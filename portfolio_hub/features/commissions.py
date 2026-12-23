"""Commission enquiries and status changes."""
import hashlib
import json
import math
import re
import secrets
import time
from contextlib import closing
from datetime import datetime, timezone
from flask import abort, jsonify, request, session

from .jobs import action_available
from .dropped_portfolios import is_live

def commission_rows(c):
    c.execute('CREATE TABLE IF NOT EXISTS commission_requests (id TEXT PRIMARY KEY, created REAL, client TEXT, contact_key TEXT, payload TEXT)')
    return [json.loads(r[0]) for r in c.execute('SELECT payload FROM commission_requests ORDER BY created ASC,id ASC')]

def commission_scope(c,actor,*,workspace_tables,profile_owned):
    if not actor:return set()
    workspace_tables(c)
    row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
    return {p['id'] for p in profile_owned(c,actor,json.loads(row[0]) if row else {})}

def commission_allowed(r,actor,scope):
    return r.get('portfolio_id') in scope or (actor=='owner' and not r.get('portfolio_id'))

def commission_limit(comm):
    n=comm.get('pendingLimit',50)
    return max(0,min(50,n)) if type(n) is int else 50

def commission_sets(portfolio, editing=False):
    """Yield the main and independently configured commission modules."""
    hidden=portfolio.get('hiddenSections', [])
    if editing or ('commissions' not in hidden and portfolio.get('modules',{}).get('commissions')):
        yield 'commissions', 'Commissions', portfolio.get('commissions',{})
    for section in portfolio.get('customSections', []):
        if 'commissionSet' in section and (editing or not section.get('private',True) and section['id'] not in hidden):
            yield section['id'], section['title'], section['commissionSet']


def valid_commission_sets(portfolio):
    custom=portfolio.get('customSections', [])
    if not any('commissionSet' in section for section in custom):
        return True
    legacy=portfolio.get('commissions',{}).get('tiers',[])
    if not isinstance(legacy,list):
        return False
    tiers={tier.get('id') for tier in legacy
           if isinstance(tier,dict) and isinstance(tier.get('id'),str)}
    for section in custom:
        if 'commissionSet' not in section:
            continue
        data=section['commissionSet']
        fields={'currency','contactEmail','terms','status','tiers','addons','pendingLimit'}
        if (section.get('items')!=[] or any(key in section for key in ('creativeWork','saleListingId','engineering',
                'photoGallery','document','spreadsheet','format','revisionKind','ftcTeam'))
                or not isinstance(data,dict) or data.keys()!=fields or data['status'] not in ('open','waitlist','closed')
                or type(data['pendingLimit']) is not int or not 0<=data['pendingLimit']<=50):
            return False
        for key,bound in (('currency',12),('contactEmail',160),('terms',3000)):
            if not isinstance(data[key],str) or len(data[key])>bound:
                return False
        for key in ('tiers','addons'):
            if not isinstance(data[key],list) or len(data[key])>25:
                return False
            identifiers=tiers if key=='tiers' else set()
            expected={'id','name','price','description','turnaround'} if key=='tiers' else {'id','name','price'}
            for offer in data[key]:
                if not isinstance(offer,dict) or offer.keys()!=expected:
                    return False
                uid,price=offer['id'],offer['price']
                if (not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',uid) or uid in identifiers
                        or type(price) not in (int,float) or not 0<=price<=1_000_000 or not math.isfinite(price)):
                    return False
                if any(not isinstance(offer[field],str) or len(offer[field])>limit for field,limit in
                       (('name',120),('description',3000),('turnaround',120)) if field in offer):
                    return False
                identifiers.add(uid)
    return True


def request_module(row):
    return row.get('module','commissions')


