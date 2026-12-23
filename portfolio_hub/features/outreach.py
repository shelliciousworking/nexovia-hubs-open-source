"""Private report rooms and opt-in FTC sponsor notices. No portfolio permissions."""
from contextlib import closing
import base64
import hashlib
import hmac
import json
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken
from flask import abort, render_template, request, session

from portfolio_hub import passkeys
from . import owner_guard, public_language


def digest(key, value):
    return hmac.new(key.encode(), ('outreach-v1:'+value).encode(), hashlib.sha256).hexdigest()


def cipher(key):
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(digest(key,'notice-key'))))


def setting(key,pid,owner):
    return 'ftc-offers:'+digest(key,json.dumps([pid,owner]))


def enabled(c,key):
    switches=dict(c.execute("SELECT name,value FROM state WHERE name LIKE 'ftc-offers:%'"))
    if not switches:return {}
    return {pid:(owner,json.loads(switches[name])['room']) for pid,owner in c.execute('SELECT pid,kid FROM portfolio_owners')
            if (name:=setting(key,pid,owner)) in switches}


def toggle(c,key,pid,owner,active):
    name=setting(key,pid,owner)
    room=passkeys.read(c,name).get('room')
    if active and not room:
        passkeys.save(c,name,{'room':'offer:'+secrets.token_hex(18)})
    if not active and room:
        c.execute('DELETE FROM state WHERE name=?',(name,))
        clear_room(c,room)


def clear_room(c,room):
    c.execute('DELETE FROM staff_chat WHERE pid=?',(room,))
    c.execute('DELETE FROM staff_chat_reads WHERE pid=?',(room,))


def case_rooms(c,key,actor,staff):
    # Rebuild from open reports, never from client-provided account IDs.
    rooms={}
    def add(kind,ref,a,b):
        for side,person in (('Reporter',a),('Respondent',b)):
            if not person or person in ('guest','anonymous','Publication protection'):continue
            if actor is not None and actor!=person and (not staff or actor in (a,b)):continue
            code=digest(key,json.dumps([kind,ref,side,person]))
            title='Moderation · '+kind+' '+code[:6].upper()
            if staff and actor!=person:
                title+=' · '+side+' · '+(digest(key,str(ref))[:6] if kind=='Account' else '#'+str(ref))
            rooms['review:'+code]=(title,person,kind,side,digest(key,str(ref))[:6] if kind=='Account' else str(ref))
    def rows(sql):
        if staff:return c.execute(sql)
        return c.execute('SELECT * FROM ('+sql+') AS cases WHERE a=? OR b=?',(actor,actor))
    for ref,a,b in rows('SELECT id,reporter AS a,sender AS b FROM message_reports WHERE resolved=0'):
        add('Chat',ref,a,b)
    for ref,a,b in rows('SELECT at,reporter AS a,target AS b FROM account_reports'):
        add('Account',ref,a,b)
    for ref,a,b in rows('SELECT m.id,m.reporter AS a,o.kid AS b FROM moderation_cases m JOIN portfolio_owners o ON o.pid=m.portfolio WHERE m.resolved=0'):
        add('Portfolio',ref,a,b)
    return rooms


def rooms(c,key,actor,staff,roles,restricted):
    result=case_rooms(c,key,actor,staff)
    offers=enabled(c,key)
    if offers and not restricted():
        for team in passkeys.read(c,'draft').get('portfolios',[]):
            pid=team['id']
            if team.get('template')!='ftc-team' or pid not in offers:continue
            owner,room=offers[pid]
            if actor==owner or roles.get(pid)=='Admin':
                result[room]=('Sponsors · '+team.get('banner',{}).get('title','FTC team'),None)
    return result


def cleanup(c,key):
    now=time.time()
    c.execute("DELETE FROM staff_chat WHERE (pid LIKE 'offer:%' OR pid LIKE 'review:%') AND created<?",(now-30*86400,))
    if c.execute("SELECT 1 FROM state WHERE name LIKE 'ftc-offers:%' LIMIT 1").fetchone():
        switches=enabled(c,key)
        teams={p['id'] for p in passkeys.read(c,'draft').get('portfolios',[]) if p.get('template')=='ftc-team'}
        keep={setting(key,pid,owner) for pid,(owner,room) in switches.items() if pid in teams}
        for name, in c.execute("SELECT name FROM state WHERE name LIKE 'ftc-offers:%'").fetchall():
            if name not in keep:c.execute('DELETE FROM state WHERE name=?',(name,))
    existing={row[0] for row in c.execute("SELECT DISTINCT pid FROM staff_chat WHERE pid LIKE 'offer:%' OR pid LIKE 'review:%'")}
    existing.update(row[0] for row in c.execute("SELECT DISTINCT pid FROM staff_chat_reads WHERE pid LIKE 'offer:%' OR pid LIKE 'review:%'"))
    if existing:
        live=set(case_rooms(c,key,None,True))
        live.update(room for owner,room in enabled(c,key).values())
        for room in existing-live:clear_room(c,room)
    limits=passkeys.read(c,'sponsor-windows')
    if limits:passkeys.save(c,'sponsor-windows',prune(limits,now))


