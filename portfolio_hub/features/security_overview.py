"""Owner-only export of a shareable security overview."""

import json
import re
import secrets
import time
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO

from flask import abort, redirect, render_template, request, send_file, session
from werkzeug.security import check_password_hash

from . import owner_guard

PATH = '/management/security-overview'
CHALLENGE_KEY = 'owner_security_overview_challenge'
CODE_LIFETIME = 300
RESEND_INTERVAL = 60

SECTIONS = (
    ('Account and invitation controls', (
        'Creator onboarding is invitation-only. Invitations expire and are consumed when an account is activated. School invitations and class membership use separate rules.',
        'Passwords are checked against hashes. Session expiry, inactivity limits, device recognition and session replacement checks protect sign-in. Optional autofill stores a sign-in hint.',
        'Eligible accounts can use authenticator-based two-factor verification and one-use recovery codes. Owner and sensitive staff actions require additional verification.',
        'Sign-in budgets and incident containment limit repeated failures. An owner incident can revoke the affected session, trigger a scoped hold or notify the verified security email. Recovery and account appeals use separate workflows.',
    )),
    ('Roles, privacy and safeguarding', (
        'Owner, manager, moderation, creator, school and browsing permissions are checked server-side. Private drafts, messages, team resources, classroom submissions and grades have separate access checks.',
        'Creators choose what to publish. Contact preferences, blocking, age safeguards and guardian access help limit unwanted contact. Guardian controls grant limited permissions and do not sign in as the creator.',
        'Verified-email flows support sensitive account changes, recovery and deletion. An erasure register is used to honor deletions during restores. Copies saved outside the platform are outside that process.',
        'Eligible individual creators can request a delayed personal data export with password, authenticator and email verification. Business or school records and additional privacy requests go through a manual review. School closure requires confirmation by registered email and an independently verified phone number.',
    )),
    ('Browser, API and infrastructure protections', (
        'Production uses HTTPS and browser security headers. A Content Security Policy limits the browser resources the app can load. State-changing browser requests are checked for a valid origin and request verification token.',
        'Endpoints validate input and use parameterized database queries. Private endpoints check the current session and permission for the operation.',
        'Private responses restrict caching and private pages revalidate on browser history restoration. Outbound provider requests are restricted to approved destinations. Runtime Python packages are version-pinned and checked for known vulnerabilities.',
        'Application rate limits, work budgets and temporary maintenance controls reduce overload. The host provides infrastructure and ingress. This overview does not attest to an upstream WAF, external DDoS guarantees or provider configuration.',
    )),
    ('Uploads, publishing and moderation', (
        'In local tests, a private scanner checks supported uploads before storage and blocks them if it cannot complete the check. The live service does not currently require this scanner. Confidential vault text and encrypted backup inspections stay separate.',
        'An isolated restore test covers a synthetic database, local media, a vault record, removal of old sessions and later account deletions. A full hosted restore remains a separate exercise.',
        'New portfolio photos are rebuilt to remove embedded metadata. Upload permissions and quotas are checked again before saving. Final removals queue unused files for cleanup while preserving files used by shared, published or recoverable work.',
        'Upload limits cover file size and account storage. The app checks supported file types and applies extra image checks. Image text scanning, when enabled, helps identify some exposed credentials. These checks are not equivalent to full malware scanning.',
        'Publishing checks can flag suspected credential exposure. Reports and automated signals can temporarily limit access in certain cases. Moderators review reports, take action, correct mistakes and handle appeals.',
        'Payment destination reviews, seller and profession verification, and confirmed-purchase reviews provide context. Transactions, delivery and third-party accounts remain subject to the external provider and the parties involved.',
    )),
    ('Connections and credentials', (
        'Google and GitHub sign-in are optional and require prior account setup and linking. Nexovia still checks account status and applicable two-factor requirements.',
        'Connections request only the access needed for the supported feature. Sensitive connection data is kept server-side. Supported connections can be paused during confirmed incidents.',
        'Private credentials and deployment settings stay on the server. Public discovery and crawler rules do not provide authorization for restricted data.',
    )),
    ('Recovery, monitoring and testing', (
        'Owner activity and authentication events are recorded without passwords or verification codes. Alerts can notify the owner about sensitive events and suspected compromise.',
        'Database backup exports are encrypted and can be inspected without restoring them into production. Media stored outside the database needs its own backup. Recovery also depends on the state of external backups and the restore process.',
        'Owner-only test tools cover selected permissions, account workflows and recovery checks. Application tests and this overview are not an independent security audit.',
        'This download requires an owner session, recent two-factor verification, the current owner password and a single-use confirmation from the verified security inbox. Invalid authenticated verification submissions revoke the submitting owner session and trigger a notification.',
    )),
)


def build_report(snapshot):
    date=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    lines=['# Nexovia Hub security overview', '', f'Generated {date}.', '',
           'This document describes controls and coverage. It excludes credentials, private records and operational thresholds.',
           '', '## Deployment indicators', '']
    lines.extend(f'- {label}: {value}' for label,value in snapshot.items())
    for title,items in SECTIONS:
        lines.extend(('', f'## {title}', ''))
        lines.extend(f'- {item}' for item in items)
    lines.extend(('', 'A configured provider, scanner or backup destination does not by itself prove delivery, detection or recoverability.', ''))
    return '\n'.join(lines).encode()


def saved_state(connection, name):
    row=connection.execute('SELECT value FROM state WHERE name=?',(name,)).fetchone()
    return json.loads(row[0]) if row else {}


def save_challenge(connection, challenge):
    connection.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(CHALLENGE_KEY,json.dumps(challenge)))


