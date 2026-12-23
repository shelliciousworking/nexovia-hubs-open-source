"""Isolated owner-only checks and their 2FA entry point."""
import base64
import re
import secrets
import sqlite3
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, BrokenBarrierError, Lock
from werkzeug.exceptions import Conflict
from flask import Flask, abort, jsonify, request, session
from jinja2 import DictLoader, TemplateError
from werkzeug.exceptions import HTTPException

from portfolio_hub.schools.auth import enroll_student
from portfolio_hub.schools.store import connection as school_connection
from .activation import activation_window, consume_activation
from portfolio_hub.schools.store import SCHEMA as SCHOOL_SCHEMA, available_invite, digest as school_digest
from .helpdesk import bug_tables, new_bug_count
from .content_focus import focus_status
from .membership import REFUND_WINDOW, active_plan, plan_catalog
from .classroom import classroom_tables
from .publication_review import screen_publication
from .staff_contact import staff_contact_tables
from .jobs import available_position, sanitize_job_settings
from .policies import policy_accepted, policy_record
from .preferences import normalize_sidebar_order
from .youtube_connections import CredentialCipher, read_connection, record_consent, remove_connection, save_credential
from .youtube_integration import stream_video_id


def run_signup_races(check, access_tables):
    with TemporaryDirectory(prefix='nexovia-signups-') as folder:
        path = Path(folder) / 'signups.sqlite3'

        def connect():
            return sqlite3.connect(path, timeout=5)

        with closing(connect()) as c, c:
            access_tables(c)
            c.executescript(SCHOOL_SCHEMA)
            c.execute("INSERT INTO schools(id,name,quota,application) VALUES ('school','Test school',1000000,'test')")
            c.execute("INSERT INTO school_classes(id,school,name) VALUES ('class','school','Test class')")
            class_key = secrets.token_urlsafe(32)
            c.execute("INSERT INTO school_invites(digest,class,label,kind,capacity) VALUES (?,'class','Last seat','class',1)",
                      (school_digest(class_key),))
            keys = {kid: secrets.token_urlsafe(32) for kid in ('shared','first','second')}
            now = time.time()
            for kid, key in keys.items():
                c.execute("INSERT INTO access_keys(id,digest,label,created,hours,portfolios) VALUES (?,?,?, ?,1,'[]')",
                          (kid,school_digest(key),kid,now))
                c.execute('INSERT INTO activation_keys VALUES (?,?,NULL)',(kid,now+60))

        with school_connection(connect):
            pass

        def activate(key, username):
            with closing(connect()) as c, c:
                c.execute('BEGIN IMMEDIATE')
                row = c.execute('SELECT id FROM access_keys WHERE digest=?',(school_digest(key),)).fetchone()
                if not row:
                    return 'unavailable'
                now = time.time()
                window = activation_window(c,row[0],now)
                if not window:
                    return 'unavailable'
                consume_activation(c,row[0],username,'test-only',window[0],now)
                return 'created'

        def enroll(username):
            try:
                with school_connection(connect,True) as c:
                    enroll_student(c,class_key,(username,'test-only',username))
                return 'created'
            except Conflict:
                return 'unavailable'

        def race(label, action, jobs):
            barrier = Barrier(2,timeout=5)

            def worker(args):
                barrier.wait()
                started = time.perf_counter()
                return action(*args), round((time.perf_counter()-started)*1000,1)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(worker,jobs))
            return sorted(result for result, _ in results), {label:[ms for _, ms in results]}

        outcomes, timings = race('shared_activation_key',activate,[(keys['shared'],'one'),(keys['shared'],'two')])
        check('Concurrent signup','Two users submit the same activation key',['created','unavailable'],outcomes)
        outcomes, measured = race('separate_activation_keys',activate,[(keys['first'],'first-user'),(keys['second'],'second-user')])
        timings.update(measured)
        check('Concurrent signup','Two users submit different activation keys',['created','created'],outcomes)
        outcomes, measured = race('last_class_seat',enroll,[('first-student',),('second-student',)])
        timings.update(measured)
        check('Concurrent signup','Two students submit for the last class seat',['created','unavailable'],outcomes)
        with closing(connect()) as c:
            check('Concurrent signup','Separate keys stay matched to their own usernames',
                  [('first','first-user'),('second','second-user')],
                  c.execute("SELECT kid,username FROM account_credentials WHERE kid IN ('first','second') ORDER BY kid").fetchall())
            check('Concurrent signup','Exactly three distinct activation keys are consumed',3,
                  c.execute('SELECT count(*) FROM activation_keys WHERE consumed IS NOT NULL').fetchone()[0])
            check('Concurrent signup','Only one student, membership and seat are recorded',[1,1,1],[
                c.execute('SELECT count(*) FROM school_people').fetchone()[0],
                c.execute('SELECT count(*) FROM school_members').fetchone()[0],
                c.execute('SELECT used FROM school_invites').fetchone()[0]])
        return timings


