"""FIRST team identity, captain designation and moderated award records."""
import hashlib
import json
from urllib.parse import urlsplit
import re
import secrets
from contextlib import closing

from cryptography.fernet import InvalidToken
from flask import abort, jsonify, redirect, render_template, request

from .creator_applications import valid_media_link
from . import outreach, first_roles, storage_capacity, ftc_pilot


PROGRAMS=first_roles.PROGRAMS
FIELDS={
    'FTC':{'strategy','design','controls','testing','outreach','sustainability','safety'},
    'FRC':{'strategy','systems','controls','testing','impact','sustainability','safety'},
    'FLL':{'edition','project','research','design','missions','testing','values'},
}


def program(portfolio):
    # Existing standalone FTC modules predate the team templates.
    return PROGRAMS.get(portfolio.get('template'),'FTC')


def claim(portfolio,number):
    code=program(portfolio)
    return number if code=='FTC' else code+':'+number


def same_team(before,after):
    if before.get('template') not in PROGRAMS:
        return after.get('template') not in PROGRAMS
    return (before.get('template')==after.get('template') and
            (profile(before) or {}).get('number')==(profile(after) or {}).get('number'))


def profile(portfolio):
    return next((section['ftcTeam'] for section in portfolio.get('customSections',[]) if 'ftcTeam' in section),None)


def valid_profile(value,code='FTC'):
    required={'number','season','summary','pdf'}
    if not isinstance(value,dict) or not required<=value.keys() or value.keys()-required-{'participations','history','matches','allowDownload','notes','linkTeam'}:
        return False
    notes=value.get('notes',{})
    if not isinstance(notes,dict) or notes.keys()-FIELDS[code] or any(
            not isinstance(text,str) or len(text)>2000 for text in notes.values()):
        return False
    if any(not isinstance(value[k],str) for k in required):
        return False
    return (not value['number'] or bool(re.fullmatch(r'[1-9][0-9]{0,5}',value['number']))) \
        and len(value['season'])<=60 and len(value['summary'])<=2000 \
        and (not value['pdf'] or bool(re.fullmatch(r'/media/pdf/[a-f0-9]{40}\.pdf',value['pdf']))) \
        and type(value.get('participations',0)) is int and 0<=value.get('participations',0)<=10000 \
        and all(isinstance(value.get(key,''),str) and len(value.get(key,''))<=3000 for key in ('history','matches')) \
        and type(value.get('allowDownload',False)) is bool and type(value.get('linkTeam',False)) is bool


def unique_claims(portfolios):
    owners={}
    for portfolio in portfolios:
        numbers={section['ftcTeam']['number'] for section in portfolio.get('customSections',[])
                 if isinstance(section.get('ftcTeam'),dict) and section['ftcTeam'].get('number')}
        if len(numbers)>1 and portfolio.get('template') in PROGRAMS:
            return False
        # FTC reservations come only from reviewed team makers. Standalone modules are references.
        if portfolio.get('template') not in ('frc-team','fll-team'):continue
        for number in numbers:
            owner=owners.setdefault(claim(portfolio,number),portfolio['id'])
            if owner!=portfolio['id']:
                return False
    return True


def registered_numbers(c):
    return {number:pid for pid,(_,code,number) in first_roles.approvals(c).items() if code=='FTC'}


def team_error(c,actor,portfolio,draft):
    if portfolio.get('template')!='ftc-team':
        return None
    number=(profile(portfolio) or {}).get('number')
    if registered_numbers(c).get(number) not in (None,portfolio['id']):
        return jsonify(reason='team_number_taken',error='This FTC number is already verified. Contact us if this looks wrong.'),409
    owned={pid for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(actor,))}
    if any(p['id']!=portfolio['id'] and p['id'] in owned and p.get('template')=='ftc-team'
           for p in draft.get('portfolios',[])):
        return jsonify(error='You already have an FTC team. Use FTC season archive for past seasons.'),409


