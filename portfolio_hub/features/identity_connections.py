"""Short-lived OAuth exchanges used only to link an external identity."""
import base64
import hashlib
import json
import re
import os
import secrets
import time
from contextlib import closing
from urllib.parse import urlencode
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from portfolio_hub.web.origin import public_origin
from flask import abort, jsonify, render_template, request, session

PROVIDERS={
    'twitch':('Twitch','https://id.twitch.tv/oauth2/authorize','https://id.twitch.tv/oauth2/token','https://id.twitch.tv/oauth2/validate',''),
    'linkedin':('LinkedIn','https://www.linkedin.com/oauth/v2/authorization','https://www.linkedin.com/oauth/v2/accessToken','https://api.linkedin.com/v2/userinfo','openid profile'),
    'discord':('Discord','https://discord.com/oauth2/authorize','https://discord.com/api/oauth2/token','https://discord.com/api/v10/users/@me','identify'),
}


DISCORD_COMMUNITY_SETTING = 'discord_community_invite'


def discord_invite(value=None):
    if value is None:
        value = os.getenv('DISCORD_SUPPORT_INVITE', '').strip()
    if not isinstance(value, str):
        return ''
    return value if re.fullmatch(r'https://(?:discord\.gg/|discord\.com/invite/)[A-Za-z0-9-]{2,100}',value) else ''


def config(provider):
    key=provider.upper()
    return tuple(os.getenv(key+'_CLIENT_'+field,'').strip() for field in ('ID','SECRET'))

def callback(provider):
    return public_origin()+'/external/'+provider+'/callback'

def provider_json(url,data=None,token=None,client_id=None):
    headers={'Accept':'application/json','User-Agent':'Nexovia-Hub'}
    if token:headers['Authorization']='Bearer '+token
    if client_id:headers['Client-Id']=client_id
    body=urlencode(data).encode() if data is not None else None
    with urlopen(Request(url,data=body,headers=headers),timeout=8) as response:
        payload=json.loads(response.read(65536))
    if not isinstance(payload,dict):raise ValueError('Invalid provider response')
    return payload

def link_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS external_identities (kid TEXT, provider TEXT, subject TEXT NOT NULL, label TEXT NOT NULL, agreed REAL NOT NULL, PRIMARY KEY(kid,provider))')

def linkedin_picture_table(c):
    c.execute('CREATE TABLE IF NOT EXISTS linkedin_link_pictures (kid TEXT PRIMARY KEY, url TEXT NOT NULL)')


def linkedin_picture(user):
    url=user.get('picture')
    if isinstance(url,str) and len(url)<=2048 and re.fullmatch(r"https://media\.licdn\.com/[A-Za-z0-9._~/%?&=+,:;-]+",url):
        return url
    return ''

def discord_profile_table(c):
    c.execute("""CREATE TABLE IF NOT EXISTS discord_link_profiles (
        kid TEXT PRIMARY KEY, display TEXT NOT NULL, avatar TEXT NOT NULL
    )""")


def discord_profile_snapshot(c,kid):
    discord_profile_table(c)
    row=c.execute("""SELECT p.display,p.avatar FROM discord_link_profiles p
        JOIN external_identities i ON i.kid=p.kid AND i.provider='discord' WHERE p.kid=?""",(kid,)).fetchone()
    return dict(display=row[0],avatar=row[1]) if row else None


def discord_import_values(user):
    label=user.get('global_name')
    if not isinstance(label,str) or not label.strip():
        label=user['username']
    label=label.strip()
    if not 1<=len(label)<=32 or any(ord(char)<32 or ord(char)==127 for char in label):
        label=''
    subject=user['id']
    avatar=user.get('avatar')
    url=''
    if (re.fullmatch(r'[0-9]{17,20}',subject) and isinstance(avatar,str)
            and re.fullmatch(r'(?:a_)?[a-f0-9]{32}',avatar)):
        url=f'https://cdn.discordapp.com/avatars/{subject}/{avatar}.png?size=256'
    return label,url