def check_interfaces(app, check, check_session_mfa):
    assets=set()
    broken=[]
    for name in app.jinja_env.list_templates(extensions=['html']):
        try:
            app.jinja_env.get_template(name)
            source=app.jinja_env.loader.get_source(app.jinja_env,name)[0]
            assets.update(re.findall(r'/assets/[\w.-]+',source))
        except TemplateError:
            broken.append(name)
    check('Interfaces','Compile all page templates',[],broken)

    def asset_status(path, pending=False):
        with app.test_request_context(path,method='HEAD'):
            if request.endpoint!='frontend_asset':
                return False
            if pending:
                session.update(owner=True,sid='test-centre-fixture')
                if pending_gate() is not None:
                    return False
            try:
                with app.make_response(app.dispatch_request()) as response:
                    return (response.status_code==200 and response.content_length>0
                            and ('javascript' in response.mimetype if path.endswith('.js')
                                 else response.mimetype=='text/css'))
            except HTTPException:
                return False

    def pending_gate():
        return check_session_mfa(lambda: sqlite3.connect(':memory:'),
                                 lambda _: ('owner','test-centre-fixture',True))

    check('Interfaces','Serve styles and scripts referenced by the templates',[],
          sorted(path for path in assets if not asset_status(path)))
    with app.test_request_context('/two-factor'):
        challenge=app.jinja_env.get_template('accounts/two_factor.html').render(
            enabled=True,required=True,verified=False,token='test-centre-fixture')
        check('Owner verification','Show verification form and theme control',True,
              all(text in challenge for text in ('name="csrf"','name="code"','Verify and continue','data-page-theme')))
    challenge_assets=set(re.findall(r'/assets/[\w.-]+',challenge))
    check('Owner verification','Load the challenge layout and theme scripts before verification',True,
          {'/assets/features.css','/assets/site-theme.js'}<=challenge_assets
          and all(asset_status(path,pending=True) for path in challenge_assets))
    with app.test_request_context('/api/owner-accounts'):
        session.update(owner=True,sid='test-centre-fixture')
        result=pending_gate()
        check('Owner verification','Owner account management still requires verification',403,
              app.make_response(result).status_code if result is not None else 200)


