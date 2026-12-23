"""Link a public GitHub identity without retaining an API token."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import closing
from urllib.parse import urlencode
from .repositories import valid_repo
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import abort, jsonify, redirect, render_template, request, session

from portfolio_hub.web.origin import public_origin


def callback():
    return public_origin()+'/github/callback'

def github_identity(client,secret,code,verifier,redirect_uri):
    params=dict(client_id=client,client_secret=secret,code=code,code_verifier=verifier,redirect_uri=redirect_uri)
    try:
        exchange=Request('https://github.com/login/oauth/access_token',data=urlencode(params).encode(),headers={'Accept':'application/json'})
        with urlopen(exchange,timeout=8) as response:token=json.loads(response.read(65537))
        if not isinstance(token,dict) or token.get('error') or not isinstance(token.get('access_token'),str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,2048}',token['access_token']):
            abort(502,'GitHub rejected the connection. Ask the owner to check the OAuth App credentials and callback URL.')
        if token.get('scope'):abort(403,'Revoke the existing GitHub grant and reconnect with public identity only.')
        identity=Request('https://api.github.com/user',headers={'Authorization':'Bearer '+token['access_token'],'User-Agent':'Nexovia-Hub'})
        with urlopen(identity,timeout=8) as response:user=json.loads(response.read(65537))
    except (OSError,ValueError):abort(502,'GitHub could not finish connecting. Please try again.')
    if not isinstance(user,dict) or type(user.get('id')) is not int or user['id']<=0 or not isinstance(user.get('login'),str) or not re.fullmatch(r'[A-Za-z0-9-]{1,39}',user.get('login','')):abort(502)
    return user


def register_github(app,db,profile_actor,csrf):
    def config():
        client=os.getenv('GITHUB_CLIENT_ID','').strip()
        secret=os.getenv('GITHUB_CLIENT_SECRET','').strip()
        if client.isdecimal() or not re.fullmatch(r'[A-Za-z0-9._-]{8,100}',client):return '',secret
        return client,secret

    @app.get('/api/github-import')
    def github_import():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            c.execute('CREATE TABLE IF NOT EXISTS github_links(kid TEXT PRIMARY KEY,github_id INTEGER,login TEXT,agreed REAL)')
            linked=c.execute('SELECT login FROM github_links WHERE kid=?',(actor,)).fetchone()
        if not linked:abort(403)
        login=linked[0]
        if not re.fullmatch(r'[A-Za-z0-9-]{1,39}',login):abort(400)
        page=request.args.get('page',1,type=int)
        if not 1<=page<=20:abort(400)
        query=urlencode(dict(type='owner',sort='updated',per_page=30,page=page))
        req=Request('https://api.github.com/users/'+login+'/repos?'+query,headers={'Accept':'application/vnd.github+json','User-Agent':'Nexovia-Hub'})
        try:
            with urlopen(req,timeout=5) as response:data=json.loads(response.read(512_000))
        except (OSError,ValueError):
            return jsonify(error='GitHub is temporarily unavailable. You can enter a public repository manually.'),503
        if not isinstance(data,list):abort(503)
        return jsonify(more=len(data)==30,items=[dict(slug=row['full_name'],description=str(row.get('description') or '')[:300])
            for row in data if isinstance(row,dict) and row.get('private') is False and row.get('visibility')=='public'
            and valid_repo(row.get('full_name')) and row['full_name'].split('/')[0].lower()==login.lower()])

    @app.get('/github/callback')
    def github_return():
        # A same-origin form submission restores the Strict session cookie.
        if request.args.get('state','').startswith('sso_'):
            return render_template('accounts/sso_return.html',title='Finish sign-in',code=request.args.get('code','')[:256],state=request.args.get('state','')[:64])
        return render_template('github_return.html',title='Finish GitHub connection',
                               code=request.args.get('code',''),state=request.args.get('state',''),moved=request.args.get('moved')=='1')

    @app.route('/api/github-connection',methods=['GET','POST'])
    @app.post('/github/finish')
    def github_connection():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            c.execute('CREATE TABLE IF NOT EXISTS github_links(kid TEXT PRIMARY KEY,github_id INTEGER,login TEXT,agreed REAL)')
            client,secret=config()
            if request.method=='GET':
                row=c.execute('SELECT login FROM github_links WHERE kid=?',(actor,)).fetchone()
                return jsonify(connected=bool(row),accepted=bool(row),login=row[0] if row else '',configured=bool(client and secret),setup_error='Use the OAuth App Client ID and Client Secret from GitHub Developer settings.' if not client or not secret else '')
            if request.path!='/github/finish':
                if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
                q=request.get_json(silent=True) or {}
                if q.get('action')=='disconnect':
                    c.execute('DELETE FROM github_links WHERE kid=?',(actor,))
                    session.pop('github_pending',None)
                    return jsonify(ok=True)
                if q.get('action')!='connect' or q.get('accepted') is not True:abort(400)
                if not client or not secret:return jsonify(error='GitHub connection setup is pending.'),503
                state=secrets.token_urlsafe(32)
                verifier=secrets.token_urlsafe(48)
                challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
                redirect_uri=callback()
                session['github_pending']=[actor,state,verifier,time.time(),redirect_uri]
                args=dict(client_id=client,redirect_uri=redirect_uri,response_type='code',scope='',state=state,code_challenge=challenge,code_challenge_method='S256')
                return jsonify(url='https://github.com/login/oauth/authorize?'+urlencode(args))
            pending=session.get('github_pending')
            if not pending or pending[0]!=actor or time.time()-pending[3]>600 or not secrets.compare_digest(pending[1].encode(),request.form.get('state','').encode()):abort(403)
            redirect_uri=pending[4] if len(pending)>4 else callback()
            if redirect_uri!=callback():abort(409,'The website address changed. Restart the GitHub connection from Manage External Apps.')
            code=request.form.get('code','')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}',code):abort(400)
            session.pop('github_pending',None)
            user=github_identity(client,secret,code,pending[2],redirect_uri)
            c.execute('INSERT OR REPLACE INTO github_links VALUES (?,?,?,?)',(actor,user['id'],user['login'],time.time()))
            return render_template('github_return.html',title='GitHub connected',login=user['login'])
