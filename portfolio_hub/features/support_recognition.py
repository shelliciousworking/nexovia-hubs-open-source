"""Public recognition from confirmed payments and explicit profile preferences."""
import re
import secrets
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .membership import PLANS, tables


def donation_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS donation_references (
        token TEXT PRIMARY KEY, kid TEXT NOT NULL, expires REAL NOT NULL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS recognized_donations (
        receipt TEXT PRIMARY KEY, kid TEXT NOT NULL
    )""")


def donation_checkout(c, link, kid, now):
    donation_tables(c)
    c.execute('DELETE FROM donation_references WHERE expires<=?', (now,))
    token = secrets.token_urlsafe(24)
    c.execute('INSERT INTO donation_references VALUES (?,?,?)', (token,kid,now+30*86400))
    parts = urlsplit(link)
    fields = [(key,value) for key,value in parse_qsl(parts.query) if key!='client_reference_id']
    fields.append(('client_reference_id',token))
    return urlunsplit(parts._replace(query=urlencode(fields)))


def record_donation(c, receipt, reference, now):
    if not isinstance(reference,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',reference):
        return
    donation_tables(c)
    account = c.execute('SELECT kid FROM donation_references WHERE token=? AND expires>?',(reference,now)).fetchone()
    if account and c.execute('INSERT OR IGNORE INTO recognized_donations VALUES (?,?)',(receipt,account[0])).rowcount:
        c.execute('DELETE FROM donation_references WHERE token=?',(reference,))


def public_recognition(c, allowed_accounts, now):
    if not allowed_accounts:
        return {},set(),None
    tables(c)
    donation_tables(c)
    plans={}
    for kid,plan in c.execute("""SELECT p.kid,p.plan
      FROM subscription_payments p LEFT JOIN subscription_periods s ON s.ref=p.ref
      WHERE p.paid<=? AND COALESCE(s.starts,p.paid)<=? AND p.expires>? AND p.refund!='refunded'
      ORDER BY COALESCE(s.starts,p.paid) DESC,p.paid DESC,p.ref DESC""",(now,now,now)):
        if kid in allowed_accounts:
            plans.setdefault(kid,plan)
    plans={kid:plan for kid,plan in plans.items() if plan in PLANS and plan!='free'}
    donors={kid for kid, in c.execute('SELECT DISTINCT kid FROM recognized_donations') if kid in allowed_accounts}
    first=c.execute("""SELECT kid FROM subscription_payments WHERE plan='world' AND paid<=? AND refund!='refunded'
                      ORDER BY paid,ref LIMIT 1""",(now,)).fetchone()
    return plans,donors,first[0] if first and plans.get(first[0])=='world' else None