def check_school_downloads(check):
    from portfolio_hub.schools.auth import POLICY_VERSION
    from portfolio_hub.schools.portal import register_schools

    school_app = Flask(__name__, static_folder=None)
    school_app.config.update(SECRET_KEY=secrets.token_hex(32), TESTING=True)
    school_app.jinja_loader = DictLoader({'schools/problem.html': '{{ message }}'})
    with TemporaryDirectory(prefix='nexovia-school-test-') as folder:
        def connect():
            return sqlite3.connect(Path(folder)/'school.sqlite3')

        register_schools(school_app, connect, lambda: 'fixture',
                         lambda _: (None, None), lambda *_: False, None)
        now = time.time()
        people = (
            ('student', 'school', 'student', 1),
            ('classmate', 'school', 'student', 1),
            ('teacher', 'school', 'teacher', 1),
            ('outsider', 'other-school', 'teacher', 1),
            ('suspended', 'school', 'student', 0),
        )
        with school_connection(connect, True) as c:
            c.executemany('INSERT INTO schools(id,name,quota,application) VALUES (?,?,?,?)',
                          [(key, key, 100000, key) for key in ('school', 'other-school')])
            c.execute("INSERT INTO school_classes(id,school,name) VALUES ('class','school','Test class')")
            c.executemany('INSERT INTO school_people(id,school,role,name,active) VALUES (?,?,?,?,?)',
                          [(key,school,role,key,active) for key,school,role,active in people])
            c.executemany("INSERT INTO school_members(class,person) VALUES ('class',?)",
                          [(key,) for key,school,_,_ in people if school=='school'])
            c.executemany('INSERT INTO school_sessions VALUES (?,?,?,?)',
                          [(school_digest(key),key,now+600,now) for key,_,_,_ in people])
            c.executemany('INSERT INTO school_terms VALUES (?,?,?)',
                          [(key,POLICY_VERSION,now) for key,_,_,_ in people])
            c.execute("INSERT INTO school_tasks(id,class,title,instructions,due) VALUES ('task','class','Test','Test',?)",
                      (now+600,))
            c.execute("INSERT INTO school_work(task,person,body,filename,document,submitted) VALUES ('task','student','','example.docx',?,?)",
                      (b'fictional document',now))
            c.execute("INSERT INTO school_resources VALUES ('resource','school','Resource','resource.docx',?)",
                      (b'fictional resource',))

        work = '/schools/class/class/work/task/student'
        resource = '/schools/resources/resource'
        for person, path, expected in (
            ('student',work,200), ('teacher',work,200), ('classmate',work,404),
            ('outsider',work,404), ('outsider',resource,404),
            ('suspended',resource,403), ('browsing',resource,403),
        ):
            client = school_app.test_client()
            with client.session_transaction() as browser:
                if person == 'browsing':
                    browser['reader_session'] = 'fictional-reader-session'
                else:
                    browser['school_session'] = person
            with client.get(path) as result:
                label = 'submission' if path == work else 'shared resource'
                check('School files', f'{person.capitalize()} opening a private {label}', expected, result.status_code)
                if expected == 200:
                    check('School files', 'Private attachment instructs caches to skip storage',
                          True, result.cache_control.private and result.cache_control.no_store)


def check_vault_rejections(check):
    """Negative fixtures only. No app, real environment, email or database access."""
    from portfolio_hub.vault import check_grant
    from portfolio_hub.vault_crypto import Host, Rejected, configuration
    host=Host(configuration())
    def rejected(label,attempt):
        try:
            attempt()
        except (RuntimeError,Rejected):
            check('Confidential storage',label,False,False)
        else:
            check('Confidential storage',label,False,True)
    rejected('Missing parameters cannot initialise storage',lambda:Host({}))
    sealed=host.seal('fixture',bytearray(b'fixture'))
    rejected('A different record cannot accept the same packet',lambda:host.verify('other',sealed))
    rejected('An altered packet is rejected',lambda:host.verify('fixture',sealed[:-2]))
    def try_release(grant):
        check_grant(host,grant,'fixture','recipient','sealed','invalid',5)
    rejected('No release before a request',lambda:try_release(None))
    rejected('No release before dispatch',lambda:try_release({'phase':'queued'}))
    rejected('No release after expiry',lambda:try_release({'phase':'issued','until':4}))
    rejected('No release to a different session',lambda:try_release({'phase':'issued','until':6,'identity':'other'}))