def prune(data,now):
    return {k:[v for v in times if v>now-3600] for k,times in data.items() if times and times[-1]>now-3600}


def register(app,db,csrf,visible_snapshot,mail_send,valid_mail,chat_tables,pause_writes):
    key=app.secret_key

    @app.route('/ftc/sponsor/<pid>',methods=['GET','POST'])
    def sponsor_offer(pid):
        def page(error='',token='',done=False,status=200):
            return render_template('sponsor_offer.html',title='Sponsor an FTC team',team=team,
                csrf=csrf(),error=error,token=token,done=done),status,{'Cache-Control':'private, no-store'}
        if request.method=='POST' and (not session.get('csrf') or not hmac.compare_digest(
                request.form.get('csrf','').encode(),csrf().encode())):abort(403)
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            dest=enabled(c,key).get(pid)
            if not dest:abort(404)
            team=next((p for p in visible_snapshot(c,True)['portfolios']
                       if p['id']==pid and p.get('template')=='ftc-team'),None)
            if not team:abort(404)
            if request.method=='GET':return page()
            room=dest[1]
            now=time.time()
            data=prune(passkeys.read(c,'sponsor-windows'),now)
            ip='ip:'+digest(key,owner_guard.source())
            token=request.form.get('token','')
            if token:
                try:
                    info=json.loads(cipher(key).decrypt(token.encode(),ttl=600))
                except (InvalidToken,ValueError):
                    return page('Code expired. Request a new one.',status=400)
                if info['room']!=room or info['session']!=digest(key,csrf()):abort(403)
                ref='attempt:'+info['nonce']
                if len(data.get(ref,[]))>=5:return page('Too many attempts. Request a new code.',status=429)
                code=request.form.get('code','').strip()
                if not hmac.compare_digest(info['proof'],digest(key,ref+code)):
                    data.setdefault(ref,[]).append(now)
                    passkeys.save(c,'sponsor-windows',data)
                    return page('Check the code and try again.',token,status=400)
                limit='sent:'+info['address_key']
                if data.get(limit) or len(data.get(room,[]))>=5:
                    return page('An hourly limit was reached. Please try again later.',status=429)
                pause_writes(c)
                chat_tables(c)
                data[limit]=[now]
                data.setdefault(room,[]).append(now)
                passkeys.save(c,'sponsor-windows',data)
                text=info['organisation']+' · '+info['address']+' · '+info['topic']+'. Email confirmed only. Check the organisation with your coach before replying.'
                c.execute('INSERT INTO staff_chat(pid,kid,author,body,created) VALUES (?,?,?,?,?)',
                    (room,'system:sponsor','Sponsor enquiry',cipher(key).encrypt(text.encode()).decode(),now))
                return page(done=True)
            address=request.form.get('email','').strip()
            org=request.form.get('organisation','').strip()
            topic=request.form.get('topic','')
            if (not valid_mail(address) or not 2<=len(org)<=80 or any(not (x.isalnum() or x in " &'-") for x in org)
                    or request.form.get('consent')!='1' or topic not in ('Equipment','Mentoring','Funding','Other')
                    or public_language.blocked_text(c,org)):
                return page('Check the email, organisation name, topic and permission. Use a short name without links.',status=400)
            local,domain=address.casefold().rsplit('@',1)
            local=local.split('+',1)[0]
            if domain in ('googlemail.com','gmail.com'):local,domain=local.replace('.',''),'gmail.com'
            address_key=digest(key,'email:'+local+'@'+domain)
            recipient='mail:'+address_key
            if (data.get('sent:'+address_key) or len(data.get(room,[]))>=5 or
                    now-max(data.get(recipient,[0]))<90 or len(data.get(recipient,[]))>=3 or
                    len(data.get(ip,[]))>=12 or len(data.get('global',[]))>=120):
                return page('Please wait before requesting another code. Only one verified offer is allowed per email per hour.',status=429)
            for bucket in (ip,recipient,'global'):data.setdefault(bucket,[]).append(now)
            passkeys.save(c,'sponsor-windows',data)
            nonce=secrets.token_hex(16)
            code=f'{secrets.randbelow(100000000):08d}'
            info=dict(session=digest(key,csrf()),room=room,organisation=org,address=address,address_key=address_key,
                      topic=topic,nonce=nonce,proof=digest(key,'attempt:'+nonce+code))
            token=cipher(key).encrypt(json.dumps(info).encode()).decode()
        try:
            mail_send(address,'Verify your Nexovia Hub sponsorship enquiry',
                      'Enter '+code+' in your original browser within 10 minutes. Do not share it. Ignore this email if you did not request it.')
        except Exception:
            return page('Unable to send a code. Try again later.',status=503)
        return page(token=token)
