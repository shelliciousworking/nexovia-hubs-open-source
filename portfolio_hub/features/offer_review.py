"""Manual publication review of specific versions of sale and commission offers."""

import hashlib
import json
import secrets
from contextlib import closing

from flask import abort, redirect, render_template, request

from .commissions import commission_sets


def tables(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS offer_publication_reviews (
        kind TEXT NOT NULL, item TEXT NOT NULL, version TEXT NOT NULL, status TEXT NOT NULL,
        PRIMARY KEY(kind,item)
    )""")


def settings(connection):
    row=connection.execute("SELECT value FROM state WHERE name='offer_review_settings'").fetchone()
    configured=json.loads(row[0]) if row else {}
    return {key:configured.get(key,True) for key in ('listing','commission')}


def version(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def listing_version(row):
    # title, description, price, seller type, listing kind, encoded bundle members
    return version(list(row))


def commission_version(portfolio):
    if (portfolio.get('modules',{}).get('commissions') and 'commissions' not in portfolio.get('hiddenSections',[])
            and portfolio.get('commissions',{}).get('status') in ('open','waitlist')):
        return version(portfolio['commissions'])
    return ''


def decisions(connection, kind):
    tables(connection)
    return {key:(stamp,status) for key,stamp,status in connection.execute(
        'SELECT item,version,status FROM offer_publication_reviews WHERE kind=?',(kind,))}


def status(approved, item, stamp):
    decision=approved.get(str(item))
    return decision[1] if decision and decision[0]==stamp else 'pending'


def restrict_public_commission(portfolio, required, approved):
    if not required:
        return
    blocked=set()
    for key,label,offer in commission_sets(portfolio):
        if offer.get('status') not in ('open','waitlist'):
            continue
        pid=portfolio['id']
        item=pid if key=='commissions' else pid+':'+key
        stamp=commission_version(portfolio) if key=='commissions' else version([label,offer])
        if status(approved,item,stamp)!='approved':
            blocked.add(key)
    if 'commissions' in blocked:
        portfolio['modules']['commissions']=False
        portfolio.pop('commissions',None)
    if blocked:
        portfolio['customSections']=[section for section in portfolio.get('customSections',[]) if section['id'] not in blocked]


def review_queue(connection):
    from .marketplace import sales_tables

    sales_tables(connection)
    required=settings(connection)
    listing_decisions=decisions(connection,'listing')
    commission_decisions=decisions(connection,'commission')
    queue=[]
    for row in connection.execute("""SELECT id,portfolio,seller,title,description,cents,seller_type,kind,items
            FROM sale_listings WHERE active=1 ORDER BY id DESC"""):
        listing,pid,seller,title,description,price,seller_type,_,_=row
        stamp=listing_version(row[3:])
        if required['listing'] or seller_type=='business':
            queue.append(dict(kind='listing',item=str(listing),title=title,description=description,
                              price=f'EUR {price/100:.2f}',owner=seller,version=stamp,
                              status=status(listing_decisions,listing,stamp)))
    if required['commission']:
        snapshot=connection.execute("SELECT value FROM state WHERE name='public'").fetchone()
        owners=dict(connection.execute('SELECT pid,kid FROM portfolio_owners'))
        for portfolio in (json.loads(snapshot[0]).get('portfolios',[]) if snapshot else []):
            pid=portfolio['id']
            for key,label,offers in commission_sets(portfolio):
                if offers.get('status') not in ('open','waitlist'):
                    continue
                title=portfolio.get('banner',{}).get('title','Portfolio')
                item=pid if key=='commissions' else pid+':'+key
                stamp=commission_version(portfolio) if key=='commissions' else version([label,offers])
                queue.append(dict(kind='commission',item=item,title=title if key=='commissions' else title+' — '+label,
                                  description=offers.get('intro',''),tiers=offers.get('tiers',[]),
                                  owner=owners.get(pid,'owner'),version=stamp,
                                  status=status(commission_decisions,item,stamp)))
    return required,queue


def register(app, db, actor_info, csrf, access_event):
    @app.route('/management/offer-reviews',methods=['GET','POST'])
    def offer_reviews():
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(connection)
            if 'inbox' not in permissions:
                abort(403)
            required,queue=review_queue(connection)
            if request.method=='POST':
                if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                operation=request.form.get('action')
                if operation=='settings':
                    if actor!='owner':
                        abort(403)
                    updated={key:request.form.get(key)=='1' for key in required}
                    connection.execute("INSERT OR REPLACE INTO state VALUES ('offer_review_settings',?)",(json.dumps(updated),))
                elif operation in ('approved','declined'):
                    current=next((offer for offer in queue if offer['kind']==request.form.get('kind')
                                  and offer['item']==request.form.get('item')),None)
                    if not current or current['version']!=request.form.get('version'):
                        abort(409,'This offer changed. Reload the review queue.')
                    if actor!='owner' and actor==current['owner']:
                        abort(403,'A different moderator must review your offer.')
                    connection.execute('INSERT OR REPLACE INTO offer_publication_reviews VALUES (?,?,?,?)',
                                       (current['kind'],current['item'],current['version'],operation))
                    access_event(connection,actor,'Offer publication review '+operation)
                else:
                    abort(400)
                from urllib.parse import urlencode
                filters = {name: request.args[name][:100] for name in ('state','account') if name in request.args}
                return redirect(request.path + ('?' + urlencode(filters) if filters else ''),303)
            selected=request.args.get('state','pending')
            if selected not in ('pending','approved','declined'):
                abort(400)
            account=request.args.get('account','').strip()[:100]
            if account:
                from .account_directory import search_accounts
                accounts={row[0] for row in search_accounts(connection,account)} | {account}
                queue=[offer for offer in queue if offer['owner'] in accounts]
            return render_template('offer_reviews.html',title='Offer publication reviews',owner=actor=='owner',
                                   required=required,queue=[offer for offer in queue if offer['status']==selected][:100],
                                   token=csrf(),selected=selected,account=account)
