"""Read existing repository alerts without sending server inventory."""
from http.client import HTTPSConnection, HTTPException
import json
import os
from threading import Lock, Thread
import time

_lock=Lock()
_next=0
_cache={'status':'Checking GitHub', 'items':[], 'checked':None}
def _path():
    repository=os.environ.get('GITHUB_REPOSITORY','').strip().strip('/')
    if not repository or '/' not in repository:
        return ''
    return '/repos/'+repository+'/dependabot/alerts?state=open&per_page=50'


def _read(token):
    global _next
    path=_path()
    if not path:
        with _lock:_cache.update(status='Automatic alert display is not configured.',items=[],checked=time.time())
        return
    client=HTTPSConnection('api.github.com',timeout=6)
    try:
        client.request('GET',path,headers={'Accept':'application/vnd.github+json','Authorization':'Bearer '+token,'User-Agent':'Nexovia-Hub'})
        response=client.getresponse()
        if response.status!=200:raise ValueError()
        raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError()
        data=json.loads(raw)
        if not isinstance(data,list):raise ValueError()
        items=[str(row['dependency']['package']['name'])[:128]+' · '+str(row['security_advisory']['severity'])[:20] for row in data]
        with _lock:_cache.update(status='First 50 open alerts' if len(items)==50 else 'Open repository alerts: '+str(len(items)),items=items,checked=time.time())
    except (OSError,HTTPException,ValueError,TypeError,KeyError):
        with _lock:
            _cache['status']='GitHub unavailable. Check the repository directly.'
            _next=time.monotonic()+300
    finally:client.close()


def current():
    global _next
    token=os.environ.get('GITHUB_DEPENDABOT_READ_TOKEN','')
    if not token:return {'status':'Automatic alert display is not connected. Open GitHub to check.', 'items':[], 'checked':None}
    with _lock:
        if time.monotonic()>=_next:
            _next=time.monotonic()+3600
            Thread(target=_read,args=(token,),daemon=True,name='repository-security-alerts').start()
        return dict(_cache)
