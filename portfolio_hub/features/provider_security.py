"""Persist provider incident holds and fail closed for affected connections."""
from contextlib import closing
import time

from flask import abort, jsonify, request

PROVIDERS={
    'discord': 'Discord',
    'github': 'GitHub',
    'google': 'Google sign-in',
    'linkedin': 'LinkedIn',
    'twitch': 'Twitch',
    'youtube': 'YouTube',
}


def incident_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS provider_incidents (provider TEXT PRIMARY KEY, hacked INTEGER NOT NULL, changed REAL NOT NULL, incident TEXT NOT NULL)')


def provider_for(path):
    if path == '/sign-in/google' or path.startswith('/sign-in/google/') or path == '/account/google-sign-in':
        return 'google'
    if path.startswith(('/sign-in/sso','/github/','/api/github-','/github-repository')):return 'github'
    if path.startswith(('/api/youtube-','/youtube-analytics/','/api/streaming-workspace')):return 'youtube'
    if path.startswith(('/api/external-identity/','/external/')):
        parts=path.strip('/').split('/')
        return parts[2] if parts[0]=='api' and len(parts)>2 else parts[1] if len(parts)>1 else ''
    return ''


def register_provider_security(app,db,is_owner,owner_recent):
    @app.get('/api/provider-status')
    def provider_status():
        with closing(db()) as c,c:
            incident_tables(c)
            hacked=[row[0] for row in c.execute('SELECT provider FROM provider_incidents WHERE hacked=1 ORDER BY provider')]
            result={'hacked':hacked}
            if is_owner():
                result['providers']=[{'id':key,'label':label} for key,label in PROVIDERS.items()]
            return jsonify(result)

    @app.post('/api/owner-provider-status')
    def owner_provider_status():
        if not is_owner() or not owner_recent():return jsonify(error='Verify 2FA again before changing provider incident status.'),403
        body=request.get_json(silent=True) or {}
        provider,hacked=body.get('provider'),body.get('hacked')
        if provider not in PROVIDERS or type(hacked) is not bool:abort(400)
        with closing(db()) as c,c:
            incident_tables(c)
            c.execute('INSERT OR REPLACE INTO provider_incidents VALUES (?,?,?,?)',(provider,int(hacked),time.time(),'owner'))
        return jsonify(ok=True)

    @app.before_request
    def enforce_provider_hold():
        provider=provider_for(request.path)
        if provider not in PROVIDERS:return
        if request.method=='POST' and request.path=='/account/google-sign-in' and request.form.get('action')=='unlink':
            return
        if request.method=='POST' and request.path.startswith(('/api/github-connection','/api/external-identity/','/api/youtube-analytics')):
            if (request.get_json(silent=True) or {}).get('action')=='disconnect':return
        with closing(db()) as c,c:
            incident_tables(c)
            row=c.execute('SELECT hacked FROM provider_incidents WHERE provider=?',(provider,)).fetchone()
        if row and row[0]:
            return jsonify(error='This connection is paused after a confirmed security incident.',status='Hacked'),503
