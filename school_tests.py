"""Private school integration cases included in the platform's isolated regression suite."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from io import BytesIO
from unittest.mock import patch
import re
import time

from portfolio_hub.schools.store import connection, digest, identifier


class SchoolCases:
    def school_fixture(self):
        sid,cid=identifier(),identifier()
        with connection(self.m.db,True) as c:
            c.execute('INSERT INTO schools(id,name,quota,application) VALUES (?,?,?,?)',(sid,'Example School',5000000,identifier()))
            c.execute('INSERT INTO school_classes(id,school,name) VALUES (?,?,?)',(cid,sid,'First year'))
        return sid,cid

    def school_actor(self,sid,cid,role):
        client=self.m.app.test_client()
        uid,token=identifier(),identifier()
        with connection(self.m.db,True) as c:
            c.execute('INSERT INTO school_people(id,school,role,name,email) VALUES (?,?,?,?,?)',(uid,sid,role,'Test '+role,(uid+'@example.edu') if role in ('teacher','admin','applicant') else None))
            if cid:c.execute('INSERT INTO school_members(class,person) VALUES (?,?)',(cid,uid))
            c.execute('INSERT INTO school_sessions VALUES (?,?,?,?)',(digest(token),uid,time.time()+900,time.time()))
            c.execute('INSERT INTO school_terms VALUES (?,?,?)',(uid,self.m.POLICY_VERSION,time.time()))
        with client.session_transaction() as s:s.update(school_session=token,csrf='token')
        return client,uid

    def school_post(self,client,url,**fields):
        with client.session_transaction() as s:token=s.setdefault('csrf',identifier())
        return client.post(url,data={'csrf':token,**fields})

    def test_school_appoints_additional_administrator_with_confirmed_email(self):
        sid,cid=self.school_fixture()
        foreign_school,foreign_class=self.school_fixture()
        admin,admin_id=self.school_actor(sid,None,'admin')
        teacher,teacher_id=self.school_actor(sid,cid,'teacher')
        _,other_teacher=self.school_actor(sid,cid,'teacher')
        _,foreign_teacher=self.school_actor(foreign_school,foreign_class,'teacher')
        _,student=self.school_actor(sid,cid,'student')
        with connection(self.m.db,True) as c:
            c.execute('UPDATE school_people SET password=? WHERE id IN (?,?,?)',
                      ('fixture-activated-password',teacher_id,other_teacher,foreign_teacher))
        endpoint='/schools/administration'
        home=admin.get('/schools/').data
        self.assertIn(b'Review administrator appointment',home)
        self.assertNotIn(b'Review administrator appointment',teacher.get('/schools/').data)
        with patch.object(self.m,'mail_send') as send:
            for target in (student,foreign_teacher):
                self.assertEqual(self.school_post(admin,endpoint,action='appoint administrator',target=target).status_code,404)
            self.assertEqual(self.school_post(teacher,endpoint,action='appoint administrator',target=other_teacher).status_code,403)
            send.assert_not_called()
            self.assertEqual(self.school_post(admin,endpoint,action='appoint administrator',target=teacher_id).status_code,303)
            self.assertEqual(send.call_args.args[0],admin_id+'@example.edu')
            code=re.search(r' is ([0-9]{8})\.',send.call_args.args[2])[1]
            self.assertNotIn(b'School administration',teacher.get('/schools/').data)
            self.assertEqual(self.school_post(admin,endpoint,action='confirm',code=code,confirmed='1').status_code,303)
            self.assertIn(b'School administration',teacher.get('/schools/').data)
            self.assertIn(b'School administration',admin.get('/schools/').data)
            self.assertEqual(self.school_post(teacher,endpoint,action='appoint administrator',target=other_teacher).status_code,403)
            self.assertEqual(self.school_post(admin,endpoint,action='revoke administrator',target=admin_id).status_code,404)
            self.assertEqual(self.school_post(admin,endpoint,action='revoke administrator',target=teacher_id).status_code,303)
            code=re.search(r' is ([0-9]{8})\.',send.call_args.args[2])[1]
            self.assertEqual(self.school_post(admin,endpoint,action='confirm',code=code,confirmed='1').status_code,303)
        self.assertEqual(teacher.get('/schools/').location,'/schools/login')
        with connection(self.m.db) as c:
            self.assertEqual(c.execute('SELECT role FROM school_people WHERE id=?',(admin_id,)).fetchone()[0],'admin')
            self.assertEqual(c.execute('SELECT role FROM school_people WHERE id=?',(teacher_id,)).fetchone()[0],'teacher')
            self.assertTrue(c.execute('SELECT 1 FROM school_members WHERE class=? AND person=?',(cid,teacher_id)).fetchone())
            events=[row[0] for row in c.execute('SELECT event FROM school_audit WHERE school=? AND actor=?',(sid,admin_id))]
            self.assertIn('appoint administrator '+teacher_id,events)
            self.assertIn('revoke administrator '+teacher_id,events)

    def test_school_seats_and_named_assignment(self):
        sid,cid=self.school_fixture()
        teacher,_=self.school_actor(sid,cid,'teacher')
        url='/schools/class/'+cid
        options=dict(kind='class',label='Design term',capacity='1')
        warning=self.school_post(teacher,url+'/invites',**options)
        self.assertIn(b'Anyone holding',warning.data)
        with connection(self.m.db) as c:self.assertEqual(c.execute('SELECT count(*) FROM school_invites WHERE class=?',(cid,)).fetchone()[0],0)
        invite=self.school_post(teacher,url+'/invites',ack='1',**options)
        key=re.search(rb'/schools/join#([A-Za-z0-9_-]+)',invite.data)[1].decode()
        with connection(self.m.db) as c:
            row=c.execute('SELECT * FROM school_invites WHERE digest=?',(digest(key),)).fetchone()
            self.assertEqual((row['used'],row['expires']),(0,None))
            group=row['cohort']
        self.assertEqual(self.school_post(teacher,url,action='assign',title='Group brief',instructions='Submit a design',cohort=group,due='2090-10-12T12:00').status_code,303)
        outside,_=self.school_actor(sid,cid,'student')
        self.assertNotIn(b'Group brief',outside.get(url).data)
        barrier=Barrier(2,timeout=5)
        def redeem(_):
            client=self.m.app.test_client()
            self.assertEqual(client.get('/schools/join').status_code,200)
            username,password=identifier(),identifier()
            barrier.wait()
            result=self.school_post(client,'/schools/join',key=key,name='School student',username=username,password=password,terms=self.m.POLICY_VERSION,remember='1')
            return result.status_code,client,username,password
        with ThreadPoolExecutor(2) as pool:out=list(pool.map(redeem,range(2)))
        self.assertEqual(sorted(status for status,*_ in out),[303,409])
        student,username,password=next((client,u,p) for status,client,u,p in out if status==303)
        original_hint=student.get_cookie('nx_school_account',path='/schools')
        self.assertTrue(original_hint.http_only)
        self.assertEqual(original_hint.same_site,'Lax')
        self.assertEqual(original_hint.secure,self.m.app.config['SESSION_COOKIE_SECURE'])
        self.assertNotIn(username,original_hint.value)
        self.assertEqual(student.get('/schools/join').location,'/schools/')
        self.assertEqual(self.school_post(student,'/schools/join',key=key).location,'/schools/')
        self.assertEqual(self.school_post(student,'/schools/logout').status_code,303)
        self.assertEqual(student.get('/schools/join').location,'/schools/login')
        self.assertIn(username.encode(),student.get('/schools/login').data)
        self.assertEqual(student.get('/schools/').location,'/schools/login')
        self.assertEqual(student.get('/schools/join?new=1').status_code,200)
        self.assertEqual(self.school_post(student,'/schools/login',username=username,password=password,remember='1').location,'/schools/')
        new_hint=student.get_cookie('nx_school_account',path='/schools')
        self.assertNotEqual(new_hint.value,original_hint.value)
        with connection(self.m.db) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM school_remembered_browsers WHERE digest=?',
                                        (digest(original_hint.value),)).fetchone())
            self.assertEqual(c.execute('SELECT used FROM school_invites WHERE digest=?',(digest(key),)).fetchone()[0],1)
        page=student.get(url)
        self.assertEqual(page.status_code,200)
        self.assertIn(b'Group brief',page.data)
        self.assertEqual(student.get('/api/community').status_code,403)
        self.assertEqual(student.get('/').location,'/schools/')
        self.assertEqual(self.school_post(student,url+'/invites',**options).status_code,403)
        second=self.school_post(teacher,url+'/invites',kind='single',label='Extra',cohort=group)
        self.assertIn(b'/schools/join#',second.data)
        with connection(self.m.db,True) as c:
            single=c.execute("SELECT * FROM school_invites WHERE class=? AND kind='single'",(cid,)).fetchone()
            self.assertAlmostEqual(single['expires']-time.time(),48*3600,delta=8)
            self.assertEqual(single['cohort'],group)
            c.execute('UPDATE school_invites SET expires=0 WHERE digest=?',(single['digest'],))
        expired=re.search(rb'/schools/join#([A-Za-z0-9_-]+)',second.data)[1].decode()
        self.assertEqual(self.school_post(self.client,'/schools/join',key=expired,name='Extra',username=identifier(),password=identifier(),terms=self.m.POLICY_VERSION).status_code,409)
        self.assertEqual(self.school_post(student,'/schools/name',name='Chosen').status_code,303)
        self.assertEqual(self.school_post(student,'/schools/name',name='Again').status_code,409)
        self.school_post(student,'/schools/logout')
        self.assertEqual(self.school_post(student,'/schools/login',action='forget-browser').status_code,303)
        self.assertIsNone(student.get_cookie('nx_school_account',path='/schools'))
        self.assertEqual(student.get('/schools/join').status_code,200)
        with connection(self.m.db) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM school_remembered_browsers WHERE digest=?',
                                        (digest(new_hint.value),)).fetchone())

    def test_school_work_files_privacy_archive_and_capacity(self):
        sid,cid=self.school_fixture()
        teacher,_=self.school_actor(sid,cid,'teacher')
        student,uid=self.school_actor(sid,cid,'student')
        peer,_=self.school_actor(sid,cid,'student')
        other_id,other_class=self.school_fixture()
        other,_=self.school_actor(other_id,other_class,'admin')
        url='/schools/class/'+cid
        self.assertEqual(other.get(url).status_code,404)
        self.assertEqual(self.school_post(teacher,url,action='assign',title='Private work',instructions='Submit',student=uid,due='2090-01-01T10:00').status_code,303)
        with connection(self.m.db) as c:task=c.execute('SELECT id FROM school_tasks WHERE class=?',(cid,)).fetchone()[0]
        self.assertNotIn(b'Private work',peer.get(url).data)
        from zipfile import ZipFile
        from PIL import Image
        preview=BytesIO()
        Image.new('RGB',(2,2),'white').save(preview,format='PNG')
        doc=BytesIO()
        with ZipFile(doc,'w') as package:
            package.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
            package.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
            package.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Exercise</w:t></w:r></w:p></w:body></w:document>')
            package.writestr('word/media/image1.png',preview.getvalue())
        scan=self.m.upload_scan
        with patch.dict(self.m.os.environ,{'NEXOVIA_CLAMAV_HOST':'127.0.0.1'}),patch.object(scan,'check_stream',side_effect=scan.ScanRejected()):
            denied=self.school_post(student,url,action='submit ',task=task,body='Document',document=(BytesIO(doc.getvalue()),'exercise.docx'))
            self.assertEqual(denied.status_code,422)
            self.assertIn(b'Upload blocked',denied.data)
            with connection(self.m.db) as c:
                self.assertFalse(c.execute('SELECT 1 FROM school_work WHERE task=?',(task,)).fetchone())
        self.assertEqual(self.school_post(student,url,action='submit',task=task,body='Document',document=(BytesIO(doc.getvalue()),'exercise.docx')).status_code,303)
        with connection(self.m.db,True) as c:c.execute('UPDATE schools SET quota=1 WHERE id=?',(sid,))
        self.assertEqual(self.school_post(teacher,'/schools/resources',title='Over quota',document=(BytesIO(doc.getvalue()),'exercise.docx')).status_code,409)
        with connection(self.m.db,True) as c:c.execute('UPDATE schools SET quota=5000000 WHERE id=?',(sid,))
        from openpyxl import Workbook
        buffer=BytesIO()
        workbook=Workbook()
        workbook.active['A1']='School exercise'
        workbook.save(buffer)
        data=buffer.getvalue()
        self.assertEqual(self.school_post(student,url,action='submit',task=task,body='My answer',document=(BytesIO(data),'answer.xlsx')).status_code,303)
        self.assertEqual(self.school_post(teacher,url,action='grade',task=task,student=uid,grade=85,feedback='Good work').status_code,303)
        self.assertIn(b'85/100',student.get(url).data)
        self.assertIn(b'Completed assignments',student.get('/schools/').data)
        self.assertIn(b'Private work',student.get('/schools/').data)
        self.assertNotIn(b'My answer',teacher.get(url).data)
        self.assertIn(b'My answer',teacher.get(url+'?assignment='+task).data)
        example=url+'/example/'+task+'/'+uid
        self.assertIn(b'My answer',teacher.get(example).data)
        self.assertNotIn(b'Good work',teacher.get(example).data)
        self.assertEqual(peer.get(example).status_code,403)
        self.assertEqual(other.get(example).status_code,404)
        self.assertEqual(self.school_post(student,'/schools/storage-and-notices',action='storage',upload_mb=8).status_code,403)
        admin,_=self.school_actor(sid,cid,'admin')
        self.assertEqual(self.school_post(admin,'/schools/storage-and-notices',action='storage',upload_mb=1,student_mb=2,**{'class':cid}).status_code,303)
        with self.school_post(student,url,action='submit',task=task,body='Large',document=(BytesIO(b'x'*(1024*1024+1)),'big.xlsx')) as oversized:
            oversized.request.input_stream.close()
            self.assertEqual(oversized.status_code,413)
        self.assertEqual(self.school_post(teacher,url,action='class notice',body='Bring your notes').status_code,303)
        self.assertIn(b'Bring your notes',student.get('/schools/').data)
        self.assertNotIn(b'Bring your notes',other.get('/schools/').data)
        video=(self.m.ROOT/'static'/'intro'/'nexovia-tour.mp4').read_bytes()
        with self.school_post(student,url,action='submit',task=task,body='Video',document=(BytesIO(video),'answer.mp4')) as denied:
            denied.request.input_stream.close()
            self.assertEqual(denied.status_code,400)
        self.assertEqual(self.school_post(teacher,url,action='assign',title='Video exercise',instructions='Submit a video',due='2089-01-01T10:00',video='1').status_code,303)
        with connection(self.m.db) as c:
            video_task=c.execute("SELECT id FROM school_tasks WHERE class=? AND title='Video exercise'",(cid,)).fetchone()[0]
        with self.school_post(student,url,action='submit',task=video_task,body='Video',document=(BytesIO(video),'answer.mp4')) as accepted:
            accepted.request.input_stream.close()
            self.assertEqual(accepted.status_code,303)
        with student.get(url+'/work/'+video_task+'/'+uid) as movie:
            self.assertTrue(movie.headers['Content-Disposition'].startswith('attachment'))
            self.assertEqual(movie.data,video)
        download=url+'/work/'+task+'/'+uid
        self.assertEqual(student.get(download).data,data)
        self.assertEqual(peer.get(download).status_code,404)
        self.assertEqual(other.get(download).status_code,404)
        self.assertEqual(self.school_post(student,url,action='submit',task=task,body='Update',document=(BytesIO(b'image'),'picture.png')).status_code,400)
        self.assertEqual(self.school_post(teacher,'/schools/resources',title='Workbook',document=(BytesIO(data),'class.xlsx')).status_code,303)
        with connection(self.m.db) as c:rid=c.execute('SELECT id FROM school_resources WHERE school=?',(sid,)).fetchone()[0]
        self.assertEqual(student.get('/schools/resources/'+rid).data,data)
        self.assertEqual(other.get('/schools/resources/'+rid).status_code,404)
        self.assertEqual(self.school_post(teacher,url,action='create event',title='Studio lab',kind='Keuzedeel',capacity=1,due='2090-01-01T10:00').status_code,303)
        with connection(self.m.db,True) as c:
            eid=c.execute('SELECT id FROM school_events WHERE class=?',(cid,)).fetchone()[0]
            c.execute('UPDATE school_tasks SET due=0 WHERE id=?',(task,))
        self.assertEqual(self.school_post(student,url,action='submit',task=task,body='Late').status_code,409)
        for pupil,expected in [(student,303),(student,303),(peer,409)]:
            self.assertEqual(self.school_post(pupil,url,action='register',event=eid).status_code,expected)
        self.assertEqual(self.school_post(student,url+'/chat',body='When is class?').status_code,303)
        self.assertEqual(teacher.get(url+'/chat').json['messages'][0]['body'],'When is class?')
        with connection(self.m.db,True) as c:c.execute('UPDATE school_classes SET archived=1 WHERE id=?',(cid,))
        self.assertEqual(self.school_post(student,url+'/chat',body='Another message').status_code,409)
        self.assertIn(b'Archived class',student.get(url).data)

    def test_school_staff_verification_and_prospectus(self):
        sid,cid=self.school_fixture()
        admin,aid=self.school_actor(sid,cid,'admin')
        issued=[]
        def mail(address,subject,body):issued.append(re.search(r'\b(\d{8})\b',body)[1])
        with patch.object(self.m,'mail_send',side_effect=mail):
            self.assertEqual(self.school_post(admin,'/schools/administration',action='publish admissions',description='Welcome applicants').status_code,303)
            self.assertNotIn(b'Welcome applicants',self.client.get('/schools/directory').data)
            self.assertIn(b'Confirm',admin.get('/schools/administration').data)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed='1',code=issued[-1]).status_code,303)
            self.assertIn(b'Welcome applicants',self.client.get('/schools/directory').data)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='add study',name='Architecture').status_code,303)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed='1',code=issued[-1]).status_code,303)
            with connection(self.m.db) as c:path=c.execute('SELECT id FROM school_studies WHERE school=?',(sid,)).fetchone()[0]
            applicant,_=self.school_actor(None,None,'applicant')
            self.assertEqual(self.school_post(applicant,'/schools/directory',path=path,share='1').status_code,303)
            self.assertIn(b'Architecture',admin.get('/schools/').data)
            self.assertEqual(applicant.get('/schools/class/'+cid).status_code,403)
            email=identifier()+'@example.edu'
            self.assertEqual(self.school_post(admin,'/schools/administration',action='add teacher',email=email).status_code,303)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed='1',code=issued[-1]).status_code,303)
            staff=self.m.app.test_client()
            self.assertEqual(self.school_post(staff,'/schools/setup',email=email).status_code,303)
            username=identifier()
            password=identifier()
            self.assertEqual(self.school_post(staff,'/schools/verify',code=issued[-1],username=username,password=password,name='Ms Test',terms=self.m.POLICY_VERSION).status_code,303)
            self.assertIn(b'Ms Test',staff.get('/schools/').data)
            self.assertEqual(staff.get('/schools/class/'+cid).status_code,404)
            self.school_post(staff,'/schools/logout')
            self.assertEqual(self.school_post(staff,'/schools/login',username=username,password=password).location,'/schools/verify')
            self.assertEqual(staff.get('/schools/').location,'/schools/login')
            self.assertEqual(self.school_post(staff,'/schools/verify',code=issued[-1]).status_code,303)
            self.assertIn(b'Ms Test',staff.get('/schools/').data)


    def test_school_application_manager_approval_is_scoped(self):
        from portfolio_hub.features.helpdesk import support_tables
        manager_id=identifier()
        manager=self.make_creator_session(manager_id,('inbox',))
        moderator_id=identifier()
        moderator=self.make_creator_session(moderator_id,('inbox',))
        application=identifier()
        with connection(self.m.db,True) as c:
            support_tables(c)
            self.m.account_overrides(c,moderator_id)
            c.execute('INSERT INTO account_overrides VALUES (?,?)',(moderator_id,'{"staff":"mod"}'))
            c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',(application,'visitor:test','School application','School application fixture',time.time(),time.time(),'open',1))
        route='/schools/provision'
        form=dict(application=application,email=identifier()+'@example.edu',name='School approval fixture',quota=100,confirmed=1)
        self.assertEqual(self.school_post(moderator,route,**form).status_code,403)
        self.assertEqual(moderator.get(route).status_code,403)
        self.assertEqual(manager.get('/schools/manage').status_code,403)
        self.assertEqual(moderator.get('/schools/manage').status_code,403)
        with connection(self.m.db,True) as c:c.execute('UPDATE managers SET permissions=? WHERE kid=?',('[]',manager_id))
        self.assertTrue(manager.get('/api/management-dashboard').json['school_only'])
        page=manager.get(route)
        self.assertEqual(page.status_code,200)
        self.assertNotIn(b'Student moderation ID',page.data)
        with manager.session_transaction() as state:state['mfa_at']=time.time()-301
        self.assertEqual(self.school_post(manager,route,**form).status_code,403)
        with manager.session_transaction() as state:state['mfa_at']=time.time()
        self.assertEqual(self.school_post(manager,route,**form).status_code,303)
        self.assertEqual(self.school_post(manager,route,**form).status_code,409)
        with connection(self.m.db) as c:
            school=c.execute('SELECT id FROM schools WHERE application=?',(application,)).fetchone()[0]
            self.assertEqual(c.execute('SELECT actor FROM school_audit WHERE school=?',(school,)).fetchone()[0],manager_id)
            self.assertEqual(c.execute('SELECT status FROM support_requests WHERE id=?',(application,)).fetchone()[0],'approved')
        self.assertEqual(self.school_post(manager,route,action='quota',school=school,quota=500,confirmed=1).status_code,403)

    def test_school_provision_and_confirmed_removal(self):
        from portfolio_hub.features.helpdesk import support_tables
        self.seed(True)
        aid=identifier()
        with connection(self.m.db,True) as c:
            support_tables(c)
            c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',(aid,'visitor:test','School application','Official institution',time.time(),time.time(),'open',1))
        fields=dict(application=aid,email=identifier()+'@example.edu',name='School Pilot',quota=100,confirmed='1')
        guest=self.m.app.test_client()
        self.assertEqual(self.school_post(guest,'/schools/provision',**fields).status_code,403)
        self.assertEqual(self.school_post(self.client,'/schools/provision',**fields).status_code,303)
        self.assertEqual(self.school_post(self.client,'/schools/provision',**fields).status_code,409)
        with connection(self.m.db,True) as c:
            school=c.execute('SELECT id,public,quota FROM schools WHERE application=?',(aid,)).fetchone()
            self.assertEqual((school['public'],school['quota']),(0,100000000))
            sid=school['id'];cid=identifier()
            c.execute('INSERT INTO school_classes(id,school,name) VALUES (?,?,?)',(cid,sid,'Records'))
        self.assertEqual(self.school_post(self.client,'/schools/provision',action='quota',school=sid,quota=125,confirmed=1).status_code,303)
        self.assertEqual(guest.get('/schools/manage').status_code,403)
        self.assertEqual(self.school_post(self.client,'/schools/manage',school=sid,quota='2',quota_unit='TB',confirmed=1).status_code,303)
        self.assertIn(b'2 TB',self.client.get('/schools/manage').data)
        admin,_=self.school_actor(sid,cid,'admin')
        teacher,tid=self.school_actor(sid,cid,'teacher')
        student,uid=self.school_actor(sid,cid,'student')
        url='/schools/class/'+cid
        self.assertEqual(self.school_post(teacher,url,action='mute class chat',student=uid).status_code,303)
        self.assertEqual(self.school_post(student,url+'/chat',body='Muted').status_code,403)
        self.assertEqual(self.school_post(teacher,url,action='restore class chat',student=uid).status_code,303)
        issued=[]
        with patch.object(self.m,'mail_send',side_effect=lambda a,s,b:issued.append(re.search(r'\b(\d{8})\b',b)[1])):
            self.assertEqual(self.school_post(admin,'/schools/administration',action='remove teacher',target=tid).status_code,303)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed=1,code='incorrect').status_code,403)
            self.assertEqual(teacher.get(url).status_code,200)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed=1,code=issued[-1]).status_code,303)
            self.assertEqual(teacher.get(url).status_code,403)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='delete class',**{'class':cid}).status_code,303)
            self.assertEqual(self.school_post(admin,'/schools/administration',action='confirm',confirmed=1,code=issued[-1]).status_code,303)
            self.assertEqual(student.get(url).status_code,404)
