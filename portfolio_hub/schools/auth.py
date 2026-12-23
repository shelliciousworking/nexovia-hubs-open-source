"""School credentials and one-use, purpose-bound email challenges."""
import hmac
import re
import secrets
import sqlite3
import time
from portfolio_hub import passkeys

from flask import abort, current_app, g, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from portfolio_hub.features.browser_preferences import browser_choice, set_browser_choice
from portfolio_hub.features.policies import POLICY_VERSION
from .store import connection, digest, email_field, field, identifier, audit, available_invite


def account_fields():
    username = field('username',40,3).lower()
    password = request.form.get('password','')
    if not re.fullmatch(r'[a-z0-9._-]{3,40}',username) or not 12<=len(password)<=128:
        abort(400,'Use a 3–40 character username and a 12–128 character password.')
    return username,generate_password_hash(password),field('name',48)


def accept_terms(c,uid):
    if request.form.get('terms')!=POLICY_VERSION:abort(400,'Please review the current platform terms.')
    c.execute('INSERT OR IGNORE INTO school_terms VALUES (?,?,?)',(uid,POLICY_VERSION,time.time()))


def sign_in(c, person):
    session.clear()
    raw = secrets.token_urlsafe(32)
    session['school_session'] = raw
    c.execute('DELETE FROM school_sessions WHERE expires<=?',(time.time(),))
    c.execute('INSERT INTO school_sessions VALUES (?,?,?,?)',(digest(raw),person,time.time()+8*3600,time.time()))


def throttle(db, scope, limit, seconds):
    now = time.time()
    with connection(db,True) as c:
        c.execute('DELETE FROM school_rate WHERE starts<=?',(now-86400,))
        key = digest(scope)
        record = c.execute('SELECT starts,count FROM school_rate WHERE scope=?',(key,)).fetchone()
        if record and now-record[0]<seconds:
            if record[1]>=limit:
                abort(429,'Please wait before trying again.')
            c.execute('UPDATE school_rate SET count=count+1 WHERE scope=?',(key,))
        else:
            c.execute('INSERT OR REPLACE INTO school_rate VALUES (?,?,1)',(key,now))


def code_hash(challenge,code):
    return hmac.digest(current_app.secret_key.encode(),('school:'+challenge+':'+code).encode(),'sha256').hex()


def issue_code(db, mail, person, purpose, *, description=None):
    throttle(db,'email:'+person['id'],5,900)
    key = identifier()
    code = str(secrets.randbelow(100_000_000)).zfill(8)
    with connection(db,True) as c:
        c.execute('DELETE FROM school_codes WHERE expires<? OR (person=? AND purpose=?)',(time.time(),person['id'],purpose))
        c.execute('INSERT INTO school_codes VALUES (?,?,?,?,?,0)',(key,person['id'],purpose,code_hash(key,code),time.time()+600))
    try:
        mail(person['email'],'Nexovia Hub Schools verification',f'Your code for {description or purpose} is {code}. It expires in 10 minutes. Use it only in the school portal you opened.')
    except Exception:
        with connection(db,True) as c:
            c.execute('DELETE FROM school_codes WHERE id=?',(key,))
        abort(503,'The school email could not be delivered. Please try again later.')
    session['school_challenge'] = key


def consume_code(db, purpose, person=None):
    key = session.get('school_challenge','')
    with connection(db,True) as c:
        row = c.execute('SELECT * FROM school_codes WHERE id=? AND purpose=? AND expires>? AND attempts<5',(key,purpose,time.time())).fetchone()
        valid = row and (person is None or person==row['person']) and hmac.compare_digest(row['digest'],code_hash(key,request.form.get('code','')[:20]))
        if row:
            if valid:
                c.execute('DELETE FROM school_codes WHERE id=?',(key,))
            else:
                c.execute('UPDATE school_codes SET attempts=attempts+1 WHERE id=?',(key,))
    if not valid:
        abort(403,'The verification code is incorrect or has expired.')
    session.pop('school_challenge',None)
    return row['person']


CLAIM_INVITE = (
    'UPDATE school_invites SET used=used+1 WHERE digest=? AND used<capacity AND revoked=0 '
    'AND (expires IS NULL OR expires>?)'
)


