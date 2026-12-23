from .browser_preferences import browser_choice, save_hint, sign_in_hint
"""Email-activated browsing accounts. Reader sessions never create an access or owner session."""
from contextlib import closing
import re
import secrets
import time

from flask import abort, make_response, redirect, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import generate_password_hash, check_password_hash

from .age_safety import first_birthday_prompt, parse_declaration, save_age_declaration
from . import browsing_profiles
from .content_focus import FOCUS, normalize_preferences, read_preferences, write_preferences
from .owner_guard import digest
from .reader_protection import PUBLIC_ACCOUNT_LIMIT, ReaderProtection, retry
from .policies import POLICY_VERSION, policy_accepted

def tables(c):
    browsing_profiles.tables(c)
    c.execute("""CREATE TABLE IF NOT EXISTS reader_accounts(
        id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role='public'), created REAL NOT NULL, terms TEXT NOT NULL)""")
    c.execute('CREATE TABLE IF NOT EXISTS reader_invites(id TEXT PRIMARY KEY, email TEXT NOT NULL, proof TEXT NOT NULL, expires REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS reader_sessions(sid TEXT PRIMARY KEY, kid TEXT NOT NULL UNIQUE, expires REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS reader_rates(scope TEXT PRIMARY KEY, count INTEGER NOT NULL, until REAL NOT NULL)')


def actor(c):
    raw=session.get('reader_session')
    if not isinstance(raw,str) or len(raw)!=43:return None
    tables(c)
    row=c.execute("""SELECT a.id FROM reader_sessions s JOIN reader_accounts a ON a.id=s.kid
        WHERE s.sid=? AND s.expires>? AND a.role='public' AND substr(a.id,1,7)='reader_'
        AND NOT EXISTS (SELECT 1 FROM reader_controls r WHERE r.kid=a.id AND r.status!='active')""",
        (digest('reader-session',raw),time.time())).fetchone()
    return row[0] if row else None


def signed_in(c):
    kid=actor(c)
    if not kid:return None
    row=c.execute('SELECT generation FROM mfa_accounts WHERE kid=?',(kid,)).fetchone()
    return kid if not row or session.get('mfa_verified')==[session.get('reader_session'),row[0]] else None


def record_activity(c,kid):
    if not kid:
        return
    c.execute('CREATE TABLE IF NOT EXISTS reader_activity (sid TEXT PRIMARY KEY, touched REAL NOT NULL)')
    sid=digest('reader-session',session['reader_session'])
    now=time.time()
    previous=c.execute('SELECT touched FROM reader_activity WHERE sid=?',(sid,)).fetchone()
    if previous and previous[0]>=now-60:
        return
    c.execute('DELETE FROM reader_activity WHERE touched<=?',(now-300,))
    c.execute('INSERT INTO reader_activity VALUES (?,?) ON CONFLICT(sid) DO UPDATE SET touched=excluded.touched',(sid,now))


def limited(c,scope,maximum,seconds):
    now=time.time()
    c.execute('DELETE FROM reader_rates WHERE until<=?',(now,))
    key=digest('reader-rate',scope)
    c.execute('INSERT INTO reader_rates VALUES (?,1,?) ON CONFLICT(scope) DO UPDATE SET count=count+1',(key,now+seconds))
    return c.execute('SELECT count FROM reader_rates WHERE scope=?',(key,)).fetchone()[0]>maximum


