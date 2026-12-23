"""Support enquiries and private bug reports."""
import re
import math
import secrets
import time
from contextlib import closing
from urllib.parse import urlsplit
from flask import abort, jsonify, request, session, redirect, render_template
from .team_capacity import SUBJECT as TEAM_LIMIT_SUBJECT
from ..web.origin import public_host


def support_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS support_requests (id TEXT PRIMARY KEY, actor TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL, seen INTEGER NOT NULL DEFAULT 0)')
    c.execute('CREATE INDEX IF NOT EXISTS support_actor_time ON support_requests(actor,created)')
    c.execute('CREATE INDEX IF NOT EXISTS support_status_subject ON support_requests(status,subject)')

APPLICATIONS={'creator':'Creator account application','school':'School application'}
FEEDBACK_QUEUES={'feature-requests':'Feature request','website-reviews':'Website review'}
ILLEGAL_CONTENT_SUBJECTS={
    'copyright':'Copyright infringement notice',
    'illegal':'Illegal content notice',
    'child_safety':'Illegal content notice — child safety',
    'imminent_harm':'Illegal content notice — immediate threat',
}
PRIORITY_NOTICES=(ILLEGAL_CONTENT_SUBJECTS['imminent_harm'],ILLEGAL_CONTENT_SUBJECTS['child_safety'])


RETAINED_SUBJECTS=(*APPLICATIONS.values(),*ILLEGAL_CONTENT_SUBJECTS.values(),
                   'DMCA removal notice','DMCA counter-notice','Privacy rights request')


def retention_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS report_retention (kind TEXT,id TEXT,PRIMARY KEY(kind,id))')
    c.execute('CREATE TABLE IF NOT EXISTS report_submit_limits (kind TEXT,actor TEXT,submitted REAL,PRIMARY KEY(kind,actor))')


def retained(c,kind,reference):
    return bool(c.execute('SELECT 1 FROM report_retention WHERE kind=? AND id=?',(kind,reference)).fetchone())


def consent(c,kind,reference,keep):
    if keep is True:
        c.execute('INSERT OR IGNORE INTO report_retention VALUES (?,?)',(kind,reference))
    else:
        c.execute('DELETE FROM report_retention WHERE kind=? AND id=?',(kind,reference))


def recent_submission(c,kind,actor):
    row=c.execute('SELECT submitted FROM report_submit_limits WHERE kind=? AND actor=?',(kind,actor)).fetchone()
    return row[0] if row else 0


def purge_reviewed_reports(c):
    support_tables(c)
    bug_tables(c)
    retention_tables(c)
    placeholders=','.join('?' for _ in RETAINED_SUBJECTS)
    c.execute(f"""DELETE FROM support_requests WHERE status='closed' AND subject NOT IN ({placeholders})
        AND NOT EXISTS (SELECT 1 FROM report_retention r WHERE r.kind='support' AND r.id=support_requests.id)""",RETAINED_SUBJECTS)
    c.execute("""DELETE FROM bug_reports WHERE status='resolved'
        AND NOT EXISTS (SELECT 1 FROM report_retention r WHERE r.kind='bug' AND r.id=bug_reports.id)""")
    c.execute('DELETE FROM report_submit_limits WHERE submitted<?',(time.time()-86400,))


def application_counts(c):
    rows=dict(c.execute("SELECT subject,COUNT(*) FROM support_requests WHERE status='open' AND subject IN (?,?) GROUP BY subject",
                        tuple(APPLICATIONS.values())))
    return {kind:rows.get(subject,0) for kind,subject in APPLICATIONS.items()}

def bug_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS bug_reports (id TEXT PRIMARY KEY, actor TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'new')")
    c.execute('CREATE INDEX IF NOT EXISTS bug_actor_time ON bug_reports(actor,created)')
    c.execute('CREATE INDEX IF NOT EXISTS bug_status ON bug_reports(status)')

def new_bug_count(c):
    return c.execute("SELECT COUNT(*) FROM bug_reports WHERE status='new'").fetchone()[0]