def enroll_student(c, token, fields, applicant=None):
    row=available_invite(c,token)
    if not row:abort(409,'This invitation is unavailable. Ask your teacher for a fresh invitation.')
    claimed = c.execute(CLAIM_INVITE, (row['digest'], time.time())).rowcount
    if not claimed:
        abort(409, 'This invitation is unavailable. Ask your teacher for a fresh invitation.')
    if fields:
        uid=identifier()
        try:c.execute("INSERT INTO school_people(id,school,role,username,password,name) VALUES (?,?,'student',?,?,?)",(uid,row['school'],*fields))
        except sqlite3.IntegrityError:abort(409,'Choose another school username. Your seat has been kept.')
    else:
        uid=applicant
        c.execute('DELETE FROM school_sessions WHERE person=?',(uid,))
        if not c.execute("UPDATE school_people SET school=?,role='student' WHERE id=? AND role='applicant' AND active=1",(row['school'],uid)).rowcount:abort(409)
    c.execute('INSERT INTO school_members(class,person) VALUES (?,?)',(row['class'],uid))
    if row['cohort']:
        c.execute('INSERT INTO school_cohort_members VALUES (?,?)',(row['cohort'],uid))
    audit(c,row['school'],uid,'Student enrolled in '+row['class'])
    return uid


SCHOOL_ACCOUNT_COOKIE = 'nx_school_account'
SCHOOL_ACCOUNT_MAX_AGE = 30 * 86400


def remembered_browser_digest():
    value = request.cookies.get(SCHOOL_ACCOUNT_COOKIE, '')
    return digest(value) if re.fullmatch(r'[A-Za-z0-9_-]{43}', value) else None


def remembered_school_account(db, *, student_only=False):
    browser = remembered_browser_digest()
    if browser_choice()!='allow' or not browser:
        return None
    with connection(db) as c:
        return c.execute("""SELECT p.username
            FROM school_remembered_browsers b JOIN school_people p ON p.id=b.person
            WHERE b.digest=? AND b.expires>? AND p.active=1 AND (?=0 OR p.role='student')
            AND p.username IS NOT NULL AND p.password IS NOT NULL""", (browser,time.time(),student_only)).fetchone()


def forget_school_browser(c, response):
    browser = remembered_browser_digest()
    if browser:
        c.execute('DELETE FROM school_remembered_browsers WHERE digest=?',(browser,))
    response.delete_cookie(SCHOOL_ACCOUNT_COOKIE,path='/schools',httponly=True,
                           secure=current_app.config['SESSION_COOKIE_SECURE'],samesite='Lax')


def school_redirect(c=None, uid=None, remember=None):
    response = redirect(url_for('schools.home'),303)
    if not uid:
        return response
    if remember is None:
        remember = request.form.get('remember') == '1'
    return save_school_hint(c,response,uid,remember)


def save_school_hint(c,response,uid,remember):
    if remember:
        browser = remembered_browser_digest()
        if browser:
            c.execute('DELETE FROM school_remembered_browsers WHERE digest=?',(browser,))
        now = time.time()
        raw = secrets.token_urlsafe(32)
        c.execute('DELETE FROM school_remembered_browsers WHERE expires<=?',(now,))
        c.execute('INSERT INTO school_remembered_browsers VALUES (?,?,?)',
                  (digest(raw),uid,now+SCHOOL_ACCOUNT_MAX_AGE))
        set_browser_choice(response,True)
        session.permanent=True
        response.set_cookie(SCHOOL_ACCOUNT_COOKIE,raw,max_age=SCHOOL_ACCOUNT_MAX_AGE,
                            path='/schools',httponly=True,
                            secure=current_app.config['SESSION_COOKIE_SECURE'],samesite='Lax')
    elif SCHOOL_ACCOUNT_COOKIE in request.cookies:
        forget_school_browser(c,response)
    return response