def register_commission_routes(app, *, db, csrf, visible_snapshot, profile_actor, scope_for):
    @app.post('/api/requests')
    def submit_request():
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): return jsonify(error='Invalid security token'),403
        if not request.is_json or (request.content_length or 0)>16000: return jsonify(error='Invalid request'),400
        q=request.get_json(silent=True)
        if not isinstance(q,dict): return jsonify(error='Invalid request'),400
        def field(key,limit):
            v=q.get(key,''); return v.strip() if isinstance(v,str) and len(v)<=limit else ''
        name=field('name',80); contact=field('contact',160); message=field('message',2000); pid=field('portfolio',100); tier=field('tier',100)
        module=field('module',100) if 'module' in q else 'commissions'
        addons=q.get('addons',[])
        if not name or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',contact) or not message or not isinstance(addons,list) or len(addons)>30 or any(not isinstance(a,str) for a in addons): return jsonify(error='Enter a name, valid email and description'),400
        if q.get('consent') is not True: return jsonify(error='Consent required'),400
        now=time.time(); stamp=datetime.now(timezone.utc).isoformat()
        # Use a signed browser session and normalized email, plus a global ceiling.
        if 'request_client' not in session: session['request_client']=secrets.token_hex(16)
        client=session['request_client']; contact_key=hashlib.sha256(contact.lower().encode()).hexdigest()
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS commission_requests (id TEXT PRIMARY KEY, created REAL, client TEXT, contact_key TEXT, payload TEXT)')
            c.execute('CREATE TABLE IF NOT EXISTS request_limits (created REAL, client TEXT, contact_key TEXT)')
            c.execute('DELETE FROM request_limits WHERE created<?',(now-86400,))
            row=c.execute('SELECT MAX(created) FROM request_limits WHERE client=? OR contact_key=?',(client,contact_key)).fetchone()
            if row[0] is not None and now-row[0]<600: return jsonify(error='Please wait before sending another request',retry_after=max(1,int(601-(now-row[0])))),429
            if c.execute('SELECT COUNT(*) FROM request_limits').fetchone()[0]>=100 or c.execute('SELECT COUNT(*) FROM commission_requests').fetchone()[0]>=1000: return jsonify(error='Requests temporarily unavailable'),429
            public=visible_snapshot(c)
            pf=next((x for x in public.get('portfolios',[]) if x['id']==pid),None)
            if not pf or not action_available(pf,'commissions'):
                return jsonify(error='Requests unavailable'),404
            selected=next(((label, data) for key,label,data in commission_sets(pf) if key==module),None)
            if selected is None:
                return jsonify(error='Requests unavailable'),404
            label,comm=selected
            if comm.get('status') not in ('open','waitlist'): return jsonify(error='Requests are closed'),409
            if sum(r.get('portfolio_id')==pid and request_module(r)==module and r.get('status')!='closed' for r in commission_rows(c))>=commission_limit(comm):return jsonify(error='Waiting list is full'),409
            package=next((x for x in comm.get('tiers',[]) if x['id']==tier),None)
            if not package: return jsonify(error='Choose an available package'),400
            chosen=[x for x in comm.get('addons',[]) if x['id'] in addons]
            if len(chosen)!=len(set(addons)): return jsonify(error='Invalid add-ons'),400
            rid=secrets.token_hex(12); payload={'id':rid,'created_at':stamp,'portfolio_id':pid,'module':module,'module_title':label,'portfolio':pf.get('banner',{}).get('title','Portfolio'),'package':package.get('name',''),'addons':[x.get('name','') for x in chosen],'name':name,'contact':contact,'message':message,'status':'new'}
            c.execute('INSERT INTO commission_requests VALUES (?,?,?,?,?)',(rid,now,client,contact_key,json.dumps(payload)))
            c.execute('INSERT INTO request_limits VALUES (?,?,?)',(now,client,contact_key))
        return jsonify(ok=True,id=rid,retry_after=600)

    @app.get('/api/requests')
    def list_requests():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            scope=scope_for(c,actor)
            return jsonify(requests=[r for r in commission_rows(c) if commission_allowed(r,actor,scope)])

    @app.post('/api/requests/manage')
    def manage_request():
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True) or {}
        if not isinstance(q,dict):abort(400)
        rid=q.get('id');action=q.get('action')
        if not isinstance(rid,str) or action not in ('read','new','closed','delete'):abort(400)
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            actor,_=profile_actor(c)
            if not actor:abort(403)
            scope=scope_for(c,actor);rows=commission_rows(c)
            data=next((r for r in rows if r.get('id')==rid and commission_allowed(r,actor,scope)),None)
            if not data:abort(404)
            if action=='delete':c.execute('DELETE FROM commission_requests WHERE id=?',(rid,))
            else:
                if data.get('status')=='closed' and action!='closed':
                    pid=data.get('portfolio_id');row=c.execute("SELECT value FROM state WHERE name='public'").fetchone()
                    pf=next((p for p in (json.loads(row[0]) if row else {}).get('portfolios',[]) if p['id']==pid and is_live(p)),None)
                    module=request_module(data)
                    comm=next((config for key,_,config in commission_sets(pf) if key==module),None) if pf else None
                    if comm is None or sum(r.get('portfolio_id')==pid and request_module(r)==module and r.get('status')!='closed'
                                           for r in rows)>=commission_limit(comm):
                        return jsonify(error='Waiting list full or portfolio unavailable'),409
                data['status']=action;c.execute('UPDATE commission_requests SET payload=? WHERE id=?',(json.dumps(data),rid))
        return jsonify(ok=True)
