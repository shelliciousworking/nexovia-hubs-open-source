"""Optional adult-supervised sharing for one group portfolio at a time."""
import hashlib
import hmac
import json
import re
import time
import secrets
from contextlib import closing
from flask import abort, current_app, g, has_app_context, redirect, render_template, request
from .age_safety import age_access, safety_tables
from .storage_capacity import state_value
from ..web.origin import public_origin

KEY='supervised-sharing-v1'
LEGACY_KEY='ftc-supervised-pilot-v1'


def enabled():
    return has_app_context() and current_app.config.get('SUPERVISED_SHARING',False)

def read_record(c):
    record=state_value(c,KEY,None)
    if record is not None:return record
    legacy=state_value(c,LEGACY_KEY,{})
    if not legacy:return {}
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(legacy)))
    c.execute('DELETE FROM state WHERE name=?',(LEGACY_KEY,))
    return legacy

def all_groups(c):
    return {p['id']:p for p in (state_value(c,'draft') or {}).get('portfolios',[])
            if p.get('kind')=='group' and p.get('template')!='ftc-archive'}

def moderator_id(record):
    return record.get('moderator') or record.get('coach')

def scope(c):
    if not enabled():return {},set()
    if hasattr(g,'supervised_scope'):return g.supervised_scope
    all_portfolios=all_groups(c)
    record=read_record(c)
    pid=record.get('pid')
    groups={pid:all_portfolios[pid]} if pid in all_portfolios else {}
    people=set()
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if groups:
        if 'portfolio_owners' in tables:
            people.update(k for pid,k in c.execute('SELECT pid,kid FROM portfolio_owners') if pid in groups)
        if 'portfolio_members' in tables:
            people.update(k for pid,k in c.execute("SELECT pid,kid FROM portfolio_members WHERE role!='Removed'") if pid in groups)
        if 'access_keys' in tables:
            people.update(k for k,ids in c.execute("SELECT id,portfolios FROM access_keys WHERE portfolios!='[]'")
                          if groups.keys() & set(json.loads(ids)))
    if moderator_id(record):people.add(moderator_id(record))
    people.discard('owner')
    g.supervised_scope=(groups,people)
    return g.supervised_scope


def participant(c,kid):
    return enabled() and kid in scope(c)[1]


def valid_moderator(c,kid):
    if not kid or kid=='owner':return False
    safety_tables(c)
    return (age_access(c,kid) and current_app.extensions['supervised_status'](c,kid)=='Active'
            and not current_app.extensions['supervised_restricted'](c,kid,'contact'))


def supervision(c,pid):
    if not enabled():return {}
    record=read_record(c)
    if record.get('pid')!=pid or not record.get('accepted') or pid not in scope(c)[0]:return {}
    if not valid_moderator(c,moderator_id(record)):return {}
    if (current_app.extensions['supervised_status'](c,record['maker'])!='Active'
            or current_app.extensions['supervised_restricted'](c,record['maker'],'publish')):return {}
    if not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,record['maker'])).fetchone():return {}
    return record


def summary(p):
    banner=p.get('banner') if isinstance(p.get('banner'),dict) else {}
    title=banner.get('title','')
    subtitle=banner.get('subtitle','')
    if not isinstance(title,str) or not title.strip() or not isinstance(subtitle,str):return None
    title=title.strip()
    subtitle=subtitle.strip()
    unsafe=re.compile(r'@|https?:|www\.|discord|[a-z0-9]\.[a-z]{2,}|(?:\d[\s()+-]*){7}',re.I)
    if any(unsafe.search(value) for value in (title,subtitle)):return None
    return dict(id=p['id'],kind='group',template='blank',
                banner={'title':title,'subtitle':subtitle},projects=[],customSections=[])


def stamp(p):
    return hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()


def network_access(c,pid,record):
    actor,identity=current_app.extensions['supervised_identity'](c)
    if not identity or current_app.extensions['supervised_status'](c,actor)!='Active':return False
    if actor in (record.get('maker'),moderator_id(record)):return True
    memberships=current_app.extensions['supervised_roles'](c,identity)
    return memberships.get(pid) in ('Admin','Member','Collaborator')