def register_auth(bp, db, mail, csrf):
    def page(mode, **args):
        return render_template('schools/auth.html',title={'login':'School sign-in','setup':'Activate a staff account',
          'register':'Create a student account','verify':'Verify your email','join':'Join your class'}[mode],mode=mode,csrf=csrf(),remember_allowed=browser_choice()=='allow',**args)

    @bp.post('/passkey')
    def manage_passkey():
        if not g.school_user:abort(403)
        uid=g.school_user['id']
        throttle(db,'passkey:'+uid,12,900)
        with connection(db,True) as c:
            user=c.execute('SELECT * FROM school_people WHERE id=? AND active=1',(uid,)).fetchone()
            if not user or not user['password']:abort(403)
            scope=passkeys.school(user)
            action=request.form.get('action')
            if action=='passkey-start-add':
                return passkeys.begin(c,scope,user['password'],csrf(),True)
            password=request.form.get('password','')
            if not 0<len(password)<=128 or not check_password_hash(user['password'],password):abort(403)
            if action=='passkey-remove':
                passkeys.forget(c,scope)
            elif action!='passkey-add' or not passkeys.complete(c,scope,user['password'],csrf(),True):
                abort(403,'Passkey setup failed. Return to your workspace and try again.')
            audit(c,user['school'],uid,action)
        return redirect('/schools/',303)

    @bp.route('/login',methods=['GET','POST'])
    def login():
        if request.method=='GET':
            if g.school_user:return redirect(url_for('schools.home'),303)
            hint = remembered_school_account(db)
            response = current_app.make_response(page('login', remembered=hint['username'] if hint else ''))
            response.cache_control.no_store = True
            return response
        if request.form.get('action')=='forget-browser':
            response = redirect(url_for('schools.login'),303)
            with connection(db,True) as c:
                forget_school_browser(c,response)
            return response
        username = field('username',40).lower()
        throttle(db,'login:'+username,12,900)
        with connection(db,True) as c:
            user = c.execute('SELECT * FROM school_people WHERE username=? AND active=1',(username,)).fetchone()
            action=request.form.get('action')
            if action=='passkey-start':
                return passkeys.begin(c,passkeys.school(user) if user else 'school:unknown',
                                      (user['password'] or '') if user else '',csrf(),False)
            password=request.form.get('password','')
            if action=='passkey-login':
                if not user or not user['password'] or not passkeys.complete(c,passkeys.school(user),user['password'],csrf(),False):
                    abort(403,'Passkey unavailable. Try signing in with your school password.')
            elif not user or not user['password'] or len(password)>128 or not check_password_hash(user['password'],password):
                abort(403,'Check your school username and password.')
            if not user['email']:
                sign_in(c,user['id'])
                return school_redirect(c,user['id'])
        issue_code(db,mail,user,'school sign-in')
        session['school_remember'] = request.form.get('remember') == '1'
        return redirect(url_for('schools.verify'),303)

    @bp.route('/setup',methods=['GET','POST'])
    @bp.route('/register',methods=['GET','POST'])
    def setup():
        independent=request.path.endswith('/register')
        if request.method=='GET':return page('register' if independent else 'setup')
        email=email_field()
        throttle(db,'setup-mail-ip:'+(request.remote_addr or 'local'),35,900)
        with connection(db,True) as c:
            user=c.execute('SELECT * FROM school_people WHERE email=? AND active=1',(email,)).fetchone()
            if independent and not user:
                uid=identifier()
                c.execute("INSERT INTO school_people(id,role,name,email) VALUES (?,'applicant','Student',?)",(uid,email))
                user=c.execute('SELECT * FROM school_people WHERE id=?',(uid,)).fetchone()
        if user and not user['password'] and (user['role']=='applicant')==independent:
            issue_code(db,mail,user,'account setup')
        else:
            session['school_challenge']=identifier()
        return redirect(url_for('schools.verify'),303)

    @bp.route('/verify',methods=['GET','POST'])
    def verify():
        with connection(db) as c:
            row=c.execute('SELECT purpose FROM school_codes WHERE id=?',(session.get('school_challenge',''),)).fetchone()
        setup_mode=not row or row[0]=='account setup'
        if request.method=='GET':return page('verify',setup=setup_mode)
        fields=account_fields() if setup_mode else None
        if setup_mode and request.form.get('terms')!=POLICY_VERSION:abort(400)
        uid=consume_code(db,'account setup' if setup_mode else 'school sign-in')
        remember=session.pop('school_remember',False)
        with connection(db,True) as c:
            user=c.execute('SELECT * FROM school_people WHERE id=? AND active=1',(uid,)).fetchone()
            if not user:abort(403)
            if setup_mode:
                if user['password']:abort(409)
                accept_terms(c,uid)
                try:c.execute('UPDATE school_people SET username=?,password=?,name=? WHERE id=?',(*fields,uid))
                except sqlite3.IntegrityError:abort(409,'Username already in use. Request another code and choose a different username.')
            sign_in(c,uid)
            if setup_mode:session['school_welcome']=True
            return school_redirect(c,uid,remember)

    @bp.route('/join',methods=['GET','POST'])
    def join():
        if g.school_user and g.school_user['role']!='applicant':
            return school_redirect()
        if request.method=='GET':
            if not g.school_user and request.args.get('new')!='1' and remembered_school_account(db,student_only=True):
                return redirect(url_for('schools.login'),303)
            return page('join',existing=bool(g.school_user))
        if request.form.get('terms')!=POLICY_VERSION:abort(400)
        token=field('key',100)
        with connection(db) as c:
            valid=available_invite(c,token)
        if not valid:abort(409,'This invitation is unavailable. Ask your teacher for a fresh invitation.')
        fields=None if g.school_user else account_fields()
        with connection(db,True) as c:
            uid=enroll_student(c,token,fields,g.school_user['id'] if g.school_user else None)
            accept_terms(c,uid)
            sign_in(c,uid)
            if fields is not None:session['school_welcome']=True
            return school_redirect(c,uid)

    @bp.post('/logout')
    def logout():
        with connection(db,True) as c:
            c.execute('DELETE FROM school_sessions WHERE digest=?',(digest(session.get('school_session','')),))
        session.clear()
        return redirect(url_for('schools.login'),303)

