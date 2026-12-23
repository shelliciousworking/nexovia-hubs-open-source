"""Moderated sales totals from external storefronts."""
import re
import secrets
import time
from contextlib import closing
from io import BytesIO
from urllib.parse import urlsplit, urlunsplit

from flask import abort, render_template, request, redirect, send_file

from .creator_applications import valid_media_link
from .sale_photos import prepare_photo

EVIDENCE_TTL=30*86400


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS external_sales_claims (
        id TEXT PRIMARY KEY, listing INTEGER NOT NULL, seller TEXT NOT NULL, source TEXT NOT NULL,
        source_key TEXT NOT NULL, product TEXT NOT NULL, amount INTEGER NOT NULL, status TEXT NOT NULL, submitted REAL NOT NULL,
        reviewed REAL, reviewer TEXT, note TEXT NOT NULL DEFAULT ''
    )""")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS external_sales_approved_source ON external_sales_claims(source_key) WHERE status='approved'")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS external_sales_pending_source ON external_sales_claims(listing,source_key) WHERE status='pending'")
    c.execute('CREATE INDEX IF NOT EXISTS external_sales_listing ON external_sales_claims(listing,status)')
    c.execute('CREATE TABLE IF NOT EXISTS external_sales_evidence (claim TEXT PRIMARY KEY, image BLOB NOT NULL)')


def cleanup(c,now):
    tables(c)
    c.execute("""UPDATE external_sales_claims SET status='expired'
        WHERE status='pending' AND (submitted<? OR NOT EXISTS
        (SELECT 1 FROM external_sales_evidence e WHERE e.claim=external_sales_claims.id))""",(now-EVIDENCE_TTL,))
    c.execute("""DELETE FROM external_sales_evidence WHERE claim NOT IN
        (SELECT id FROM external_sales_claims WHERE status='pending')""")


def canonical_source(source):
    if not valid_media_link(source) or not source:
        abort(400,'Enter an HTTPS link to the original product listing.')
    value=urlsplit(source)
    host=value.hostname.lower().removeprefix('www.')
    if value.path in ('','/') or source.endswith('#'):
        abort(400,'Use a link to the product page rather than the storefront homepage.')
    return urlunsplit(('https',host,value.path.rstrip('/'),'',''))


def submit(c,listing,seller,product,source,amount,screenshot):
    key=canonical_source(source)
    if type(amount) is not int or not 1<=amount<=10_000_000:
        abort(400,'Enter a sales total from 1 to 10,000,000.')
    now=time.time()
    cleanup(c,now)
    if c.execute("SELECT COUNT(*) FROM external_sales_claims WHERE seller=? AND submitted>?",(seller,now-86400)).fetchone()[0]>=5:
        abort(429,'You can send five sales proofs per day.')
    if c.execute("SELECT COUNT(*) FROM external_sales_claims WHERE status='pending'").fetchone()[0]>=100:
        abort(429,'The review queue is full. Please try again later.')
    previous=c.execute("SELECT listing FROM external_sales_claims WHERE source_key=? AND status='approved'",(key,)).fetchone()
    if previous and previous[0]!=listing:
        abort(409,'This source is already counted for another listing.')
    if c.execute("SELECT 1 FROM external_sales_claims WHERE listing=? AND source_key=? AND status='pending'",(listing,key)).fetchone():
        abort(409,'This source is already waiting for review.')
    photo=prepare_photo(screenshot)
    if not photo:
        abort(400,'Attach an image showing the product and sales count.')
    reference=secrets.token_urlsafe(18)
    c.execute("""INSERT INTO external_sales_claims (id,listing,seller,source,source_key,product,amount,status,submitted)
        VALUES (?,?,?,?,?,?,?,'pending',?)""",(reference,listing,seller,key,key,product,amount,now))
    c.execute('INSERT INTO external_sales_evidence VALUES (?,?)',(reference,photo))


def totals(c,portfolio,seller):
    tables(c)
    return dict(c.execute("""SELECT x.listing,SUM(x.amount) FROM external_sales_claims x
        JOIN sale_listings l ON l.id=x.listing AND l.seller=x.seller
        WHERE l.portfolio=? AND l.seller=? AND x.status='approved' AND x.product=l.title
        GROUP BY x.listing""",(portfolio,seller)))


def badge(count):
    if count>=100_000:
        return 'Top choice'
    if count>=10_000:
        return 'Popular choice'
    return ''


def delete_seller(c,seller):
    tables(c)
    c.execute('DELETE FROM external_sales_evidence WHERE claim IN (SELECT id FROM external_sales_claims WHERE seller=?)',(seller,))
    c.execute('DELETE FROM external_sales_claims WHERE seller=?',(seller,))


def register(app,db,actor_info,csrf,access_event):
    @app.route('/management/sales-counts',methods=['GET','POST'])
    def sales_count_reviews():
        with closing(db()) as c,c:
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(c)
            if 'inbox' not in permissions:
                abort(403)
            cleanup(c,time.time())
            if request.method=='POST':
                if 'remove' not in permissions or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                reference=request.form.get('claim','')
                decision=request.form.get('decision')
                note=request.form.get('note','').strip()
                if decision not in ('approved','declined','revoked') or len(note)>500:
                    abort(400)
                claim=c.execute("""SELECT x.listing,x.seller,x.source_key,x.product,l.title
                    FROM external_sales_claims x JOIN sale_listings l ON l.id=x.listing AND l.seller=x.seller
                    WHERE x.id=? AND x.status=?""",(reference,'approved' if decision=='revoked' else 'pending')).fetchone()
                if not claim:
                    abort(409,'This claim is no longer waiting for review.')
                listing,seller,key,product,current=claim
                if decision=='approved' and product!=current:
                    abort(409,'The listing changed after this proof was sent. Decline this claim and ask the seller to resubmit.')
                if seller==actor:
                    abort(403,'A different moderator must review your claim.')
                if decision=='approved':
                    other=c.execute("SELECT listing FROM external_sales_claims WHERE source_key=? AND status='approved'",(key,)).fetchone()
                    if other and other[0]!=listing:
                        abort(409,'This source is already counted for another product.')
                    c.execute("UPDATE external_sales_claims SET status='superseded' WHERE listing=? AND source_key=? AND status='approved'",(listing,key))
                c.execute('UPDATE external_sales_claims SET status=?,reviewed=?,reviewer=?,note=? WHERE id=?',(decision,time.time(),actor,note,reference))
                c.execute('DELETE FROM external_sales_evidence WHERE claim=?',(reference,))
                access_event(c,actor,'External sales claim '+decision+' '+reference)
                return redirect(request.path+('?state=approved' if decision=='revoked' else ''),303)
            approved=request.args.get('state')=='approved'
            rows=c.execute("""SELECT x.id,x.product,x.source,x.amount,x.seller FROM external_sales_claims x
                JOIN sale_listings l ON l.id=x.listing AND l.seller=x.seller
                WHERE x.status=? ORDER BY x.submitted LIMIT 100""",('approved' if approved else 'pending',)).fetchall()
            return render_template('sales_count_reviews.html',title='External sales review',rows=rows,token=csrf(),approved=approved,can_decide='remove' in permissions),200,{'Cache-Control':'private, no-store'}

    @app.get('/management/sales-counts/evidence/<reference>')
    def sales_count_evidence(reference):
        if not re.fullmatch(r'[A-Za-z0-9_-]{24}',reference):
            abort(404)
        with closing(db()) as c,c:
            _,_,permissions=actor_info(c)
            if 'inbox' not in permissions:
                abort(403)
            tables(c)
            row=c.execute("""SELECT e.image FROM external_sales_evidence e JOIN external_sales_claims x ON x.id=e.claim
                WHERE e.claim=? AND x.status='pending' AND x.submitted>?""",(reference,time.time()-EVIDENCE_TTL)).fetchone()
            if not row:
                abort(404)
            response=send_file(BytesIO(row[0]),mimetype='image/jpeg',max_age=0)
            response.headers['Cache-Control']='private, no-store'
            return response
