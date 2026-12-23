"""Private school portal, provisioning and independently published admissions."""
import secrets
import sqlite3
import time
from decimal import Decimal
from flask import Blueprint, abort, g, redirect, render_template, request, session, url_for
from .auth import register_auth, issue_code, consume_code, throttle, accept_terms, POLICY_VERSION
from .store import connection, field, number, email_field, identifier, audit, class_for, digest, used_bytes, upload_mb, school_storage_usage
from .classroom import register_classwork
from portfolio_hub.features.helpdesk import support_tables
from portfolio_hub.web.origin import public_origin


def discard_unverified_applicant(c,email):
    c.execute("DELETE FROM school_people WHERE email=? AND role='applicant' AND password IS NULL",(email,))


SCHOOL_ADMIN_CHANGES=('appoint administrator','revoke administrator')
SCHOOL_ADMIN_DELEGATE='school_admin_delegate:'


def can_appoint_school_admin(c,user):
    return not c.execute('SELECT 1 FROM state WHERE name=?',(SCHOOL_ADMIN_DELEGATE+user['id'],)).fetchone()


def school_admin_target(c,user,action,target):
    if not can_appoint_school_admin(c,user):
        abort(403,'Only a founding school administrator can change administrator access.')
    required_role='teacher' if action=='appoint administrator' else 'admin'
    person=c.execute("""SELECT id,name FROM school_people
                         WHERE school=? AND id=? AND role=? AND active=1
                         AND email IS NOT NULL AND password IS NOT NULL""",
                     (user['school'],target,required_role)).fetchone()
    if not person or (required_role=='admin' and not c.execute(
            'SELECT 1 FROM state WHERE name=?',(SCHOOL_ADMIN_DELEGATE+target,)).fetchone()):
        abort(404,'Select an eligible staff member from this school.')
    return person


def school_change_purpose(pending):
    purpose='school change '+pending['action']
    if pending['action'] in SCHOOL_ADMIN_CHANGES:
        purpose+=':'+digest(pending['target'])
    return purpose


