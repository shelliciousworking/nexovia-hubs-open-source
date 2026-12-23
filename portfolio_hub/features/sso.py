"""Optional sign-in for existing creators using a dedicated gate and a linked GitHub ID."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import closing
from urllib.parse import urlencode

from flask import abort, render_template, request, session
from werkzeug.security import check_password_hash

from .github_connection import callback, github_identity
from .google_signin import config as google_config


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def linked(c,kid):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='github_links'").fetchone():
        return None
    return c.execute('SELECT github_id,agreed FROM github_links WHERE kid=?',(kid,)).fetchone()


def sso_binding(c,kid,fingerprint,provider_id=None):
    row=c.execute('SELECT value FROM state WHERE name=?',('github_sso:'+kid,)).fetchone()
    if not row:
        return None
    stored=json.loads(row[0])
    identity=linked(c,kid)
    cred=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
    if (identity and cred and list(identity)==stored['identity'] and
            secrets.compare_digest(stored['credential'],digest(cred[0])) and
            secrets.compare_digest(stored['gate'],fingerprint) and
            (provider_id is None or identity[0]==provider_id)):
        return identity[0]
    return None


def register_sso(app,db,identify,csrf,signin,status):
    def config():
        client=os.getenv('GITHUB_CLIENT_ID','')
        secret=os.getenv('GITHUB_CLIENT_SECRET','')
        if not re.fullmatch(r'[A-Za-z0-9._-]{8,100}',client) or client.isdecimal() or not secret:
            abort(503,'GitHub sign-in is unavailable. Use your Nexovia password.')
        return client,secret

    def form(names):
        request.max_content_length=8192
        if request.mimetype!='application/x-www-form-urlencoded' or set(request.form)-set(names) or any(len(request.form.getlist(k))!=1 for k in request.form):
            abort(400)
        if 'csrf' in names and not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)

    @app.route('/account/sso',methods=['GET','POST'])
    def sso_settings():
        issued=None
        with closing(db()) as c,c:
            if request.method=='POST':
                form(('csrf','action','password'))
                c.execute('BEGIN IMMEDIATE')
            account=identify(c)
            if not account:abort(403)
            kid=account[0]
            if request.method=='POST':
                password=request.form.get('password','')
                cred=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
                if not cred or not 1<=len(password)<=128 or not check_password_hash(cred[0],password):abort(403)
                name='github_sso:'+kid
                if request.form.get('action')=='disable':
                    c.execute('DELETE FROM state WHERE name=?',(name,))
                elif request.form.get('action')=='issue':
                    config()
                    identity=linked(c,kid)
                    if not identity:abort(409,'Connect GitHub in Manage External Apps first.')
                    issued=secrets.token_urlsafe(32)
                    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(name,json.dumps(dict(gate=digest(issued),identity=list(identity),credential=digest(cred[0])))))
                else:abort(400)
            row=c.execute('SELECT value FROM state WHERE name=?',('github_sso:'+kid,)).fetchone()
            enabled=bool(row and sso_binding(c,kid,json.loads(row[0])['gate']))
        return render_template('accounts/sso.html',title='Single sign-on',issued=issued,enabled=enabled,token=csrf(),google_signin_enabled=bool(google_config()))

    @app.post('/sign-in/sso')
    def sso_gate():
        form(('csrf','username','key'))
        name=request.form.get('username','').strip().lower()
        key=request.form.get('key','')
        if not re.fullmatch(r'[a-z0-9_.-]{3,40}',name) or not re.fullmatch(r'[A-Za-z0-9_-]{43}',key):abort(403)
        fp=digest(key)
        with closing(db()) as c:
            row=c.execute('SELECT kid FROM account_credentials WHERE username=?',(name,)).fetchone()
            if not row or not sso_binding(c,row[0],fp) or status(c,row[0])!='Active':abort(403,'Check your sign-in key and username.')
        client,_=config()
        state='sso_'+secrets.token_urlsafe(32)
        verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        session['sso_pending']=[row[0],fp,state,verifier,time.time()+300]
        args=dict(client_id=client,redirect_uri=callback(),scope='',state=state,response_type='code',code_challenge=challenge,code_challenge_method='S256')
        return render_template('accounts/sso.html',title='Single sign-on',url='https://github.com/login/oauth/authorize?'+urlencode(args))

    @app.post('/sign-in/sso/finish')
    def sso_finish():
        form(('code','state','replace_session'))
        pending=session.get('sso_pending')
        if not pending or pending[4]<=time.time():abort(403,'Your sign-in expired. Start again with your access key.')
        if not secrets.compare_digest(request.form.get('state','').encode(),pending[2].encode()):abort(403)
        code=request.form.get('code','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',code):abort(400)
        session.pop('sso_pending')
        client,secret=config()
        user=github_identity(client,secret,code,pending[3],callback())
        return signin((pending[0],pending[1],user['id'],pending[4]))
