"""Owner-only sign-in holds and device recognition. Device recognition grants no permissions."""
import hashlib
import hmac
import ipaddress
import os
import secrets
import time

from flask import current_app, g, request, session

DEVICE_COOKIE = 'nx_owner_device'


def digest(scope, value):
    return hmac.new(current_app.secret_key.encode(), (scope+'\0'+value).encode(), hashlib.sha256).hexdigest()


def ingress_address():
    if os.getenv('TRUST_RAILWAY_CLIENT_IP')=='1':
        try:return str(ipaddress.ip_address(request.headers.get('X-Real-IP','')))
        except ValueError:pass
    return None


def source():
    return ingress_address() or request.remote_addr or 'unidentified'


def tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS owner_holds(scope TEXT PRIMARY KEY, expires REAL NOT NULL, proof TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS owner_devices(digest TEXT PRIMARY KEY, expires REAL NOT NULL)')


def network_scope():
    if os.getenv('RAILWAY_ENVIRONMENT_ID') and not ingress_address():
        # A proxy peer can be shared by every visitor. Hold the source browser
        # and revoke its server session until ingress attribution is configured.
        token=request.cookies.get('nx_owner_source','')
        return digest('owner-browser',token) if len(token)==43 else digest('owner-session',session.get('sid',''))
    return digest('owner-network',source())


def hold(c, scope, address, duration):
    tables(c)
    now = time.time()
    c.execute('DELETE FROM owner_holds WHERE expires<=?', (now,))
    proof = secrets.token_urlsafe(24)
    if c.execute('INSERT OR IGNORE INTO owner_holds VALUES (?,?,?)',
                 (scope,now+duration,digest('unlock',proof))).rowcount and address:
        g.owner_unlock_mail = (address, proof)


def held(c):
    tables(c)
    return bool(c.execute('SELECT 1 FROM owner_holds WHERE scope IN (?,?) AND expires>?',
                          ('password',network_scope(),time.time())).fetchone())


def unlock(c, proof):
    tables(c)
    if not isinstance(proof,str) or len(proof)!=32:
        return False
    # Proof clears exactly the hold named by the email. It never authenticates the visitor.
    row=c.execute('DELETE FROM owner_holds WHERE proof=? AND expires>? RETURNING scope',
                  (digest('unlock',proof), time.time())).fetchone()
    if row and row[0]=='password':
        c.execute("DELETE FROM state WHERE name='login_attempts'")
        c.execute("DELETE FROM auth_failure_state WHERE kid='owner'")
    return bool(row)


def recognize_device(c, response, secure):
    from .browser_preferences import browser_choice
    requested=session.pop('remember_owner_device',False)
    if browser_choice()!='allow':
        return False
    tables(c)
    token=request.cookies.get(DEVICE_COOKIE,'')
    now=time.time()
    c.execute('DELETE FROM owner_devices WHERE expires<=?',(now,))
    if len(token)==43 and c.execute('SELECT 1 FROM owner_devices WHERE digest=?',(digest('device',token),)).fetchone():
        return True
    if requested:enroll_device(c,response,secure)
    return False


def enroll_device(c,response,secure):
    tables(c)
    token=secrets.token_urlsafe(32)
    c.execute('INSERT INTO owner_devices VALUES (?,?)',(digest('device',token),time.time()+30*86400))
    response.set_cookie(DEVICE_COOKIE,token,max_age=30*86400,secure=secure,httponly=True,samesite='Strict',path='/')


def forget_device(c,response):
    session.pop('remember_owner_device',None)
    token=request.cookies.get(DEVICE_COOKIE,'')
    if token:
        tables(c)
        c.execute('DELETE FROM owner_devices WHERE digest=?',(digest('device',token),))
        response.delete_cookie(DEVICE_COOKIE,path='/',secure=current_app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Strict')

