"""Public GitHub metadata and an explicit archive download handoff."""
import json
import re
import time
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import abort, jsonify, redirect, render_template, request

REPO=re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}')
CACHE={}
LOCK=Lock()


def valid_repo(value):
    return isinstance(value,str) and bool(REPO.fullmatch(value)) and value.split('/')[1] not in ('.','..')


def public_repository(slug,fresh=False):
    if not valid_repo(slug):abort(404)
    key=slug.lower()
    now=time.monotonic()
    with LOCK:
        cached=CACHE.get(key)
        if not fresh and cached and now-cached[0]<60:return cached[1]
    req=Request('https://api.github.com/repos/'+slug,headers={'Accept':'application/vnd.github+json','User-Agent':'Nexovia-Hub'})
    try:
        with urlopen(req,timeout=5) as response:data=json.loads(response.read(65536))
    except HTTPError as error:
        status=error.code
        error.close()
        abort(404 if status in (404,410) else 503,'Repository unavailable. Try again later.')
    except (URLError,TimeoutError,ValueError):
        abort(503,'GitHub could not be reached. Try again later.')
    if (not isinstance(data,dict) or data.get('private') is not False or data.get('visibility')!='public'
            or str(data.get('full_name','')).lower()!=key):
        abort(404,'Only public repositories are available.')
    result={'slug':slug,'url':'https://github.com/'+slug,'description':str(data.get('description') or '')[:300],
            'language':str(data.get('language') or '')[:45]}
    with LOCK:
        if len(CACHE)>=256:CACHE.pop(next(iter(CACHE)))
        CACHE[key]=(now,result)
    return result


def register_repositories(app,csrf):
    @app.get('/api/github-repository')
    def github_repository_data():
        return jsonify(public_repository(request.args.get('repo','')))

    @app.route('/github-repository',methods=['GET','POST'])
    def github_repository():
        import hmac
        slug=request.args.get('repo','')
        if request.method=='POST':
            if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()) or request.form.get('agree')!='1':
                abort(403)
            public_repository(slug,fresh=True)
            return redirect('https://api.github.com/repos/'+slug+'/zipball',303)
        return render_template('github_repository.html',title='GitHub repository',repo=public_repository(slug),csrf=csrf())
