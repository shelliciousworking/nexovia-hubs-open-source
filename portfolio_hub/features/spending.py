"""Reconcile recorded transactions and owner-entered spending in EUR cents."""
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import re

from .membership import BILLING_ZONE, PLANS
from .storage_capacity import state_value

PERIOD = re.compile(r'20[0-9]{2}-(0[1-9]|1[0-2])')


def window(period):
    month = datetime.strptime(period, '%Y-%m').replace(tzinfo=BILLING_ZONE)
    following = month.replace(year=month.year+1, month=1) if month.month==12 else month.replace(month=month.month+1)
    return month.timestamp(),following.timestamp()


def report(c, period, railway):
    start,end=window(period)
    amounts=[]
    refunds=undated=0
    for plan,paid,status,amount,refund_date in c.execute("""SELECT p.plan,p.paid,p.refund,
        COALESCE(s.cents,i.cents),r.value FROM subscription_payments p LEFT JOIN invoiced_rates i ON i.ref=p.ref
        LEFT JOIN stripe_receipts s ON s.session=p.ref AND s.currency='eur'
        LEFT JOIN state r ON r.name='finance-refund:'||p.ref
        WHERE (p.paid>=? AND p.paid<?) OR p.refund='refunded'""",(start,end)):
        if plan not in PLANS:
            continue
        amount=amount if amount is not None else PLANS[plan][2]
        if start<=paid<end:
            amounts.append(amount)
        if status=='refunded':
            reversed_at=json.loads(refund_date) if refund_date is not None else None
            if reversed_at is None:
                undated+=amount
            elif start<=reversed_at<end:
                refunds+=amount
    for amount,notified,paid in c.execute("""SELECT s.cents,s.notified,p.value FROM stripe_receipts s
        LEFT JOIN state p ON p.name='finance-receipt:'||s.session
        WHERE s.currency='eur' AND NOT EXISTS (SELECT 1 FROM subscription_payments p WHERE p.ref=s.session)"""):
        received=json.loads(paid) if paid is not None else notified
        if start<=received<end:
            amounts.append(amount)
    gross=sum(amounts)
    fees=sum((amount*35+500)//1000 for amount in amounts)
    manual=state_value(c,'spending:'+period,{})
    received_adjustment=manual.get('revenue',0)
    expenses_adjustment=manual.get('cost',0)
    planned=manual.get('malware',0)
    rate=Decimal(str(railway['fx']['usd_per_eur'])) if railway and railway.get('fx') else None
    hosting=None
    if rate and rate>0:
        recorded=c.execute('SELECT cents FROM hosting_costs WHERE period=?',(period,)).fetchone()
        if recorded:
            hosting=int((Decimal(recorded[0])/rate).quantize(Decimal(1),rounding=ROUND_HALF_UP))
        elif railway['start'][:7]==period and railway.get('current_bill') is not None:
            hosting=int((Decimal(str(railway['current_bill']))*100/rate).quantize(Decimal(1),rounding=ROUND_HALF_UP))
    net_revenue=gross-fees-refunds+received_adjustment
    costs=None if hosting is None else hosting+expenses_adjustment
    return dict(period=period,gross=gross,fees=fees,refunds=refunds,undated_refunds=undated,
                revenue_adjustment=received_adjustment,cost_adjustment=expenses_adjustment,
                railway=hosting,planned_scanning=planned,net_revenue=net_revenue,
                costs=costs,balance=None if costs is None else net_revenue-costs,
                forecast_balance=None if costs is None else net_revenue-costs-planned)