def register_schools(app, db, csrf, profile_actor, website_manager, mail):
    from portfolio_hub.features import storage_capacity
    app.jinja_env.globals['storage_bytes']=storage_capacity.format_bytes
    bp=Blueprint('schools',__name__,url_prefix='/schools')

    @app.before_request
    def school_boundary():
        raw=session.get('school_session')
        g.school_user=None
        if raw:
            if request.endpoint=='frontend_asset':return
            with connection(db) as c:
                g.school_user=c.execute("""SELECT p.*,s.touched FROM school_sessions s JOIN school_people p ON p.id=s.person
                  WHERE s.digest=? AND s.expires>? AND s.touched>? AND p.active=1""",(digest(raw),time.time(),time.time()-1800)).fetchone()
                if g.school_user and g.school_user['touched']<time.time()-60 and request.blueprint=='schools' and (request.endpoint!='schools.chat' or request.method=='POST'):
                    c.execute('UPDATE school_sessions SET touched=? WHERE digest=? AND touched<?',(time.time(),digest(raw),time.time()-60))
            if not g.school_user:session.clear()
            elif request.blueprint!='schools' and request.path not in ('/schools/cookie-preferences','/privacy-request') and not (request.method in ('GET','HEAD') and request.path in ('/platform-policy','/content-terms','/policies','/privacy-policy','/terms-of-service','/integration-policies','/status','/school-application')):
                if request.path=='/' and request.method=='GET':return redirect('/schools/')
                abort(403,'This account uses the school workspace.')
    # Keep maintenance and admission checks first. Enforce the school boundary before global account handlers.
    hooks=app.before_request_funcs[None]
    hooks.remove(school_boundary)
    hooks.insert(next((i for i,f in enumerate(hooks) if f.__name__=='reject_invalid_json'),len(hooks)),school_boundary)

    @bp.before_request
    def form_security():
        if g.school_user and request.endpoint not in ('schools.terms','schools.logout'):
            with connection(db) as c:
                accepted=c.execute('SELECT 1 FROM school_terms WHERE person=? AND version=?',(g.school_user['id'],POLICY_VERSION)).fetchone()
            if not accepted:return redirect(url_for('schools.terms'),303)
        if request.method=='POST':
            request.max_content_length=280*1024 if request.endpoint=='schools.confidential_vault' else 9*1024*1024
            if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            if request.endpoint in ('schools.login','schools.setup','schools.verify','schools.join'):
                throttle(db,'auth-ip:'+(request.remote_addr or 'local'),800,900)
            if g.school_user and request.endpoint in ('schools.setup','schools.login','schools.verify'):abort(403)

    @bp.errorhandler(503)
    def school_unavailable(error):
        return render_template('schools/problem.html',title='School service unavailable',message=error.description),503

    @bp.errorhandler(400)
    @bp.errorhandler(403)
    @bp.errorhandler(404)
    @bp.errorhandler(409)
    @bp.errorhandler(413)
    @bp.errorhandler(429)
    def school_error(error):
        return render_template('schools/problem.html',title='School request could not be completed',message=error.description),error.code

    @bp.app_context_processor
    def school_helpers():
        return {'school_csrf':csrf,'school_policy':POLICY_VERSION} if request.blueprint=='schools' else {}

    def member(*roles):
        user=g.school_user
        if user is None:abort(403,'Sign in to your school workspace.')
        if roles and user['role'] not in roles:abort(403)
        return user

    def school_page(template,title,**data):
        if template in ('home','student'):
            from portfolio_hub import passkeys
            with connection(db) as c:
                data['school_key']=passkeys.available(c,passkeys.school(g.school_user),g.school_user['password'] or '')
        return render_template('schools/'+template+'.html',title=title,person=g.school_user,**data)

    def require_recent_verification():
        stamp=session.get('mfa_at',0)
        if type(stamp) not in (int,float) or not 0<=time.time()-stamp<300:
            abort(403,'Verify two-factor authentication and retry.')

    def requested_allowance():
        try:
            return storage_capacity.parse_size(request.form.get('quota',''),request.form.get('quota_unit','MB'))
        except ValueError as exc:
            abort(400,str(exc))

    def save_school_allowance(c):
        require_recent_verification()
        if request.form.get('confirmed')!='1':abort(400,'Confirm the revised agreement with the school.')
        sid=field('school',64)
        allowance=requested_allowance()
        if allowance<used_bytes(c,sid):abort(409,'The allowance must cover current school usage.')
        if not c.execute('UPDATE schools SET quota=? WHERE id=?',(allowance,sid)).rowcount:abort(404)
        audit(c,sid,'owner','Updated contracted school storage allowance')

    @bp.route('/terms',methods=['GET','POST'])
    def terms():
        user=member()
        if request.method=='POST':
            with connection(db,True) as c:accept_terms(c,user['id'])
            return redirect(url_for('schools.home'),303)
        return school_page('terms','School terms')

    @bp.route('/provision',methods=['GET','POST'])
    def provision():
        with connection(db,request.method=='POST') as c:
            actor,_=profile_actor(c)
            owner=actor=='owner'
            if not owner and (not actor or not website_manager(c,actor)):abort(403)
            support_tables(c)
            if request.method=='POST':
                if request.form.get('action')=='quota':
                    if not owner:abort(403)
                    save_school_allowance(c)
                    return redirect(url_for('schools.provision'),303)
                require_recent_verification()
                allowance=requested_allowance()
                aid=field('application',100)
                row=c.execute("SELECT status FROM support_requests WHERE id=? AND subject='School application'",(aid,)).fetchone()
                if not row or request.form.get('confirmed')!='1':abort(400)
                if row['status']!='open':abort(409,'This application is no longer open.')
                name=field('name',120)
                email=email_field()
                sid=identifier()
                try:
                    c.execute('INSERT INTO schools(id,name,quota,application) VALUES (?,?,?,?)',(sid,name,allowance,aid))
                    discard_unverified_applicant(c,email)
                    c.execute("INSERT INTO school_people(id,school,role,name,email) VALUES (?,?,'admin',?,?)",(identifier(),sid,name,email))
                except sqlite3.IntegrityError:abort(409,'This request or staff email is already assigned.')
                c.execute("UPDATE support_requests SET status='approved',updated=?,revision=revision+1,seen=1 WHERE id=?",(time.time(),aid))
                audit(c,sid,actor,'School application approved and private workspace provisioned')
                return redirect(url_for('schools.provision'),303)
            pending=c.execute("""SELECT r.id,r.body FROM support_requests r LEFT JOIN schools s ON s.application=r.id
                WHERE r.subject='School application' AND r.status='open' AND s.id IS NULL ORDER BY r.created DESC""").fetchall()
            if not owner:return school_page('provision','School applications',applications=pending,owner=False)
            lookup=request.args.get('student','').strip()
            record=c.execute("""SELECT p.id,p.name,p.active,k.name AS school FROM school_people p JOIN schools k ON k.id=p.school
              WHERE p.id=? AND p.role='student'""",(lookup,)).fetchone() if lookup else None
            return school_page('provision','School setup',applications=pending,owner=True,record=record,lookup=lookup)

    @bp.route('/manage',methods=['GET','POST'])
    def manage():
        with connection(db,request.method=='POST') as c:
            actor,_=profile_actor(c)
            if actor!='owner':abort(403)
            if request.method=='POST':
                save_school_allowance(c)
                return redirect(url_for('schools.manage',updated=1),303)
            usage=school_storage_usage(c)
            schools=[dict(id=sid,name=name,quota=quota,used=usage.get(sid,0),
                          amount=format(Decimal(quota).scaleb(-6).normalize(),'f'))
                     for sid,name,quota in c.execute('SELECT id,name,quota FROM schools ORDER BY name,id')]
            return school_page('manage','Manage schools',schools=schools,updated=request.args.get('updated')=='1')

    @bp.get('/')
    def home():
        if not g.school_user:return redirect(url_for('schools.login'))
        user=member()
        if user['role']=='applicant':return redirect(url_for('schools.directory'))
        with connection(db) as c:
            school=c.execute('SELECT * FROM schools WHERE id=?',(user['school'],)).fetchone()
            classes=c.execute("""SELECT k.* FROM school_classes k WHERE k.school=? AND
             (?='admin' OR EXISTS(SELECT 1 FROM school_members m WHERE m.class=k.id AND m.person=?))
             ORDER BY k.archived,k.name""",(school['id'],user['role'],user['id'])).fetchall()
            resources=c.execute('SELECT id,title,filename FROM school_resources WHERE school=? ORDER BY title',(school['id'],)).fetchall()
            if user['role']=='student':
                tasks=c.execute("""SELECT t.id,t.title,t.class,t.due,k.name AS class_name,k.archived,w.submitted,w.grade
                    FROM school_tasks t JOIN school_classes k ON k.id=t.class JOIN school_members m ON m.class=k.id
                    LEFT JOIN school_work w ON w.task=t.id AND w.person=m.person
                    WHERE k.school=? AND m.person=? AND (t.target IS NULL OR t.target=m.person)
                    AND (t.cohort IS NULL OR EXISTS (SELECT 1 FROM school_cohort_members g WHERE g.cohort=t.cohort AND g.person=m.person))
                    ORDER BY t.due,t.id""",(school['id'],user['id'])).fetchall()
                notices=c.execute("""SELECT n.body,n.created,k.name AS class_name FROM school_notices n LEFT JOIN school_classes k ON k.id=n.class
                     WHERE n.school=? AND (n.class IS NULL OR EXISTS(SELECT 1 FROM school_members m WHERE m.class=n.class AND m.person=?))
                     ORDER BY n.id DESC LIMIT 20""",(school['id'],user['id'])).fetchall()
                today=int(time.time()//86400)
                return school_page('student',school['name'],classes=classes,resources=resources,tasks=tasks,
                    today=today,notices=notices,upload_limit=upload_mb(c,school['id']))
            people=studies=inquiries=history=[]
            can_appoint=False
            projections={}
            if user['role']=='admin':
                projections={r['id']:r for r in c.execute("""SELECT k.id,k.name,COALESCE(l.student_mb,0) AS cap,COUNT(p.id) AS students
                  FROM school_classes k LEFT JOIN school_class_storage l ON l.class=k.id LEFT JOIN school_members m ON m.class=k.id
                  LEFT JOIN school_people p ON p.id=m.person AND p.role='student' AND p.active=1
                  WHERE k.school=? AND k.archived=0 GROUP BY k.id ORDER BY k.name""",(school['id'],))}
            if user['role']=='admin':
                history=c.execute("""SELECT a.event,a.created,COALESCE(p.name,'Platform owner') AS actor FROM school_audit a
                    LEFT JOIN school_people p ON p.id=a.actor WHERE a.school=? ORDER BY a.id DESC LIMIT 40""",(school['id'],)).fetchall()
                can_appoint=can_appoint_school_admin(c,user)
                people=c.execute("""SELECT p.id,p.name,p.role,p.email,p.active,p.password IS NOT NULL AS activated,
                           EXISTS(SELECT 1 FROM state WHERE name=? || p.id) AS delegated_admin
                    FROM school_people p WHERE p.school=? AND (p.active=1 OR p.role='student') ORDER BY p.role,p.name""",
                    (SCHOOL_ADMIN_DELEGATE,school['id'])).fetchall()
                studies=c.execute('SELECT id,name FROM school_studies WHERE school=?',(school['id'],)).fetchall()
                inquiries=c.execute("""SELECT a.person,a.path,a.status,p.name,p.email,s.name AS study FROM school_applications a
                    JOIN school_people p ON p.id=a.person JOIN school_studies s ON s.id=a.path WHERE a.school=? ORDER BY a.status,p.name""",(school['id'],)).fetchall()
            return school_page('home',school['name'],school=school,classes=classes,resources=resources,history=history,projections=projections,upload_limit=upload_mb(c,school['id']),
                people=people,can_appoint=can_appoint,studies=studies,inquiries=inquiries,used=used_bytes(c,school['id']))

    @bp.post('/storage-and-notices')
    def storage_and_notices():
        user=member('admin')
        sid=user['school']
        with connection(db,True) as c:
            operation=field('action',24)
            if operation=='storage':
                c.execute('INSERT OR REPLACE INTO school_storage_rules VALUES (?,?)',(sid,number('upload_mb',1,8)))
                cid=field('class',64,0)
                if cid:
                    class_for(c,user,cid)
                    c.execute('INSERT OR REPLACE INTO school_class_storage VALUES (?,?)',(cid,number('student_mb',0,100000)))
                audit(c,sid,user['id'],'School storage limits updated')
            elif operation=='notice':
                c.execute('INSERT INTO school_notices(school,body,created) VALUES (?,?,?)',(sid,field('body',1000),time.time()))
                audit(c,sid,user['id'],'Posted school announcement')
            else:abort(400)
        return redirect(url_for('schools.home'),303)

    @bp.post('/name')
    def rename_self():
        user=member('student','applicant')
        with connection(db,True) as c:
            if not c.execute('UPDATE school_people SET name=?,renamed=1 WHERE id=? AND renamed=0',(field('name',48),user['id'])).rowcount:
                abort(409,'You have used your name change. Ask your teacher for help.')
        return redirect(url_for('schools.home'),303)

    @bp.route('/administration',methods=['GET','POST'])
    def administration():
        user=member('admin')
        if request.method=='GET':
            pending=session.get('school_change')
            if not pending:return redirect(url_for('schools.home'))
            return school_page('confirm','Confirm school change',pending=pending)
        action=field('action',24)
        if action=='confirm':
            pending=session.get('school_change')
            if not pending or request.form.get('confirmed')!='1':abort(400)
            consume_code(db,school_change_purpose(pending),user['id'])
            session.pop('school_change',None)
            action=pending['action']
        else:
            if action not in ('add teacher','remove teacher','create class','rename class','archive class','restore class',
                'delete class','assign member','remove member','suspend student','restore student','publish admissions','hide admissions','add study',
                *SCHOOL_ADMIN_CHANGES):abort(400)
            pending={k:field(k,n,0) for k,n in [('target',64),('class',64),('name',120),('description',1500)]}
            pending['action']=action
            if action=='add teacher':pending['email']=email_field()
            if action in SCHOOL_ADMIN_CHANGES:
                with connection(db) as c:
                    pending['name']=school_admin_target(c,user,action,pending['target'])['name']
            session['school_change']=pending
            issue_code(db,mail,user,school_change_purpose(pending),
                       description='changing school administrator access' if action in SCHOOL_ADMIN_CHANGES else None)
            return redirect(url_for('schools.administration'),303)
        sid=user['school']
        with connection(db,True) as c:
            cid=pending['class']
            target=pending['target']
            name=pending['name']
            if action in ('create class','rename class','add study') and not name:abort(400)
            if action=='create class':
                c.execute('INSERT INTO school_classes(id,school,name) VALUES (?,?,?)',(identifier(),sid,name))
            elif action=='add teacher':
                discard_unverified_applicant(c,pending['email'])
                try:c.execute("INSERT INTO school_people(id,school,role,name,email) VALUES (?,?,'teacher',?,?)",(identifier(),sid,name or 'Teacher',pending['email']))
                except sqlite3.IntegrityError:abort(409,'This email already belongs to an active account.')
            elif action in SCHOOL_ADMIN_CHANGES:
                school_admin_target(c,user,action,target)
                marker=SCHOOL_ADMIN_DELEGATE+target
                if action=='appoint administrator':
                    c.execute("UPDATE school_people SET role='admin' WHERE id=? AND school=?",(target,sid))
                    c.execute('INSERT INTO state(name,value) VALUES (?,?)',(marker,'1'))
                else:
                    c.execute("UPDATE school_people SET role='teacher' WHERE id=? AND school=?",(target,sid))
                    c.execute('DELETE FROM state WHERE name=?',(marker,))
                    c.execute('DELETE FROM school_sessions WHERE person=?',(target,))
            elif action=='remove teacher':
                if not c.execute("UPDATE school_people SET active=0 WHERE id=? AND school=? AND role='teacher' AND active=1",(target,sid)).rowcount:abort(404)
                c.execute('DELETE FROM school_sessions WHERE person=?',(target,))
                c.execute('DELETE FROM school_members WHERE person=?',(target,))
            elif action in ('suspend student','restore student'):
                if not c.execute("UPDATE school_people SET active=? WHERE school=? AND id=? AND role='student'",(int(action=='restore student'),sid,target)).rowcount:abort(404)
                c.execute('DELETE FROM school_sessions WHERE person=?',(target,))
            elif action in ('publish admissions','hide admissions'):
                c.execute('UPDATE schools SET public=?,prospectus=? WHERE id=?',(int(action=='publish admissions'),pending['description'],sid))
            elif action=='add study':
                c.execute('INSERT INTO school_studies VALUES (?,?,?)',(identifier(),sid,name))
            else:
                class_for(c,user,cid)
                if action=='delete class':
                    c.execute('DELETE FROM school_classes WHERE id=?',(cid,))
                elif action=='rename class':
                    c.execute('UPDATE school_classes SET name=? WHERE id=?',(name,cid))
                elif action in ('archive class','restore class'):
                    c.execute('UPDATE school_classes SET archived=? WHERE id=?',(int(action=='archive class'),cid))
                else:
                    if not c.execute("SELECT 1 FROM school_people WHERE id=? AND school=? AND active=1 AND role IN ('student','teacher')",(target,sid)).fetchone():abort(404)
                    if action=='assign member':c.execute('INSERT OR IGNORE INTO school_members(class,person) VALUES (?,?)',(cid,target))
                    else:c.execute('DELETE FROM school_members WHERE class=? AND person=?',(cid,target))
            audit(c,sid,user['id'],action+' '+(cid or target))
        return redirect(url_for('schools.home'),303)

    @bp.post('/class/<cid>/invites')
    def invites(cid):
        user=member('admin','teacher')
        with connection(db,True) as c:
            klass=class_for(c,user,cid,manage=True,write=True)
            kind=field('kind',8)
            if kind=='revoke':
                if not c.execute('UPDATE school_invites SET revoked=1 WHERE digest=? AND class=?',(field('invite',64),cid)).rowcount:abort(404)
                return redirect(url_for('schools.classroom',cid=cid),303)
            if kind not in ('class','single'):abort(400)
            if not session.get('school_warned') and request.form.get('ack')!='1':
                return school_page('warning','Keep the invitation private',cid=cid,kind=kind,label=field('label',80),capacity=number('capacity',1,2000) if kind=='class' else 1,cohort=field('cohort',64,0))
            session['school_warned']=True
            capacity=number('capacity',1,2000) if kind=='class' else 1
            label=field('label',80)
            cohort=field('cohort',64,0) or None
            if cohort and not c.execute('SELECT 1 FROM school_cohorts WHERE id=? AND class=?',(cohort,cid)).fetchone():abort(404)
            if kind=='class' and not cohort:
                cohort=identifier()
                try:c.execute('INSERT INTO school_cohorts VALUES (?,?,?)',(cohort,cid,label))
                except sqlite3.IntegrityError:abort(409,'This group already exists. Select it to issue a replacement link.')
            raw=secrets.token_urlsafe(32)
            c.execute('INSERT INTO school_invites(digest,class,label,kind,capacity,cohort,expires) VALUES (?,?,?,?,?,?,?)',
                      (digest(raw),cid,label,kind,capacity,cohort,None if kind=='class' else time.time()+48*3600))
            audit(c,user['school'],user['id'],'Created '+kind+' invitation for '+cid)
            return school_page('invite','Student invitation',url=public_origin()+'/schools/join#'+raw,kind=kind,capacity=capacity,klass=klass)

    @bp.route('/directory',methods=['GET','POST'])
    def directory():
        with connection(db,request.method=='POST') as c:
            if request.method=='POST':
                user=member('applicant','student')
                if not user['email']:abort(403,'Use an independent, email-verified student profile to apply to another school.')
                if request.form.get('share')!='1':abort(400)
                path=field('path',64)
                study=c.execute('SELECT s.school FROM school_studies s JOIN schools k ON k.id=s.school WHERE s.id=? AND k.public=1',(path,)).fetchone()
                if not study:abort(404)
                c.execute('INSERT OR IGNORE INTO school_applications(school,person,path) VALUES (?,?,?)',(study[0],user['id'],path))
                return redirect(url_for('schools.directory'),303)
            selected=request.args.get('school')
            listings=c.execute('SELECT id,name,prospectus FROM schools WHERE public=1 AND (? IS NULL OR id=?) ORDER BY name',(selected,selected)).fetchall()
            studies=c.execute('SELECT s.* FROM school_studies s JOIN schools k ON k.id=s.school WHERE k.public=1 ORDER BY s.name').fetchall()
            mine=c.execute("""SELECT a.status,k.name AS school,t.name AS study FROM school_applications a JOIN schools k ON k.id=a.school
             JOIN school_studies t ON t.id=a.path WHERE a.person=?""",(g.school_user['id'],)).fetchall() if g.school_user else []
            return school_page('directory','Explore study paths',schools=listings,studies=studies,mine=mine)

    @bp.post('/admissions')
    def admissions():
        user=member('admin')
        status=field('status',10)
        if status not in ('accepted','declined','pending'):abort(400)
        with connection(db,True) as c:
            if not c.execute('UPDATE school_applications SET status=? WHERE school=? AND person=? AND path=?',(status,user['school'],field('person',64),field('path',64))).rowcount:abort(404)
        return redirect(url_for('schools.home'),303)

    register_auth(bp,db,mail,csrf)
    @bp.route('/vault',methods=['GET','POST'])
    def confidential_vault():
        member('admin')
        return app.extensions['confidential_vault'].view(school=True)

    register_classwork(bp,db,member,school_page)
    app.register_blueprint(bp)