def register_readers(app, db, csrf, send, mfa_tables):
    protection = ReaderProtection()
    # Unknown accounts use the same password-check path to keep responses uniform.
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    @app.route('/public-account', methods=['GET','POST'])
    def reader_account():
        action=None
        email=''
        mode=request.args.get('mode','')
        if mode not in ('login','signup','activate','rotate'):
            mode='activate' if session.get('reader_invite') else 'login'
        other_session=any(session.get(name) for name in ('owner','access_sid','school_session'))

        def page(message='',status=200,headers=None,kid=None,selected=()):
            pending=bool(session.get('reader_invite'))
            return make_response(render_template(
                'accounts/reader.html',title='Public browsing account',kid=kid,focus=FOCUS,
                selected=selected,profile=browsing_profiles.profile(c,kid) if kid else None,renames=browsing_profiles.rename_count(c,kid,time.time()) if kid else 0,csrf=csrf(),terms=POLICY_VERSION,pending=pending,public_account_limit=PUBLIC_ACCOUNT_LIMIT,
                mode=mode,email=email[:254],remember_allowed=browser_choice()=='allow',other_session=other_session,message=message,error=status>=400
            ),status,headers or {})

        if request.method=='POST':
            request.max_content_length=8192
            request.max_form_parts=12
            if request.mimetype!='application/x-www-form-urlencoded':
                return page('Submit the form from the public account page.',415)
            try:action=request.form.get('action')
            except RequestEntityTooLarge:return page('This form was too large. Enter just your account details and try again.',413)
            if action in protection.limits:
                mode=action
                email=request.form.get('email','').strip().casefold()
            if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                return page('This form expired. Reloaded below so you can submit it again.',403)
            if action in protection.limits:
                delay=protection.retry_after(action)
                if delay:
                    return page(f'Too many requests from this connection. Retry in {delay} seconds.',429,{'Retry-After':str(delay)})

        with closing(db()) as c,c:
            tables(c);mfa_tables(c)
            kid=signed_in(c)
            if action=='logout':
                c.execute('DELETE FROM reader_sessions WHERE sid=?',(digest('reader-session',session.get('reader_session','')),))
                session.clear()
                return redirect('/',303)
            if kid and action in ('profile','preferences'):
                c.execute('BEGIN IMMEDIATE')
                if signed_in(c)!=kid:abort(403)
            if kid and action=='profile':
                if not c.execute('SELECT 1 FROM reader_accounts WHERE id=? AND terms=?',(kid,POLICY_VERSION)).fetchone() and not policy_accepted(c,kid):
                    session['policy_return_path']='/public-account'
                    return redirect('/platform-policy',303)
                browsing_profiles.save_profile(c,kid,request.form,time.time())
                return redirect('/public-account',303)
            if kid and action=='preferences':
                try:choices=normalize_preferences(request.form.getlist('focus'))
                except ValueError:return page('Choose a listed Discover interest.',400,kid=kid,selected=read_preferences(c,kid))
                write_preferences(c,kid,choices)
                return redirect('/',303)
            if request.method=='GET':
                record_activity(c,kid)
                if mode=='login' and not kid and not other_session:
                    email=sign_in_hint(c,'reader')
                return page('Account activated. Sign in with your email and new password.' if session.pop('reader_activated',False) else '',kid=kid,selected=read_preferences(c,kid))
            if kid or other_session:
                return page('Sign out before switching accounts.',409,kid=kid,selected=read_preferences(c,kid))

            password=request.form.get('password','')
            if action in ('signup','login') and (len(email)>254 or not re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',email)):
                return page('Enter a valid email address.',400)
            now=time.time()
            if action=='signup':
                if not protection.activation_emails.acquire(blocking=False):
                    return page('Activation email is busy. Retry in five seconds.',429,{'Retry-After':'5'})
                try:
                    result=issue_invitation(c,send,email,now)
                finally:
                    protection.activation_emails.release()
                if isinstance(result,tuple):
                    return page(*result)
                mode='activate'
                return page(result)
            if action=='rotate':
                return browsing_profiles.redeem_rotation(c,request.form,now)
            if action not in ('login','activate'):
                return page('Choose a public account action and try again.',400)
            slots=protection.activations if action=='activate' else protection.password_checks
            if not slots.acquire(blocking=False):
                return page('Public account verification is busy. Retry in three seconds.',429,{'Retry-After':'3'})
            try:
                if action=='activate':
                    result=activate(c,password,now)
                    if isinstance(result,tuple):
                        return page(*result)
                    if isinstance(result,str):
                        return page(result,400)
                    session['reader_activated']=True
                    return result
                row=c.execute("SELECT id,password_hash FROM reader_accounts WHERE email=? AND role='public'",(email,)).fetchone()
                if len(password)<=128 and check_password_hash(row[1] if row else dummy_hash,password) and row:
                    c.execute('BEGIN IMMEDIATE')
                    if not c.execute("""SELECT 1 FROM reader_accounts a WHERE a.id=? AND a.password_hash=?
                        AND NOT EXISTS (SELECT 1 FROM reader_controls r WHERE r.kid=a.id AND r.status!='active')""",row).fetchone():
                        return page('Sign-in is unavailable for this account.',401)
                    token=secrets.token_urlsafe(32)
                    c.execute('INSERT OR REPLACE INTO reader_sessions VALUES (?,?,?)',(digest('reader-session',token),row[0],now+8*3600))
                    newly_activated=session.get('reader_activated')
                    session.clear()
                    if newly_activated:session['reader_welcome']=True
                    session.permanent=True
                    session['reader_session']=token
                    session['sales_login_at']=now
                    needs_birthday=first_birthday_prompt(c,row[0])
                    return save_hint(c,redirect('/age-safety' if needs_birthday else '/public-account',303),'reader',row[0])
                return page('We couldn’t sign you in with that email and password. '+(
                    'If you requested an email key in this browser, choose Finish activation.'
                    if session.get('reader_invite') else
                    'If this is your first visit, choose Create account to get your activation key.'),401)
            finally:
                slots.release()


def issue_invitation(c,send,email,now):
    message='If this email is eligible, look for a one-time activation key in your inbox.'
    c.execute('BEGIN IMMEDIATE')
    if c.execute('SELECT COUNT(*) FROM reader_accounts').fetchone()[0]>=PUBLIC_ACCOUNT_LIMIT:
        return f'All {PUBLIC_ACCOUNT_LIMIT} public browsing places are filled.',409
    if c.execute('SELECT 1 FROM reader_accounts WHERE email=?',(email,)).fetchone():
        if not session.get('reader_invite'):
            session['reader_invite']=secrets.token_urlsafe(24)
        return message
    if limited(c,'send:'+email,2,900) or limited(c,'send-total',30,3600):
        return retry('Please wait before requesting another activation email.',900)
    c.execute('DELETE FROM reader_invites WHERE expires<=?',(now,))
    invite=secrets.token_urlsafe(24)
    key=secrets.token_urlsafe(18)
    session['reader_invite']=invite
    c.execute('INSERT INTO reader_invites VALUES (?,?,?,?)',(invite,email,digest('reader-invite',key),now+900))
    c.commit()
    try:
        send(email,'Activate your Nexovia Hub browsing account','Enter this one-use key in the browser where you requested it within 15 minutes: '+key)
    except Exception:
        c.execute('DELETE FROM reader_invites WHERE id=?',(invite,))
        session.pop('reader_invite',None)
        return 'We could not send an activation email. Try again later or contact Nexovia Hub support.',503
    return message


def activate(c,password,now):
    if request.form.get('birthday'):
        parse_declaration(request.form['birthday'],request.form.get('age_choice','birthday'))
    invite=session.pop('reader_invite','')
    row=c.execute('DELETE FROM reader_invites WHERE id=? RETURNING email,proof,expires',(invite,)).fetchone()
    c.commit()
    if not row or row[2]<=now or not secrets.compare_digest(row[1],digest('reader-invite',request.form.get('key',''))):
        return 'Activation failed. Request a fresh key.'
    if request.form.get('terms')!=POLICY_VERSION or not 12<=len(password)<=128:
        return 'Accept the current terms and choose a password of 12–128 characters. Request a fresh key.'
    password_hash=generate_password_hash(password)
    c.execute('BEGIN IMMEDIATE')
    if c.execute('SELECT COUNT(*) FROM reader_accounts').fetchone()[0]>=PUBLIC_ACCOUNT_LIMIT:
        return f'All {PUBLIC_ACCOUNT_LIMIT} public browsing places are filled.',409
    kid='reader_'+secrets.token_hex(16)
    if c.execute("INSERT OR IGNORE INTO reader_accounts VALUES (?,?,?,'public',?,?)",
                 (kid,row[0],password_hash,now,POLICY_VERSION)).rowcount:
        if request.form.get('birthday'):
            save_age_declaration(c,kid,request.form['birthday'],request.form.get('age_choice','birthday'))
        c.execute('DELETE FROM reader_invites WHERE email=?',(row[0],))
        return save_hint(c,redirect('/public-account',303),'reader',kid)
    return redirect('/public-account',303)
