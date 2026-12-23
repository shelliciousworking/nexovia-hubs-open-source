"""Optional sign-in hints. Tokens never authenticate a request."""
import hashlib
import re
import secrets
import time

from flask import current_app, request

COOKIE_CHOICE = 'nx_optional_cookies'
MAX_AGE = 30 * 86400
LOOKUPS = {
    'creator': """SELECT a.username FROM account_credentials a JOIN access_keys k ON k.id=a.kid
                  WHERE a.kid=? AND k.status='active'""",
    'reader': "SELECT email FROM reader_accounts WHERE id=? AND role='public'",
}


def cookie_options():
    return dict(secure=current_app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Lax')


def browser_choice():
    choice=request.cookies.get(COOKIE_CHOICE,'')
    return choice if choice in ('allow','decline') else ''


def set_browser_choice(response, allowed):
    response.set_cookie(COOKIE_CHOICE,'allow' if allowed else 'decline',
                        max_age=MAX_AGE,**cookie_options())


def hint_cookie(kind):
    return 'nx_signin_'+kind


def token_digest(kind):
    token=request.cookies.get(hint_cookie(kind),'')
    if re.fullmatch(r'[A-Za-z0-9_-]{43}',token):
        return hashlib.sha256(token.encode()).hexdigest()
    return None


def hint_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS browser_signin_hints (
        digest TEXT PRIMARY KEY, kind TEXT NOT NULL, account TEXT NOT NULL, expires REAL NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS browser_signin_hint_expiry ON browser_signin_hints(expires)')


def sign_in_hint(c,kind):
    token=token_digest(kind)
    if browser_choice()!='allow' or not token:
        return ''
    hint_tables(c)
    saved=c.execute('SELECT account FROM browser_signin_hints WHERE digest=? AND kind=? AND expires>?',
                    (token,kind,time.time())).fetchone()
    row=c.execute(LOOKUPS[kind],(saved[0],)).fetchone() if saved else None
    return row[0] if row else ''


def clear_hint(c,response,kind):
    token=token_digest(kind)
    if token:
        hint_tables(c)
        c.execute('DELETE FROM browser_signin_hints WHERE digest=? AND kind=?',(token,kind))
    if hint_cookie(kind) in request.cookies:
        response.delete_cookie(hint_cookie(kind),**cookie_options())


def save_hint(c,response,kind,account,*,remember=None):
    clear_hint(c,response,kind)
    if remember is None:
        remember=request.form.get('remember_signin')=='1'
    if not remember:
        return response
    hint_tables(c)
    now=time.time()
    token=secrets.token_urlsafe(32)
    c.execute('DELETE FROM browser_signin_hints WHERE expires<=?',(now,))
    c.execute('INSERT INTO browser_signin_hints VALUES (?,?,?,?)',
              (hashlib.sha256(token.encode()).hexdigest(),kind,account,now+MAX_AGE))
    set_browser_choice(response,True)
    response.set_cookie(hint_cookie(kind),token,max_age=MAX_AGE,**cookie_options())
    return response
