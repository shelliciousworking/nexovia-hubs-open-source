"""Stripe subscription invoices and the customer portal for Nexovia Hub plans."""
import json
import os
import re
import time
from contextlib import closing
from urllib.parse import urlencode, urlsplit
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import abort, current_app, redirect, request

from .membership import PLANS, tables, unlock_plan_growth
from portfolio_hub.web.origin import public_origin


def monthly_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS monthly_orders (
        id TEXT PRIMARY KEY, price TEXT NOT NULL, subscription TEXT UNIQUE, customer TEXT,
        ended INTEGER NOT NULL DEFAULT 0
    )""")


def monthly_price(plan):
    value=os.getenv('STRIPE_MONTHLY_PRICE_'+plan.upper(),'')
    return value if re.fullmatch(r'price_[A-Za-z0-9]{1,160}',value) else ''


def portal_config():
    value=os.getenv('STRIPE_BILLING_PORTAL_CONFIGURATION','')
    return value if re.fullmatch(r'bpc_[A-Za-z0-9]{1,160}',value) else ''


def stripe_billing(path,params=None):
    token=os.getenv('STRIPE_CHECKOUT_API_KEY','')
    if not token.startswith(('sk_live_','rk_live_')):raise ValueError('Live Stripe is unconfigured')
    headers={'Authorization':'Bearer '+token,'Accept':'application/json'}
    data=urlencode(params).encode() if params is not None else None
    with urlopen(Request('https://api.stripe.com/v1/'+path,data=data,headers=headers),timeout=10) as response:
        return json.loads(response.read(256000))


def valid_monthly_price(item,cents):
    recurrence=item.get('recurring') or {}
    return (item.get('livemode') is True and item.get('active') is True
        and item.get('currency')=='eur' and item.get('unit_amount')==cents and item.get('tax_behavior')=='inclusive'
        and recurrence.get('interval')=='month' and recurrence.get('interval_count')==1
        and recurrence.get('usage_type')=='licensed')


def active_monthly(c,actor):
    monthly_tables(c)
    return c.execute("""SELECT m.customer,o.plan FROM monthly_orders m JOIN plan_orders o ON o.id=m.id
        WHERE o.actor=? AND m.customer IS NOT NULL AND m.ended=0 ORDER BY o.cutoff DESC LIMIT 1""",(actor,)).fetchone()


def settle_monthly_invoice(c,obj,now):
    if obj.get('status')!='paid' or obj.get('billing_reason') not in ('subscription_create','subscription_cycle'):
        return None
    details=(obj.get('parent') or {}).get('subscription_details') or obj.get('subscription_details') or {}
    order=(details.get('metadata') or {}).get('nexovia_order')
    sub=details.get('subscription') or obj.get('subscription')
    customer=obj.get('customer')
    if not (isinstance(sub,str) and re.fullmatch(r'sub_[A-Za-z0-9]{1,160}',sub) and
            isinstance(customer,str) and re.fullmatch(r'cus_[A-Za-z0-9]{1,160}',customer)):
        return None
    monthly_tables(c)
    row=c.execute("""SELECT o.id,o.actor,o.plan,o.cents,o.state,m.price,m.subscription,m.customer,m.ended
        FROM monthly_orders m JOIN plan_orders o ON o.id=m.id
        WHERE m.subscription=? OR (m.id=? AND m.subscription IS NULL)""",(sub,order)).fetchone()
    if not row:return None
    order,actor,plan,cents,state,price,_,known_customer,ended=row
    line_item=obj.get('lines') or {}
    lines=line_item.get('data') or []
    if (actor=='owner' or state not in ('open','paid','expired') or known_customer and known_customer!=customer
        or obj.get('currency')!='eur' or obj.get('amount_paid')!=cents or line_item.get('has_more') or len(lines)!=1):
        return None
    line=lines[0]
    line_price=((line.get('pricing') or {}).get('price_details') or {}).get('price') or (line.get('price') or {}).get('id')
    period=line.get('period') or {}
    start,end=period.get('start'),period.get('end')
    if (line_price!=price or line.get('quantity')!=1 or type(start) is not int or type(end) is not int
            or not 27*86400<=end-start<=32*86400 or start>now+86400):
        return None
    recorded=(obj.get('status_transitions') or {}).get('paid_at')
    if ended and not (type(recorded) is int and 0<recorded<=ended):return None
    if state=='expired' and not ended:return None
    tables(c)
    c.execute('UPDATE monthly_orders SET subscription=?,customer=? WHERE id=?',(sub,customer,order))
    c.execute("UPDATE plan_orders SET state='paid' WHERE id=?",(order,))
    ref=obj['id']
    paid=(obj.get('status_transitions') or {}).get('paid_at')
    paid=paid if type(paid) is int and 0<paid<=now else min(start,now)
    if c.execute('INSERT OR IGNORE INTO subscription_payments(ref,kid,plan,paid,expires) VALUES (?,?,?,?,?)',
                 (ref,actor,plan,paid,end)).rowcount:
        c.execute('INSERT INTO subscription_periods VALUES (?,?)',(ref,start))
        c.execute('INSERT INTO invoiced_rates VALUES (?,?)',(ref,cents))
        if plan=='world':unlock_plan_growth(c,now)
    return (plan,)


def register_monthly_portal(app,db,profile_actor,csrf):
    @app.post('/membership/billing')
    def monthly_portal():
        import secrets
        from .plan_checkout import order_tables
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        with closing(db()) as c,c:
            actor,identity=profile_actor(c)
            if not identity or actor=='owner':abort(403)
            order_tables(c)
            row=active_monthly(c,actor)
        config=portal_config()
        if not row or not config:abort(409,'Contact support for help with billing.')
        try:
            result=stripe_billing('billing_portal/sessions',{'customer':row[0],'configuration':config,
                'return_url':public_origin()+('/account-settings' if current_app.config['PRIVATE_PREVIEW'] else '/membership')})
            url=result.get('url','')
            parsed=urlsplit(url)
            if (not re.fullmatch(r'/p/session/[A-Za-z0-9_]+',parsed.path)
                    or url!='https://billing.stripe.com'+parsed.path):
                raise ValueError
        except (OSError,ValueError):abort(503,'Stripe billing is temporarily unavailable.')
        return redirect(url,303)