def reader_url(record):
    nonce=record.get('read_nonce')
    if not nonce or not record.get('read_version'):return ''
    payload=json.dumps([record['pid'],record['read_version'],nonce]).encode()
    token=hmac.new(current_app.secret_key.encode() if isinstance(current_app.secret_key,str) else current_app.secret_key,payload,'sha256').hexdigest()
    return public_origin()+'/sharing/read#'+token


def clear_approval(c,pid):
    if not enabled():return
    record=read_record(c)
    if record.get('pid')==pid:
        for key in ('approved','requested_public','public','read_request','read_version','read_nonce'):
            record.pop(key,None)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(record)))


def public_view(c,p,owner,network=False):
    if not enabled():return p
    if p['id'] in scope(c)[0]:
        record=supervision(c,p['id'])
        safe=summary(p)
        if (safe and request.endpoint=='supervised_read' and record.get('read_version')==stamp(safe)
                and record.get('read_nonce') and hmac.compare_digest(reader_url(record),getattr(g,'supervised_read_url',''))):
            return safe
        if safe and record.get('approved')==stamp(safe):
            if record.get('public')==stamp(safe) or (network and network_access(c,p['id'],record)):
                return safe
        return None
    if p.get('template')=='ftc-archive':return None
    return p


def forget(c,*,kid=None,pid=None):
    record=read_record(c)
    if record and ((kid and kid in (record.get('maker'),moderator_id(record))) or (pid and pid==record.get('pid'))):
        c.execute('DELETE FROM state WHERE name IN (?,?)',(KEY,LEGACY_KEY))


