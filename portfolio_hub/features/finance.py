"""Read-only finance access and owner finance controls."""

from collections import Counter
from contextlib import closing
from datetime import datetime
from decimal import Decimal
import re
from secrets import compare_digest
import time

from flask import abort, redirect, render_template, request, session

from .membership import BILLING_ZONE, PLANS, tables as membership_tables
from .payments import PAYMENTS_START, payment_tables, payments_published


def finance_role(c, actor):
    c.execute('CREATE TABLE IF NOT EXISTS finance_roles (kid TEXT PRIMARY KEY)')
    return bool(c.execute('SELECT 1 FROM finance_roles WHERE kid=?', (actor,)).fetchone())


def hosting_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS hosting_costs (period TEXT PRIMARY KEY, cents INTEGER NOT NULL, recorded TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS hosting_forecast (id INTEGER PRIMARY KEY CHECK(id=1), cents INTEGER NOT NULL)')


def active_plan_counts(c, now):
    active = {}
    for kid, plan, cents in c.execute("""
        SELECT p.kid,p.plan,r.cents FROM subscription_payments p LEFT JOIN invoiced_rates r ON r.ref=p.ref
        LEFT JOIN subscription_periods s ON s.ref=p.ref
        WHERE p.paid<=? AND COALESCE(s.starts,p.paid)<=? AND p.expires>? AND p.refund!='refunded'
        ORDER BY COALESCE(s.starts,p.paid) DESC,p.paid DESC,p.ref DESC
    """, (now, now, now)):
        active.setdefault(kid, (plan,cents if cents is not None else PLANS[plan][2]))
    return Counter(active.values())


def register_finance(app, db, profile_actor, owner_recent, csrf, mfa_tables, account_status, access_event):
    @app.route('/finance', methods=['GET', 'POST'])
    def finance():
        with closing(db()) as c, c:
            actor, identity = profile_actor(c) if session.get('sid') or session.get('access_sid') else (None, None)
            owner = actor == 'owner'
            delegated = finance_role(c, actor)
            if not owner:
                if not identity or not delegated:
                    abort(403)
                mfa_tables(c)
                row = c.execute('SELECT generation FROM mfa_accounts WHERE kid=?', (actor,)).fetchone()
                if not row or session.get('mfa_verified') != [session.get('access_sid'), row[0]]:
                    abort(403)
            c.execute('CREATE TABLE IF NOT EXISTS finance_balance (id INTEGER PRIMARY KEY CHECK(id=1), cents INTEGER NOT NULL)')
            if request.method == 'POST':
                if not owner or not owner_recent() or not compare_digest(request.form.get('csrf', '').encode(), csrf().encode()):
                    abort(403, 'Owner access and recent two-factor verification are required.')
                action = request.form.get('action')
                if action == 'balance':
                    value = request.form.get('balance', '').strip()
                    if not re.fullmatch(r'[0-9]{1,9}(?:[.,][0-9]{1,2})?', value):
                        abort(400, 'Enter a euro amount with up to two decimals.')
                    cents = int(Decimal(value.replace(',', '.')) * 100)
                    c.execute('INSERT OR REPLACE INTO finance_balance VALUES (1,?)', (cents,))
                    access_event(c, 'owner', 'Finance balance updated')
                elif action in ('grant', 'revoke'):
                    kid = request.form.get('kid', '').strip()
                    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', kid):
                        abort(400)
                    if action == 'grant':
                        account = c.execute("SELECT display FROM access_keys WHERE id=?", (kid,)).fetchone()
                        if not account or not account[0] or account_status(c, kid) != 'Active':
                            abort(400, 'Choose an activated account.')
                        c.execute('INSERT OR IGNORE INTO finance_roles VALUES (?)', (kid,))
                    else:
                        c.execute('DELETE FROM finance_roles WHERE kid=?', (kid,))
                    access_event(c, 'owner', 'Finance access ' + action + ': ' + kid)
                else:
                    abort(400)
                return redirect('/finance', 303)
            now = time.time()
            membership_tables(c)
            payment_tables(c)
            hosting_tables(c)
            counts = active_plan_counts(c, now)
            enabled = {row[0] for row in c.execute('SELECT kind FROM plan_checkout_enabled WHERE enabled=1')}
            plans = [(name, counts[key,cents], cents, key in enabled)
                     for key, (_, name, cents, _, _) in PLANS.items() if key != 'free']
            for (key,cents),count in counts.items():
                if cents!=PLANS[key][2]:plans.append((PLANS[key][1]+' · student rate',count,cents,key in enabled))
            gross = sum(count * cents for _, count, cents, _ in plans)
            net = gross - (gross * 35 + 500) // 1000
            balance = c.execute('SELECT cents FROM finance_balance WHERE id=1').fetchone()
            forecast = c.execute('SELECT cents FROM hosting_forecast WHERE id=1').fetchone()
            month = datetime.fromtimestamp(now, BILLING_ZONE).strftime('%Y-%m')
            hosting = c.execute('SELECT cents FROM hosting_costs WHERE period=?', (month,)).fetchone()
            receipts = c.execute("""SELECT kind, SUM(cents), COUNT(*) FROM stripe_receipts
                WHERE currency='eur' GROUP BY kind ORDER BY kind""").fetchall()
            refunds = c.execute("SELECT COUNT(*) FROM subscription_payments WHERE refund='requested'").fetchone()[0]
            role_rows = c.execute("""SELECT f.kid,k.display FROM finance_roles f LEFT JOIN access_keys k ON k.id=f.kid
                ORDER BY k.display""").fetchall() if owner else []
            return render_template('finance.html', title='Finance', owner=owner, recent=owner_recent() if owner else False,
                                   csrf=csrf(), plans=plans, gross=gross, net=net, balance=balance, forecast=forecast,
                                   hosting=hosting, month=month, receipts=receipts, refunds=refunds, role_rows=role_rows,
                                   published=payments_published(c, now), launch=datetime.fromtimestamp(PAYMENTS_START, BILLING_ZONE).strftime('%d %B %Y')), 200, {'Cache-Control': 'private, no-store'}
