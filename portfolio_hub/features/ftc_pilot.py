"""Closed FIRST pilot. No public registration, new teams or new account grants."""
import hashlib
import hmac
import json
import re
import time
import secrets
from contextlib import closing
from flask import abort, current_app, g, has_app_context, redirect, render_template, request
from . import first_roles
from .age_safety import age_access, safety_tables
from .storage_capacity import state_value
from ..web.origin import public_origin

KEY='ftc-supervised-pilot-v1'


def enabled():
    return has_app_context() and current_app.config.get('FTC_PILOT',False)


def scope(c):
    if not enabled():return {},set()
    if hasattr(g,'pilot_scope'):return g.pilot_scope
    teams={p['id']:p for p in (state_value(c,'draft') or {}).get('portfolios',[])
           if p.get('template')=='ftc-team'}
    people=set()
    tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if teams:
        if 'portfolio_owners' in tables:
            people.update(k for pid,k in c.execute('SELECT pid,kid FROM portfolio_owners') if pid in teams)
        if 'portfolio_members' in tables:
            people.update(k for pid,k in c.execute("SELECT pid,kid FROM portfolio_members WHERE role!='Removed'") if pid in teams)
        if 'access_keys' in tables:
            people.update(k for k,ids in c.execute("SELECT id,portfolios FROM access_keys WHERE portfolios!='[]'")
                          if teams.keys() & set(json.loads(ids)))
    record=state_value(c,KEY,{})
    if record.get('coach'):people.add(record['coach'])
    people.discard('owner')
    g.pilot_scope=(teams,people)
    return g.pilot_scope


def participant(c,kid):
    return enabled() and kid in scope(c)[1]


def valid_coach(c,kid):
    if not kid or kid=='owner':return False
    safety_tables(c)
    return (age_access(c,kid) and current_app.extensions['pilot_status'](c,kid)=='Active'
            and not current_app.extensions['pilot_restricted'](c,kid,'contact'))


def supervision(c,pid):
    if not enabled():return {}
    record=state_value(c,KEY,{})
    if record.get('pid')!=pid or not record.get('accepted') or pid not in scope(c)[0]:return {}
    if not valid_coach(c,record.get('coach')):return {}
    if (current_app.extensions['pilot_status'](c,record['maker'])!='Active'
            or current_app.extensions['pilot_restricted'](c,record['maker'],'publish')):return {}
    if not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,record['maker'])).fetchone():return {}
    return record


def summary(p):
    # Only these fields can leave the supervised workspace. A change requires another review.
    team=next((s['ftcTeam'] for s in p.get('customSections',[]) if s.get('ftcTeam') and not s.get('private')),None)
    if not team:return None
    data={k:team.get(k,'') for k in ('number','season','summary')}
    title=p.get('banner',{}).get('title','')
    if not title or not data['number'] or any(re.search(r'@|https?:|www\.|discord|[a-z0-9]\.[a-z]{2,}|(?:\d[\s()+-]*){7}',s,re.I)
                                               for s in (title,data['season'],data['summary'])):return None
    return dict(id=p['id'],kind='group',template='ftc-team',banner={'title':title},projects=[],
                customSections=[dict(id='custom_pilot',title='Team summary',items=[],private=False,ftcTeam={**data,'pdf':''})])


def stamp(p):
    return hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()


def network_access(c,pid,record):
    # Only for authenticated workspace and individual page requests, never shared caches.
    actor,identity=current_app.extensions['ftc_identity'](c)
    if not identity or current_app.extensions['pilot_status'](c,actor)!='Active':return False
    if actor==record['coach']:return True
    grant=record.get('viewers',{}).get(actor,{})
    if grant.get('role') in ('scout','sponsor') and grant.get('expires',0)>time.time() and valid_coach(c,actor):
        return True
    memberships=current_app.extensions['ftc_roles'](c,identity)
    if memberships.get(pid) in ('Admin','Member','Collaborator'):return True
    return any(code=='FTC' and memberships.get(team) in ('Member','Admin','Collaborator')
               and current_app.extensions['pilot_status'](c,maker)=='Active'
               for team,(maker,code,_) in first_roles.approvals(c).items())