def register(app,db,actor_info,owner_recent,csrf,account_status,guardian_restriction,access_event,prepare,roles,visible_snapshot):
    app.extensions['supervised_identity']=actor_info
    app.extensions['supervised_roles']=roles
    app.extensions['supervised_status']=account_status
    app.extensions['supervised_restricted']=guardian_restriction

    @app.get('/ftc/read')
    @app.get('/sharing/read')
    def supervised_read():
        if not enabled():abort(404)
        token=request.headers.get('X-Share-Read')
        if token is None:
            return render_template('supervised_read.html',title='Group summary'),200,{'X-Robots-Tag':'noindex, nofollow'}
        if not re.fullmatch('[a-f0-9]{64}',token):abort(404)
        with closing(db()) as c,c:
            record=read_record(c)
            url=reader_url(record)
            if not url or not hmac.compare_digest(token,url.split('#')[1]):abort(404)
            g.supervised_read_url=url
            page=next((x for x in visible_snapshot(c,True)['portfolios'] if x['id']==record['pid']),None)
            if not page or page.get('adultOnly') or stamp(summary(page))!=record['read_version']:abort(404)
            safe=summary(page)
            return dict(title=safe['banner']['title'],summary=safe['banner']['subtitle'])

    @app.route('/ftc-pilot',methods=['GET','POST'])
    @app.route('/supervised-sharing',methods=['GET','POST'])
    def supervised_sharing():
        if not enabled():abort(404)
        with closing(db()) as c,c:
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
                if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            prepare(c)
            actor,_=actor_info(c)
            if not actor:abort(403)
            groups,people=scope(c)
            all_group_portfolios=all_groups(c)
            record=read_record(c)
            owner=actor=='owner'
            moderator=actor==moderator_id(record) and valid_moderator(c,actor)
            pid=record.get('pid')
            maker=actor==record.get('maker')
            if not owner and not moderator and actor not in people:abort(403)
            active=supervision(c,pid) if pid else {}
            live=next((p for p in (state_value(c,'public') or {}).get('portfolios',[]) if p['id']==pid),None)
            candidate=summary(live) if live and c.execute("SELECT 1 FROM portfolio_visibility WHERE pid=? AND mode='public'",(pid,)).fetchone() else None
            if candidate and not active:candidate=None
            if request.method=='POST':
                action=request.form.get('action')
                if request.form.get('confirm')!='yes':abort(400)
                if action=='nominate' and owner and owner_recent() and not record:
                    pid=request.form.get('pid')
                    adult=request.form.get('moderator','').strip()
                    maker=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
                    if not adult or pid not in all_group_portfolios or not maker or adult==maker[0] or not valid_moderator(c,adult):abort(403)
                    record=dict(pid=pid,maker=maker[0],moderator=adult,accepted=False)
                elif action=='stop' and ((owner and owner_recent()) or moderator):
                    record={}
                elif action=='accept' and moderator and pid in groups and not record.get('accepted'):
                    record['accepted']=time.time()
                elif action=='request-link' and maker and active and candidate:
                    if request.form.get('version')!=stamp(candidate) or request.form.get('risk')!='yes':abort(409)
                    record['read_request']=stamp(candidate)
                elif action=='approve-link' and moderator and active and candidate:
                    if (request.form.get('version')!=stamp(candidate) or record.get('read_request')!=stamp(candidate)
                            or request.form.get('risk')!='yes'):abort(409)
                    record['read_version']=stamp(candidate)
                    record['read_nonce']=secrets.token_urlsafe(32)
                    record.pop('read_request',None)
                elif action=='revoke-link' and record and (owner or maker or moderator):
                    for key in ('read_request','read_version','read_nonce'):record.pop(key,None)
                elif action=='request-public' and maker and active and candidate:
                    if request.form.get('version')!=stamp(candidate) or request.form.get('risk')!='yes':abort(409)
                    record['requested_public']=stamp(candidate)
                elif action=='network' and record and (owner or maker or moderator):
                    record.pop('requested_public',None)
                    record.pop('public',None)
                elif action=='approve-public' and moderator and active and candidate:
                    if (request.form.get('version')!=stamp(candidate) or record.get('requested_public')!=stamp(candidate)
                            or request.form.get('risk')!='yes'):abort(409)
                    record['approved']=record['public']=stamp(candidate)
                    record.pop('requested_public',None)
                elif action=='approve' and moderator and active and candidate:
                    if request.form.get('version')!=stamp(candidate):abort(409,'The summary changed. Review it again.')
                    record['approved']=stamp(candidate)
                    record.pop('public',None)
                elif action=='hide' and record and (moderator or owner or maker):
                    for key in ('approved','requested_public','public','read_request','read_version','read_nonce'):record.pop(key,None)
                elif action=='join' and moderator and active:
                    invite=request.form.get('invite')
                    if not c.execute("SELECT 1 FROM team_invites WHERE id=? AND pid=? AND status='pending' AND role='Member'",(invite,pid)).fetchone():abort(409)
                    record['joins']=(record.get('joins',[])+[invite])[-10:]
                else:abort(403)
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(record)))
                access_event(c,actor,'Supervised sharing '+action)
                return redirect('/supervised-sharing',303)
            messages=[]
            invitations=[]
            if moderator and active:
                messages=c.execute('SELECT author,body FROM team_chat WHERE pid=? AND created>=? ORDER BY id DESC LIMIT 100',(pid,record['accepted'])).fetchall()
                invitations=[(i,name,k) for i,name,k in c.execute("""SELECT t.id,k.display,k.id FROM team_invites t JOIN access_keys k ON t.target=k.id
                    WHERE t.pid=? AND t.expires>? AND t.status='pending' AND t.role='Member' AND k.display IS NOT NULL""",(pid,time.time()))
                    if i not in record.get('joins',[])]
            return render_template('supervised_sharing.html',title='Supervised sharing',token=csrf(),owner=owner,moderator=moderator,
                groups=all_group_portfolios if owner else {},group_title=all_group_portfolios.get(pid,{}).get('banner',{}).get('title','this group'),
                record=record,active=active,invites=invitations,
                maker=maker,read_link=reader_url(record) if maker or moderator else '',messages=messages,candidate=candidate,version=stamp(candidate)),200,{'Cache-Control':'private, no-store'}