def register_helpdesk_routes(app, *, db, profile_actor, is_owner, staff_access, can_review_feedback, csrf, policy_accepted, review_urgent_notice):
    @app.route('/report-illegal-content', methods=['GET','POST'])
    @app.route('/privacy-request', methods=['GET','POST'])
    def illegal_content_notice():
        privacy=request.path=='/privacy-request'
        mode='' if privacy else request.args.get('procedure','')
        if mode not in ('','dmca','counter'):abort(404)
        def page(error='', status=200, reference=''):
            return render_template('policies/illegal_content_notice.html',title='Privacy request' if privacy else 'Report illegal content',privacy=privacy,
                                   csrf=csrf(),error=error,reference=reference,mode=mode),status,{'Cache-Control':'no-store'}

        if request.method=='GET':return page()
        request.max_content_length=24*1024
        if request.mimetype!='application/x-www-form-urlencoded':abort(415)
        form=request.form
        if not secrets.compare_digest(form.get('csrf','').encode(),csrf().encode()):abort(403)
        if form.get('good_faith')!='1':return page('Confirm that your report is accurate and complete to the best of your knowledge.',400)
        kind=form.get('kind')
        subject=ILLEGAL_CONTENT_SUBJECTS.get(kind)
        if privacy:
            subject='Privacy rights request'
        if mode:
            subject='DMCA removal notice' if mode=='dmca' else 'DMCA counter-notice'
            kind='copyright'
        if not subject:return page('Choose a report subject.',400)
        location,reason,name,email=(form.get(key,'').strip() for key in ('location','reason','name','email'))
        try:
            url=urlsplit(location)
            host=public_host()
            valid_location=(url.scheme=='https' and url.hostname==host and url.port in (None,443)
                            and not url.username and not url.password and not re.search(r'[\s\\]',location))
        except ValueError:
            valid_location=False
        if privacy and not 1<=len(reason)<=3000:
            return page('Describe your privacy request in up to 3,000 characters.',400)
        if not privacy and (not valid_location or len(location)>2048 or not 1<=len(reason)<=3000):
            return page('Enter the exact HTTPS address for this instance and explain the report in up to 3,000 characters.',400)
        if len(name)>120 or len(email)>254 or (email and not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',email)):
            return page('Enter a valid contact email and keep your name under 120 characters.',400)
        if (privacy or kind!='child_safety') and (not name or not email):
            return page('Enter your name and contact email.',400)
        declaration=''
        if mode:
            if form.get('signed')!='1':
                return page('Read and sign the declaration before sending.',400)
            declaration='Electronic signature: '+name
            if mode=='dmca':
                declaration+='\nConfirmed good-faith lack of authorisation, accuracy and authority under penalty of perjury.'
            else:
                address=form.get('address','').strip()
                phone=form.get('phone','').strip()
                if not 1<=len(address)<=500 or not 1<=len(phone)<=50:
                    return page('Enter your postal address and telephone number.',400)
                declaration+=f'\nAddress: {address}\nTelephone: {phone}\nConfirmed good-faith mistake under penalty of perjury, court jurisdiction and acceptance of service.'
        visitor='notice:'+session.setdefault('notice_visitor',secrets.token_urlsafe(24))
        now=time.time()
        reference=secrets.token_urlsafe(18)
        body=f'Exact location: {location}\nName: {name or "Withheld"}\nContact email: {email or "Withheld"}\nGood-faith declaration confirmed.\n\n{reason}'
        if privacy:body=f'Name: {name}\nContact email: {email}\n\n{reason}'
        if declaration:body+='\n'+declaration
        with closing(db()) as c,c:
            support_tables(c)
            c.execute('BEGIN IMMEDIATE')
            recent=c.execute('SELECT COUNT(*) FROM support_requests WHERE actor=? AND created>?',(visitor,now-600)).fetchone()[0]
            if recent>=5:return page('Please wait a few minutes before submitting another report.',429)
            c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',
                      (reference,visitor,subject,body,now,now,'open',1))
            if not privacy and not mode and kind in ('imminent_harm','child_safety'):
                review_urgent_notice(c,location)
        return page(reference=reference)

    @app.route('/school-application',methods=['GET','POST'])
    def school_application():
        subject=APPLICATIONS['school']
        sent_key='school_application_sent'
        with closing(db()) as connection:
            applicant,_=profile_actor(connection)
            accepted=policy_accepted(connection,applicant)
        if not accepted:session['policy_return_path']=request.path
        def page(error='',status=200):
            return render_template('schools/application.html',title='School workspaces',csrf=csrf(),
                                   error=error,accepted=accepted,sent=request.args.get('sent')=='1' and session.get(sent_key)),status,{'Cache-Control':'no-store'}
        if request.method=='GET':return page()
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        email=request.form.get('email','').strip()
        note=request.form.get('note','').strip()
        if len(email)>254 or not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',email) or len(note)>1500:return page('Enter a valid contact email and keep your introduction under 1,500 characters.',400)
        details='Contact email: '+email+'\n\n'+note
        name,site,role=(request.form.get(key,'').strip() for key in ('school_name','school_site','role'))
        try:
            url=urlsplit(site)
            valid_site=url.scheme=='https' and url.hostname and '.' in url.hostname and not url.username and not url.password and not re.search(r'[\s\\\\]',site)
        except ValueError:
            valid_site=False
        if not 2<=len(name)<=120 or not 1<=len(role)<=80 or len(site)>250 or not valid_site or request.form.get('represent')!='1':
            return page('Enter your school’s official name, HTTPS website and role, and confirm that you may submit the application.',400)
        details='Institution: '+name+'\nOfficial website: '+site+'\nApplicant role: '+role+'\n'+details
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not policy_accepted(c,actor):
                session['policy_return_path']=request.path
                return redirect('/platform-policy',303)
            if not actor:actor='visitor:'+session.setdefault('support_visitor',secrets.token_urlsafe(32))
            support_tables(c)
            c.execute('BEGIN IMMEDIATE')
            now=time.time()
            if c.execute('SELECT 1 FROM support_requests WHERE actor=? AND created>?',(actor,now-3600)).fetchone() or c.execute('SELECT COUNT(*) FROM support_requests WHERE created>?',(now-86400,)).fetchone()[0]>=200:return page('Applications are temporarily limited. Please try again later.',429)
            c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',(secrets.token_urlsafe(18),actor,subject,details,now,now,'open',1))
        session[sent_key]=True
        return redirect(request.path+'?sent=1',303)

    @app.route('/api/support',methods=['GET','POST'])
    def support_api():
        with closing(db()) as c,c:
            kid,_=profile_actor(c)
            actor=kid
            if not actor:
                if 'support_visitor' not in session:session['support_visitor']=secrets.token_urlsafe(32)
                actor='visitor:'+session['support_visitor']
            support_tables(c)
            retention_tables(c)
            queue=request.args.get('application')
            review=request.args.get('review')=='1'
            if queue and (not review or queue not in (*APPLICATIONS,*FEEDBACK_QUEUES,'illegal-content','support')):abort(400)
            feedback_subject=FEEDBACK_QUEUES.get(queue)
            staff=is_owner() or bool(review and feedback_subject and can_review_feedback(c))
            if review and not staff:abort(403)
            if request.method=='GET':
                select='SELECT id,subject,body,created,updated,status,revision FROM support_requests '
                if queue=='illegal-content':
                    subjects=(*ILLEGAL_CONTENT_SUBJECTS.values(),'DMCA removal notice','DMCA counter-notice')
                    placeholders=','.join('?' for _ in subjects)
                    rows=c.execute(select+f"""WHERE status='open' AND subject IN ({placeholders})
                        ORDER BY CASE WHEN subject IN (?,?) THEN 0 ELSE 1 END, created LIMIT 200""",
                        (*subjects,*PRIORITY_NOTICES)).fetchall()
                elif queue=='support':
                    excluded=(*APPLICATIONS.values(),*ILLEGAL_CONTENT_SUBJECTS.values(),*FEEDBACK_QUEUES.values(),
                              'DMCA removal notice','DMCA counter-notice')
                    placeholders=','.join('?' for _ in excluded)
                    rows=c.execute(select+f"WHERE status='open' AND subject NOT IN ({placeholders}) ORDER BY created LIMIT 200",excluded).fetchall()
                elif queue:
                    subject=feedback_subject or APPLICATIONS[queue]
                    rows=c.execute(select+"WHERE subject=? AND status='open' ORDER BY created LIMIT 200",(subject,)).fetchall()
                elif review:
                    rows=c.execute(select+"ORDER BY CASE WHEN status='open' AND subject IN (?,?) THEN 0 ELSE 1 END, updated DESC LIMIT 200",PRIORITY_NOTICES).fetchall()
                else:
                    rows=c.execute(select+'WHERE actor=? ORDER BY created DESC LIMIT 100',(actor,)).fetchall()
                last=c.execute('SELECT MAX(created) FROM support_requests WHERE actor=?',(actor,)).fetchone()[0] or 0
                last=max(last,recent_submission(c,'support',actor))
                verified=set()
                if review and any(row[1]==APPLICATIONS['creator'] for row in rows):
                    from .creator_applications import tables
                    tables(c)
                    verified={reference for reference, in c.execute('SELECT id FROM creator_application_contacts')}
                return jsonify(items=[dict(zip(('id','subject','body','created','updated','status','revision'),r),email_verified=r[0] in verified,keep=retained(c,'support',r[0])) for r in rows],retry_after=max(0,math.ceil(last+3600-time.time())),review=review)
            q=request.get_json(silent=True) or {}; action=q.get('action'); now=time.time()
            c.commit();c.execute('BEGIN IMMEDIATE')
            if action in ('create','edit'):
                subject=q.get('subject');body=q.get('body')
                if not isinstance(subject,str) or not isinstance(body,str) or not 1<=len(subject.strip())<=120 or not 1<=len(body.strip())<=4000: return jsonify(error='Enter a subject and description (maximum 120 and 4000 characters).'),400
                if subject.strip()==TEAM_LIMIT_SUBJECT or (action=='edit' and c.execute(
                        'SELECT 1 FROM support_requests WHERE id=? AND subject=?',(q.get('id'),TEAM_LIMIT_SUBJECT)).fetchone()):
                    return jsonify(error='Manage this request from the team editor.'),400
                if subject.strip() in (*ILLEGAL_CONTENT_SUBJECTS.values(),'DMCA removal notice','DMCA counter-notice','Privacy rights request'):
                    return jsonify(error='Use the dedicated report or privacy form.'),400
                if action=='edit' and c.execute('SELECT 1 FROM support_requests WHERE id=? AND subject=?',(q.get('id'),APPLICATIONS['creator'])).fetchone():
                    return jsonify(error='Verified creator applications cannot be edited.'),409
                if subject.strip() in APPLICATIONS.values():
                    if action=='create' or not c.execute('SELECT 1 FROM support_requests WHERE id=? AND actor=? AND subject=?',(q.get('id'),actor,subject.strip())).fetchone():
                        return jsonify(error='Use the creator or school application form.'),400
                if action=='create':
                    last=c.execute('SELECT MAX(created) FROM support_requests WHERE actor=?',(actor,)).fetchone()[0] or 0
                    last=max(last,recent_submission(c,'support',actor))
                    if now-last<3600:return jsonify(error='New requests are limited to one per hour.',retry_after=math.ceil(last+3600-now)),429
                    if c.execute('SELECT COUNT(*) FROM support_requests WHERE actor=? AND status=\'open\'',(actor,)).fetchone()[0]>=10:return jsonify(error='You already have 10 open requests.'),409
                    if c.execute('SELECT COUNT(*) FROM support_requests WHERE created>?',(now-86400,)).fetchone()[0]>=200:return jsonify(error='Support is temporarily at capacity.'),429
                    reference=secrets.token_urlsafe(18)
                    c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',(reference,actor,subject.strip(),body.strip(),now,now,'open',1))
                    consent(c,'support',reference,q.get('keep'))
                    c.execute('INSERT OR REPLACE INTO report_submit_limits VALUES (?,?,?)',('support',actor,now))
                else:
                    changed=c.execute("UPDATE support_requests SET subject=?,body=?,updated=?,revision=revision+1,seen=0 WHERE id=? AND actor=? AND status='open' AND revision=?",(subject.strip(),body.strip(),now,q.get('id'),actor,q.get('revision'))).rowcount
                    if not changed:return jsonify(error='Request changed or is no longer editable. Refresh and try again.'),409
                    if 'keep' in q:consent(c,'support',q.get('id'),q['keep'])
            elif action in ('close','read'):
                if not staff:abort(403)
                if feedback_subject and not c.execute('SELECT 1 FROM support_requests WHERE id=? AND subject=?',
                                                      (q.get('id'),feedback_subject)).fetchone():
                    abort(403)
                changed=c.execute('UPDATE support_requests SET status=CASE WHEN ?=\'close\' THEN \'closed\' ELSE status END,seen=1,revision=revision+1 WHERE id=? AND revision=?',(action,q.get('id'),q.get('revision'))).rowcount
                if not changed:return jsonify(error='Request changed. Refresh first.'),409
                if action=='close':
                    subject=c.execute('SELECT subject FROM support_requests WHERE id=?',(q.get('id'),)).fetchone()[0]
                    if subject not in RETAINED_SUBJECTS and not retained(c,'support',q.get('id')):
                        c.execute('DELETE FROM support_requests WHERE id=?',(q.get('id'),))
            else:abort(400)
            return jsonify(ok=True)

    @app.route('/api/bug-reports', methods=['GET','POST'])
    def bug_reports():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor:abort(403)
            staff=actor=='owner' or staff_access(c,actor)
            bug_tables(c)
            retention_tables(c)
            review=request.args.get('review')=='1'
            if request.method=='GET':
                if review and not staff:abort(403)
                rows=c.execute('SELECT id,subject,body,created,status FROM bug_reports '+('ORDER BY created DESC LIMIT 200' if review else 'WHERE actor=? ORDER BY created DESC LIMIT 100'),() if review else (actor,)).fetchall()
                return jsonify(items=[dict(zip(('id','subject','body','created','status'),r)) for r in rows],staff=staff)
            q=request.get_json(silent=True)
            if not isinstance(q,dict):abort(400)
            c.commit();c.execute('BEGIN IMMEDIATE')
            action=q.get('action');now=time.time()
            if action=='create':
                subject=q.get('subject');body=q.get('body')
                if not isinstance(subject,str) or not isinstance(body,str) or not 1<=len(subject.strip())<=120 or not 1<=len(body.strip())<=4000:return jsonify(error='Enter a title and description (120 / 4000 characters maximum).'),400
                if (now-recent_submission(c,'bug',actor)<300 or c.execute('SELECT 1 FROM bug_reports WHERE actor=? AND created>?',(actor,now-300)).fetchone()):return jsonify(error='Please wait five minutes between reports.'),429
                if c.execute("SELECT COUNT(*) FROM bug_reports WHERE actor=? AND status!='resolved'",(actor,)).fetchone()[0]>=20:return jsonify(error='You have 20 unresolved reports.'),409
                if c.execute('SELECT COUNT(*) FROM bug_reports WHERE created>?',(now-86400,)).fetchone()[0]>=200:return jsonify(error='Daily report capacity reached.'),429
                reference=secrets.token_urlsafe(18)
                c.execute('INSERT INTO bug_reports VALUES (?,?,?,?,?,?)',(reference,actor,subject.strip(),body.strip(),now,'new'))
                consent(c,'bug',reference,q.get('keep'))
                c.execute('INSERT OR REPLACE INTO report_submit_limits VALUES (?,?,?)',('bug',actor,now))
            elif action=='status':
                if not staff:abort(403)
                if q.get('status') not in ('reviewing','resolved','new') or not isinstance(q.get('id'),str):abort(400)
                if not c.execute('UPDATE bug_reports SET status=? WHERE id=?',(q['status'],q['id'])).rowcount:abort(404)
                if q['status']=='resolved' and not retained(c,'bug',q['id']):
                    c.execute('DELETE FROM bug_reports WHERE id=?',(q['id'],))
            else:abort(400)
            return jsonify(ok=True)
