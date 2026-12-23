"""Private freelance enquiries scoped to one published portfolio module."""

from contextlib import closing
import json
import re
import secrets
import time

from flask import abort, redirect, render_template, request, url_for

from .age_safety import guardian_restriction
from .jobs import job_tables


POSITION_PREFIX = 'brief:'
ACTIVE = ('new', 'reviewing', 'accepted', 'closed')
TITLES = {'new': 'New enquiry', 'reviewing': 'In discussion', 'accepted': 'Accepted',
          'closed': 'Closed', 'withdrawn': 'Withdrawn'}


def module(portfolio, key):
    if not portfolio:
        return None
    return next((section for section in portfolio.get('customSections', [])
                 if section['id'] == key and section.get('creativeWork', {}).get('kind') == 'client-brief'), None)


def register(app, db, profile_actor, profile_name, visible_snapshot, scope_for, csrf, policy_accepted):
    @app.get('/client-briefs')
    def client_brief_list():
        with closing(db()) as connection:
            actor,_=profile_actor(connection)
            if not actor:
                abort(403)
            job_tables(connection)
            scope=tuple(scope_for(connection,actor))
            keep='applicant=?'
            if scope:
                keep+=' OR portfolio IN ('+','.join('?' for _ in scope)+')'
            entries=connection.execute(
                "SELECT portfolio,position,portfolio_title,position_title,applicant,status FROM job_applications "
                "WHERE position LIKE 'brief:%' AND ("+keep+') ORDER BY created DESC LIMIT 200',
                (actor,*scope)).fetchall()
            groups={'Received':{},'Sent':{}}
            for pid,position,title,name,sender,state in entries:
                group=groups['Sent' if sender==actor else 'Received']
                key=position[len(POSITION_PREFIX):]
                entry=group.setdefault((pid,key),dict(pid=pid,key=key,title=title,name=name,count=0,state=state))
                if state=='new':
                    entry['count']+=1
            return render_template('client_brief_list.html',title='Client enquiries',groups=groups,titles=TITLES)

    @app.route('/client-brief/<pid>/<key>', methods=['GET', 'POST'])
    def client_brief(pid,key):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', pid) or not re.fullmatch(r'custom_[A-Za-z0-9_-]{1,90}', key):
            abort(404)
        position=POSITION_PREFIX+key
        with closing(db()) as connection, connection:
            actor,_=profile_actor(connection)
            if request.method=='POST':
                if not actor or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                connection.execute('BEGIN IMMEDIATE')
            job_tables(connection)
            manages=bool(actor and pid in scope_for(connection,actor))
            published=next((p for p in visible_snapshot(connection)['portfolios'] if p['id']==pid),None)
            section=module(published,key)
            own=connection.execute(
                'SELECT id,message,status,revision FROM job_applications WHERE portfolio=? AND position=? AND applicant=?',
                (pid,position,actor)).fetchone() if actor and not manages else None
            if not section and not manages and not own:
                abort(404)
            if manages and not section:
                snapshot=connection.execute("SELECT value FROM state WHERE name='draft'").fetchone()
                draft=next((p for p in (json.loads(snapshot[0]).get('portfolios',[]) if snapshot else []) if p['id']==pid),None)
                section=module(draft,key)
            incoming=connection.execute("""SELECT id,applicant,message,status,revision FROM job_applications
                WHERE portfolio=? AND position=? ORDER BY created DESC LIMIT 200""", (pid,position)).fetchall() if manages else ()
            if not section and not own and not incoming:
                abort(404)
            can_send=bool(actor and not manages and not own and section and published and
                          not guardian_restriction(connection,actor,'contact') and policy_accepted(connection,actor))

            def unpack(raw):
                return json.loads(raw) if raw else {}

            def page(error='',status=200):
                received=[dict(id=row[0],name=profile_name(connection,row[1]) or 'Unavailable account',
                               data=unpack(row[2]),state=row[3],revision=row[4]) for row in incoming]
                sent=dict(id=own[0],data=unpack(own[1]),state=own[2],revision=own[3]) if own else None
                return render_template('client_brief.html',title=section['title'] if section else 'Client brief',
                                       prompt=section['creativeWork']['prompt'] if section else '',received=received,
                                       sent=sent,manages=manages,can_send=can_send,actor=actor,csrf=csrf(),
                                       titles=TITLES,options=ACTIVE,error=error),status

            if request.method=='GET':
                return page()
            action=request.form.get('action')
            if action=='send' and can_send:
                data={name:request.form.get(name,'').strip() for name in ('project','details','timeline','budget')}
                if (not 1<=len(data['project'])<=120 or not 1<=len(data['details'])<=1500
                        or len(data['timeline'])>100 or len(data['budget'])>100 or request.form.get('consent')!='1'):
                    return page('Enter your project and a brief, then confirm who can see it.',400)
                now=time.time()
                if connection.execute('SELECT COUNT(*) FROM job_applications WHERE applicant=? AND created>?',
                                      (actor,now-86400)).fetchone()[0]>=20:
                    return page('Daily request limit reached. Try again tomorrow.',429)
                if connection.execute('SELECT COUNT(*) FROM job_applications WHERE portfolio=? AND position=?',
                                      (pid,position)).fetchone()[0]>=200:
                    return page('This inbox is temporarily full.',429)
                connection.execute('INSERT INTO job_applications VALUES (?,?,?,?,?,?,?,?,?,1)',
                                   (secrets.token_hex(12),pid,position,published.get('banner',{}).get('title','Portfolio'),
                                    section['title'],actor,json.dumps(data),'new',now))
            elif action=='update' and manages:
                form_id=request.form.get('id')
                row=next((row for row in incoming if row[0]==form_id),None)
                target=request.form.get('status')
                response=request.form.get('response','').strip()
                if not row or row[3]=='withdrawn':
                    abort(404)
                if row[4]!=request.form.get('revision',type=int):
                    return page('This enquiry changed. Refresh and retry.',409)
                if target not in ACTIVE or len(response)>1500:
                    return page('Choose a status and keep your reply under 1,500 characters.',400)
                data=unpack(row[2])
                data['response']=response
                connection.execute('UPDATE job_applications SET status=?,message=?,revision=revision+1 WHERE id=?',
                                   (target,json.dumps(data),form_id))
            elif action=='withdraw' and own and own[2]!='withdrawn':
                if request.form.get('revision',type=int)!=own[3]:
                    return page('This enquiry changed. Refresh and retry.',409)
                connection.execute("UPDATE job_applications SET status='withdrawn',message='',revision=revision+1 WHERE id=?",
                                   (own[0],))
            else:
                abort(403)
            return redirect(url_for('client_brief',pid=pid,key=key),303)