def register_identity_connections(app,db,profile_actor,policy_accepted):
    @app.get('/api/my-connected-platforms')
    def my_connected_platforms():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            link_tables(c)
            items=[]
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='github_links'").fetchone():
                github=c.execute('SELECT login FROM github_links WHERE kid=?',(actor,)).fetchone()
                if github:items.append(dict(provider='GitHub',label=github[0],url='https://github.com/'+github[0]))
            for key,label in c.execute('SELECT provider,label FROM external_identities WHERE kid=? ORDER BY provider',(actor,)):
                if key not in PROVIDERS:continue
                url=''
                if key=='twitch':
                    if not re.fullmatch(r'[A-Za-z0-9_]{1,25}',label):continue
                    url='https://www.twitch.tv/'+label
                items.append(dict(provider=PROVIDERS[key][0],label=label,url=url))
        return jsonify(items=items)
    @app.route('/api/external-identity/<provider>',methods=['GET','POST'])
    def external_identity(provider):
        if provider not in PROVIDERS:abort(404)
        name,authorize,*_,scope=PROVIDERS[provider]
        client,secret=config(provider)
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            link_tables(c)
            if request.method=='GET':
                row=c.execute('SELECT label FROM external_identities WHERE kid=? AND provider=?',(actor,provider)).fetchone()
                preview=discord_profile_snapshot(c,actor) if row and provider=='discord' else None
                if preview and actor=='owner':preview['display']=''
                if row and provider=='linkedin' and client and secret:
                    linkedin_picture_table(c)
                    picture=c.execute('SELECT url FROM linkedin_link_pictures WHERE kid=?',(actor,)).fetchone()
                    preview={'display':row[0],'avatar':picture[0] if picture else ''}
                return jsonify(configured=bool(client and secret),connected=bool(row),accepted=bool(row),login=row[0] if row else '',profile=preview)
            q=request.get_json(silent=True) or {}
            if q.get('action')=='disconnect':
                c.execute('DELETE FROM external_identities WHERE kid=? AND provider=?',(actor,provider))
                if provider=='discord':
                    discord_profile_table(c)
                    c.execute('DELETE FROM discord_link_profiles WHERE kid=?',(actor,))
                if provider=='linkedin':
                    linkedin_picture_table(c)
                    c.execute('DELETE FROM linkedin_link_pictures WHERE kid=?',(actor,))
                session.pop('external_identity_pending',None)
                return jsonify(ok=True)
            if q.get('action')!='connect' or q.get('accepted') is not True:abort(400)
            if not client or not secret:return jsonify(error=name+' setup is pending.'),503
            state=secrets.token_urlsafe(32)
            pending=[provider,actor,state,time.time()]
            args=dict(client_id=client,redirect_uri=callback(provider),response_type='code',scope=scope,state=state)
            if provider=='discord':
                verifier=secrets.token_urlsafe(48)
                pending.append(verifier)
                args.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('='),code_challenge_method='S256')
            session['external_identity_pending']=pending
            return jsonify(url=authorize+'?'+urlencode(args))

    @app.get('/external/<provider>/callback')
    def external_identity_return(provider):
        if provider not in PROVIDERS or not all(config(provider)):abort(404)
        return render_template('external_identity.html',title='Finish linking '+PROVIDERS[provider][0],
                               provider=provider,code=request.args.get('code','')[:2048],state=request.args.get('state','')[:128])

    @app.post('/external/<provider>/finish')
    def external_identity_finish(provider):
        if provider not in PROVIDERS:abort(404)
        name,_,exchange,identity,scope=PROVIDERS[provider]
        def page(error='',login='',status=200):
            return render_template('external_identity.html',title=name+' connection',provider=provider,error=error,login=login),status
        client,secret=config(provider)
        pending=session.get('external_identity_pending')
        state=request.form.get('state','')
        code=request.form.get('code','')
        if not client or not secret:return page(name+' setup is pending.',status=503)
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor or not policy_accepted(c,actor):return page('Sign in and accept the platform terms before reconnecting.',status=403)
        if (not pending or pending[:2]!=[provider,actor] or time.time()-pending[3]>600
                or not secrets.compare_digest(pending[2].encode(),state.encode()) or not 1<=len(code)<=2048):
            return page('This connection expired. Start again from Manage External Apps.',status=403)
        session.pop('external_identity_pending',None)
        try:
            params=dict(client_id=client,client_secret=secret,code=code,redirect_uri=callback(provider),grant_type='authorization_code')
            if provider=='discord':
                if len(pending)!=5:return page('Start a new Discord connection from Manage External Apps.',status=403)
                params['code_verifier']=pending[4]
            token=provider_json(exchange,params)
            if not isinstance(token.get('access_token'),str) or not token['access_token']:raise ValueError('Missing token')
            scopes=token.get('scope')
            if isinstance(scopes,str):scopes=scopes.split()
            if scopes is not None and (not isinstance(scopes,list) or set(scopes)!=set(scope.split())):raise ValueError('Unexpected permissions')
            user=provider_json(identity,token=token['access_token'])
            if provider=='twitch':
                if user.get('client_id')!=client or user.get('scopes') not in ([],None):raise ValueError('Unexpected permissions')
                subject,label=user.get('user_id'),user.get('login')
            elif provider=='linkedin':
                subject,label=user.get('sub'),user.get('name')
            else:
                subject,label=user.get('id'),user.get('username')
            if not isinstance(subject,str) or not 1<=len(subject)<=255 or not isinstance(label,str) or not 1<=len(label)<=180:raise ValueError('Invalid profile')
        except (OSError,ValueError,TypeError):
            return page(name+' could not finish connecting. Check the app setup or try again.',status=502)
        with closing(db()) as c,c:
            if profile_actor(c)[0]!=actor:abort(403)
            link_tables(c)
            c.execute('INSERT OR REPLACE INTO external_identities VALUES (?,?,?,?,?)',(actor,provider,subject,label,time.time()))
            if provider=='discord':
                discord_profile_table(c)
                c.execute('INSERT OR REPLACE INTO discord_link_profiles VALUES (?,?,?)',
                          (actor,*discord_import_values(user)))
            if provider=='linkedin':
                linkedin_picture_table(c)
                c.execute('INSERT OR REPLACE INTO linkedin_link_pictures VALUES (?,?)',(actor,linkedin_picture(user)))
        return page(login=label)