def public_connections(c,portfolios):
    # Rebuild from current roles on each public read. Never trust a saved badge.
    for p in portfolios:
        p.pop('ftcLinks',None)
        p.pop('ftcVerified',None)
    if not any(profile(p) for p in portfolios):return
    approved=first_roles.approvals(c)
    owners=dict(c.execute("SELECT pid,kid FROM portfolio_owners"))
    teams={}
    for p in portfolios:
        pid=p['id']
        if pid not in approved or p.get('template')!='ftc-team':continue
        maker,code,number=approved[pid]
        if code=='FTC' and number==(profile(p) or {}).get('number'):
            p['ftcVerified']=True
            teams[number]=(pid,{maker})
    if not teams:return
    by_id={pid:members for pid,members in teams.values()}
    for pid,kid in c.execute("SELECT pid,kid FROM portfolio_members WHERE role IN ('Admin','Member','Collaborator')"):
        if pid in by_id:by_id[pid].add(kid)
    for p in portfolios:
        if p.get('template') in PROGRAMS:continue
        for section in p.get('customSections',[]):
            data=section.get('ftcTeam',{})
            number=data.get('number')
            if number not in teams or not (p.get('template')=='ftc-archive' or data.get('linkTeam') is True):continue
            pid,members=teams[number]
            if owners.get(p['id']) in members:
                p.setdefault('ftcLinks',{})[number]=pid


def contact_box(key):
    return outreach.cipher(outreach.digest(key,'ftc-review-contact-v1'))


def seal_contact(key,request_id,payload):
    email=payload.get('email')
    discord=payload.get('discord','')
    if (not isinstance(email,str) or len(email)>254 or not re.fullmatch(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}',email)
            or not isinstance(discord,str) or (discord and not re.fullmatch(r'[a-zA-Z0-9_.]{2,32}',discord))):
        abort(400,'Enter a team email and, optionally, a Discord username without @.')
    token=contact_box(key).encrypt(json.dumps([request_id,email,discord]).encode()).decode()
    return payload['evidence']+'\n'+token


def tables(connection):
    connection.execute('CREATE TABLE IF NOT EXISTS ftc_captains (pid TEXT PRIMARY KEY, kid TEXT NOT NULL)')
    connection.execute("""CREATE TABLE IF NOT EXISTS ftc_awards (
        id TEXT PRIMARY KEY, pid TEXT NOT NULL, number TEXT NOT NULL, name TEXT NOT NULL,
        amount INTEGER NOT NULL, evidence TEXT NOT NULL, status TEXT NOT NULL
    )""")
    connection.execute('CREATE INDEX IF NOT EXISTS ftc_awards_portfolio ON ftc_awards(pid,status)')


def contact_key(number,owner):
    # Disjoint from awards and invalidated by an ownership change.
    return 'contact:'+number+':'+hashlib.sha256(owner.encode()).hexdigest()


def contact_url(link):
    return (isinstance(link,str) and bool(link) and valid_media_link(link)
            and not urlsplit(link).query and not urlsplit(link).fragment
            and bool(re.fullmatch(r'[A-Za-z0-9.-]+',urlsplit(link).hostname)))


def network(c,actor,roles,public,restricted):
    if not roles and actor!="owner":return [],{}
    draft=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
    teams={p['id']:profile(p)['number'] for p in (json.loads(draft[0]).get('portfolios',[]) if draft else [])
           if p.get('template')=='ftc-team' and p.get('kind')=='group' and profile(p)}
    if not teams:return [],{}
    owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
    mine={pid for pid in teams if owners.get(pid)==actor or roles.get(pid) in ('Admin','Member','Collaborator')}
    tags=sorted(teams[p] for p in mine)
    if not mine or restricted():return tags,{}
    tables(c)
    public_numbers={p['id']:profile(p)['number'] for p in public if p.get('template')=='ftc-team' and profile(p)}
    contacts={pid:link for pid,key,link in c.execute(
        "SELECT pid,number,evidence FROM ftc_awards WHERE status='approved' AND number LIKE 'contact:%'")
        if pid in teams and pid in owners and key==contact_key(teams[pid],owners[pid]) and contact_url(link)}
    if not mine.intersection(contacts):return tags,{}
    return tags,{pid:url for pid,url in contacts.items() if pid not in mine and public_numbers.get(pid)==teams[pid]}