def reader_url(record):
    nonce=record.get('read_nonce')
    if not nonce or not record.get('read_version'):return ''
    payload=json.dumps([record['pid'],record['read_version'],nonce]).encode()
    token=hmac.new(current_app.secret_key.encode() if isinstance(current_app.secret_key,str) else current_app.secret_key,payload,'sha256').hexdigest()
    return public_origin()+'/ftc/read#'+token


def clear_approval(c,pid):
    if not enabled():return
    record=state_value(c,KEY,{})
    if record.get('pid')==pid:
        for key in ('approved','requested_public','public','read_request','read_version','read_nonce'):
            record.pop(key,None)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(record)))


def public_view(c,p,owner,network=False):
    if not enabled():return p
    if p.get('template')=='ftc-team' or p['id'] in scope(c)[0]:
        record=supervision(c,p['id'])
        safe=summary(p)
        if (safe and request.endpoint=='ftc_read' and record.get('read_version')==stamp(safe)
                and record.get('read_nonce') and hmac.compare_digest(reader_url(record),getattr(g,'ftc_read_url',''))):
            return safe
        if safe and record.get('approved')==stamp(safe):
            if record.get('public')==stamp(safe) or (network and network_access(c,p['id'],record)):
                return safe
        return None
    if p.get('template')=='ftc-archive':return None
    return p


def forget(c,*,kid=None,pid=None):
    record=state_value(c,KEY,{})
    if kid and kid in record.get('viewers',{}):
        record['viewers'].pop(kid)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(record)))
    if record and ((kid and kid in (record.get('maker'),record.get('coach'))) or (pid and pid==record.get('pid'))):
        c.execute('DELETE FROM state WHERE name=?',(KEY,))


