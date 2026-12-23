"""Replace a browsing account authenticator without disabling its current factor."""
import base64
from contextlib import closing
import json
import secrets
import time

from flask import abort, make_response, redirect, render_template, request, session
from werkzeug.security import check_password_hash

from . import readers
from .owner_guard import digest


def register_reader_authenticator(app, db, csrf, send, mfa_tables, cipher, totp_step,
                                  recovery_hash, record_event, restricted):
    @app.route('/browsing-authenticator-reset', methods=['GET', 'POST'])
    def reader_authenticator_reset():
        def page(stage='password', error='', status=200, **details):
            html = render_template('accounts/reader_authenticator.html', stage=stage, error=error,
                                   token=csrf(), **details)
            return make_response(html, status, {'Cache-Control': 'no-store'})

        with closing(db()) as c, c:
            if any(session.get(key) for key in ('owner', 'sid', 'access_sid', 'school_session')):
                abort(403)
            kid = readers.actor(c)
            if not kid:
                return redirect('/public-account', 303)
            if request.method == 'POST':
                request.max_content_length = 4096
                if not secrets.compare_digest(request.form.get('csrf', '').encode(), csrf().encode()):
                    abort(403)
            mfa_tables(c)
            c.execute("""CREATE TABLE IF NOT EXISTS reader_mfa_resets (
                kid TEXT PRIMARY KEY, sid TEXT NOT NULL, generation TEXT NOT NULL,
                proof TEXT NOT NULL, secret TEXT NOT NULL, expires REAL NOT NULL,
                attempts INTEGER NOT NULL
            )""")
            c.execute('BEGIN IMMEDIATE')
            if readers.actor(c) != kid:
                return redirect('/public-account', 303)
            if restricted(c, kid):
                abort(403, 'Account restricted. Contact Nexovia Hub support.')
            row = c.execute('SELECT generation FROM mfa_accounts WHERE kid=?', (kid,)).fetchone()
            if not row:
                return redirect('/two-factor', 303)
            generation = row[0]
            sid = digest('reader-mfa-session', session['reader_session'])
            now = time.time()
            c.execute('DELETE FROM reader_mfa_resets WHERE expires<=? OR attempts>=5', (now,))
            pending = c.execute('''SELECT proof,secret,attempts FROM reader_mfa_resets
                WHERE kid=? AND sid=? AND generation=?''', (kid, sid, generation)).fetchone()
            if request.method == 'GET':
                if pending and pending[1]:
                    return page('setup', setup=cipher().decrypt(pending[1].encode()).decode())
                return page('email' if pending else 'password')

            action = request.form.get('action')
            lock = c.execute('SELECT locked_until FROM auth_failure_state WHERE kid=?', (kid,)).fetchone()
            if lock and lock[0] > now:
                return page(error='Too many verification attempts. Wait for the lockout to end.', status=429)
            if action == 'send':
                if pending:
                    return redirect('/browsing-authenticator-reset', 303)
                if readers.limited(c, 'mfa-reset-password:'+kid, 5, 900):
                    return page(error='Too many attempts. Try again in 15 minutes.', status=429)
                address, password_hash = c.execute(
                    "SELECT email,password_hash FROM reader_accounts WHERE id=? AND role='public'", (kid,)
                ).fetchone()
                password = request.form.get('password', '')
                if len(password) > 128 or not check_password_hash(password_hash, password):
                    return page(error='The account password is incorrect.', status=401)
                if readers.limited(c, 'mfa-reset-mail:'+kid, 2, 900):
                    return page(error='Too many emails requested. Try again in 15 minutes.', status=429)
                code = f'{secrets.randbelow(100_000_000):08d}'
                proof = digest('reader-mfa-email:'+sid, code)
                c.execute('INSERT OR REPLACE INTO reader_mfa_resets VALUES (?,?,?,?,?,?,0)',
                          (kid, sid, generation, proof, '', now+600))
                c.commit()
                try:
                    send(address, 'Nexovia Hub authenticator reset',
                         f'Enter this one-time code in the browser that requested it within 10 minutes: {code}\n'
                         'If you did not request a reset, leave the code unused.')
                except Exception:
                    c.execute('DELETE FROM reader_mfa_resets WHERE kid=? AND proof=?', (kid, proof))
                    return page(error='Could not send the reset email. Try again later.', status=503)
                return redirect('/browsing-authenticator-reset', 303)

            if action not in ('verify-email', 'finish'):
                abort(400)
            if not pending:
                return page(error='This reset expired or ran out of attempts. Start again.', status=409)
            proof, encrypted, _ = pending
            code = request.form.get('code', '').strip()
            if action == 'verify-email' and not encrypted:
                if not secrets.compare_digest(proof, digest('reader-mfa-email:'+sid, code)):
                    c.execute('UPDATE reader_mfa_resets SET attempts=attempts+1 WHERE kid=?', (kid,))
                    return page('email', error='Incorrect email code.', status=400)
                secret = base64.b32encode(secrets.token_bytes(20)).decode()
                c.execute('UPDATE reader_mfa_resets SET secret=?, proof=?, attempts=0, expires=? WHERE kid=?',
                          (cipher().encrypt(secret.encode()).decode(), '', now+600, kid))
                return redirect('/browsing-authenticator-reset', 303)
            if action != 'finish' or not encrypted:
                abort(400)
            secret = cipher().decrypt(encrypted.encode()).decode()
            step = totp_step(secret, code, -1)
            if step is None:
                c.execute('UPDATE reader_mfa_resets SET attempts=attempts+1 WHERE kid=?', (kid,))
                return page('setup', error='Incorrect authenticator code.', status=400, setup=secret)

            codes = [secrets.token_hex(10) for _ in range(8)]
            generation = secrets.token_hex(16)
            c.execute('UPDATE mfa_accounts SET secret=?, generation=?, last_step=?, recovery=? WHERE kid=?',
                      (encrypted, generation, step, json.dumps([recovery_hash(kid, code) for code in codes]), kid))
            c.execute('DELETE FROM reader_mfa_resets WHERE kid=?', (kid,))
            record_event(c, kid, 'rotation', 'success', 'verified email and totp')
            old_session = digest('reader-session', session['reader_session'])
            new_session = secrets.token_urlsafe(32)
            c.execute('UPDATE reader_sessions SET sid=? WHERE sid=? AND kid=?',
                      (digest('reader-session', new_session), old_session, kid))
            session['reader_session'] = new_session
            session['mfa_verified'] = [new_session, generation]
            session['mfa_at'] = now
            return page('done', codes=codes)