def public_awards(connection,portfolios):
    numbers={portfolio['id']:claim(portfolio,info['number']) for portfolio in portfolios if (info:=profile(portfolio)) and info['number']}
    for portfolio in portfolios:
        portfolio.pop('ftcAwardSummary',None)
    if not numbers:
        return
    tables(connection)
    awards={}
    for pid,number,name,count in connection.execute("SELECT pid,number,name,amount FROM ftc_awards WHERE status='approved'"):
        if numbers.get(pid)==number:
            awards.setdefault(pid,[]).append({'name':name,'count':count})
    for portfolio in portfolios:
        if portfolio['id'] in awards:
            portfolio['ftcAwardSummary']=awards[portfolio['id']]


def register(app,db,profile_actor,portfolio_roles,actor_info,csrf,access_event,account_status,readonly,allow_offers,chat_tables):
    @app.get('/api/ftc-number')
    def number_status():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            number=request.args.get('number','')
            if not re.fullmatch(r'[1-9][0-9]{0,5}',number):abort(400)
            return jsonify(taken=number in registered_numbers(c)),200,{'Cache-Control':'private, no-store'}

    @app.route('/api/ftc-team',methods=['GET','POST'])
    def ftc_management_api():
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            actor,identity=profile_actor(connection)
            if not actor:
                abort(403)
            payload=request.get_json(silent=True) or {} if request.method=='POST' else request.args
            if request.method=='POST':
                if not secrets.compare_digest(request.headers.get('X-CSRF-Token','').encode(),csrf().encode()):
                    abort(403)
                if not isinstance(payload,dict) or readonly(connection,actor):abort(403)
            pid=payload.get('portfolio')
            draft=connection.execute("SELECT value FROM state WHERE name='draft'").fetchone()
            portfolio=next((p for p in (json.loads(draft[0]).get('portfolios',[]) if draft else []) if p['id']==pid),None)
            if not portfolio or portfolio.get('template') not in PROGRAMS:
                abort(404)
            if actor!='owner' and (not identity or portfolio_roles(connection,identity).get(pid)!='Admin'):
                abort(403)
            info=profile(portfolio)
            number_key=claim(portfolio,info['number'])
            owner=connection.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            can_appoint=actor=='owner' or owner==(actor,)
            tables(connection)
            admins=[dict(id=k,name=name or 'Team member') for k,name in connection.execute("""SELECT k.id,COALESCE(k.display,k.label)
                    FROM access_keys k LEFT JOIN portfolio_members m ON m.kid=k.id AND m.pid=?
                    WHERE (m.role='Admin' OR k.id=?) AND k.status='active' ORDER BY k.id""",(pid,owner[0] if owner else 'owner'))
                    if account_status(connection,k)=='Active' and not readonly(connection,k)]
            if owner==('owner',):
                admins.insert(0,{'id':'owner','name':'Owner'})
            contact=contact_key(info['number'],owner[0]) if owner and program(portfolio)=='FTC' else None
            maker=first_roles.maker_key(program(portfolio),info['number'],owner[0]) if owner else None
            original=bool(owner and owner[0]==actor and actor!='owner' and not connection.execute(
                'SELECT 1 FROM state WHERE name=?',('first-transferred:'+pid,)).fetchone())
            if request.method=='GET':
                maker_row=connection.execute("SELECT status FROM ftc_awards WHERE pid=? AND number=? AND status IN ('approved','pending')",(pid,maker)).fetchone()
                state=connection.execute("SELECT status FROM ftc_awards WHERE pid=? AND number=? AND status IN ('approved','pending')",(pid,contact)).fetchone()
                captain=connection.execute('SELECT kid FROM ftc_captains WHERE pid=?',(pid,)).fetchone()
                pending=[dict(name=name,count=count,status=status) for name,count,status in connection.execute(
                    "SELECT name,amount,status FROM ftc_awards WHERE pid=? AND number=? AND status!='superseded' ORDER BY name",
                    (pid,number_key))]
                return jsonify(original=original,maker_status=maker_row[0] if maker_row else '',program=program(portfolio),captain=captain[0] if captain and any(x['id']==captain[0] for x in admins) else '',
                               offers=pid in outreach.enabled(connection,app.secret_key),offer_allowed=bool(contact and actor==owner[0] and allow_offers(connection,actor)),
                               admins=admins, can_appoint=can_appoint,awards=pending,contact_state=state[0] if state else '',contact_owner=bool(contact and owner[0]==actor and not ftc_pilot.enabled()))
            action=payload.get('action')
            if ftc_pilot.enabled() and action in ('offers','contact'):abort(403)
            if action=='maker':
                if not original or not info['number'] or account_status(connection,actor)!='Active':abort(403)
                evidence=payload.get('evidence')
                if not contact_url(evidence):return jsonify(error='Use an official HTTPS team page without extra parameters.'),400
                if connection.execute("SELECT 1 FROM ftc_awards WHERE pid=? AND number=? AND status IN ('approved','pending')",(pid,maker)).fetchone():abort(409)
                review_id=secrets.token_urlsafe(18)
                if program(portfolio)=='FTC':
                    if registered_numbers(connection).get(info['number']) not in (None,pid):
                        return jsonify(error='This number has been verified for another team. Contact support for a review.'),409
                    evidence=seal_contact(app.secret_key,review_id,payload)
                connection.execute("DELETE FROM ftc_awards WHERE pid=? AND number=? AND status='declined'",(pid,maker))
                connection.execute('INSERT INTO ftc_awards VALUES (?,?,?,?,?,?,?)',
                    (review_id,pid,maker,'Team maker',1,evidence,'pending'))
            elif action=='offers':
                active=payload.get('enabled')
                if not contact or owner[0]!=actor or type(active)!=bool or (active and not allow_offers(connection,actor)):abort(403)
                chat_tables(connection)
                outreach.toggle(connection,app.secret_key,pid,actor,active)
            elif action in ('contact','withdraw_contact'):
                if not contact or owner[0]!=actor:abort(403)
                if action=='withdraw_contact':
                    connection.execute("DELETE FROM ftc_awards WHERE pid=? AND number LIKE 'contact:%'",(pid,))
                else:
                    link=payload.get('evidence')
                    if not contact_url(link):
                        return jsonify(error='Use an HTTPS team contact page without query parameters.'),400
                    if connection.execute("SELECT 1 FROM ftc_awards WHERE pid=? AND number=? AND status IN ('approved','pending')",(pid,contact)).fetchone():
                        abort(409)
                    connection.execute("DELETE FROM ftc_awards WHERE pid=? AND number LIKE 'contact:%'",(pid,))
                    connection.execute('INSERT INTO ftc_awards VALUES (?,?,?,?,?,?,?)',
                        (secrets.token_urlsafe(18),pid,contact,'FTC contact',1,link,'pending'))
            elif action=='captain':
                if not can_appoint:
                    abort(403)
                target=payload.get('captain')
                if target=='':
                    connection.execute('DELETE FROM ftc_captains WHERE pid=?',(pid,))
                elif isinstance(target,str) and target in {x['id'] for x in admins}:
                    connection.execute('INSERT OR REPLACE INTO ftc_captains VALUES (?,?)',(pid,target))
                else:
                    abort(400,'Choose an active team administrator.')
            elif action=='award':
                name,count,evidence=(payload.get(key) for key in ('name','count','evidence'))
                if (not info['number'] or not isinstance(name,str) or not 1<=len(name.strip())<=120
                        or type(count) is not int or not 1<=count<=250 or not isinstance(evidence,str)
                        or not evidence or not valid_media_link(evidence)):
                    return jsonify(error='Enter an award, its total count and an HTTPS results link.'),400
                if connection.execute("SELECT COUNT(*) FROM ftc_awards WHERE pid=? AND status='pending'",(pid,)).fetchone()[0]>=20:
                    abort(429)
                if connection.execute("SELECT 1 FROM ftc_awards WHERE pid=? AND number=? AND lower(name)=lower(?) AND status='pending'",
                                      (pid,number_key,name.strip())).fetchone():
                    return jsonify(error='This award already has a request awaiting review.'),409
                connection.execute('INSERT INTO ftc_awards VALUES (?,?,?,?,?,?,?)',
                                   (secrets.token_urlsafe(18),pid,number_key,name.strip(),count,evidence,'pending'))
            else:
                abort(400)
            access_event(connection,actor,program(portfolio)+' team '+action+' '+pid)
            return jsonify(ok=True)

    @app.route('/management/ftc-awards',methods=['GET','POST'])
    def ftc_award_reviews():
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(connection)
            if 'inbox' not in permissions:
                abort(403)
            tables(connection)
            if request.method=='POST':
                if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                id=request.form.get('id')
                action=request.form.get('action')
                if action=='review-contact':
                    row=connection.execute("SELECT evidence FROM ftc_awards WHERE id=? AND number LIKE 'maker:FTC:%' AND status='pending'",(id,)).fetchone()
                    if not row:abort(404)
                    try:
                        bound,email,discord=json.loads(contact_box(app.secret_key).decrypt(row[0].partition('\n')[2].encode()))
                    except (InvalidToken,ValueError):abort(409)
                    if bound!=id:abort(409)
                    access_event(connection,actor,'FTC verification contact viewed')
                    return render_template('ftc_award_reviews.html',title='Private team contact',private_contact=(email,discord)),200,{'Cache-Control':'private, no-store'}
                if action not in ('approved','declined'):
                    abort(400)
                row=connection.execute("SELECT pid,number,name FROM ftc_awards WHERE id=? AND status='pending'",(id,)).fetchone()
                if not row:
                    abort(409)
                maker=row[1].startswith('maker:')
                if maker and action=='approved':
                    if request.form.get('confirmed')!='1':abort(400)
                    owner=connection.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(row[0],)).fetchone()
                    draft=storage_capacity.state_value(connection,'draft',{})
                    team=next((p for p in draft.get('portfolios',[]) if p['id']==row[0] and p.get('template') in PROGRAMS),None)
                    if (not owner or not team or actor==owner[0] or account_status(connection,owner[0])!='Active'
                            or row[1]!=first_roles.maker_key(program(team),profile(team)['number'],owner[0])
                            or connection.execute('SELECT 1 FROM state WHERE name=?',('first-transferred:'+row[0],)).fetchone()):abort(409)
                    if program(team)=='FTC':
                        conflict=team_error(connection,owner[0],team,draft)
                        if conflict:return conflict
                    before=storage_capacity.summary(connection)
                if row[1].startswith('contact:') and action=='approved':
                    if request.form.get('confirmed')!='1':abort(400)
                    owner=connection.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(row[0],)).fetchone()
                    if not owner or row[1]!=contact_key(row[1].split(':')[1],owner[0]):abort(409)
                if action=='approved':
                    connection.execute("UPDATE ftc_awards SET status='superseded' WHERE pid=? AND number=? AND lower(name)=lower(?) AND status='approved'",row)
                connection.execute('UPDATE ftc_awards SET status=? WHERE id=?',(action,id))
                if maker:
                    if action=='approved':storage_capacity.check(connection,before)
                    connection.execute("UPDATE ftc_awards SET evidence='' WHERE id=?",(id,))
                access_event(connection,actor,('FIRST team verification ' if maker else 'FIRST award ')+action+' '+row[0])
                return redirect(request.path,303)
            rows=connection.execute("SELECT id,pid,number,name,amount,evidence FROM ftc_awards WHERE status='pending' ORDER BY number,name LIMIT 100").fetchall()
            return render_template('ftc_award_reviews.html',title='FIRST award reviews',rows=rows,token=csrf())