def bound(challenge, sid, mfa_at, generation, address, password_binding):
    return (challenge.get('session')==owner_guard.digest('security-overview-session',sid)
            and challenge.get('mfa_at')==mfa_at and challenge.get('generation')==generation
            and challenge.get('password_binding')==password_binding
            and challenge.get('address')==owner_guard.digest('security-overview-address',address))


def record_failure(connection, sid, audit, reason):
    audit(connection,403,reason)
    connection.execute('DELETE FROM state WHERE name=?',('owner_session',))
    connection.execute('DELETE FROM state WHERE name=?',(CHALLENGE_KEY,))
    connection.execute('DELETE FROM session_activity WHERE sid=?',(sid,))
    session.clear()


def register(app, db, owner_session, csrf, password_hash, mail_ready, send_mail, alert, audit, snapshot):
    @app.route(PATH, methods=['GET', 'POST'])
    def security_overview():
        error=''
        status=200
        code=None
        revoked=False
        download=None
        challenge={}
        address=''
        now=time.time()
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            if not owner_session(connection) or owner_guard.held(connection):
                abort(403)
            sid=session['sid']
            row=connection.execute("SELECT generation FROM mfa_accounts WHERE kid='owner'").fetchone()
            if not row or session.get('mfa_verified')!=[sid,row[0]]:
                abort(403)
            generation=row[0]
            mfa_at=session.get('mfa_at',0)
            recent=type(mfa_at) in (int,float) and 0<=now-mfa_at<CODE_LIFETIME
            address=saved_state(connection,'owner_email').get('security') or ''
            challenge=saved_state(connection,CHALLENGE_KEY)
            password_binding=owner_guard.digest('security-overview-password',password_hash)
            active=bool(address and recent and bound(challenge,sid,mfa_at,generation,address,password_binding)
                        and challenge.get('expires',0)>now)
            if request.method=='POST':
                if (request.mimetype!='application/x-www-form-urlencoded' or
                        not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode())):
                    abort(403)
                action=request.form.get('action')
                if action=='issue':
                    password=request.form.get('password','')
                    if not recent:
                        return redirect('/two-factor?return=security-overview',303)
                    if not address or not mail_ready():
                        error,status='Configure and verify your owner security email first.',409
                    elif not 1<=len(password)<=1024 or not check_password_hash(password_hash,password):
                        record_failure(connection,sid,audit,'Owner password check failed')
                        revoked=True
                    elif now-challenge.get('issued',0)<RESEND_INTERVAL:
                        error,status='Wait one minute before requesting another code.',429
                    else:
                        reference=secrets.token_hex(4).upper()
                        code=f'{secrets.randbelow(100_000_000):08d}'
                        challenge=dict(
                            ref=reference,session=owner_guard.digest('security-overview-session',sid),
                            address=owner_guard.digest('security-overview-address',address),mfa_at=mfa_at,
                            generation=generation,password_binding=password_binding,
                            issued=now,expires=min(now+CODE_LIFETIME,mfa_at+CODE_LIFETIME),
                            proof=owner_guard.digest('security-overview-code',reference+code),status='sending',
                        )
                        save_challenge(connection,challenge)
                elif action=='download':
                    supplied=re.sub(r'[ \-]','',request.form.get('code',''))
                    reference=request.form.get('reference','')
                    same_request=bool(address and bound(challenge,sid,mfa_at,generation,address,password_binding)
                                      and reference==challenge.get('ref'))
                    if same_request and (not active or challenge.get('status')=='sending'):
                        error,status='This request expired or is still awaiting delivery. Start again if needed.',409
                    elif (not active or not same_request or challenge.get('status')!='pending'
                          or not re.fullmatch(r'[0-9]{8}',supplied)
                          or not secrets.compare_digest(challenge['proof'],owner_guard.digest('security-overview-code',reference+supplied))):
                        record_failure(connection,sid,audit,'Email confirmation was invalid or no matching request existed')
                        revoked=True
                    else:
                        save_challenge(connection,{'issued':challenge['issued'],'status':'used'})
                        audit(connection,200,'Security overview downloaded')
                        download=send_file(BytesIO(build_report(snapshot())),mimetype='text/markdown',
                                           as_attachment=True,download_name='nexovia-hub-security-overview.md',
                                           max_age=0)
                else:
                    abort(400)
        if download is not None:
            alert('security_overview_downloaded')
            return download
        if revoked:
            alert('security_overview_denied')
            return render_template('accounts/security_overview.html',title='Security overview',revoked=True),403
        if code is not None:
            delivery='pending'
            try:
                send_mail(address,'Nexovia Hub security overview confirmation',
                          f'Your confirmation code is {code}. Request reference: {challenge["ref"]}. Enter the eight-digit confirmation code in the download form. '
                          'Enter it in the owner dashboard. If you did not request the download, ignore this email.')
            except Exception:
                delivery='failed'
            with closing(db()) as connection,connection:
                connection.execute('BEGIN IMMEDIATE')
                saved=saved_state(connection,CHALLENGE_KEY)
                if saved.get('ref')==challenge['ref'] and saved.get('status')=='sending':
                    saved['status']=delivery
                    if delivery=='failed':
                        saved.pop('proof',None)
                    save_challenge(connection,saved)
            return redirect(PATH,303)
        return render_template('accounts/security_overview.html',title='Security overview',token=csrf(),
                               recent=recent,email_ready=bool(address and mail_ready()),error=error,
                               pending=challenge if active and challenge.get('status')=='pending' else None,
                               failed=active and challenge.get('status')=='failed'),status
