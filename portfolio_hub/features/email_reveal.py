"""Single-use access to email addresses after a dedicated 2FA check."""
import hashlib
import json
import time

from flask import session


STATE_KEY = 'email_address_reveal_grants'
LIFETIME = 120


def read_grants(connection, now):
    row = connection.execute('SELECT value FROM state WHERE name=?', (STATE_KEY,)).fetchone()
    return {key: grant for key, grant in (json.loads(row[0]) if row else {}).items() if grant[2] > now}


def write_grants(connection, grants):
    if grants:
        connection.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (STATE_KEY, json.dumps(grants)))
    else:
        connection.execute('DELETE FROM state WHERE name=?', (STATE_KEY,))


def grant(connection, account, sid, generation):
    now = time.time()
    grants = read_grants(connection, now)
    grants[hashlib.sha256(sid.encode()).hexdigest()] = [account, generation, now + LIFETIME]
    write_grants(connection, grants)


def consume(connection, account):
    sid = session.get('sid' if account == 'owner' else 'access_sid')
    if not isinstance(sid, str) or not sid:
        return False
    connection.execute('BEGIN IMMEDIATE')
    mfa = connection.execute('SELECT generation FROM mfa_accounts WHERE kid=?', (account,)).fetchone()
    if not mfa or session.get('mfa_verified') != [sid, mfa[0]]:
        return False
    grants = read_grants(connection, time.time())
    key = hashlib.sha256(sid.encode()).hexdigest()
    entry = grants.get(key)
    if not entry or entry[:2] != [account, mfa[0]]:
        return False
    grants.pop(key)
    write_grants(connection, grants)
    return True
