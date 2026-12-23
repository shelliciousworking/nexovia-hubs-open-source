"""Google identity for creators who have already redeemed a Nexovia invitation."""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import closing
from functools import partial
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import abort, redirect, render_template, request, session
from werkzeug.exceptions import Forbidden
from werkzeug.security import check_password_hash

from portfolio_hub.web.origin import public_origin
from .membership import tables as membership_tables

CALLBACK_PATH = '/sign-in/google/callback'
CODE = re.compile(r'[!-~]{1,2048}')
STATE = re.compile(r'[A-Za-z0-9_-]{43}')
EMAIL = re.compile(r'[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,63}')


def config():
    client = os.environ.get('GOOGLE_OAUTH_CLIENT_ID', '').strip()
    secret = os.environ.get('GOOGLE_OAUTH_CLIENT_SECRET', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,200}\.apps\.googleusercontent\.com', client) or not secret:
        return None
    return client, secret


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def callback_url():
    return public_origin() + CALLBACK_PATH


def tables(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS google_creator_signin (
        kid TEXT PRIMARY KEY, subject TEXT NOT NULL UNIQUE, credential TEXT NOT NULL
    )""")


def linked_account(connection, subject):
    tables(connection)
    row = connection.execute("""SELECT g.kid, g.credential, a.password_hash FROM google_creator_signin g
        JOIN account_credentials a ON a.kid=g.kid
        WHERE g.subject=? AND g.kid!='owner'""", (subject,)).fetchone()
    if row and secrets.compare_digest(row[1], digest(row[2])):
        return row[0]
    return None


def verify_google_identity(client, secret, code, verifier, nonce):
    from google.auth import exceptions
    from google.auth.transport.urllib3 import Request as GoogleRequest
    from google.oauth2 import id_token

    body = urlencode(dict(client_id=client, client_secret=secret, code=code, code_verifier=verifier,
                          redirect_uri=callback_url(), grant_type='authorization_code')).encode()
    exchange = Request('https://oauth2.googleapis.com/token', data=body)
    try:
        with urlopen(exchange, timeout=5) as response:
            payload = json.loads(response.read(65537))
        token = payload.get('id_token') if isinstance(payload, dict) else None
        if not isinstance(token, str) or not 1 <= len(token) <= 16384:
            abort(403, 'Google sign-in could not be verified.')
        claims = id_token.verify_oauth2_token(token, partial(GoogleRequest(), timeout=5), audience=client)
    except (ValueError, URLError, TimeoutError, exceptions.GoogleAuthError):
        abort(403, 'Google sign-in could not be verified. Please try again.')
    if (claims.get('nonce') != nonce or not isinstance(claims.get('sub'), str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}', claims['sub'])):
        abort(403, 'Google sign-in could not be verified.')
    return claims


def verified_email(claims):
    address = claims.get('email')
    if (claims.get('email_verified') is not True or not isinstance(address, str)
            or len(address) > 254 or not EMAIL.fullmatch(address)):
        return None
    domain = address.rsplit('@', 1)[1].lower()
    hosted_domain = claims.get('hd')
    if domain == 'gmail.com' or (isinstance(hosted_domain, str) and hosted_domain.lower() == domain):
        return address
    return None


def register_google_signin(app, db, identify, csrf, signin, current_policy, access_event):
    def begin(mode, credential=None):
        credentials = config()
        if not credentials:
            abort(503, 'Google sign-in is unavailable. Use your Nexovia password.')
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        session['google_signin_pending'] = dict(mode=mode, state=state, nonce=nonce, verifier=verifier,
                                              expires=time.time()+300, sid=session.get('access_sid'),
                                              credential=credential, replace=request.form.get('replace_session') == '1')
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        params = dict(client_id=credentials[0], redirect_uri=callback_url(), response_type='code',
                      scope='openid email', state=state, nonce=nonce, code_challenge=challenge,
                      code_challenge_method='S256', prompt='select_account')
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(params)
        return render_template('accounts/google_signin.html', title='Google sign-in', authorization_url=url)

    @app.route('/account/google-sign-in', methods=['GET', 'POST'])
    def google_signin_settings():
        with closing(db()) as connection, connection:
            actor = identify(connection)
            if not actor:
                abort(403)
            kid = actor[0]
            tables(connection)
            credential = connection.execute('SELECT password_hash FROM account_credentials WHERE kid=?', (kid,)).fetchone()
            fingerprint = digest(credential[0]) if credential else None
            linked = connection.execute('SELECT credential FROM google_creator_signin WHERE kid=?', (kid,)).fetchone()
            if request.method == 'POST':
                password = request.form.get('password', '')
                if (not credential or request.mimetype != 'application/x-www-form-urlencoded'
                        or not secrets.compare_digest(request.form.get('csrf', '').encode(), csrf().encode())
                        or not 1 <= len(password) <= 128 or not check_password_hash(credential[0], password)):
                    abort(403, 'Enter your current Nexovia password.')
                if request.form.get('action') == 'unlink':
                    connection.execute('DELETE FROM google_creator_signin WHERE kid=?', (kid,))
                    session.pop('google_signin_pending', None)
                    access_event(connection, kid, 'Google sign-in disconnected')
                    return redirect(request.path, 303)
                if request.form.get('action') != 'link':
                    abort(400)
                if not current_policy(connection, kid):
                    session['policy_return_path'] = request.path
                    return redirect('/platform-policy', 303)
                return begin('link', fingerprint)
        return render_template('accounts/google_signin.html', title='Google sign-in', token=csrf(),
                               linked=bool(linked), active=bool(linked and linked[0] == fingerprint),
                               configured=bool(config()), needs_password=credential is None,
                               updated=request.args.get('linked') == '1')

    @app.post('/sign-in/google')
    def google_signin_start():
        if (session.get('owner') or session.get('reader_session') or session.get('access_sid')
                or request.mimetype != 'application/x-www-form-urlencoded'
                or not secrets.compare_digest(request.form.get('csrf', '').encode(), csrf().encode())):
            abort(403)
        return begin('signin')

    @app.get(CALLBACK_PATH)
    def google_signin_callback():
        if not config():
            abort(503)
        code, state = request.args.get('code', ''), request.args.get('state', '')
        # A cross-site Google redirect arrives without the Strict session cookie.
        # Submit the return code from a same-origin page to recover the pending session.
        return render_template('accounts/google_signin.html', title='Finish Google sign-in',
                               returning=True, code=code if CODE.fullmatch(code) and STATE.fullmatch(state) else '',
                               state=state)

    @app.post('/sign-in/google/finish')
    def google_signin_finish():
        pending = session.get('google_signin_pending')
        code, state = request.form.get('code', ''), request.form.get('state', '')
        if (request.mimetype != 'application/x-www-form-urlencoded' or not pending
                or pending['expires'] <= time.time() or not CODE.fullmatch(code)
                or not STATE.fullmatch(state) or not secrets.compare_digest(state, pending['state'])):
            abort(403, 'The Google sign-in request expired. Start again from Nexovia Hub.')
        session.pop('google_signin_pending', None)
        credentials = config()
        if not credentials:
            abort(503)
        if session.get('access_sid') != pending['sid'] or session.get('owner') or session.get('reader_session'):
            abort(403)
        try:
            claims = verify_google_identity(*credentials, code, pending['verifier'], pending['nonce'])
        except Forbidden:
            if pending['mode'] == 'link':
                return redirect('/account/google-sign-in?retry=1', 303)
            return redirect('/sign-in/providers?reason=google', 303)
        subject = digest(claims['sub'])
        if pending['mode'] == 'signin':
            return signin(google_sso=subject, replace_session=pending['replace'])

        with closing(db()) as connection, connection:
            connection.execute('BEGIN IMMEDIATE')
            actor = identify(connection)
            if not actor or not current_policy(connection, actor[0]):
                abort(403)
            kid = actor[0]
            tables(connection)
            credential = connection.execute('SELECT password_hash FROM account_credentials WHERE kid=?', (kid,)).fetchone()
            if not credential or digest(credential[0]) != pending['credential']:
                abort(403)
            owner = connection.execute('SELECT kid FROM google_creator_signin WHERE subject=?', (subject,)).fetchone()
            previous = connection.execute('SELECT subject FROM google_creator_signin WHERE kid=?', (kid,)).fetchone()
            if (owner and owner[0] != kid) or (previous and previous[0] != subject):
                abort(409, 'Use the Google account you previously linked or disconnect it first.')
            connection.execute("""
                INSERT INTO google_creator_signin(kid,subject,credential) VALUES (?,?,?)
                ON CONFLICT(kid) DO UPDATE SET credential=excluded.credential
            """, (kid, subject, pending['credential']))
            address = verified_email(claims)
            if address:
                membership_tables(connection)
                connection.execute("""INSERT INTO account_email(kid,address,attempts) VALUES (?,?,0)
                    ON CONFLICT(kid) DO NOTHING""", (kid, address))
            access_event(connection, kid, 'Google sign-in connected')
        return redirect('/account/google-sign-in?linked=1', 303)