def register(app,db,actor_info,owner_recent,csrf,account_status,guardian_restriction,access_event,prepare,roles,visible_snapshot):
    app.extensions['ftc_identity']=actor_info
    app.extensions['ftc_roles']=roles
    app.extensions['pilot_status']=account_status
    app.extensions['pilot_restricted']=guardian_restriction

    @app.get('/ftc/read')
    def ftc_read():
        if not enabled():abort(404)
        token=request.headers.get('X-FTC-Read')
        if token is None:
            return render_template('ftc_read.html',title='FTC team summary'),200,{'X-Robots-Tag':'noindex, nofollow'}
        if not re.fullmatch('[a-f0-9]{64}',token):abort(404)
        with closing(db()) as c,c:
            record=state_value(c,KEY,{})
            url=reader_url(record)
            if not url or not hmac.compare_digest(token,url.split('#')[1]):abort(404)
            g.ftc_read_url=url
            page=next((x for x in visible_snapshot(c,True)['portfolios'] if x['id']==record['pid']),None)
            if not page or page.get('adultOnly') or stamp(summary(page))!=record['read_version']:abort(404)
            safe=summary(page)
            return dict(title=safe['banner']['title'],**{k:safe['customSections'][0]['ftcTeam'][k] for k in ('number','season','summary')})

    @app.route('/ftc-pilot',methods=['GET','POST'])
    def ftc_pilot():
        if not enabled():abort(404)
        with closing(db()) as c,c:
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
                if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            prepare(c)
            actor,_=actor_info(c)
            if not actor:abort(403)
            teams,people=scope(c)
            record=state_value(c,KEY,{})
            owner=actor=='owner'
            coach=actor==record.get('coach') and valid_coach(c,actor)
            pid=record.get('pid')
            maker=actor==record.get('maker')
            if not owner and not coach and actor not in people:abort(403)
            active=supervision(c,pid) if pid else {}
            live=next((p for p in (state_value(c,'public') or {}).get('portfolios',[]) if p['id']==pid),None)
            candidate=summary(live) if live and c.execute("SELECT 1 FROM portfolio_visibility WHERE pid=? AND mode='public'",(pid,)).fetchone() else None
            if candidate and not active:candidate=None
            viewers=record.get('viewers',{})
            viewers={k:v for k,v in viewers.items() if v['expires']>time.time()}
            if request.method=='POST':
                action=request.form.get('action')
                if request.form.get('confirm')!='yes':abort(400)
                if action=='nominate' and owner and owner_recent() and not record:
                    pid=request.form.get('pid')
                    adult=request.form.get('coach','').strip()
                    maker=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
                    if not adult or pid not in teams or not maker or adult==maker[0] or not valid_coach(c,adult):abort(403)
                    record=dict(pid=pid,maker=maker[0],coach=adult,accepted=False)
                elif action=='stop' and ((owner and owner_recent()) or coach):
                    record={}
                elif action=='accept' and coach and pid in teams and not record.get('accepted'):
                    record['accepted']=time.time()
                elif action=='grant' and owner and owner_recent() and active:
                    target=request.form.get('target','').strip()
                    role=request.form.get('role')
                    if (role not in ('scout','sponsor') or not target or target in people or
                            not valid_coach(c,target) or len(viewers)>=100):abort(403)
                    viewers[target]=dict(role=role,expires=time.time()+30*86400)
                    record['viewers']=viewers
                elif action=='revoke' and owner and owner_recent() and record:
                    viewers.pop(request.form.get('target'),None)
                    record['viewers']=viewers
                elif action=='request-link' and maker and active and candidate:
                    if request.form.get('version')!=stamp(candidate) or request.form.get('risk')!='yes':abort(409)
                    record['read_request']=stamp(candidate)
                elif action=='approve-link' and coach and active and candidate:
                    if (request.form.get('version')!=stamp(candidate) or record.get('read_request')!=stamp(candidate)
                            or request.form.get('risk')!='yes'):abort(409)
                    record['read_version']=stamp(candidate)
                    record['read_nonce']=secrets.token_urlsafe(32)
                    record.pop('read_request',None)
                elif action=='revoke-link' and record and (owner or maker or coach):
                    for key in ('read_request','read_version','read_nonce'):record.pop(key,None)
                elif action=='request-public' and maker and active and candidate:
                    if request.form.get('version')!=stamp(candidate) or request.form.get('risk')!='yes':abort(409)
                    record['requested_public']=stamp(candidate)
                elif action=='network' and record and (owner or maker or coach):
                    record.pop('requested_public',None)
                    record.pop('public',None)
                elif action=='approve-public' and coach and active and candidate:
                    if (request.form.get('version')!=stamp(candidate) or record.get('requested_public')!=stamp(candidate)
                            or request.form.get('risk')!='yes'):abort(409)
                    record['approved']=record['public']=stamp(candidate)
                    record.pop('requested_public',None)
                elif action=='approve' and coach and active and candidate:
                    if request.form.get('version')!=stamp(candidate):abort(409,'The summary changed. Review it again.')
                    record['approved']=stamp(candidate)
                    record.pop('public',None)
                elif action=='hide' and record and (coach or owner or maker):
                    for key in ('approved','requested_public','public','read_request','read_version','read_nonce'):record.pop(key,None)
                elif action=='join' and coach and active:
                    invite=request.form.get('invite')
                    if not c.execute("SELECT 1 FROM team_invites WHERE id=? AND pid=? AND status='pending' AND role='Member'",(invite,pid)).fetchone():abort(409)
                    record['joins']=(record.get('joins',[])+[invite])[-10:]
                else:abort(403)
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(KEY,json.dumps(record)))
                access_event(c,actor,'FTC pilot '+action)
                return redirect('/ftc-pilot',303)
            messages=[]
            invitations=[]
            if coach and active:
                messages=c.execute('SELECT author,body FROM team_chat WHERE pid=? AND created>=? ORDER BY id DESC LIMIT 100',(pid,record['accepted'])).fetchall()
                invitations=[(i,name,k) for i,name,k in c.execute("""SELECT t.id,k.display,k.id FROM team_invites t JOIN access_keys k ON t.target=k.id
                    WHERE t.pid=? AND t.expires>? AND t.status='pending' AND t.role='Member' AND k.display IS NOT NULL""",(pid,time.time()))
                    if i not in record.get('joins',[])]
            return render_template('ftc_pilot.html',title='FTC pilot',token=csrf(),owner=owner,coach=coach,
                teams=teams if owner else {},team_title=teams.get(pid,{}).get('banner',{}).get('title','this team'),
                record=record,active=active,invites=invitations,
                maker=maker,read_link=reader_url(record) if maker or coach else '',viewers=viewers if owner else {},messages=messages,candidate=candidate,version=stamp(candidate)),200,{'Cache-Control':'private, no-store'}
