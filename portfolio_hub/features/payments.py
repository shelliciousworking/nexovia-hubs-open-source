"""Owner-managed checkout links and signed Stripe payment notifications."""
from contextlib import closing
import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import abort, jsonify, request

LINK=re.compile(r'https://buy\.stripe\.com/[A-Za-z0-9_]+')
LINK_ID=re.compile(r'plink_[A-Za-z0-9]+')
PLAN_KEYS=('donation','basic','pro','creator','business','world')
PAYMENTS_START=datetime(2027,6,1,tzinfo=ZoneInfo('Europe/Amsterdam')).timestamp()


CLAIM_RECEIPT_NOTICE = (
    'UPDATE stripe_receipts SET notified=? WHERE session=? '
    'AND (notified=0 OR (notified<0 AND notified>=?))'
)


def payment_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS plan_checkout_enabled (kind TEXT PRIMARY KEY, enabled INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS payment_publication (id INTEGER PRIMARY KEY CHECK(id=1), published REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS stripe_verified_destinations (kind TEXT PRIMARY KEY,url TEXT NOT NULL, provider_id TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS checkout_links (kind TEXT PRIMARY KEY, url TEXT NOT NULL, provider_id TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS stripe_subscription_links (subscription TEXT PRIMARY KEY, kind TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS stripe_receipts (session TEXT PRIMARY KEY, kind TEXT NOT NULL, cents INTEGER NOT NULL, currency TEXT NOT NULL, notified REAL NOT NULL DEFAULT 0)')


def payments_published(c,now=None):
    now=time.time() if now is None else now
    return os.getenv('PAYMENTS_PAUSED')!='1' and now>=PAYMENTS_START and bool(c.execute('SELECT 1 FROM payment_publication WHERE id=1').fetchone())


def plan_checkout_enabled(c,kind):
    row=c.execute('SELECT enabled FROM plan_checkout_enabled WHERE kind=?',(kind,)).fetchone()
    return bool(row and row[0])


def live_checkout_url(url):
    return isinstance(url,str) and bool(LINK.fullmatch(url)) and not url.rsplit('/',1)[1].startswith('test_')


def donation_available():
    return os.getenv('STRIPE_DONATION_APPROVED')=='1'


def checkout_url(db,kind):
    if kind=='donation' and not donation_available():return ''
    with closing(db()) as c,c:
        payment_tables(c)
        if not payments_published(c):return ''
        row=c.execute('SELECT url FROM checkout_links JOIN stripe_verified_destinations USING(kind,url,provider_id) WHERE kind=?',(kind,)).fetchone()
    return row[0] if row and live_checkout_url(row[0]) else ''


def stripe_signature(payload,header,key,now):
    fields=[part.strip().partition('=') for part in header.split(',')]
    stamps=[v for k,_,v in fields if k=='t']
    if not key or len(stamps)!=1 or not re.fullmatch(r'[0-9]{1,12}',stamps[0]) or abs(now-int(stamps[0]))>300:return False
    expected=hmac.new(key.encode(),stamps[0].encode()+b'.'+payload,hashlib.sha256).hexdigest()
    return any(k=='v1' and re.fullmatch('[a-f0-9]{64}',v) and hmac.compare_digest(expected,v) for k,_,v in fields)


def register_payments(app,db,is_owner,owner_recent,notify):
    @app.route('/api/owner-checkout',methods=['GET','POST'])
    def owner_checkout():
        from .monthly_billing import monthly_price,portal_config
        if not is_owner():abort(403)
        if request.method=='POST' and not owner_recent():
            return jsonify(error='Verify 2FA again before changing a payment link.'),403
        with closing(db()) as c,c:
            payment_tables(c)
            if request.method=='POST':
                data=request.get_json(silent=True) or {}
                if data.get('action')=='plan-ready':
                    plan,enabled=data.get('kind'),data.get('enabled')
                    if plan not in PLAN_KEYS[1:] or type(enabled) is not bool:abort(400)
                    if enabled and data.get('legal_ready') is not True:abort(400,'Confirm checkout readiness first.')
                    if enabled and (not monthly_price(plan) or not portal_config() or not os.getenv('STRIPE_CHECKOUT_API_KEY','').startswith(('sk_live_','rk_live_'))):
                        return jsonify(error='Configure the monthly Stripe Price, live API key, and billing portal before enabling checkout.'),409
                    c.execute('INSERT OR REPLACE INTO plan_checkout_enabled VALUES (?,?)',(plan,int(enabled)))
                    return jsonify(ok=True)
                if data.get('action')=='publish':
                    if time.time()<PAYMENTS_START:return jsonify(error='Payments can be published from June 1, 2027 (Netherlands time).'),409
                    if data.get('legal_ready') is not True:abort(400,'Confirm checkout readiness first.')
                    if not os.getenv('STRIPE_WEBHOOK_SECRET','').startswith('whsec_'):abort(409,'Configure Stripe payment verification before publishing.')
                    if not c.execute('INSERT OR IGNORE INTO payment_publication VALUES (1,?)',(time.time(),)).rowcount:return jsonify(error='Payments were already published.'),409
                    return jsonify(ok=True)
                kind,url,provider=(data.get(key,'') for key in ('kind','url','provider_id'))
                if url and data.get('legal_ready') is not True:abort(400,'Confirm checkout readiness first.')
                if (kind not in PLAN_KEYS or not isinstance(url,str) or not isinstance(provider,str)
                        or (url and (not LINK.fullmatch(url) or not LINK_ID.fullmatch(provider)))
                        or (not url and provider)):
                    return jsonify(error='Enter a Stripe Payment Link and its Payment Link ID, or clear both fields.'),400
                if live_checkout_url(url):
                    from .monthly_billing import stripe_billing
                    try:
                        remote=stripe_billing('payment_links/'+provider)
                    except (OSError,ValueError):
                        return jsonify(error='Stripe could not verify the link. Check the live API key, its Payment Links read permission and the link ID.'),409
                    if not (remote.get('id')==provider and remote.get('url')==url and remote.get('active') is True and remote.get('livemode') is True):
                        return jsonify(error='Stripe did not confirm an active live link matching this address and ID.'),409
                c.execute('BEGIN IMMEDIATE')
                if provider and c.execute('SELECT 1 FROM checkout_links WHERE provider_id=? AND kind!=?',(provider,kind)).fetchone():
                    return jsonify(error='Use a separate Stripe link for each plan or donation.'),409
                c.execute('INSERT OR REPLACE INTO checkout_links VALUES (?,?,?)',(kind,url,provider))
                c.execute('DELETE FROM stripe_verified_destinations WHERE kind=?',(kind,))
                if live_checkout_url(url):c.execute('INSERT INTO stripe_verified_destinations VALUES (?,?,?)',(kind,url,provider))
                return jsonify(ok=True)
            rows={kind:dict(url=url,provider_id=provider,active=bool(verified and live_checkout_url(url))) for kind,url,provider,verified in
                  c.execute('SELECT l.kind,l.url,l.provider_id,v.kind FROM checkout_links l LEFT JOIN stripe_verified_destinations v USING(kind,url,provider_id)')}
            published=payments_published(c)
            enabled=[kind for kind, in c.execute('SELECT kind FROM plan_checkout_enabled WHERE enabled=1')]
            pending=c.execute('SELECT COUNT(*) FROM stripe_receipts WHERE notified<=0').fetchone()[0]
        return jsonify(links=rows,published=published,enabled=enabled,monthly_configured=[key for key in PLAN_KEYS[1:] if monthly_price(key) and portal_config() and os.getenv('STRIPE_CHECKOUT_API_KEY','').startswith(('sk_live_','rk_live_'))],donation_approved=donation_available(),webhook_configured=bool(os.getenv('STRIPE_WEBHOOK_SECRET')),pending=pending)

    @app.post('/stripe/webhook')
    def stripe_webhook():
        if request.content_length is None or request.content_length>262144:abort(413)
        payload=request.get_data(cache=False)
        now=time.time()
        if not stripe_signature(payload,request.headers.get('Stripe-Signature',''),os.getenv('STRIPE_WEBHOOK_SECRET',''),now):abort(400)
        try:
            event=json.loads(payload)
            event_type=event.get('type')
            if event.get('livemode') is not True or event_type not in ('checkout.session.completed','checkout.session.async_payment_succeeded','invoice.paid','customer.subscription.deleted'):
                return jsonify(ok=True)
            obj=event['data']['object']
            sid,plink,cents,currency=(obj.get(k) for k in ('id','payment_link','amount_total','currency'))
            if event_type=='customer.subscription.deleted':
                from .monthly_billing import monthly_tables
                from .plan_checkout import order_tables
                with closing(db()) as c,c:
                    order_tables(c);monthly_tables(c);c.execute('BEGIN IMMEDIATE')
                    order=(obj.get('metadata') or {}).get('nexovia_order')
                    ended=event.get('created')
                    if type(ended) is not int or not 0<ended<=now:ended=int(now)
                    c.execute('UPDATE monthly_orders SET ended=? WHERE ended=0 AND (subscription=? OR (subscription IS NULL AND id=?))',(ended,sid,order))
                    c.execute("UPDATE plan_orders SET state='expired' WHERE id=? AND state='open' AND EXISTS (SELECT 1 FROM monthly_orders m WHERE m.id=? AND ended>0)",(order,order))
                return jsonify(ok=True)
            renewal=event_type=='invoice.paid'
            subscription=obj.get('subscription')
            if renewal:
                if obj.get('billing_reason') not in ('subscription_create','subscription_cycle') or obj.get('status')!='paid':return jsonify(ok=True)
                parent=obj.get('parent') or {}
                details=parent.get('subscription_details') or {}
                subscription=details.get('subscription') or subscription
                cents=obj.get('amount_paid')
        except (ValueError,TypeError,KeyError,AttributeError):abort(400)
        subscription_ok=isinstance(subscription,str) and bool(re.fullmatch(r'sub_[A-Za-z0-9]{1,160}',subscription))
        from .plan_checkout import settle_plan_checkout,order_tables
        from .monthly_billing import monthly_tables,settle_monthly_invoice
        order=(obj.get('metadata') or {}).get('nexovia_order') if not renewal else None
        if (not isinstance(sid,str) or not re.fullmatch(r'(?:in_|cs_live_)[A-Za-z0-9_]{1,240}',sid)
                or (renewal and (not subscription_ok or not sid.startswith('in_')))
                or (not renewal and (obj.get('payment_status')!='paid' or not sid.startswith('cs_live_') or (not order and (not isinstance(plink,str) or not LINK_ID.fullmatch(plink)))))
                or type(cents) is not int or cents<=0 or not isinstance(currency,str) or not re.fullmatch(r'[a-z]{3}',currency)):
            return jsonify(ok=True)
        with closing(db()) as c,c:
            payment_tables(c);order_tables(c);monthly_tables(c)
            c.execute('BEGIN IMMEDIATE')
            if order:
                if c.execute('SELECT 1 FROM monthly_orders WHERE id=?',(order,)).fetchone():return jsonify(ok=True)
                match=settle_plan_checkout(c,order,obj,now)
            elif renewal:
                match=settle_monthly_invoice(c,obj,now)
                if not match and obj.get('billing_reason')=='subscription_cycle':
                    match=c.execute('SELECT kind FROM stripe_subscription_links WHERE subscription=?',(subscription,)).fetchone()
            else:
                match=c.execute('SELECT kind FROM checkout_links WHERE provider_id=? AND url!=?',(plink,'')).fetchone()
            if not match:return jsonify(ok=True)
            kind=match[0]
            if not renewal and subscription_ok and kind!='donation':
                c.execute('INSERT INTO stripe_subscription_links VALUES (?,?) ON CONFLICT(subscription) DO NOTHING',(subscription,kind))
            inserted=c.execute('INSERT INTO stripe_receipts(session,kind,cents,currency) VALUES (?,?,?,?) ON CONFLICT(session) DO NOTHING',(sid,kind,cents,currency)).rowcount
            if inserted:
                received=event.get('created')
                if type(received) is not int or not 0<received<=now:received=now
                c.execute('INSERT OR IGNORE INTO state VALUES (?,?)',('finance-receipt:'+sid,json.dumps(received)))
            if kind=='donation' and not renewal:
                from .support_recognition import record_donation
                record_donation(c,sid,obj.get('client_reference_id'),now)
            claimed = c.execute(CLAIM_RECEIPT_NOTICE, (-now, sid, 60-now)).rowcount
            if not claimed:
                row=c.execute('SELECT notified FROM stripe_receipts WHERE session=?',(sid,)).fetchone()
                if row and row[0]>0:return jsonify(ok=True)
                return jsonify(error='Notification already processing.'),503
        try:
            notify(kind,cents,currency,sid)
        except Exception:
            with closing(db()) as c,c:c.execute('UPDATE stripe_receipts SET notified=0 WHERE session=? AND notified=?',(sid,-now))
            return jsonify(error='Payment recorded. Notification will retry.'),503
        with closing(db()) as c,c:c.execute('UPDATE stripe_receipts SET notified=? WHERE session=? AND notified=?',(time.time(),sid,-now))
        return jsonify(ok=True)
