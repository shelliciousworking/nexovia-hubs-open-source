"""Seller checkout destinations are bound to one offer and reviewed before use."""
import hashlib
import json
import re
import secrets
import time
from contextlib import closing
from urllib.parse import urlsplit

from flask import abort, redirect, render_template, request, url_for

from .age_safety import guardian_restriction
from .commissions import commission_sets


PROVIDERS = {
    'buy.stripe.com': r'/[A-Za-z0-9]+',
    'www.paypal.com': r'/ncp/payment/[A-Za-z0-9]+',
    'square.link': r'/u/[A-Za-z0-9_-]+',
    'pay.sumup.com': r'/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)?',
}
MISPLACED = re.compile(r'(?i)\b(?:buy\.stripe\.com|checkout\.stripe\.com|paypal\.me|paypal\.com/(?:ncp/payment|paypalme|pay|invoice)|square\.link|pay\.sumup\.com|tikkie\.me|cash\.app|venmo\.com|revolut\.me)(?:[/?:#]|\b)|https?://[^\s/]+/(?:checkout|payment|pay)(?:[/?#]|\b)')
WARNING = 'Payment links belong in the payment box. Check the listing, course or commission. If its box is empty, do not pay using a link sent elsewhere.'


def protect_public_links(value):
    """Filter user-authored destinations at the public response boundary, including older publications."""
    if isinstance(value,dict):
        for key,child in value.items():
            if isinstance(child,str) and '.' in child and MISPLACED.search(child):
                value[key]='' if key.lower() in ('url','href','checkout','src','image','video') else WARNING
            elif isinstance(child,(list,dict)):
                protect_public_links(child)
    elif isinstance(value,list):
        for index,child in enumerate(value):
            if isinstance(child,str) and '.' in child and MISPLACED.search(child):value[index]=WARNING
            elif isinstance(child,(list,dict)):protect_public_links(child)


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS seller_checkouts (
        seller TEXT, pid TEXT, kind TEXT, item TEXT, title TEXT NOT NULL, url TEXT NOT NULL,
        signature TEXT NOT NULL, state TEXT NOT NULL, version TEXT UNIQUE NOT NULL, updated REAL NOT NULL,
        PRIMARY KEY(seller,pid,kind,item))""")
    c.execute('CREATE INDEX IF NOT EXISTS seller_checkout_queue ON seller_checkouts(state,updated)')


def supported(url):
    if not isinstance(url,str) or len(url)>512:return False
    try:
        parts=urlsplit(url)
        pattern=PROVIDERS.get(parts.netloc)
        return bool(pattern and re.fullmatch(pattern,parts.path) and url=='https://'+parts.netloc+parts.path)
    except ValueError:
        return False


def identity(title,price):
    return hashlib.sha256(json.dumps([title,price],ensure_ascii=False).encode()).hexdigest()


def get_link(c,scope):
    return c.execute('SELECT url,state,version,signature FROM seller_checkouts WHERE seller=? AND pid=? AND kind=? AND item=?',scope).fetchone()


def live_scope(scope):
    # A previous approval remains individually revocable in the same moderation queue.
    seller,pid,kind,item=scope
    return seller,pid,'live_'+kind,item


def remove_live(c,scope):
    c.execute('DELETE FROM seller_checkouts WHERE seller=? AND pid=? AND kind=? AND item=?',live_scope(scope))


def submit(c,scope,title,signature,url,version,withdraw=False):
    row=get_link(c,scope)
    if (row[2] if row else '')!=version:abort(409,'This payment link changed. Reload before editing it.')
    if not url:
        remove_live(c,scope)
        c.execute('DELETE FROM seller_checkouts WHERE seller=? AND pid=? AND kind=? AND item=?',scope)
        return
    if not supported(url):abort(400,'Use a hosted Stripe Payment Link, PayPal payment button, Square link or SumUp payment link. Leave out tracking parameters.')
    if withdraw or not row or row[3]!=signature:
        remove_live(c,scope)
    if row and row[0]==url and row[3]==signature:
        if withdraw and row[1]=='approved':
            c.execute('DELETE FROM seller_checkouts WHERE version=?',(version,))
        elif withdraw:
            c.execute('UPDATE seller_checkouts SET version=? WHERE version=?',(secrets.token_urlsafe(24),version))
        return
    if row and row[1]=='approved' and row[3]==signature and not withdraw:
        c.execute('INSERT OR REPLACE INTO seller_checkouts VALUES (?,?,?,?,?,?,?,?,?,?)',
                  (*live_scope(scope),title,row[0],signature,'approved',secrets.token_urlsafe(24),time.time()))
    c.execute('INSERT OR REPLACE INTO seller_checkouts VALUES (?,?,?,?,?,?,?,?,?,?)',
              (*scope,title,url,signature,'pending',secrets.token_urlsafe(24),time.time()))


def register(app,db,sales_actor,sale_terms,visible_snapshot,csrf,actor_info,owner_recent,access_event):
    from .marketplace import CATALOGUE_TEMPLATES,listing_rows,sales_tables

    def secure_post(c):
        request.max_content_length=4096
        if request.mimetype!='application/x-www-form-urlencoded':abort(415)
        if not secrets.compare_digest(csrf().encode(),request.form.get('csrf','').encode()):abort(403)
        c.execute('BEGIN IMMEDIATE')

    @app.route('/offer/<pid>/<kind>/<item>/payment',methods=['GET','POST'])
    def offer_payment(pid,kind,item):
        if kind not in ('listing','course','commission') or not all(re.fullmatch(r'[A-Za-z0-9_-]{1,100}',s) for s in (pid,item)):abort(404)
        with closing(db()) as c,c:
            sales_tables(c)
            if request.method=='POST':secure_post(c)
            actor,reader=sales_actor(c)
            # Initializes ownership and visibility tables and enforces publication holds.
            public=visible_snapshot(c)
            owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            seller=owner[0] if owner else 'owner'
            editing=request.args.get('edit')=='1'
            if editing:
                if actor!=seller or reader:abort(403)
                raw=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
                source=json.loads(raw[0]) if raw else {}
            else:source=public
            pf=next((p for p in source.get('portfolios',[]) if p.get('id')==pid),None)
            if not pf:abort(404)
            if kind=='listing' and pf.get('template') in CATALOGUE_TEMPLATES:
                offer=next((x for x in listing_rows(c,pid,seller,editing) if str(x['id'])==item),None)
                title=offer and offer['title']
                price=offer and offer['cents']
            elif kind=='course':
                if not editing and (not pf.get('modules',{}).get('courses') or pf.get('coursesPrivate',True) or 'courses' in pf.get('hiddenSections',[])):abort(404)
                offer=next((x for x in pf.get('courses',[]) if x.get('id')==item),None)
                title=offer and offer['title']
                price=offer and offer.get('video')
            elif kind=='commission':
                match=next(((config,tier) for _,_,config in commission_sets(pf,editing)
                            for tier in config.get('tiers',[]) if tier.get('id')==item),None)
                comm,offer=match if match else ({},None)
                title=offer and offer['name']
                price=offer and [comm.get('currency'),offer.get('price')]
            else:abort(404)
            if not title:abort(404)
            if seller!='owner' and not c.execute("SELECT 1 FROM access_keys WHERE id=? AND status='active' AND (expires IS NULL OR expires>?) AND NOT EXISTS (SELECT 1 FROM moderation_holds WHERE kid=?)",(seller,time.time(),seller)).fetchone():abort(404)
            scope=(seller,pid,kind,item)
            signature=identity(title,price)
            row=get_link(c,scope)
            previous=get_link(c,live_scope(scope)) if row and row[1] in ('pending','declined') else None
            if previous and (previous[1]!='approved' or previous[3]!=signature or not supported(previous[0])):
                previous=None
            if previous and not editing:row=previous
            approved=bool(row and row[1]=='approved' and row[3]==signature and supported(row[0]))
            if request.method=='POST':
                if not actor or not sale_terms(c,actor,reader):abort(403,'Sign in and accept the current platform terms first.')
                if guardian_restriction(c,actor,'contact'):abort(403,'Your account settings restrict this action.')
                if editing:
                    summary=title
                    if kind=='listing':summary+=f' · EUR {price/100:.2f}'
                    if kind=='commission':summary+=f' · {price[0] or ""} {price[1]} (base package)'
                    submit(c,scope,summary,signature,request.form.get('url','').strip(),request.form.get('version',''),request.form.get('withdraw')=='1')
                    return redirect(request.path+'?edit=1',303)
                if not approved or row[2]!=request.form.get('version') or request.form.get('agree')!='1':
                    abort(409,'Checkout is unavailable or changed. Open the payment box again.')
                response=redirect(row[0],303)
                response.headers['Referrer-Policy']='no-referrer'
                response.headers['Cache-Control']='no-store'
                return response
            state=row[1] if row and row[3]==signature else ('changed' if row else 'empty')
            return render_template('offer_payment.html',title=title,editing=editing,state=state,kind=kind,pid=pid,
                previous=bool(previous),approved=approved,actor=actor,terms_ok=bool(actor and sale_terms(c,actor,reader)),
                host=urlsplit(row[0]).hostname if approved else '',value=row[0] if editing and row else '',
                version=row[2] if row and (approved or editing) else '',csrf=csrf()),200,{'Cache-Control':'private, no-store'}

    @app.route('/management/payment-links',methods=['GET','POST'])
    def payment_link_reviews():
        with closing(db()) as c,c:
            tables(c)
            if request.method=='POST':secure_post(c)
            actor,_,permissions=actor_info(c)
            if not actor or not {'inbox','remove'}<=permissions:abort(403)
            if request.method=='POST':
                action=request.form.get('decision')
                if actor=='owner' and not owner_recent():abort(403,'Verify owner 2FA first.')
                if action not in ('approve','decline','revoke'):abort(400)
                version=request.form.get('version','')
                row=c.execute('SELECT seller,url,pid,kind,item FROM seller_checkouts WHERE version=?',(version,)).fetchone()
                if not row:abort(409,'The submission changed.')
                if action=='approve' and (actor==row[0] or not supported(row[1]) or request.form.get('checked')!='1'):abort(403)
                state={'approve':'approved','decline':'declined','revoke':'revoked'}[action]
                changed=c.execute('UPDATE seller_checkouts SET state=?,version=?,updated=? WHERE version=? AND state=?',
                    (state,secrets.token_urlsafe(24),time.time(),version,'approved' if action=='revoke' else 'pending')).rowcount
                if not changed:abort(409,'The submission changed.')
                if action=='approve':
                    remove_live(c,(row[0],*row[2:]))
                access_event(c,actor,'payment link '+state+' '+' '.join([row[0],*row[2:]]))
                return redirect(request.path,303)
            state='approved' if request.args.get('state')=='approved' else 'pending'
            page=max(0,request.args.get('page',0,type=int))
            rows=c.execute('SELECT seller,pid,kind,item,title,url,version FROM seller_checkouts WHERE state=? ORDER BY updated,version LIMIT 31 OFFSET ?',
                           (state,min(page,100000)*30)).fetchall()
            return render_template('payment_link_reviews.html',title='Payment link reviews',rows=rows[:30],state=state,
                        more=len(rows)>30,page=page,csrf=csrf()),200,{'Cache-Control':'private, no-store'}
