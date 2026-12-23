"""Email confirmation and moderated creator invitations."""
import re
import secrets
import time
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import abort, jsonify, redirect, render_template, request, session

from .activation import issue_invitation
from .owner_guard import digest
from ..web.origin import public_origin

SUBJECT='Creator account application'


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS creator_application_verification (
        id TEXT PRIMARY KEY, email TEXT NOT NULL, note TEXT NOT NULL, media TEXT NOT NULL,
        network TEXT NOT NULL, proof TEXT NOT NULL, created REAL NOT NULL, attempts INTEGER NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS creator_application_email ON creator_application_verification(email,created)')
    c.execute('CREATE INDEX IF NOT EXISTS creator_application_network ON creator_application_verification(network,created)')
    c.execute("""CREATE TABLE IF NOT EXISTS creator_application_contacts (
        id TEXT PRIMARY KEY, email TEXT NOT NULL, invitation TEXT, sending REAL NOT NULL DEFAULT 0
    )""")


def valid_media_link(link):
    if not link:
        return True
    try:
        url=urlsplit(link)
        return bool(len(link)<=500 and url.scheme=='https' and url.hostname and '.' in url.hostname
                    and not url.username and not url.password and not re.search(r'[\s\\\x00-\x1f]',link)
                    and url.port in (None,443))
    except ValueError:
        return False


def register(app, db, profile_actor, is_owner, owner_recent, csrf, policy_accepted,
             access_tables, support_tables, send_mail, audit):
    @app.route('/creator-application',methods=['GET','POST'])
    @app.route('/create-account/apply',methods=['GET','POST'])
    def creator_application():
        with closing(db()) as connection:
            actor,_=profile_actor(connection)
            accepted=policy_accepted(connection,actor)
        if not accepted:
            session['policy_return_path']=request.path

        def page(error='', status=200):
            return render_template('creator_application.html',title='Apply for a creator account',
                                   csrf=csrf(),accepted=accepted,error=error,
                                   verify=bool(session.get('creator_application_pending')),
                                   sent=request.args.get('sent')=='1' and session.get('creator_application_sent')),status,{'Cache-Control':'no-store'}

        if request.method=='GET':
            return page()
        if not accepted:
            return redirect('/platform-policy',303)
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)
        operation=request.form.get('action')
        now=time.time()
        visitor=actor or 'visitor:'+session.setdefault('support_visitor',secrets.token_urlsafe(32))
        if operation=='verify':
            with closing(db()) as connection,connection:
                connection.execute('BEGIN IMMEDIATE')
                tables(connection)
                support_tables(connection)
                reference=session.get('creator_application_pending','')
                row=connection.execute('SELECT email,note,media,proof,created,attempts FROM creator_application_verification WHERE id=?',(reference,)).fetchone()
                if not row or now-row[4]>=900 or row[5]>=5:
                    session.pop('creator_application_pending',None)
                    return page('This verification expired. Request a new email.',400)
                code=request.form.get('code','').strip()
                if not re.fullmatch(r'[0-9]{8}',code) or not secrets.compare_digest(row[3],digest('creator-application-code',reference+code)):
                    connection.execute('UPDATE creator_application_verification SET attempts=attempts+1 WHERE id=?',(reference,))
                    return page('Enter the eight-digit code from your email.',400)
                email,note,media=row[:3]
                if connection.execute("""SELECT 1 FROM creator_application_contacts a
                        JOIN support_requests r ON r.id=a.id WHERE a.email=? AND r.status='open'""",(email,)).fetchone():
                    return page('An application with this address is already pending.',409)
                if connection.execute('SELECT COUNT(*) FROM support_requests WHERE created>?',(now-86400,)).fetchone()[0]>=200:
                    return page('Applications are temporarily limited. Try again later.',429)
                details='Email verified. Applicant confirmed they are applying personally.\nContact email: '+email+'\n\n'+note
                if media:
                    details+='\n\nWork or media link: '+media
                connection.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',
                                   (reference,visitor,SUBJECT,details,now,now,'open',1))
                connection.execute('INSERT INTO creator_application_contacts(id,email) VALUES (?,?)',(reference,email))
                connection.execute("UPDATE creator_application_verification SET email=?,note='',media='',proof='',attempts=5 WHERE id=?",
                                   (digest('creator-application-consumed',email),reference))
            session.pop('creator_application_pending',None)
            session['creator_application_sent']=True
            return redirect('/create-account/apply?sent=1',303)
        if operation=='restart':
            session.pop('creator_application_pending',None)
            return redirect('/create-account/apply',303)
        if operation!='apply':
            abort(400)
        email=request.form.get('email','').strip().lower()
        note=request.form.get('note','').strip()
        media=request.form.get('media','').strip()
        if (len(email)>254 or not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',email)
                or not 1<=len(note)<=1500 or not valid_media_link(media) or request.form.get('human')!='1'
                or request.form.get('website')):
            return page('Enter your email, tell us what you want to create and confirm that you are applying yourself. Use HTTPS for an optional media link.',400)
        network=digest('creator-application-network',request.remote_addr or 'unknown')
        reference=secrets.token_urlsafe(18)
        code=f'{secrets.randbelow(100_000_000):08d}'
        proof=digest('creator-application-code',reference+code)
        with closing(db()) as connection,connection:
            connection.execute('BEGIN IMMEDIATE')
            tables(connection)
            connection.execute('DELETE FROM creator_application_verification WHERE created<?',(now-86400,))
            recent=connection.execute('SELECT COUNT(*) FROM creator_application_verification WHERE email IN (?,?) AND created>?',
                                      (email,digest('creator-application-consumed',email),now-900)).fetchone()[0]
            from_network=connection.execute('SELECT COUNT(*) FROM creator_application_verification WHERE network=? AND created>?',(network,now-3600)).fetchone()[0]
            total=connection.execute('SELECT COUNT(*) FROM creator_application_verification').fetchone()[0]
            if recent>=2 or from_network>=15 or total>=300:
                return page('Too many verification requests. Try again later.',429)
            connection.execute('INSERT INTO creator_application_verification VALUES (?,?,?,?,?,?,?,0)',
                               (reference,email,note,media,network,proof,now))
        try:
            send_mail(email,'Confirm your Nexovia Hub creator application',
                      f'Your eight-digit confirmation code is {code}. Enter it in the browser you used to apply. '
                      'The code expires in 15 minutes. Keep it private. After confirmation your application goes to moderation.')
        except Exception:
            return page('We could not send the verification email. Try again later.',503)
        session['creator_application_pending']=reference
        session.pop('creator_application_sent',None)
        return redirect('/create-account/apply',303)

    @app.post('/api/creator-applications/approve')
    def approve_creator_application():
        if not is_owner() or not owner_recent():
            abort(403)
        payload=request.get_json(silent=True) or {}
        reference=payload.get('id')
        if not isinstance(reference,str) or not re.fullmatch(r'[A-Za-z0-9_-]{24}',reference) or payload.get('reviewed') is not True:
            abort(400)
        now=time.time()
        with closing(db()) as connection,connection:
            connection.execute('BEGIN IMMEDIATE')
            access_tables(connection)
            support_tables(connection)
            tables(connection)
            row=connection.execute("""SELECT a.email,a.invitation,a.sending FROM creator_application_contacts a
                JOIN support_requests r ON r.id=a.id WHERE a.id=? AND r.status='open' AND r.subject=?""",(reference,SUBJECT)).fetchone()
            if not row or (row[2] and now-row[2]<300):
                return jsonify(error='Only a verified, pending application can be approved.'),409
            from . import storage_capacity
            before=storage_capacity.summary(connection)
            email,previous,_=row
            if previous:
                if connection.execute('SELECT consumed FROM activation_keys WHERE kid=?',(previous,)).fetchone()[0] is not None:
                    return jsonify(error='This applicant has already activated their account.'),409
                connection.execute('UPDATE activation_keys SET expires=0 WHERE kid=? AND consumed IS NULL',(previous,))
            kid,key,expires=issue_invitation(connection,'Creator application',now)
            storage_capacity.check(connection,before)
            connection.execute('UPDATE creator_application_contacts SET invitation=?,sending=? WHERE id=?',(kid,now,reference))
        try:
            link=public_origin()+'/create-account/invite#invite='+key
            expires_label=datetime.fromtimestamp(expires,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
            send_mail(email,'Nexovia Hub approved your creator application',
                      f'Create your creator account: {link}\n\nActivation key: {key}\n'
                      f'Your invitation can be used once and expires at {expires_label}. Keep the link and key private. '
                      f'You can also enter the key at {public_origin()}/create-account.')
        except Exception:
            with closing(db()) as connection,connection:
                connection.execute('BEGIN IMMEDIATE')
                connection.execute("UPDATE activation_keys SET expires=0 WHERE kid=? AND consumed IS NULL",(kid,))
                connection.execute("UPDATE access_keys SET status='revoked' WHERE id=? AND used=0",(kid,))
                connection.execute('UPDATE creator_application_contacts SET sending=0 WHERE id=? AND invitation=?',(reference,kid))
            return jsonify(error='The invitation email could not be sent. Retry approval to issue a new invitation.'),503
        with closing(db()) as connection,connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute("UPDATE support_requests SET status='closed',seen=1,updated=?,revision=revision+1 WHERE id=?",(time.time(),reference))
            audit(connection,kid,'Email-confirmed creator application approved')
        return jsonify(ok=True)
