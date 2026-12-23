"""Email-based guardian access, scoped to parental controls."""
import json
import re
import secrets
import time
from contextlib import closing
from datetime import date

from flask import abort, redirect, render_template, request, session

from .owner_guard import digest
from ..web.origin import public_origin


def state(c, key):
    row=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
    return json.loads(row[0]) if row else None


def store(c, key, value):
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(value)))


def signup_guardian(c, kid, address):
    if not valid_guardian_email(address):
        return
    store(c,'guardian_signup:'+kid,digest('guardian-signup',kid+':'+address))


def valid_guardian_email(address):
    return len(address)<=254 and bool(re.fullmatch(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}',address))


def forget(c,kid):
    revoke(c,kid)
    c.execute('DELETE FROM state WHERE name=?',('guardian_signup:'+kid,))


def revoke(c,kid):
    row=state(c,'guardian_link:'+kid)
    if row:
        c.execute('DELETE FROM state WHERE name IN (?,?)',('guardian_link:'+kid,'guardian_entry:'+row['entry']))


def register_guardian_portal(app,db,profile_actor,csrf,account_status,access_event,send,hide_portfolio,portfolio_titles):
    from .age_safety import private_birthday,safety_tables,under_eighteen
    from .account_limits import tables as membership_tables

    @app.post('/account/guardian')
    def guardian_settings():
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            kid,_=profile_actor(c)
            if not kid or kid=='owner':abort(403)
            safety_tables(c)
            linked=state(c,'guardian_link:'+kid)
            action=request.form.get('action')
            if action=='remove':
                born=private_birthday(c,kid)
                if not born or under_eighteen(born,date.today()):abort(403,'Parental controls can be removed from your account when you are 18.')
                forget(c,kid)
                c.execute('UPDATE age_profiles SET guardian=NULL,guardian_requested=0,restrict_contact=0,restrict_publish=0 WHERE kid=?',(kid,))
                access_event(c,kid,'Age-eligible removal of parental controls')
                return redirect('/age-safety',303)
            age=c.execute('SELECT minor,guardian FROM age_profiles WHERE kid=?',(kid,)).fetchone()
            if action!='invite' or not age or not age[0] or age[1] or linked:abort(409,'Contact support to review or replace an existing guardian.')
            address=request.form.get('email','').strip().lower()
            allowed=state(c,'guardian_signup:'+kid)
            if not valid_guardian_email(address) or not allowed or not secrets.compare_digest(
                    allowed,digest('guardian-signup',kid+':'+address)):
                abort(403,'Use the guardian email registered when this account was created.')
            membership_tables(c)
            own=c.execute('SELECT address FROM account_email WHERE kid=?',(kid,)).fetchone()
            if own and own[0] and own[0].lower()==address:abort(400,'Use a separate address for your parent or guardian.')
            entry=secrets.token_urlsafe(24)
            store(c,'guardian_entry:'+entry,kid)
            store(c,'guardian_link:'+kid,{'entry':entry,'email':address,'active':False})
            access_event(c,kid,'Parental access invitation created')
        if not send(address,'Nexovia Hub parent invitation','Open this private page to start parental controls: '+public_origin()+'/parent/'+entry+'. You will confirm your email before using any controls.'):
            with closing(db()) as c,c:
                c.execute('BEGIN IMMEDIATE')
                current=state(c,'guardian_link:'+kid)
                if current and current['entry']==entry and not current['active']:revoke(c,kid)
            abort(503,'The invitation could not be sent. Please try again later.')
        return redirect('/age-safety',303)

    @app.route('/parent', methods=['GET', 'POST'])
    def guardian_signin():
        if request.method == 'POST':
            if not secrets.compare_digest(request.form.get('csrf', '').encode(), csrf().encode()):
                abort(403)
            invitation = request.form.get('invitation', '').strip()
            match = re.fullmatch(re.escape(public_origin()) + r'/parent/([A-Za-z0-9_-]{32})', invitation)
            if match:
                return redirect('/parent/' + match[1], 303)
            return render_template('accounts/guardian_signin.html', title='Parent and guardian sign-in',
                                   csrf=csrf(), message='Paste the full Nexovia Hub invitation link from your email.'), 400
        return render_template('accounts/guardian_signin.html', title='Parent and guardian sign-in', csrf=csrf())

    @app.route('/parent/<entry>',methods=['GET','POST'])
    def guardian_portal(entry):
        if not re.fullmatch(r'[A-Za-z0-9_-]{32}',entry):abort(404)
        key='guardian_entry:'+entry
        now=time.time()
        action=request.form.get('action') if request.method=='POST' else None
        with closing(db()) as c,c:
            if action:
                if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                c.execute('BEGIN IMMEDIATE')
            kid=state(c,key)
            link=state(c,'guardian_link:'+kid) if kid else None
            if not link or link['entry']!=entry or account_status(c,kid)!='Active':abort(404)
            age=c.execute('SELECT minor,restrict_contact,restrict_publish FROM age_profiles WHERE kid=?',(kid,)).fetchone()
            born=private_birthday(c,kid)
            if not age or not age[0] or born and not under_eighteen(born,date.today()):abort(404)
            proof=session.get('guardian_access')
            signed=bool(link['active'] and proof and proof[0]==entry and proof[1]>now)
            if action=='send':
                if now-link.get('sent',0)<300:abort(429,'Wait five minutes before asking for another code.')
                code=f'{secrets.randbelow(100_000_000):08d}'
                link.update(sent=now,code=digest('guardian-email',entry+code),tries=0)
                store(c,'guardian_link:'+kid,link)
            elif action=='verify':
                code=request.form.get('code','')
                if not link.get('code') or link['tries']>=5 or now-link['sent']>=900:abort(403,'The code expired. Ask for a new one.')
                if not re.fullmatch(r'[0-9]{8}',code) or not secrets.compare_digest(link['code'],digest('guardian-email',entry+code)):
                    link['tries']+=1
                    store(c,'guardian_link:'+kid,link)
                    return render_template('accounts/guardian_portal.html',title='Parent and guardian access',csrf=csrf(),message='Code incorrect.'),400
                link.pop('code')
                link['active']=True
                store(c,'guardian_link:'+kid,link)
                session['guardian_access']=[entry, now+1800]
                access_event(c,kid,'Parent or guardian verified their email')
                return redirect(request.path,303)
            elif action and signed:
                if action=='leave':
                    session.pop('guardian_access',None)
                elif action=='restrictions':
                    c.execute('UPDATE age_profiles SET restrict_contact=?,restrict_publish=? WHERE kid=?',
                              (int(request.form.get('contact')=='1'),int(request.form.get('publish')=='1'),kid))
                    access_event(c,kid,'Parental restrictions changed')
                elif action=='hide':
                    if not hide_portfolio(c,kid,request.form.get('portfolio','')):abort(404)
                    access_event(c,kid,'Parent or guardian made a portfolio private')
                else:abort(400)
                return redirect(request.path,303)
            elif action:abort(403)
            items=c.execute("""SELECT o.pid FROM portfolio_owners o JOIN portfolio_visibility v ON v.pid=o.pid
                WHERE o.kid=? AND v.mode IN ('public','unlisted') ORDER BY o.pid""",(kid,)).fetchall() if signed else []
        if action=='send':
            if not send(link['email'],'Nexovia Hub parent sign-in code','Your parent sign-in code is '+code+'. It expires in 15 minutes.'):
                with closing(db()) as c,c:
                    c.execute('BEGIN IMMEDIATE')
                    current=state(c,'guardian_link:'+kid)
                    if current and current.get('code')==link['code']:
                        current.pop('code')
                        current.pop('sent')
                        store(c,'guardian_link:'+kid,current)
                abort(503,'The code could not be sent. Try again later.')
        return render_template('accounts/guardian_portal.html',title='Parent and guardian access',csrf=csrf(),
                               signed=signed, contact=age[1],publish=age[2],items=portfolio_titles(items),
                               message='Check your email for the code.' if action=='send' else '')
