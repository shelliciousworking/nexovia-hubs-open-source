"""Email recovery for owner-confirmed creator account compromises."""
import json
import re
import secrets
import time
from contextlib import closing

from flask import abort, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .owner_guard import digest
from .membership import tables as membership_tables
from ..web.origin import public_origin


def register_recovery(app,db,csrf,mail_send,access_event):
    @app.route('/account-recovery',methods=['GET','POST'])
    def compromise_recovery():
        def page(message='',status=200):
            return render_template('accounts/compromise_recovery.html',title='Recover your account',message=message,token=csrf()),status
        if request.method=='GET':return page()
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        name=request.form.get('username','').strip().lower()
        action=request.form.get('action')
        if not re.fullmatch(r'[a-z0-9_.-]{3,40}',name) or action not in ('send','recover'):abort(400)
        generic='If recovery is open and a verified address is available, check your email for a code.'
        invalid='Code invalid or expired.'
        now=time.time()
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            membership_tables(c)
            row=c.execute("""SELECT a.kid,a.password_hash,e.address,i.updated FROM account_credentials a
                JOIN auth_incidents i ON i.kid=a.kid JOIN access_keys k ON k.id=a.kid
                LEFT JOIN account_email e ON e.kid=a.kid
                WHERE a.username=? AND i.restriction='recovering' AND k.status='active'
                AND (k.expires IS NULL OR k.expires>?)""",(name,now)).fetchone()
            if not row or not row[2]:return page(generic) if action=='send' else page(invalid,400)
            kid,old,address,opened=row
            key='compromise_recovery:'+kid
            record=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
            challenge=json.loads(record[0]) if record else None
            if action=='send':
                if challenge and now-challenge[1]<3600:return page(generic)
                code=f'{secrets.randbelow(100_000_000):08d}'
                proof=digest('compromise-recovery',f'{kid}:{opened}:{address}:{code}')
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps([proof,now,0])))
            else:
                code=request.form.get('code','')
                if not challenge or now-challenge[1]>=3600 or challenge[2]>=5:return page(invalid,400)
                proof=digest('compromise-recovery',f'{kid}:{opened}:{address}:{code}')
                if not re.fullmatch(r'[0-9]{8}',code) or not secrets.compare_digest(proof,challenge[0]):
                    challenge[2]+=1
                    c.execute('UPDATE state SET value=? WHERE name=?',(json.dumps(challenge),key))
                    return page(invalid,400)
                password=request.form.get('password','')
                if not 12<=len(password)<=128 or password!=request.form.get('confirmation') or check_password_hash(old,password):
                    return page('Choose a different password of at least 12 characters and confirm it.',400)
                c.execute('UPDATE account_credentials SET password_hash=? WHERE kid=?',(generate_password_hash(password),kid))
                c.execute('DELETE FROM state WHERE name IN (?,?)',(key,'github_sso:'+kid))
                c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
                c.execute('DELETE FROM auth_failure_state WHERE kid=?',(kid,))
                c.execute("UPDATE auth_incidents SET restriction='none',resolved=1,due=NULL,updated=? WHERE kid=?",(now,kid))
                access_event(c,kid,'Account recovered through verified email')
        if action=='send':
            try:
                mail_send(address,'Nexovia Hub account recovery',
                          'We paused sign-in after a confirmed security incident. Open '+public_origin()+'/account-recovery and enter '+code+'. The code lasts one hour. Work stays private until you republish it.')
            except Exception:
                app.logger.warning('Recovery email delivery failed')
            return page(generic)
        session.clear()
        return redirect('/sign-in?reason=recovered',303)