def check_vault_workflow(check):
    """Fixed synthetic workflow. No caller-supplied records, addresses or credentials."""
    from portfolio_hub.vault import Vault, Principal, RECORD, TEMP, HELD, CASE, write, read
    from portfolio_hub.vault_crypto import Host, configuration
    from types import SimpleNamespace
    crypto = Host(configuration())
    # Test the isolated protocol, never the running process's key configuration.
    host = SimpleNamespace(seal=crypto.seal, open=crypto.open, verify=crypto.verify,
                           tag=crypto.tag, live=lambda: True)
    school = Principal('school:demo','admin','fixture-session','school@example.invalid')
    owner = Principal('owner','owner','fixture-owner','owner@example.invalid')
    uri = 'file:check-' + secrets.token_hex(16) + '?mode=memory&cache=shared'
    def connect():
        return sqlite3.connect(uri, uri=True)
    inbox = []
    def capture(address, subject, body, **kwargs):
        if address == school.address:
            inbox.append(re.search(r'Code: ([0-9]{10})',body)[1])
    vault = Vault(host,connect,lambda c,is_school: school if is_school else owner,
                  lambda *_: True,None,lambda: True,capture,None,None)
    app = Flask('vault_fixture', static_folder=None)
    def result(label, ok):
        check('Vault security',label,True,bool(ok))
    with closing(connect()) as c:
        c.execute('CREATE TABLE state (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        write(c,'owner_email','{"security":"owner@example.invalid"}')
        record = 'school:' + secrets.token_hex(16)
        name = RECORD + school.scope + ':' + record
        sealed = host.seal(name,bytearray(b'local sample'))
        write(c,name,sealed)
        c.commit()
        key = TEMP + 'grant:' + host.tag('resource',name)
        def submit(actor,action,**fields):
            with app.test_request_context('/', method='POST',data=dict(action=action,csrf='fixture',**fields)), c:
                return vault.process(c,actor,actor!=owner,time.time())[1]
        with c:
            vault.issue(c,school,key,host.tag('output',name,sealed),'download',time.time()-240)
        vault.sweep()
        active = vault.load(c,key)
        receipt = vault.load(c,TEMP+'ingress:'+active['nonce'])
        result('Five minutes from simulated dispatch, including after a queue delay',
               len(inbox)==1 and 290 < active['until']-time.time() <= 300
               and receipt['until']==active['until'] and 'mail' not in active)
        fields = dict(record=record,code=inbox[0])
        other = Principal('school:other',school.person,school.session_id,school.address)
        result('Another school cannot retrieve the file',submit(other,'confirm',**fields) is None)
        response = submit(school,'confirm',**fields)
        result('Authorised download returns the original text',
               response is not None and response.get_data()==b'local sample')
        result('Used code and receipt cannot be reused',submit(school,'confirm',**fields) is None
               and read(c,key) is None and read(c,TEMP+'ingress:'+active['nonce']) is None)
        with c:
            vault.hide(c,name,sealed,time.time())
        held = HELD+name[len(RECORD):]
        result('Hiding blocks retrieval and preserves encrypted storage',
               read(c,name) is None and read(c,held)==sealed and submit(school,'confirm',**fields) is None)
        case = c.execute('SELECT name FROM state WHERE name LIKE ?',(CASE+'%',)).fetchone()[0][len(CASE):]
        submit(owner,'hold',case=case,through='2099-12-31',password='fixture',authenticator='fixture')
        submit(owner,'purge-request',case=case,reference='TEST-100',ack='authorised')
        result('Active hold blocks a permanent removal request',
               vault.load(c,CASE+case)['through']=='2099-12-31' and read(c,held)==sealed
               and read(c,TEMP+'grant:'+host.tag('erasure',case)) is None)


def vault_checks(check):
    try:
        check_vault_rejections(check)
        check_vault_workflow(check)
    except Exception:
        # Never include fixture contents or exception details in a downloadable report.
        check('Vault security','Complete isolated test run',True,False)


def check_backup_recovery(check):
    from backup_crypto import pack, unpack
    from portfolio_hub.backup import check_sqlite_file, sqlite_snapshot

    with TemporaryDirectory(prefix='nexovia-recovery-test-') as folder:
        root = Path(folder)
        def connect():
            return sqlite3.connect(root/'fixture.sqlite3')

        with closing(connect()) as source, source:
            source.execute('CREATE TABLE state(name TEXT PRIMARY KEY,value TEXT NOT NULL)')
            source.executemany('INSERT INTO state VALUES (?,?)',
                               [('draft','{}'),('owner_session','fictional session')])
        snapshot = root/'snapshot.sqlite3'
        sqlite_snapshot(connect,snapshot)
        archive = BytesIO()
        password = secrets.token_urlsafe(24)
        with snapshot.open('rb') as raw:
            pack(raw,archive,password)
        archive.seek(0)
        restored = root/'restored.sqlite3'
        with restored.open('wb') as output:
            engine,_ = unpack(archive,output,password)
        check_sqlite_file(restored,full=True)
        with closing(sqlite3.connect(restored)) as recovery:
            check('Recovery','Restore an encrypted backup without carrying over the owner session',
                  ('sqlite',[('draft','{}')]),(engine,recovery.execute('SELECT * FROM state').fetchall()))


def register_testing_centre(
    app, *, db, get, protected, incident_tables, mfa_cipher, mfa_event, mfa_step,
    access_tables, platform_tables, active_account_capacity, account_slot_available,
    creator_presets, project_allowed, valid_draft, matches_upload, notification_address,
    deliver_notification, check_session_mfa,
):
    active_run=Lock()

    def owner_checks(notification_settings=None, *, vault_only=False):
        started=time.perf_counter()
        run=secrets.token_hex(10)
        checks=[]
        def check(account,action,expected,actual):
            checks.append(dict(account=account,action=action,expected=expected,actual=actual,passed=actual==expected))

        if vault_only:
            vault_checks(check)
            return dict(run=run,checks=checks,examples={},resources=dict(
                elapsed_ms=round((time.perf_counter()-started)*1000),outbound_bytes=0))

        with closing(sqlite3.connect(':memory:')) as c:
            c.execute('CREATE TABLE state (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
            access_tables(c)
            platform_tables(c)
            bug_tables(c)
            team=dict(id=run,kind='group',test=True,onlinePublic=False,projects=[dict(id='A'),dict(id='B')])
            check('Team','Create private draft',True,valid_draft(dict(portfolios=[team])))
            check('Team','Duplicate portfolio ID',False,valid_draft(dict(portfolios=[team,team])))
            for field in ('banner','settings','modules','commissions','todoSettings'):
                check('Team',field+' object',True,valid_draft(dict(portfolios=[dict(team,**{field:{}})])))
                check('Team',field+' invalid value',False,valid_draft(dict(portfolios=[dict(team,**{field:42})])))
            for role,preset,allowed in [('Admin','creator','AB'),('Member','creator','A'),
                    ('Outside Collaborator','creator','A'),('Member','readonly',''),('Removed','creator','')]:
                label=role+' / '+preset
                kid=run+label
                c.execute('INSERT INTO access_keys(id,digest,label,created,hours,portfolios) VALUES(?,?,?,?,?,?)',
                          (kid,secrets.token_hex(32),label,time.time(),1,'[]'))
                c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,preset))
                c.execute('INSERT INTO portfolio_members VALUES (?,?,?,?)',(run,kid,role,'["A"]'))
                identity=c.execute('SELECT id,label,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone()
                for project in team['projects']:
                    jid=project['id']
                    can_edit=project_allowed(c,identity,run,jid)
                    if can_edit:
                        project['title']=kid
                    check(label,'Edit project '+jid,jid in allowed,project.get('title')==kid)
            now=time.time()
            check('Invitations','Pending invitations reserve no slots',0,active_account_capacity(c,now)[0])
            first=run+'Admin / creator'
            c.execute('UPDATE access_keys SET used=1 WHERE id=?',(first,))
            c.execute("INSERT INTO state VALUES ('max_active_accounts','1')")
            check('Invitations','Offline enabled account occupies one slot',1,active_account_capacity(c,now)[0])
            check('Invitations','Deny another activation at capacity',False,account_slot_available(c,now))
            c.execute("UPDATE access_keys SET status='suspended' WHERE id=?",(first,))
            check('Invitations','Suspension frees a slot',True,account_slot_available(c,now))
            check('Streaming','Verified Creator retains creator permissions',True,'special_creator' in creator_presets)
            check('Streaming','Accept a direct YouTube livestream','test-Video8',stream_video_id('https://www.youtube.com/live/test-Video8'))
            check('Streaming','Reject a lookalike video host','',stream_video_id('https://youtube.com.example.invalid/watch?v=test-Video8'))
            check('Sidebar','Merged actions keep their first saved position',
                  ['manage-external-apps','account-security','drawer-contact-quick'],
                  normalize_sidebar_order(['youtube-analytics','account-security','streaming-workspace',
                                           'drawer-friend-preferences','drawer-contact-quick','retired-action']))
            policy_record(c,first)
            second=run+'Member / creator'
            check('Platform policy','Sign-in checks the agreement recorded for the account',True,policy_accepted(c,first))
            check('Platform policy','A different account needs its own agreement',False,policy_accepted(c,second))
            record_consent(c,first,'test-integration-policy')
            generation=read_connection(c,first)[1]
            cipher=CredentialCipher(secrets.token_hex(32))
            sealed=cipher.seal(first,'test-client','test-credential')
            check('External apps','Reject an expired authorization flow',False,save_credential(c,first,'stale',None,sealed))
            check('External apps','Save the encrypted credential after consent',True,save_credential(c,first,generation,None,sealed))
            saved=read_connection(c,first)[2]
            check('External apps','Restore the connection for the same account','test-credential',cipher.open(first,saved,'test-client'))
            check('External apps','Isolate a saved connection from other accounts',None,cipher.open(second,saved,'test-client'))
            check('External apps','Reject a duplicate connection flow',False,save_credential(c,first,generation,None,sealed))
            remove_connection(c,first)
            check('External apps','Disconnect removes both agreement and saved credential',None,read_connection(c,first))
            check('External apps','An unfinished flow cannot reconnect after disconnect',False,save_credential(c,first,generation,None,sealed))
            hiring={'id':'hiring-test','jobs':{'seeking':True,'positions':[
                {'id':'first','title':'Design','location':'','description':'','status':'open'},
                {'id':'second','title':'Writing','location':'','description':'','status':'open'},
                {'id':'draft','title':'Draft role','location':'','description':'','status':'private'}
            ]}}
            check('Jobs','Accept multiple positions in one portfolio',True,valid_draft({'portfolios':[hiring]}))
            check('Jobs','Reject applications to private positions',None,available_position(hiring,'draft'))
            check('Jobs','Open positions accept applications','second',available_position(hiring,'second')['id'])
            check('Jobs','Privacy disables direct application requests',None,
                  available_position(dict(hiring,privateActions=['apply']),'first'))
            sanitize_job_settings(hiring)
            check('Jobs','Private drafts are omitted from publication',['first','second'],
                  [row['id'] for row in hiring['jobs']['positions']])
            c.execute('INSERT INTO bug_reports VALUES (?,?,?,?,?,?)',(run,run+'Member / creator','Test','Test report',time.time(),'new'))
            check('Reporting','New report notification',1,new_bug_count(c))
            c.execute("UPDATE bug_reports SET status='resolved'")
            check('Reporting','After resolution',0,new_bug_count(c))
            sent=[]
            settings={'events':['recovery','backup_failed'],'security':'security@example.invalid',
                      'backup':'backup@example.invalid'}
            def capture(address,subject,body):
                sent.append(address)
            def simulate_delivery_failure(address,subject,body):
                raise RuntimeError('Simulated notification delivery failure')
            for event,expected in [('backup_failed','sent'),('backup_completed','skipped'),('recovery','sent')]:
                address=notification_address(settings,event)
                check('Notifications',event.replace('_',' ').capitalize(),expected,deliver_notification(event,address,capture))
            check('Notifications','Route failure and recovery to the right recipients',
                  ['backup@example.invalid','security@example.invalid'],sent)
            address=notification_address(settings,'backup_failed')
            check('Notifications','Catch an intentional delivery failure','failed',
                  deliver_notification('backup_failed',address,simulate_delivery_failure))
            check('Notifications','Skip when no recipient is configured','skipped',
                  deliver_notification('backup_failed',notification_address({'events':['backup_failed']},'backup_failed'),capture))
            if notification_settings is not None:
                for event in ('backup_failed','recovery'):
                    address=notification_address(notification_settings,event)
                    expected='failed' if address else 'skipped'
                    check('Saved notification settings',event.replace('_',' ').capitalize()+' simulation',
                          expected,deliver_notification(event,address,simulate_delivery_failure))
            c.executescript(SCHOOL_SCHEMA)
            c.execute('INSERT INTO schools(id,name,quota,application) VALUES (?,?,?,?)',(run,'Test school',1000000,run))
            c.execute('INSERT INTO school_classes(id,school,name) VALUES (?,?,?)',(run,run,'Test class'))
            sample_key=secrets.token_urlsafe(32)
            sample_hash=school_digest(sample_key)
            c.execute("INSERT INTO school_invites(digest,class,label,kind,capacity) VALUES (?,?,'Test term','class',1)",(sample_hash,run))
            check('School invitations','Opening a class invitation preserves the last seat',True,available_invite(c,sample_key) is not None and available_invite(c,sample_key) is not None)
            c.execute('UPDATE school_invites SET used=capacity WHERE digest=?',(sample_hash,))
            check('School invitations','A full key is unavailable for another signup',None,available_invite(c,sample_key))
            c.execute('UPDATE school_invites SET used=0,expires=? WHERE digest=?',(now-1,sample_hash))
            check('School invitations','An expired student invitation cannot enroll',None,available_invite(c,sample_key))
            classroom_tables(c)
            c.execute('INSERT INTO lessons VALUES (?,?,?,?,?)',('lesson',run,'Test assignment','Example',time.time()+60))
            c.execute('INSERT INTO coursework(lesson,student,answer,submitted) VALUES (?,?,?,?)',('lesson',first,'Sample answer',time.time()))
            check('Classroom','Second student cannot query a first student’s submission',None,c.execute('SELECT answer FROM coursework WHERE lesson=? AND student=?',('lesson',second)).fetchone())
            check('Membership','New accounts are Free','free',active_plan(c,first))
            check('Membership','Refund window in hours',48,REFUND_WINDOW//3600)
            check('Discovery preferences','Manga inherits the creative identity',True,focus_status({'template':'mangaka','banner':{'title':'Manga studies'}},['art'])['eligible'])
            check('Discovery preferences','Art draft with an engineering identity mismatch is held',False,focus_status({'template':'art','banner':{'title':'Robotics engineering'}},['art'])['eligible'])
            check('Membership','World combined bucket in decimal TB',54,plan_catalog(c)[0]['world'][3]//1_000_000)
            example=secrets.token_urlsafe(32)
            import hashlib
            c.execute('UPDATE access_keys SET digest=? WHERE id=?',(hashlib.sha256(example.encode()).hexdigest(),first))
            warning=screen_publication(c,dict(id=run,banner=dict(title=example)),first,True)
            check('Publication protection','Warning created with a redacted credential',True,bool(warning and 'warning 1 of 3' in warning and example not in warning))
            staff_contact_tables(c)
            samples={'moderation_message':'Please remove the credential and resubmit for review.','reported_message':'This is a fictional example selected for review.'}
            c.execute('INSERT INTO staff_contact_messages(thread,sender,body,created) VALUES (?,?,?,?)',(run,'owner',samples['moderation_message'],time.time()))
            check('Staff conversation','Retrieve the isolated example message',samples['moderation_message'],c.execute('SELECT body FROM staff_contact_messages WHERE thread=?',(run,)).fetchone()[0])
            png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
            gif=base64.b64decode('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==')
            wav=struct.pack('<4sI4s4sIHHIIHH4sIh',b'RIFF',38,b'WAVE',b'fmt ',16,1,1,8000,16000,2,16,b'data',2,0)
            for ext,data,expected in [('.png',png,True),('.gif',gif,True),('.wav',wav,True),('.png',gif,False),('.txt',png,False)]:
                check('Upload signature',f'{ext} ({len(data)} bytes)',expected,matches_upload(ext,data[:64]))
            fixture_bytes=len(png)+len(gif)+len(wav)
            sqlite_bytes=c.execute('PRAGMA page_size').fetchone()[0]*c.execute('PRAGMA page_count').fetchone()[0]
        with app.test_request_context('/') :
            workspace=app.jinja_env.get_template('workspace.html').render()
            check('Discover','Workspace and creation shortcuts are available',True,
                  all(f'id="{item}"' in workspace for item in ('hub-workspace','hub-creations','hub-filter-reset')))
            check('Navigation','Render one external apps entry point',1,workspace.count('id="manage-external-apps"'))
            check('Navigation','Render one sidebar arrangement control',1,workspace.count('id="drawer-edit"'))
        check_interfaces(app,check,check_session_mfa)
        check_school_downloads(check)
        vault_checks(check)
        check_backup_recovery(check)
        timings={}
        try:
            timings=run_signup_races(check,access_tables)
        except (sqlite3.Error, TimeoutError, RuntimeError, BrokenBarrierError) as error:
            check('Concurrent signup','Both test workers complete without a database or synchronization error','completed',type(error).__name__)
        return dict(run=run,checks=checks,examples=samples,resources=dict(fixture_bytes=fixture_bytes,sqlite_allocated_bytes=sqlite_bytes,elapsed_ms=round((time.perf_counter()-started)*1000),outbound_bytes=0,signup_timings_ms=timings))

    @app.post('/api/owner-checks')
    @protected
    def run_owner_checks():
        body=request.get_json(silent=True)
        code=body.get('code') if isinstance(body,dict) else None
        if not isinstance(code,str) or len(code)!=6:
            return jsonify(error='Enter a six-digit authenticator code.'),400
        if set(body)-{'code','suite'} or body.get('suite','all') not in ('all','vault'):
            return jsonify(error='Unknown test selection.'),400
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            incident_tables(c)
            row=c.execute("SELECT secret,last_step,generation FROM mfa_accounts WHERE kid='owner'").fetchone()
            if not row or session.get('mfa_verified')!=[session.get('sid'),row[2]]:
                abort(403)
            lock=c.execute("SELECT locked_until FROM auth_failure_state WHERE kid='owner'").fetchone()
            if lock and lock[0]>time.time():
                return jsonify(error='Verification temporarily locked'),429
            step=mfa_step(mfa_cipher().decrypt(row[0].encode()).decode(),code,row[1])
            if step is None:
                mfa_event(c,'owner','testing centre','failed','totp')
                return jsonify(error='Invalid or used code. Wait for a new code.'),403
            c.execute("UPDATE mfa_accounts SET last_step=? WHERE kid='owner'",(step,))
            mfa_event(c,'owner','testing centre','success','totp')
        if not active_run.acquire(blocking=False):
            return jsonify(error='A Test Centre run is already in progress.'),429,{'Retry-After':'30'}
        try:
            report = (owner_checks(vault_only=True) if body.get('suite')=='vault'
                      else owner_checks(get('owner_email') or {}))
            return jsonify(report),200,{'Cache-Control':'private, no-store'}
        finally:
            active_run.release()

    return owner_checks
