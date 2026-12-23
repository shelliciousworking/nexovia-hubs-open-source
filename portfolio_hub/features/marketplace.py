"""Classified listings and private sales enquiries. Checkout and delivery are offsite."""

from contextlib import closing
from decimal import Decimal
import json
import re
import time

from flask import abort, jsonify, make_response, redirect, render_template, request, session, url_for
from secrets import compare_digest

from . import external_sales
from . import content_language
from .age_safety import contact_age, guardian_restriction, private_chat_age_allowed
from .publication_review import credential_location
from . import content_language, offer_review, readers, professions, seller_checkout, public_language
from .sale_reviews import record_ready_review, review_prompt, review_tables, reviews_for_listing
from .sale_photos import PHOTO_UPLOAD_LIMIT, is_photo_token, photo_tables, prepare_photo, save_photo

CATALOGUE_TEMPLATES = ('sales','writer','mangaka')

NOTICE = 'sales-preview-v1'
SALES_TERMS_VERSION = 'product-listing-v5'


def sales_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS verified_companies (kid TEXT PRIMARY KEY, name TEXT NOT NULL, verified REAL NOT NULL)')
    c.execute("""CREATE TABLE IF NOT EXISTS sale_listings (
        id INTEGER PRIMARY KEY, portfolio TEXT NOT NULL, seller TEXT NOT NULL, title TEXT NOT NULL,
        description TEXT NOT NULL, cents INTEGER NOT NULL, seller_type TEXT NOT NULL,
        kind TEXT NOT NULL, items TEXT NOT NULL, active INTEGER NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sale_portfolio_index ON sale_listings(portfolio,seller,id)')
    c.execute("""CREATE TABLE IF NOT EXISTS sale_enquiries (
        id INTEGER PRIMARY KEY, listing INTEGER NOT NULL, seller TEXT NOT NULL, buyer TEXT NOT NULL,
        title TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL,
        UNIQUE(listing,buyer)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS sale_messages (
        id INTEGER PRIMARY KEY, enquiry INTEGER NOT NULL, author TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS sale_confirmations (
        enquiry INTEGER PRIMARY KEY, listing INTEGER NOT NULL, seller_ok INTEGER NOT NULL DEFAULT 0,
        buyer_ok INTEGER NOT NULL DEFAULT 0, stars INTEGER CHECK(stars BETWEEN 1 AND 5)
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sale_confirmations_listing ON sale_confirmations(listing)')
    c.execute('CREATE INDEX IF NOT EXISTS sale_messages_thread ON sale_messages(enquiry,id)')
    c.execute('CREATE INDEX IF NOT EXISTS sale_enquiries_by_buyer ON sale_enquiries(buyer,updated)')
    c.execute('CREATE INDEX IF NOT EXISTS sale_enquiries_by_seller ON sale_enquiries(seller,updated)')
    c.execute('CREATE TABLE IF NOT EXISTS sale_listing_settings (listing INTEGER PRIMARY KEY, show_sold INTEGER NOT NULL)')
    c.execute("""CREATE TABLE IF NOT EXISTS sale_buy_requests (
        enquiry INTEGER PRIMARY KEY, buyer TEXT NOT NULL, seller TEXT NOT NULL,
        created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sale_request_rate ON sale_buy_requests(buyer,created)')
    c.execute("""CREATE TABLE IF NOT EXISTS sale_alerts (
        recipient TEXT, thread INTEGER, event TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(recipient,thread))""")
    seller_checkout.tables(c)
    review_tables(c)
    photo_tables(c)


def notify_sale(c,recipient,thread,event):
    c.execute("""INSERT INTO sale_alerts VALUES (?,?,?,?) ON CONFLICT(recipient,thread)
                 DO UPDATE SET event=CASE WHEN instr(' · '||sale_alerts.event||' · ',' · '||excluded.event||' · ')>0
                 THEN sale_alerts.event ELSE sale_alerts.event||' · '||excluded.event END,updated=excluded.updated""",(recipient,thread,event,time.time()))


def delete_sales_data(c, kid):
    external_sales.delete_seller(c,kid)
    sales_tables(c)
    c.execute('DELETE FROM sale_alerts WHERE thread IN (SELECT id FROM sale_enquiries WHERE buyer=? OR seller=?)',(kid,kid))
    c.execute('DELETE FROM seller_checkouts WHERE seller=?',(kid,))
    c.execute('DELETE FROM verified_companies WHERE kid=?',(kid,))
    for table in ('sale_review_reports','sale_review_content','sale_review_ready','sale_buy_requests'):
        c.execute(f'DELETE FROM {table} WHERE enquiry IN (SELECT id FROM sale_enquiries WHERE buyer=? OR seller=?)',(kid,kid))
    c.execute('DELETE FROM sale_listing_settings WHERE listing IN (SELECT id FROM sale_listings WHERE seller=?)',(kid,))
    for table in ('sale_photos','sale_terms_acceptance'):
        c.execute(f'DELETE FROM {table} WHERE listing IN (SELECT id FROM sale_listings WHERE seller=?)',(kid,))
    c.execute('DELETE FROM sale_confirmations WHERE enquiry IN (SELECT id FROM sale_enquiries WHERE buyer=? OR seller=?)',(kid,kid))
    c.execute('DELETE FROM sale_messages WHERE enquiry IN (SELECT id FROM sale_enquiries WHERE buyer=? OR seller=?)',(kid,kid))
    c.execute('DELETE FROM sale_enquiries WHERE buyer=? OR seller=?',(kid,kid))
    c.execute('DELETE FROM sale_listings WHERE seller=?',(kid,))


def price_cents(value):
    if not re.fullmatch(r'[0-9]{1,7}(?:[.,][0-9]{1,2})?', value):
        raise ValueError('Enter an EUR price with up to two decimals.')
    cents = int(Decimal(value.replace(',', '.')) * 100)
    if cents <= 0:
        raise ValueError('Enter a price greater than zero.')
    return cents


def listing_rows(c, portfolio, seller, include_hidden):
    company=c.execute('SELECT name FROM verified_companies WHERE kid=?',(seller,)).fetchone()
    rows = c.execute("""SELECT l.id,l.title,l.description,l.cents,l.seller_type,l.kind,l.items,l.active,
        COALESCE(o.show_sold,1) FROM sale_listings l LEFT JOIN sale_listing_settings o ON o.listing=l.id
        WHERE l.portfolio=? AND l.seller=? ORDER BY l.id DESC LIMIT 100""", (portfolio, seller)).fetchall()
    ratings = {sid: (sold, rating, reviews) for sid, sold, rating, reviews in c.execute("""
        SELECT l.id, count(*),
            avg(CASE WHEN COALESCE(r.hidden,0)=0 THEN s.stars END),
            count(CASE WHEN COALESCE(r.hidden,0)=0 THEN s.stars END) FROM sale_listings l
        JOIN sale_confirmations s ON s.listing=l.id
        LEFT JOIN sale_review_content r ON r.enquiry=s.enquiry
        WHERE l.portfolio=? AND l.seller=? AND s.seller_ok=1 AND s.buyer_ok=1
        GROUP BY l.id""", (portfolio, seller))}
    photos = {sid:(token,status) for sid,token,status in c.execute("""SELECT p.listing,p.token,p.status
        FROM sale_photos p JOIN sale_listings l ON l.id=p.listing WHERE l.portfolio=? AND l.seller=?""",
        (portfolio,seller))}
    required=offer_review.settings(c)['listing']
    approvals=offer_review.decisions(c,'listing')
    review_states={row[0]:offer_review.status(approvals,row[0],offer_review.listing_version(row[1:7]))
                   if required or row[4]=='business' else 'approved' for row in rows}
    active_items = {row[0]:row[1] for row in rows if row[5]=='item' and row[7]
                    and (row[4]!='business' or company) and review_states[row[0]]=='approved'}
    elsewhere=external_sales.totals(c,portfolio,seller)
    result = []
    for sid,title,description,cents,seller_type,kind,encoded,active,show_sold in rows:
        items = json.loads(encoded)
        available = bool(active and review_states[sid]=='approved' and (seller_type!='business' or company)
                         and (kind=='item' or all(item in active_items for item in items)))
        if available or include_hidden:
            local_sold,rating,reviews=ratings.get(sid, (0, None, 0))
            external_sold=elsewhere.get(sid,0)
            sold=local_sold+external_sold
            show_count=bool(show_sold or include_hidden)
            token,status=photos.get(sid,('',''))
            photo = '/sales/photo/'+token if status=='approved' or (include_hidden and status=='pending') else ''
            result.append(dict(company=company[0] if company and seller_type=='business' else '',sold=sold if show_count else None,external_sold=external_sold if show_count else None,sales_badge=external_sales.badge(sold) if show_count else '',show_sold=bool(show_sold),rating=rating or 0,reviews=reviews,id=sid,title=title,description=description,cents=cents,seller_type=seller_type,kind=kind,
                               items=items,item_names=[active_items.get(item,'Unavailable item') for item in items],
                               available=available,active=bool(active),photo=photo,
                               photo_status=status if include_hidden else '', publication_review=review_states[sid] if include_hidden else ''))
    if not include_hidden:seller_checkout.protect_public_links(result)
    return result


def business_summary(c, seller, profile, public):
    if not profile.get('business'):
        return None
    sales_tables(c)
    public_ids = {p['id'] for p in public.get('portfolios', ()) if p.get('template') in CATALOGUE_TEMPLATES}
    products = sold = 0
    for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(seller,)):
        if pid in public_ids:
            listings = listing_rows(c,pid,seller,False)
            products += len(listings)
            sold += sum(item['sold'] or 0 for item in listings)
    return dict(products=products,sold=sold,verified=bool(c.execute(
        'SELECT 1 FROM verified_companies WHERE kid=?',(seller,)).fetchone()))


def listing_available(c, listing, pid, seller):
    return any(item['id']==listing for item in listing_rows(c,pid,seller,False))

def checked_text(c, value, limit, *, report=False):
    value = value.strip()
    if not 1 <= len(value) <= limit:
        abort(400, 'Enter text within the displayed length limit.')
    if not report and public_language.blocked_text(c,value):abort(400,'Use different wording before submitting this offer.')
    if not report and seller_checkout.MISPLACED.search(value):abort(400,seller_checkout.WARNING)
    if credential_location(value, {row[0] for row in c.execute('SELECT digest FROM access_keys')}):
        abort(400, 'Remove private credentials before sending or publishing.')
    return value


def register_marketplace(app,db,profile_actor,profile_name,visible_snapshot,csrf,policy_accepted,owner_recent,actor_info,access_event,incident_restricted):
    def sales_actor(c):
        creator,_ = profile_actor(c)
        if creator or not session.get('reader_session'):
            return creator, False
        reader = readers.signed_in(c)
        return (reader, True) if reader and not incident_restricted(c,reader) else (None, False)

    def sale_terms(c, actor, reader):
        if not actor:
            return False
        if reader and c.execute('SELECT 1 FROM reader_accounts WHERE id=? AND terms=?',
                               (actor, readers.POLICY_VERSION)).fetchone():
            return True
        return policy_accepted(c,actor)

    seller_checkout.register(app,db,sales_actor,sale_terms,visible_snapshot,csrf,actor_info,owner_recent,access_event)
    external_sales.register(app,db,actor_info,csrf,access_event)

    def begin_form(c,actor,allow_photo=False):
        request.max_content_length = PHOTO_UPLOAD_LIMIT+32_768 if allow_photo else 8192
        request.max_form_parts = 32
        if not actor or not compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)
        if not sale_terms(c,actor,actor.startswith('reader_')):
            abort(403, 'Accept the current platform terms before continuing.')
        if request.files and not allow_photo:
            abort(403)
        if allow_photo and request.files:
            from portfolio_hub.upload_scan import scan_upload
            owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(request.view_args['pid'],)).fetchone()
            if actor != (owner[0] if owner else 'owner'):abort(403)
            for field in ('photo','screenshot'):
                picture=request.files.get(field)
                if picture and picture.filename:
                    scan_upload(picture,PHOTO_UPLOAD_LIMIT)
        c.execute('BEGIN IMMEDIATE')
        if allow_photo and sales_actor(c)[0]!=actor:abort(403)
        if actor.startswith('reader_') and readers.signed_in(c)!=actor:
            abort(403)

    def allowed_contact(c,buyer,seller):
        if not profile_name(c,buyer) or not profile_name(c,seller):
            return False
        if not private_chat_age_allowed(c,buyer,seller):return False
        if any(guardian_restriction(c,kid,'contact') for kid in (buyer,seller)):
            return False
        c.execute('CREATE TABLE IF NOT EXISTS social_blocks (kid TEXT,target TEXT,PRIMARY KEY(kid,target))')
        return not c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',
                             (buyer,seller,seller,buyer)).fetchone()

    def allowed_request(c,buyer,seller):
        if not buyer.startswith('reader_'):
            return allowed_contact(c,buyer,seller)
        readers.tables(c)
        if c.execute("SELECT 1 FROM reader_controls WHERE kid=? AND status!='active'",(buyer,)).fetchone():return False
        if not profile_name(c,seller) or guardian_restriction(c,seller,'contact'):
            return False
        c.execute('CREATE TABLE IF NOT EXISTS social_blocks (kid TEXT,target TEXT,PRIMARY KEY(kid,target))')
        return not c.execute('SELECT 1 FROM social_blocks WHERE kid=? AND target=?',(seller,buyer)).fetchone()

    @app.route('/sales/company-verification',methods=['GET','POST'])
    def company_verification():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if actor!='owner':abort(403)
            sales_tables(c)
            if request.method=='POST':
                if not owner_recent():abort(403,'Verify owner 2FA first.')
                if not compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                kid=request.form.get('kid','').strip()
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',kid):abort(400)
                if request.form.get('action')=='revoke':
                    c.execute('DELETE FROM verified_companies WHERE kid=?',(kid,))
                else:
                    if request.form.get('confirmed')!='1' or not profile_name(c,kid):abort(400)
                    name=checked_text(c,request.form.get('name',''),120)
                    c.execute('INSERT OR REPLACE INTO verified_companies VALUES (?,?,?)',(kid,name,time.time()))
                return redirect(url_for('company_verification'),303)
            companies=c.execute('SELECT kid,name FROM verified_companies ORDER BY name').fetchall()
            return render_template('company_verification.html',title='Company verification',companies=companies,csrf=csrf())

    @app.route('/sales/<pid>', methods=['GET','POST'])
    def sales_catalogue(pid):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid):
            abort(404)
        with closing(db()) as c,c:
            actor,reader=sales_actor(c)
            sales_tables(c)
            if request.method=='POST':
                begin_form(c,actor,allow_photo=bool(actor and not reader))
            row=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            seller=row[0] if row else 'owner'
            module_view = request.args.get('view') if request.method == 'GET' else None
            manage=actor==seller and module_view != 'public-modules'
            if module_view == 'editor-modules' and not manage:
                abort(403)
            state=c.execute("SELECT value FROM state WHERE name='draft'").fetchone() if manage else None
            portfolios=(json.loads(state[0]).get('portfolios',[]) if state else []) if manage else visible_snapshot(c)['portfolios']
            portfolio=next((p for p in portfolios if p['id']==pid and p.get('template') in CATALOGUE_TEMPLATES),None)
            if not portfolio or not profile_name(c,seller):
                abort(404)
            options=listing_rows(c,pid,seller,manage and module_view != 'preview-modules')
            seller_badges=[b for b in professions.badges(c,seller) if b['verified']]
            if module_view in ('editor-modules', 'preview-modules', 'public-modules'):
                return {'listings': options, 'seller_badges':seller_badges}, 200, {'Cache-Control': 'private, no-store'}
            if request.method=='POST':
                form=request.form
                action=form.get('action')
                sid=form.get('listing',type=int)
                current=next((item for item in options if item['id']==sid),None)
                if action=='external-sales' and manage and current:
                    if current['kind']!='item':
                        abort(400,'External sales proof must match one product.')
                    from portfolio_hub.features.storage_capacity import pause_writes
                    pause_writes(c)
                    external_sales.submit(c,sid,seller,current['title'],form.get('source','').strip(),
                                          form.get('count',type=int),request.files.get('screenshot'))
                    return redirect(url_for('sales_catalogue',pid=pid,sales_claim='sent',_anchor='listing-'+str(sid)),303)
                if action=='report-review' and manage and current:
                    enquiry=form.get('review',type=int)
                    review=c.execute("""SELECT s.stars,COALESCE(r.body,''),COALESCE(r.edited,0)
                        FROM sale_confirmations s LEFT JOIN sale_review_content r ON r.enquiry=s.enquiry
                        WHERE s.enquiry=? AND s.listing=? AND s.seller_ok=1 AND s.buyer_ok=1 AND s.stars IS NOT NULL""",
                        (enquiry,sid)).fetchone()
                    if not review:abort(404)
                    reason=checked_text(c,form.get('reason',''),800,report=True)
                    stars,body,version=review
                    c.execute("""INSERT OR IGNORE INTO sale_review_reports(enquiry,reason,body,stars,version,reported)
                        SELECT ?,?,?,?,?,? WHERE NOT EXISTS (
                            SELECT 1 FROM sale_review_reports WHERE enquiry=? AND resolution=''
                        )""", (enquiry,reason,body,stars,version,time.time(),enquiry))
                    return redirect(url_for('sales_catalogue',pid=pid,reviews=sid,reported=1),303)
                if action=='save' and manage:
                    if sid is not None and not current:
                        abort(404)
                    if sid is None and len(options)>=100:
                        abort(409,'This catalogue has reached its listing limit.')
                    kind,seller_type=form.get('kind'),form.get('seller_type')
                    if kind not in ('item','bundle') or seller_type not in ('individual','business'):
                        abort(400)
                    if current and current['kind']!=kind:
                        abort(400,'Create a separate listing to change from item to bundle.')
                    if form.get('publish_ack')!=SALES_TERMS_VERSION:
                        abort(400,'Accept the current Terms of Sale before saving this listing.')
                    title=checked_text(c,form.get('title',''),80)
                    description=checked_text(c,form.get('description',''),1500)
                    if any(content_language.blocked(text) or content_language.emoji_limit_exceeded(text)
                           for text in (title,description)):
                        abort(400,'Use different wording or fewer emoji in the listing.')

                    try:
                        cents=price_cents(form.get('price','').strip())
                        items=list(dict.fromkeys(int(item) for item in form.getlist('items'))) if kind=='bundle' else []
                    except ValueError as exc:
                        abort(400,str(exc))
                    allowed={item['id'] for item in options if item['kind']=='item'}
                    if kind=='bundle' and (not 2<=len(items)<=12 or not set(items)<=allowed):
                        abort(400,'Select 2–12 items from this catalogue.')
                    active=form.get('active')=='1'
                    if active and seller_type=='business' and not c.execute('SELECT 1 FROM verified_companies WHERE kid=?',(seller,)).fetchone():
                        abort(409,'Request company verification through Contact us before publishing a business listing.')
                    if active and guardian_restriction(c,actor,'publish'):
                        abort(403,'Parental publishing protections are active.')
                    photo_file=request.files.get('photo')
                    if photo_file and guardian_restriction(c,actor,'publish'):
                        abort(403,'Parental publishing protections are active.')
                    from portfolio_hub.features.storage_capacity import pause_writes
                    if photo_file and photo_file.filename:pause_writes(c)
                    photo=prepare_photo(photo_file)
                    values=(title,description,cents,seller_type,kind,json.dumps(items),int(active))
                    if sid is None:
                        sid=c.execute("""INSERT INTO sale_listings(portfolio,seller,title,description,cents,seller_type,kind,items,active)
                            VALUES (?,?,?,?,?,?,?,?,?)""",(pid,seller,*values)).lastrowid
                    else:
                        c.execute("""UPDATE sale_listings SET title=?,description=?,cents=?,seller_type=?,kind=?,items=?,active=?
                            WHERE id=? AND portfolio=? AND seller=?""",(*values,sid,pid,seller))
                    c.execute('INSERT OR REPLACE INTO sale_listing_settings VALUES (?,?)',(sid,int(form.get('show_sold')=='1')))
                    c.execute('INSERT OR REPLACE INTO sale_terms_acceptance VALUES (?,?,?,?)',
                              (sid,seller,SALES_TERMS_VERSION,time.time()))
                    if 'payment_link' in form:
                        seller_checkout.submit(c,(seller,pid,'listing',str(sid)),f'{title} · EUR {cents/100:.2f}',seller_checkout.identity(title,cents),
                            form.get('payment_link','').strip(),form.get('payment_version',''),form.get('withdraw')=='1')
                    if photo is not None:
                        save_photo(c,sid,seller,photo)
                    elif form.get('remove_photo')=='1':
                        c.execute('DELETE FROM sale_photos WHERE listing=?',(sid,))
                    return redirect(url_for('sales_catalogue',pid=pid),303)
                if action not in ('contact','buy-request') or manage or not current or form.get('notice')!=NOTICE:
                    abort(403)
                if not allowed_request(c,actor,seller) or (reader and action!='buy-request'):
                    abort(403,'Sales contact is unavailable for this account.')
                old=c.execute('SELECT id FROM sale_enquiries WHERE listing=? AND buyer=?',(sid,actor)).fetchone()
                if old:
                    return redirect(url_for('sales_inquiries',thread=old[0]),303)
                now=time.time()
                if action=='buy-request':
                    recent=c.execute('SELECT seller,created FROM sale_buy_requests WHERE buyer=? AND created>? ORDER BY created',
                                     (actor,now-3600)).fetchall()
                    same_seller=[at for target,at in recent if target==seller and at>now-600]
                    wait=max(recent[-5][1]+3600-now if len(recent)>=5 else 0,
                             same_seller[-3]+600-now if len(same_seller)>=3 else 0)
                    if wait>0:
                        seconds=int(wait)+1
                        return (f'Too many new buy requests. Try again in about {(seconds+59)//60} minutes. '
                                'You can still open and manage existing requests.'),429,{'Retry-After':str(seconds)}
                else:
                    if c.execute("""SELECT COUNT(*) FROM sale_enquiries e
                        WHERE e.buyer=? AND (SELECT min(created) FROM sale_messages WHERE enquiry=e.id)>?""",
                        (actor,now-3600)).fetchone()[0]>=5:
                        abort(429)
                    body=checked_text(c,form.get('body',''),1000)
                thread=c.execute('INSERT INTO sale_enquiries(listing,seller,buyer,title,updated) VALUES (?,?,?,?,?)',
                                 (sid,seller,actor,current['title'],now)).lastrowid
                if action=='buy-request':
                    c.execute('INSERT INTO sale_buy_requests(enquiry,buyer,seller,created) VALUES (?,?,?,?)',
                              (thread,actor,seller,now))
                else:
                    from portfolio_hub.features.storage_capacity import pause_writes
                    pause_writes(c)
                    c.execute('INSERT INTO sale_messages(enquiry,author,body,created) VALUES (?,?,?,?)',(thread,actor,body,now))
                notify_sale(c,seller,thread,'New buy request' if action=='buy-request' else 'New sales enquiry')
                return redirect(url_for('sales_inquiries',thread=thread),303)
            terms_ok=sale_terms(c,actor,reader)
            if actor and not terms_ok:session['policy_return_path']=request.path
            review_id=request.args.get('reviews',type=int)
            if review_id is not None:
                item=next((listing for listing in options if listing['id']==review_id),None)
                if not item:abort(404)
                page=min(500,max(0,request.args.get('page',0,type=int)))
                reviews=reviews_for_listing(c,review_id,manage,page)
                return render_template('sale_reviews.html',title=item['title']+' reviews',
                    pid=pid,item=item,reviews=reviews[:20],more=len(reviews)>20,page=page,manage=manage,
                    terms_ok=terms_ok,csrf=csrf(),reported=request.args.get('reported')=='1')
            edit=request.args.get('edit',type=int) if manage else None
            editing=next((item for item in options if item['id']==edit),None)
            link=seller_checkout.get_link(c,(seller,pid,'listing',str(edit))) if editing else None
            return render_template('sales_catalogue.html',editing_link=link,title=portfolio.get('banner',{}).get('title') or 'Sales catalogue',
                                   seller_badges=seller_badges,bookshop=portfolio.get('template') in ('writer','mangaka'),pid=pid,seller=profile_name(c,seller),actor=actor,manage=manage,
                                   listings=options,editing=editing,items=[item for item in options if item['kind']=='item'],
                                   notice=NOTICE,terms_ok=terms_ok,reader=reader,csrf=csrf(),sales_terms=SALES_TERMS_VERSION)

    @app.get('/sales/photo/<token>')
    def sales_photo(token):
        if not is_photo_token(token):abort(404)
        with closing(db()) as c,c:
            sales_tables(c)
            row=c.execute("""SELECT l.id,l.portfolio,l.seller,p.status,p.image
                FROM sale_photos p JOIN sale_listings l ON l.id=p.listing WHERE p.token=? AND p.status!='rejected'""",
                (token,)).fetchone()
            if not row:abort(404)
            listing,pid,seller,status,image=row
            actor,_,permissions=actor_info(c)
            if actor!=seller and 'inbox' not in permissions:
                if status!='approved' or not profile_name(c,seller):abort(404)
                if not any(p['id']==pid and p.get('template') in CATALOGUE_TEMPLATES for p in visible_snapshot(c)['portfolios']):
                    abort(404)
                if not listing_available(c,listing,pid,seller):abort(404)
            return make_response(image,200,{'Content-Type':'image/jpeg','X-Content-Type-Options':'nosniff'})

    @app.route('/sales/photo-queue',methods=['GET','POST'])
    def sales_photo_queue():
        with closing(db()) as c,c:
            actor,_,permissions=actor_info(c)
            if not actor or 'inbox' not in permissions:abort(403)
            sales_tables(c)
            if request.method=='POST':
                begin_form(c,actor)
                if 'remove' not in permissions:abort(403)
                token=request.form.get('token','')
                decision=request.form.get('decision')
                if not is_photo_token(token) or decision not in ('approve','reject'):abort(400)
                if decision=='approve':
                    row=c.execute("UPDATE sale_photos SET status='approved' WHERE token=? AND status='pending' RETURNING listing",(token,)).fetchone()
                else:
                    row=c.execute("UPDATE sale_photos SET status='rejected',image=X'' WHERE token=? AND status IN ('pending','approved') RETURNING listing",(token,)).fetchone()
                if not row:abort(409,'This photo has changed. Reopen the queue.')
                access_event(c,actor,'product photo '+decision+' listing '+str(row[0]))
                return redirect(url_for('sales_photo_queue'),303)
            approved=request.args.get('status')=='approved'
            page=min(500,max(0,request.args.get('page',0,type=int)))
            photos=c.execute("""SELECT p.token,l.title,l.portfolio,l.id FROM sale_photos p
                JOIN sale_listings l ON l.id=p.listing WHERE p.status=?
                ORDER BY p.updated DESC,p.listing DESC LIMIT 25 OFFSET ?""",
                ('approved' if approved else 'pending',page*24)).fetchall()
            return render_template('sale_photo_queue.html',title='Product photo moderation',photos=photos[:24],
                approved=approved,more=len(photos)>24,page=page,can_decide='remove' in permissions,csrf=csrf())

    @app.route('/sales/inquiries',methods=['GET','POST'])
    def sales_inquiries():
        with closing(db()) as c,c:
            actor,reader=sales_actor(c)
            if not actor:
                abort(403)
            sales_tables(c)
            if request.method=='GET' and request.args.get('view')=='alerts':
                count=c.execute('SELECT COUNT(*) FROM sale_alerts WHERE recipient=?',(actor,)).fetchone()[0]
                return jsonify(unread=count),200,{'Cache-Control':'private, no-store'}
            if request.method=='GET' and request.args.get('view')=='chats':
                rows=c.execute("""SELECT e.id,e.title FROM sale_enquiries e
                    JOIN sale_buy_requests r ON r.enquiry=e.id
                    LEFT JOIN sale_confirmations s ON s.enquiry=e.id
                    WHERE (e.buyer=? OR e.seller=?) AND r.status='accepted' AND e.closed=0
                    AND NOT (COALESCE(s.seller_ok,0)=1 AND COALESCE(s.buyer_ok,0)=1)
                    ORDER BY e.updated DESC LIMIT 50""",(actor,actor))
                return jsonify(chats=[dict(id=i,title=title) for i,title in rows]),200,{'Cache-Control':'private, no-store'}
            if request.method=='POST':
                begin_form(c,actor)
            thread=request.args.get('thread',type=int)
            selected=c.execute('SELECT id,title,buyer,seller,closed,listing FROM sale_enquiries WHERE id=? AND (buyer=? OR seller=?)',
                               (thread,actor,actor)).fetchone() if thread else None
            if thread and not selected:
                abort(404)
            request_row=c.execute('SELECT status FROM sale_buy_requests WHERE enquiry=?',(thread,)).fetchone() if selected else None
            request_status=request_row[0] if request_row else None
            def chat_open():
                if not selected or selected[4] or request_status not in (None,'accepted'):
                    return False
                buyer,seller=selected[2:4]
                if request_status is None:
                    return allowed_contact(c,buyer,seller)
                if not allowed_request(c,buyer,seller) or any(guardian_restriction(c,k,'contact') for k in (buyer,seller)):
                    return False
                if buyer.startswith('reader_'):
                    if (not c.execute("SELECT 1 FROM reader_accounts WHERE id=? AND role='public'",(buyer,)).fetchone()
                        or incident_restricted(c,buyer)):return False
                ages=[contact_age(c,k) for k in (buyer,seller)]
                return 'Age undeclared' not in ages and private_chat_age_allowed(c,buyer,seller)
            can_confirm=not request_row or request_status=='accepted'
            if request.method=='POST':
                if not selected:
                    abort(404)
                action=request.form.get('action')
                event=None
                if action in ('accept-request','decline-request') and actor==selected[3] and request_status=='pending':
                    if action=='accept-request' and not allowed_request(c,selected[2],selected[3]):abort(403)
                    status='accepted' if action=='accept-request' else 'declined'
                    event='Request '+status
                    c.execute('UPDATE sale_buy_requests SET status=? WHERE enquiry=?',(status,thread))
                    c.execute('UPDATE sale_enquiries SET updated=? WHERE id=?',(time.time(),thread))
                elif action=='close' and (not request_row or actor==selected[3] and request_status=='accepted'):
                    if not selected[4]:event='Sales chat closed'
                    c.execute('UPDATE sale_enquiries SET closed=1 WHERE id=?',(thread,))
                elif action=='confirm-sale' and can_confirm:
                    if request.form.get('confirmed')!='1':abort(400)
                    c.execute('INSERT OR IGNORE INTO sale_confirmations(enquiry,listing) VALUES (?,?)',(thread,selected[5]))
                    column='buyer_ok' if actor==selected[2] else 'seller_ok'
                    if c.execute(f'UPDATE sale_confirmations SET {column}=1 WHERE enquiry=? AND {column}=0',(thread,)).rowcount:
                        event='Purchase confirmation received'
                    record_ready_review(c,thread)
                    c.execute('''UPDATE sale_enquiries SET closed=1 WHERE id=? AND EXISTS
                        (SELECT 1 FROM sale_confirmations WHERE enquiry=? AND buyer_ok=1 AND seller_ok=1)''',(thread,thread))
                elif action=='rate-sale':
                    stars=request.form.get('stars',type=int)
                    prior=c.execute("""SELECT s.stars,COALESCE(r.body,''),COALESCE(r.hidden,0) FROM sale_confirmations s
                        LEFT JOIN sale_review_content r ON r.enquiry=s.enquiry
                        WHERE s.enquiry=? AND s.buyer_ok=1 AND s.seller_ok=1""", (thread,)).fetchone()
                    if actor!=selected[2] or stars not in range(1,6) or prior is None or prior[2]==2:
                        abort(403)
                    body=request.form.get('review_text','').strip()
                    if body:
                        body=checked_text(c,body,1200)
                        if re.search(r'https?://|[^\s@]+@[^\s@]+\.[^\s@]+',body,re.I):
                            abort(400,'Leave links and email addresses out of public reviews.')
                    if prior[:2]!=(stars,body):
                        event='Review updated' if prior[0] else 'New buyer review'
                        c.execute('UPDATE sale_confirmations SET stars=? WHERE enquiry=?',(stars,thread))
                        c.execute("""INSERT INTO sale_review_content(enquiry,body,edited) VALUES (?,?,?)
                            ON CONFLICT(enquiry) DO UPDATE SET body=excluded.body,edited=excluded.edited""",
                            (thread,body,time.time()))
                elif action=='reply' and chat_open():
                    event='New sales message'
                    if c.execute('SELECT 1 FROM sale_confirmations WHERE enquiry=? AND buyer_ok=1 AND seller_ok=1',(thread,)).fetchone():abort(403)
                    now=time.time()
                    count,last=c.execute('SELECT COUNT(*),MAX(created) FROM sale_messages WHERE enquiry=? AND author=?',
                                         (thread,actor)).fetchone()
                    if count>=50 or (last and now-last<2):
                        abort(429)
                    body=checked_text(c,request.form.get('body',''),1000)
                    from portfolio_hub.features.storage_capacity import pause_writes
                    pause_writes(c)
                    c.execute('INSERT INTO sale_messages(enquiry,author,body,created) VALUES (?,?,?,?)',(thread,actor,body,now))
                    c.execute('UPDATE sale_enquiries SET updated=? WHERE id=?',(now,thread))
                else:
                    abort(403)
                if event:notify_sale(c,selected[2] if actor==selected[3] else selected[3],thread,event)
                return redirect(url_for('sales_inquiries',thread=thread),303)
            if request.method=='GET' and request.args.get('view')=='messages':
                if not selected:abort(404)
                confirmed=c.execute('SELECT 1 FROM sale_confirmations WHERE enquiry=? AND buyer_ok=1 AND seller_ok=1',(thread,)).fetchone()
                writable=bool(not confirmed and sale_terms(c,actor,reader) and chat_open())
                since=max(0,request.args.get('after',0,type=int))
                rows=c.execute('SELECT id,author,body FROM sale_messages WHERE enquiry=? AND id>? ORDER BY id LIMIT 100',(thread,since))
                return jsonify(writable=writable,messages=[dict(id=i,own=k==actor,body=b) for i,k,b in rows]),200,{'Cache-Control':'private, no-store'}
            if selected:c.execute('DELETE FROM sale_alerts WHERE recipient=? AND thread=?',(actor,thread))
            threads=c.execute("""SELECT e.id,e.title,e.buyer,e.seller,e.closed,r.status,a.event FROM sale_enquiries e
                LEFT JOIN sale_alerts a ON a.thread=e.id AND a.recipient=?
                LEFT JOIN sale_buy_requests r ON r.enquiry=e.id
                WHERE e.buyer=? OR e.seller=? ORDER BY (a.updated IS NOT NULL) DESC,a.updated DESC,(r.status='pending') DESC,e.updated DESC LIMIT 100""",
                (actor,actor,actor)).fetchall()
            messages=c.execute('SELECT id,author,body FROM sale_messages WHERE enquiry=? ORDER BY id LIMIT 100',(thread,)).fetchall() if selected else []
            confirmation=c.execute('SELECT seller_ok,buyer_ok,stars FROM sale_confirmations WHERE enquiry=?',(thread,)).fetchone() or (0,0,None)
            review=c.execute('SELECT body,hidden FROM sale_review_content WHERE enquiry=?',(thread,)).fetchone() or ('',0)
            peer=(selected[2] if actor==selected[3] else selected[3]) if selected else None
            terms_ok=sale_terms(c,actor,reader)
            if not terms_ok:session['policy_return_path']=request.path
            item=c.execute('SELECT id,portfolio FROM sale_listings WHERE id=?',(selected[5],)).fetchone() if selected else None
            return render_template('sales_inquiries.html',title='Sales requests & enquiries',actor=actor,threads=threads,
                                   seller_badges=[b for b in professions.badges(c,selected[3]) if b["verified"]] if selected else [],selected=selected,confirmation=confirmation,review=review,item=item,
                                   request_status=request_status,can_confirm=can_confirm,
                                   peer=('Browsing account' if peer.startswith('reader_') else profile_name(c,peer)) if peer else None,
                                   messages=messages,terms_ok=terms_ok,
                                   contact=bool(terms_ok and chat_open() and not all(confirmation[:2])),csrf=csrf())

    @app.get('/api/sales-review-prompt')
    def sales_review_prompt():
        with closing(db()) as c,c:
            actor,reader=sales_actor(c)
            if not actor or not sale_terms(c,actor,reader) or session.get('sales_review_prompt_seen'):
                return jsonify(review=None)
            sales_tables(c)
            prompt=review_prompt(c,actor,session.get('sales_login_at'))
            if prompt:session['sales_review_prompt_seen']=True
            return jsonify(review=prompt)

    @app.route('/sales/review-queue',methods=['GET','POST'])
    def sales_review_queue():
        with closing(db()) as c,c:
            actor,_,permissions=actor_info(c)
            if not actor or 'inbox' not in permissions:
                abort(403)
            sales_tables(c)
            if request.method=='POST':
                begin_form(c,actor)
                report=request.form.get('report',type=int)
                action=request.form.get('action')
                case=c.execute('''SELECT r.enquiry,r.resolution,COALESCE(v.hidden,0) FROM sale_review_reports r
                    LEFT JOIN sale_review_content v ON v.enquiry=r.enquiry WHERE r.id=?''',(report,)).fetchone()
                if not case:abort(404)
                if action in ('hide','restore','delete') and 'remove' not in permissions:abort(403)
                if case[2]==2:abort(409,'This review was deleted.')
                if action=='delete':
                    if request.form.get('confirm_delete')!='1':abort(400,'Confirm permanent deletion.')
                    c.execute('''INSERT INTO sale_review_content VALUES (?,'',0,2)
                        ON CONFLICT(enquiry) DO UPDATE SET body='',edited=0,hidden=2''',(case[0],))
                    c.execute('UPDATE sale_confirmations SET stars=NULL WHERE enquiry=?',(case[0],))
                    c.execute("UPDATE sale_review_reports SET resolution='deleted',body='',stars=0 WHERE enquiry=?",(case[0],))
                elif action=='reopen' and case[1]:
                    c.execute("UPDATE sale_review_reports SET resolution='' WHERE id=?",(report,))
                elif action=='restore' and case[2]==1 and case[1] in ('','hidden'):
                    c.execute('UPDATE sale_review_content SET hidden=0 WHERE enquiry=?',(case[0],))
                    c.execute("UPDATE sale_review_reports SET resolution='restored' WHERE enquiry=? AND resolution='hidden'",(case[0],))
                    c.execute("UPDATE sale_review_reports SET resolution='restored',body='' WHERE id=?",(report,))
                elif action in ('dismiss','hide') and not case[1]:
                    if action=='hide':
                        c.execute("""INSERT INTO sale_review_content VALUES (?,'',0,1)
                            ON CONFLICT(enquiry) DO UPDATE SET hidden=1""", (case[0],))
                    c.execute("UPDATE sale_review_reports SET resolution=?,body='' WHERE id=?",
                              ('hidden' if action=='hide' else 'dismissed',report))
                else:abort(409,'This report has already been handled.')
                access_event(c,actor,'sales review '+action+' '+str(report))
                return redirect(url_for('sales_review_queue',status='resolved' if action in ('restore','delete') else 'pending'),303)
            resolved=request.args.get('status')=='resolved'
            page=min(500,max(0,request.args.get('page',0,type=int)))
            cases=c.execute("""SELECT r.id,l.title,r.reason,r.stars,r.body,r.resolution,
                s.stars AS current_rating,COALESCE(v.body,'') AS current_body,COALESCE(v.hidden,0)
                FROM sale_review_reports r JOIN sale_enquiries e ON e.id=r.enquiry
                JOIN sale_listings l ON l.id=e.listing JOIN sale_confirmations s ON s.enquiry=e.id
                LEFT JOIN sale_review_content v ON v.enquiry=e.id
                WHERE (r.resolution!='')=? ORDER BY r.id DESC LIMIT 31 OFFSET ?""",
                (resolved,page*30)).fetchall()
            return render_template('sale_review_queue.html',title='Sales review moderation',cases=cases[:30],
                resolved=resolved,page=page,more=len(cases)>30,can_hide='remove' in permissions,csrf=csrf())
