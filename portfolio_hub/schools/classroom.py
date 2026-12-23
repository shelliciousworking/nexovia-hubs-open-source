"""Class-bound assignments, shared school documents, electives and chat."""
from datetime import datetime, timezone
from io import BytesIO
import time

from flask import abort, jsonify, redirect, request, send_file, url_for
from .store import audit, class_for, connection, field, identifier, number, used_bytes, upload_mb, class_storage, student_bytes
from .documents import read_document
from .auth import throttle
from portfolio_hub.upload_scan import scan_upload


def deadline():
    try:value=datetime.fromisoformat(field('due',32)).replace(tzinfo=timezone.utc).timestamp()
    except (ValueError,OverflowError,OSError):abort(400,'Enter a UTC deadline.')
    if value<=time.time():abort(400,'The deadline must be in the future.')
    return value


def register_classwork(bp,db,member,page):
    def scan_document(user, cid=None):
        file=request.files.get('document')
        if not file or not file.filename:return
        # Never wait for the scanner while holding the database writer lock.
        with connection(db) as check:
            if cid is not None:class_for(check,user,cid,write=True)
            maximum=upload_mb(check,user['school'])*1024*1024
        scan_upload(file,maximum)

    @bp.app_template_filter('school_time')
    def school_time(value):
        return datetime.fromtimestamp(value,timezone.utc).strftime('%d %b %Y, %H:%M UTC')

    @bp.route('/class/<cid>',methods=['GET','POST'])
    def classroom(cid):
        user=member('admin','teacher','student')
        staff=user['role'] in ('admin','teacher')
        if request.method=='POST' and not staff and field('action',24)=='submit':
            scan_document(user,cid)
        with connection(db,request.method=='POST') as c:
            klass=class_for(c,user,cid,write=request.method=='POST')
            roster=c.execute("""SELECT p.id,p.name,p.role,m.muted FROM school_members m JOIN school_people p ON p.id=m.person
             WHERE m.class=? AND p.active=1 ORDER BY p.name""",(cid,)).fetchall() if staff else []
            upload_limit=upload_mb(c,user['school'])
            pupil_limit=class_storage(c,cid)
            cohorts=c.execute('SELECT * FROM school_cohorts WHERE class=? ORDER BY name',(cid,)).fetchall()
            groups=c.execute('SELECT m.* FROM school_cohort_members m JOIN school_cohorts h ON h.id=m.cohort WHERE h.class=?',(cid,)).fetchall()
            my_groups={r['cohort'] for r in groups if r['person']==user['id']}
            if request.method=='POST':
                audience=field('cohort',64,0) or None
                if audience and audience not in {h['id'] for h in cohorts}:abort(404)
                action=field('action',24)
                if action in ('assign','create event','rename student','adjust seats','rename invitation','grade','moderate chat','class notice','mute class chat','restore class chat') and not staff:abort(403)
                if action=='assign':
                    target=field('student',64,0) or None
                    if target and target not in {r['id'] for r in roster if r['role']=='student'}:abort(404)
                    if target and audience:abort(400,'Choose a student or a named group.')
                    task_id=identifier()
                    c.execute('INSERT INTO school_tasks(id,class,title,instructions,due,target,cohort) VALUES (?,?,?,?,?,?,?)',
                      (task_id,cid,field('title',100),field('instructions',4000),deadline(),target,audience))
                    if request.form.get('video')=='1':c.execute('INSERT INTO school_task_video VALUES (?)',(task_id,))
                elif action=='class notice':
                    c.execute('INSERT INTO school_notices(school,class,body,created) VALUES (?,?,?,?)',(user['school'],cid,field('body',1000),time.time()))
                elif action=='create event':
                    kind=field('kind',16)
                    if kind not in ('Event','Keuzedeel','Study path'):abort(400)
                    c.execute('INSERT INTO school_events VALUES (?,?,?,?,?,?,?)',(identifier(),cid,field('title',100),kind,number('capacity',1,2000),deadline(),audience))
                elif action=='rename student':
                    student=field('student',64)
                    if student not in {r['id'] for r in roster if r['role']=='student'}:abort(404)
                    c.execute('UPDATE school_people SET name=? WHERE id=?',(field('name',48),student))
                    audit(c,user['school'],user['id'],'Updated student display name '+student)
                elif action=='rename invitation':
                    invite=c.execute('SELECT cohort,kind FROM school_invites WHERE class=? AND digest=?',(cid,field('invite',64))).fetchone()
                    if not invite:abort(404)
                    label=field('label',80)
                    if invite['kind']=='class' and invite['cohort']:
                        if c.execute('SELECT 1 FROM school_cohorts WHERE class=? AND name=? AND id!=?',(cid,label,invite['cohort'])).fetchone():abort(409,'This group name is already in use.')
                        c.execute('UPDATE school_cohorts SET name=? WHERE id=?',(label,invite['cohort']))
                        c.execute("UPDATE school_invites SET label=? WHERE cohort=? AND kind='class'",(label,invite['cohort']))
                    else:c.execute('UPDATE school_invites SET label=? WHERE class=? AND digest=?',(label,cid,field('invite',64)))
                elif action in ('mute class chat','restore class chat'):
                    student=field('student',64)
                    if student not in {r['id'] for r in roster if r['role']=='student'}:abort(404)
                    c.execute('UPDATE school_members SET muted=? WHERE class=? AND person=?',(int(action=='mute class chat'),cid,student))
                    audit(c,user['school'],user['id'],action+' '+student+' '+cid)
                elif action=='adjust seats':
                    if not c.execute("""UPDATE school_invites SET capacity=? WHERE class=? AND digest=? AND used<=? AND
                      kind='class' AND revoked=0""",(number('capacity',1,2000),cid,field('invite',64),number('capacity',1,2000))).rowcount:
                        abort(409,'The limit must cover every account already created.')
                elif action in ('submit','grade'):
                    task=c.execute('SELECT * FROM school_tasks WHERE class=? AND id=?',(cid,field('task',64))).fetchone()
                    if not task:abort(404)
                    if action=='grade':
                        if not c.execute('UPDATE school_work SET grade=?,feedback=? WHERE task=? AND person=?',
                            (number('grade',0,100),field('feedback',1500,0),task['id'],field('student',64))).rowcount:abort(404)
                    else:
                        if staff or task['target'] and task['target']!=user['id'] or task['cohort'] and task['cohort'] not in my_groups:abort(403)
                        if time.time()>=task['due']:abort(409,'The deadline has passed.')
                        text=field('body',12000,0)
                        allow_video=bool(c.execute('SELECT 1 FROM school_task_video WHERE task=?',(task['id'],)).fetchone())
                        from portfolio_hub.features.storage_capacity import pause_writes
                        pause_writes(c)
                        filename,data=read_document(request.files.get('document'),upload_limit*1024*1024,allow_video)
                        old=c.execute('SELECT filename,length(document),length(CAST(body AS BLOB)) FROM school_work WHERE person=? AND task=?',(user['id'],task['id'])).fetchone()
                        if not text and not filename and not (old and old[0]):abort(400,'Add a document or a written answer.')
                        delta=len(text.encode())-(old[2] if old else 0)
                        if data:delta+=len(data)-((old[1] or 0) if old else 0)
                        if pupil_limit and delta>0 and student_bytes(c,cid,user['id'])+delta>pupil_limit*1024*1024:
                            abort(409,'You reached your storage allowance for this class.')
                        check_quota(c,user['school'],delta)
                        c.execute("""INSERT INTO school_work VALUES (?,?,?,?,?,?,NULL,NULL) ON CONFLICT(task,person)
                          DO UPDATE SET body=excluded.body,filename=COALESCE(excluded.filename,school_work.filename),
                          document=COALESCE(excluded.document,school_work.document),submitted=excluded.submitted,grade=NULL,feedback=NULL""",
                          (task['id'],user['id'],text,filename,data,time.time()))
                elif action in ('register','withdraw'):
                    if staff:abort(403)
                    eid=field('event',64)
                    event=c.execute('SELECT * FROM school_events WHERE id=? AND class=?',(eid,cid)).fetchone()
                    if not event or event['cohort'] and event['cohort'] not in my_groups:abort(404)
                    if time.time()>=event['deadline']:abort(409,'Registration has closed.')
                    if action=='withdraw':c.execute('DELETE FROM school_bookings WHERE event=? AND person=?',(eid,user['id']))
                    elif not c.execute('SELECT 1 FROM school_bookings WHERE event=? AND person=?',(eid,user['id'])).fetchone():
                        if c.execute('SELECT count(*) FROM school_bookings WHERE event=?',(eid,)).fetchone()[0]>=event['capacity']:abort(409,'All places are taken.')
                        c.execute('INSERT INTO school_bookings VALUES (?,?)',(eid,user['id']))
                elif action=='moderate chat':
                    if not c.execute('DELETE FROM school_chat WHERE id=? AND class=?',(number('message',1,2**63-1),cid)).rowcount:abort(404)
                    audit(c,user['school'],user['id'],'Removed class chat message')
                else:abort(400)
                return redirect(url_for('schools.classroom',cid=cid),303)
            selected=request.args.get('assignment' if staff else 'task','')
            tasks=c.execute("""SELECT *,EXISTS(SELECT 1 FROM school_task_video v WHERE v.task=school_tasks.id) AS video FROM school_tasks WHERE class=? AND (? OR target IS NULL OR target=?) ORDER BY due""",(cid,staff,user['id'])).fetchall()
            work=c.execute("""SELECT w.task,w.person,w.body,w.filename,w.submitted,w.grade,w.feedback,p.name
              FROM school_work w JOIN school_tasks t ON t.id=w.task JOIN school_people p ON p.id=w.person WHERE t.class=? AND ((? AND t.id=?) OR (NOT ? AND w.person=? AND (t.target IS NULL OR t.target=?)))""",
              (cid,staff,selected,staff,user['id'],user['id'])).fetchall()
            invites=c.execute('SELECT * FROM school_invites WHERE class=? ORDER BY rowid DESC',(cid,)).fetchall() if staff else []
            events=c.execute("""SELECT e.*,(SELECT count(*) FROM school_bookings WHERE event=e.id) AS taken,
              EXISTS(SELECT 1 FROM school_bookings WHERE event=e.id AND person=?) AS booked FROM school_events e WHERE class=? ORDER BY deadline""",(user['id'],cid)).fetchall()
            bookings=c.execute("""SELECT b.event,p.name FROM school_bookings b JOIN school_events e ON e.id=b.event JOIN school_people p ON p.id=b.person WHERE e.class=? ORDER BY p.name""",(cid,)).fetchall() if staff else []
            return page('classroom',klass['name'],klass=klass,staff=staff,roster=roster,tasks=[t for t in tasks if staff or not t['cohort'] or t['cohort'] in my_groups],work=work,invites=invites,
                        selected=selected,upload_limit=upload_limit,pupil_limit=pupil_limit,events=[e for e in events if staff or not e['cohort'] or e['cohort'] in my_groups],bookings=bookings,cohorts=cohorts,groups=groups,now=time.time())

    @bp.route('/class/<cid>/chat',methods=['GET','POST'])
    def chat(cid):
        user=member('admin','teacher','student')
        if request.method=='POST':throttle(db,'chat:'+user['id'],15,60)
        with connection(db,request.method=='POST') as c:
            class_for(c,user,cid,write=request.method=='POST')
            if request.method=='POST':
                if c.execute('SELECT 1 FROM school_members WHERE class=? AND person=? AND muted=1',(cid,user['id'])).fetchone():abort(403,'Your teacher has paused your class chat access.')
                from portfolio_hub.features.storage_capacity import pause_writes
                pause_writes(c)
                c.execute('INSERT INTO school_chat(class,person,body,created) VALUES (?,?,?,?)',(cid,user['id'],field('body',1200),time.time()))
                return redirect(url_for('schools.classroom',cid=cid)+'#chat',303)
            after=request.args.get('after',type=int)
            sql="""SELECT m.id,m.body,p.name,p.role FROM school_chat m JOIN school_people p ON p.id=m.person WHERE m.class=?"""
            if after is None:
                rows=list(reversed(c.execute(sql+' ORDER BY m.id DESC LIMIT 50',(cid,)).fetchall()))
            else:rows=c.execute(sql+' AND m.id>? ORDER BY m.id LIMIT 50',(cid,after)).fetchall()
            return jsonify(messages=[dict(r) for r in rows])

    def check_quota(c,sid,delta):
        limit=c.execute('SELECT quota FROM schools WHERE id=?',(sid,)).fetchone()[0]
        if delta>0 and used_bytes(c,sid)+delta>limit:abort(409,'School storage is full. Contact your administrator.')

    @bp.post('/resources')
    def resources():
        user=member('teacher','admin')
        if not request.form.get('remove'):scan_document(user)
        with connection(db,True) as c:
            if request.form.get('remove'):
                if user['role']!='admin':abort(403)
                if not c.execute('DELETE FROM school_resources WHERE id=? AND school=?',(field('remove',64),user['school'])).rowcount:abort(404)
            else:
                from portfolio_hub.features.storage_capacity import pause_writes
                pause_writes(c)
                filename,data=read_document(request.files.get('document'),upload_mb(c,user['school'])*1024*1024)
                if not data:abort(400)
                check_quota(c,user['school'],len(data))
                c.execute('INSERT INTO school_resources VALUES (?,?,?,?,?)',(identifier(),user['school'],field('title',100),filename,data))
        return redirect(url_for('schools.home'),303)

    @bp.get('/resources/<rid>')
    def resource(rid):
        user=member('student','teacher','admin')
        with connection(db) as c:
            row=c.execute('SELECT filename,document FROM school_resources WHERE id=? AND school=?',(rid,user['school'])).fetchone()
            if not row:abort(404)
            response = send_file(BytesIO(row[1]), as_attachment=True, download_name=row[0])
            response.headers['Cache-Control'] = 'private, no-store'
            return response

    @bp.get('/class/<cid>/example/<task>/<student>')
    def example(cid,task,student):
        user=member('admin','teacher')
        with connection(db) as c:
            klass=class_for(c,user,cid,manage=True)
            row=c.execute("""SELECT t.title,w.body FROM school_work w JOIN school_tasks t ON t.id=w.task
                WHERE t.class=? AND t.id=? AND w.person=?""",(cid,task,student)).fetchone()
            if not row:abort(404)
            return page('example','Assignment example',assignment=row,klass=klass)

    @bp.get('/class/<cid>/work/<task>/<student>')
    def download_work(cid,task,student):
        user=member('student','teacher','admin')
        with connection(db) as c:
            class_for(c,user,cid)
            if user['role']=='student' and user['id']!=student:abort(404)
            row=c.execute("""SELECT w.filename,w.document FROM school_work w JOIN school_tasks t ON t.id=w.task
              WHERE t.class=? AND w.task=? AND w.person=? AND (?!='student' OR ((t.target IS NULL OR t.target=?) AND (t.cohort IS NULL OR EXISTS (SELECT 1 FROM school_cohort_members m WHERE m.cohort=t.cohort AND m.person=w.person))))""",(cid,task,student,user['role'],user['id'])).fetchone()
            if not row or not row[0]:abort(404)
            response = send_file(BytesIO(row[1]), as_attachment=True, download_name=row[0])
            response.headers['Cache-Control'] = 'private, no-store'
            return response

