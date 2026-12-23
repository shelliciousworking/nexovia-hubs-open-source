"""Account invitation checks and writes within the caller's write transaction."""
import hashlib
import json
import secrets


def activation_window(c, kid, now):
    window = c.execute('SELECT COALESCE(a.expires,k.created+86400),a.consumed FROM access_keys k LEFT JOIN activation_keys a ON a.kid=k.id WHERE k.id=?',(kid,)).fetchone()
    if window and window[0] > now and window[1] is None and not c.execute(
        'SELECT 1 FROM account_credentials WHERE kid=?', (kid,)
    ).fetchone():
        return window
    return None


def consume_activation(c, kid, username, password_hash, expires, now):
    c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,username,password_hash))
    c.execute('INSERT INTO activation_keys VALUES (?,?,?) ON CONFLICT(kid) DO UPDATE SET consumed=excluded.consumed',(kid,expires,now))
    c.execute('UPDATE access_keys SET digest=? WHERE id=?',(secrets.token_hex(32),kid))


def issue_invitation(c, label, now, activation_hours=24, *, allowance=None, expiry=None, hours=8,
                     portfolios=(), preset='creator', edit_projects=False):
    kid=secrets.token_hex(16)
    key=secrets.token_urlsafe(32)
    expires=min(now+activation_hours*3600,expiry) if expiry is not None else now+activation_hours*3600
    c.execute('INSERT INTO access_keys(id,digest,label,allowance,created,expires,hours,portfolios,edit_projects) VALUES (?,?,?,?,?,?,?,?,?)',
              (kid,hashlib.sha256(key.encode()).hexdigest(),label,allowance,now,expiry,hours,json.dumps(portfolios),int(edit_projects)))
    c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,preset))
    c.execute('INSERT INTO activation_keys VALUES (?,?,NULL)',(kid,expires))
    return kid,key,expires


def invitation_by_key(c, key, now):
    row=c.execute("SELECT id,expires FROM access_keys WHERE digest=? AND status='active'",
                  (hashlib.sha256(key.encode()).hexdigest(),)).fetchone()
    if not row or (row[1] is not None and row[1]<=now):
        return None
    window=activation_window(c,row[0],now)
    return min(window[0],row[1]) if window and row[1] is not None else window[0] if window else None
