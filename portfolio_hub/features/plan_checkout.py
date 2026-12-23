"""Stripe Checkout admission and settlement of previously issued prepaid orders."""
import json
import math
import os
import re
import secrets
import time
from contextlib import closing
from urllib.parse import urlencode, urlsplit
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import abort, redirect, request

from portfolio_hub.web.origin import public_origin
from .verification import basic_available
from .membership import BILLING_ZONE, PLANS, student_rate, subscription_cents, active_entitlement, next_billing_month, tables, unlock_plan_growth
from datetime import datetime
from .payments import payment_tables, payments_published, plan_checkout_enabled
from .monthly_billing import active_monthly, monthly_price, monthly_tables, portal_config, stripe_billing, valid_monthly_price
from .policies import POLICY_VERSION




def order_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS plan_orders (
        id TEXT PRIMARY KEY, actor TEXT NOT NULL, plan TEXT NOT NULL, prior_ref TEXT NOT NULL,
        cents INTEGER NOT NULL, starts REAL NOT NULL, ends REAL NOT NULL, cutoff INTEGER NOT NULL,
        state TEXT NOT NULL, sid TEXT NOT NULL DEFAULT '')""")
    c.execute('CREATE TABLE IF NOT EXISTS checkout_attempts (actor TEXT PRIMARY KEY, window_start REAL NOT NULL, last_attempt REAL NOT NULL, attempts INTEGER NOT NULL)')
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_open_plan_order ON plan_orders(actor) WHERE state='open'")


def stripe_request(path,params=None,key=None):
    token=os.getenv('STRIPE_CHECKOUT_API_KEY','')
    if not token.startswith(('sk_live_','rk_live_')):raise ValueError('Live Stripe Checkout is unconfigured')
    headers={'Authorization':'Bearer '+token,'Accept':'application/json'}
    if key:headers['Idempotency-Key']=key
    data=urlencode(params).encode() if params is not None else None
    with urlopen(Request('https://api.stripe.com/v1/checkout/sessions'+path,data=data,headers=headers),timeout=10) as response:
        return json.loads(response.read(131072))


def verified_checkout_url(url):
    if not isinstance(url,str) or len(url)>2500:
        return False
    try:
        parts=urlsplit(url)
    except ValueError:
        return False
    if not re.fullmatch(r'/c/pay/[A-Za-z0-9_]+',parts.path):
        return False
    fragment=parts.fragment
    if fragment and not re.fullmatch(r'[A-Za-z0-9%_~.!()*+,;=:@/-]{1,2048}',fragment):
        return False
    return url=='https://checkout.stripe.com'+parts.path+('#'+fragment if fragment else '')


def billing_anchor(c,actor,stamp):
    row=c.execute('SELECT day FROM plan_billing_anchors WHERE kid=?',(actor,)).fetchone()
    return row[0] if row else datetime.fromtimestamp(stamp,BILLING_ZONE).day


def quote(c,actor,plan,now):
    if plan not in PLANS or plan=='free':abort(400)
    current=active_entitlement(c,actor,now)
    ref,previous,start,end=current if current else ('','free',0,0)
    if plan==previous:abort(409,'This plan is already active. Renew after the paid period ends.')
    if c.execute("SELECT 1 FROM subscription_payments p JOIN subscription_periods s ON s.ref=p.ref WHERE p.kid=? AND s.starts>? AND p.refund!='refunded'",(actor,now)).fetchone():
        abort(409,'You already have a paid plan scheduled.')
    amount=PLANS[plan][2]
    if current and end-now<3600:abort(409,'Wait until the current period ends before making this change.')
    if current and amount<PLANS[previous][2]:
        return ref,amount,end,next_billing_month(end,billing_anchor(c,actor,start))
    if current:
        return ref,max(50,math.ceil((amount-PLANS[previous][2])*(end-now)/max(next_billing_month(start,billing_anchor(c,actor,start))-start,end-start,1))),now,end
    return '',amount,now,next_billing_month(now)


def settle_plan_checkout(c,order,obj,now):
    tables(c)
    order_tables(c)
    if not isinstance(order,str) or not re.fullmatch('[a-f0-9]{32}',order):return None
    row=c.execute('SELECT actor,plan,prior_ref,cents,starts,ends,state,sid,cutoff FROM plan_orders WHERE id=?',(order,)).fetchone()
    if not row:return None
    actor,plan,prior,cents,start,end,state,sid,cutoff=row
    paid_sid=obj.get('id')
    if obj.get('amount_total')!=cents or obj.get('currency')!='eur' or obj.get('client_reference_id')!=order or sid and sid!=paid_sid:return None
    if state=='paid':return (plan,)
    if state=='review':return (plan+' (manual review)',)
    if state!='open':return None
    current=active_entitlement(c,actor,now)
    expected=(current[0] if current else '')==prior
    if not expected or end<=now or now>=cutoff+86400:
        c.execute("UPDATE plan_orders SET state='review',sid=? WHERE id=?",(paid_sid,order))
        return (plan+' (manual review)',)
    if not prior:
        anchor=datetime.fromtimestamp(now,BILLING_ZONE).day
        c.execute('INSERT INTO plan_billing_anchors VALUES (?,?) ON CONFLICT(kid) DO UPDATE SET day=excluded.day',(actor,anchor))
        start,end=now,next_billing_month(now,anchor)
    c.execute('INSERT INTO subscription_payments(ref,kid,plan,paid,expires) VALUES (?,?,?,?,?)',(paid_sid,actor,plan,now,end))
    c.execute('INSERT INTO subscription_periods VALUES (?,?)',(paid_sid,max(start,now)))
    c.execute("UPDATE plan_orders SET state='paid',sid=? WHERE id=?",(paid_sid,order))
    if plan=='world':unlock_plan_growth(c,now)
    return (plan,)


def register_plan_checkout(app,db,profile_actor,csrf,policy_accepted):
    @app.post('/membership/checkout')
    def start_plan_checkout():
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        if request.form.get('accept')!='1':abort(400,'Review and accept the monthly subscription terms.')
        if request.form.get('immediate')!='1':abort(400,'Request immediate service to continue to checkout, or return to your account without purchasing.')
        selected=request.form.get('plan','')
        now=time.time()
        with closing(db()) as c,c:
            actor,identity=profile_actor(c)
            if not identity or actor=='owner' or not policy_accepted(c,actor):abort(403)
            tables(c);payment_tables(c);order_tables(c);monthly_tables(c)
            if selected not in PLANS or selected=='free':abort(400)
            if selected=='basic' and not basic_available(c,actor):
                abort(409,'Basic is unavailable for Verified Creator accounts.')
            student=selected=='pro' and student_rate(c,actor)
            amount=subscription_cents(selected,student)
            price=monthly_price('student_pro' if student else selected)
            if not price or not portal_config() or not os.getenv('STRIPE_CHECKOUT_API_KEY','').startswith(('sk_live_','rk_live_')):abort(503,'Monthly checkout is unavailable.')
            address=c.execute('SELECT address FROM account_email WHERE kid=?',(actor,)).fetchone()
            if not address or not address[0]:abort(409,'Verify your account email before purchasing a plan.')
            if not payments_published(c,now) or not plan_checkout_enabled(c,selected):abort(503,'Plan checkout is unavailable.')
            c.execute('BEGIN IMMEDIATE')
            if active_monthly(c,actor):abort(409,'Manage your existing subscription in Stripe.')
            if active_entitlement(c,actor,now):abort(409,'Start monthly billing after your current paid access ends.')
            if c.execute("SELECT 1 FROM subscription_payments p JOIN subscription_periods s ON s.ref=p.ref WHERE p.kid=? AND s.starts>? AND p.refund!='refunded'",(actor,now)).fetchone():abort(409,'You already have paid access scheduled.')
            recent=c.execute('SELECT window_start,last_attempt,attempts FROM checkout_attempts WHERE actor=?',(actor,)).fetchone()
            if recent and now-recent[0]<60:
                if now-recent[1]<2 or recent[2]>=6:
                    return 'Please wait before retrying checkout.',429,{'Retry-After':str(max(2,math.ceil(60-(now-recent[0])) if recent[2]>=6 else 2))}
                c.execute('UPDATE checkout_attempts SET last_attempt=?,attempts=attempts+1 WHERE actor=?',(now,actor))
            else:
                c.execute('INSERT OR REPLACE INTO checkout_attempts VALUES (?,?,?,1)',(actor,now,now))
            row=c.execute("SELECT id,plan,cents,cutoff,sid FROM plan_orders WHERE actor=? AND state='open'",(actor,)).fetchone()
        if row and row[3]<=now:
            if not row[4]:abort(409,'Previous checkout needs reconciliation. Contact support.')
            try:remote=stripe_request('/'+row[4])
            except (OSError,ValueError):abort(503,'Stripe could not verify the previous checkout.')
            if remote.get('status')!='expired':abort(409,'A previous checkout is still open or awaiting confirmation.')
            with closing(db()) as c,c:
                c.execute("UPDATE plan_orders SET state='expired' WHERE id=? AND state='open'",(row[0],))
        if not row or not row[4]:
            try:
                if not valid_monthly_price(stripe_billing('prices/'+price),amount):raise ValueError
            except (OSError,ValueError):abort(503,'The configured Stripe price does not match this monthly plan.')
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT 1 FROM plan_orders WHERE actor=? AND state='review'",(actor,)).fetchone():
                abort(409,'A previous payment is under review. Contact support before trying again.')
            row=c.execute("SELECT id,plan,cents,cutoff,sid FROM plan_orders WHERE actor=? AND state='open'",(actor,)).fetchone()
            if active_monthly(c,actor) or active_entitlement(c,actor,now):abort(409,'This account already has paid access or a subscription.')
            if selected=='basic' and not basic_available(c,actor):
                abort(409,'Basic is unavailable for Verified Creator accounts.')
            if (selected=='pro' and student_rate(c,actor))!=student:abort(409,'Student status changed. Review the price and try again.')
            from . import storage_capacity
            if selected=='world':
                storage_capacity.pause_writes(c)
            if row:
                if selected=='world':
                    storage_capacity.require_world_capacity(storage_capacity.summary(c))
                order,plan,cents,cutoff,sid=row
                if selected!=plan:abort(409,'Finish or let your open checkout expire before choosing a different plan.')
                saved=c.execute('SELECT price FROM monthly_orders WHERE id=?',(order,)).fetchone()
                if not saved:abort(409,'A previous prepaid checkout is still open. Wait for it to expire.')
                if cents!=amount or saved[0]!=price:abort(409,'An earlier checkout has a different rate. Wait for it to expire before continuing.')
                if not c.execute('SELECT 1 FROM state WHERE name=?',('immediate_delivery:'+order,)).fetchone():
                    abort(409,'An earlier checkout did not record this request. Wait for it to expire before continuing.')
            else:
                before=storage_capacity.summary(c)
                prior,_,starts,ends=quote(c,actor,selected,now)
                cents=amount
                order,plan,cutoff,sid=secrets.token_hex(16),selected,int(now)+3600,''
                c.execute("INSERT INTO plan_orders(id,actor,plan,prior_ref,cents,starts,ends,cutoff,state) VALUES (?,?,?,?,?,?,?,?,'open')",
                          (order,actor,plan,prior,cents,starts,ends,cutoff))
                storage_capacity.check(c,before,world=selected=='world')
                c.execute('INSERT INTO state VALUES (?,?)',('immediate_delivery:'+order,
                    json.dumps({'requested_at':now,'policy_version':POLICY_VERSION})))
            c.execute('INSERT OR IGNORE INTO monthly_orders(id,price) VALUES (?,?)',(order,price))
        params={'mode':'subscription','expires_at':cutoff,'client_reference_id':order,'metadata[nexovia_order]':order,'metadata[immediate_delivery_requested]':'true',
                'success_url':public_origin()+'/membership?checkout=return','cancel_url':public_origin()+'/membership',
                'payment_method_types[0]':'card','automatic_tax[enabled]':'true','line_items[0][price]':price,
                'line_items[0][quantity]':1,'customer_email':address[0],'subscription_data[metadata][nexovia_order]':order}
        try:
            result=stripe_request('/'+sid) if sid else stripe_request('',params,order)
            url=result.get('url') or ''
            session_id=result.get('id') or ''
            if (not verified_checkout_url(url) or not isinstance(session_id,str)
                    or not re.fullmatch(r'cs_live_[A-Za-z0-9_]{1,240}',session_id)):
                raise ValueError('Checkout is not open')
        except (OSError,ValueError):abort(503,'Stripe checkout could not open. Retry this plan or contact support.')
        with closing(db()) as c,c:
            changed=c.execute("UPDATE plan_orders SET sid=? WHERE id=? AND state='open' AND (sid='' OR sid=?)",(session_id,order,session_id)).rowcount
            if not changed:abort(409,'This checkout already changed. Refresh your plan page.')
        return redirect(url,303)
