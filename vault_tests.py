"""Offline fixtures only. These tests are never called by the website."""
from contextlib import closing, contextmanager
from io import BytesIO
import os
import re
import secrets
import time
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from portfolio_hub.vault import TEMP, ALERT, RECORD, TUNING, CASE, HELD, read
from portfolio_hub.vault_crypto import Host, KEYS, configuration


class VaultCases:
    @contextmanager
    def vault_fixture(self):
        m=self.m
        old=m.get('owner_email')
        m.put('owner_email',{'security':'test-admin@example.test'})
        sent=[]
        with patch.object(m,'mail_configured',return_value=True), patch.object(m,'mail_send',
                side_effect=lambda *args,**kw:sent.append(args)), patch('portfolio_hub.vault.time.sleep'):
            try:
                yield sent
            finally:
                m.put('owner_email',old or {})
                with closing(m.db()) as c,c:
                    for prefix in (RECORD, CASE, HELD, TEMP, ALERT, TUNING, 'vault-usage:'):
                        c.execute('DELETE FROM state WHERE name LIKE ?',(prefix+'%',))

    def verified_vault_code(self,sent):
        m=self.m
        with m.app.app_context():
            m.confidential.sweep()
        return [re.search(r'Code: ([0-9]{10})',body)[1] for _,subject,body in sent if 'confirmation' in subject][-1]

    def test_vault_rejects_bad_keys_and_fails_closed(self):
        m=self.m
        with patch.dict(os.environ):
            os.environ.pop(KEYS[0])
            self.assertEqual(self.client.get('/').status_code,503)
            self.assertEqual(self.client.get('/health/ready').status_code,503)
            self.assertRaises(RuntimeError,Host,os.environ)
        with patch.dict(os.environ,configuration()),closing(m.db()) as c,c:
            self.assertEqual(self.client.get('/').status_code,503)
            self.assertRaises(RuntimeError,Host(os.environ).pin,c)
        self.assertTrue(m.vault_host.live())

    def test_vault_host_backup_recovery(self):
        from backup_crypto import pack,unpack,SIGNATURES
        data=SIGNATURES[b'S']+b'synthetic'
        password=secrets.token_urlsafe(24)
        archive=BytesIO()
        pack(BytesIO(data),archive,password,bind_host=True)
        with patch.dict(os.environ,configuration()):
            self.assertRaises(InvalidTag,unpack,archive,BytesIO(),password)
        out=BytesIO()
        unpack(archive,out,password)
        self.assertEqual(out.getvalue(),data)

    def test_vault_school_isolation_and_replay(self):
        m=self.m
        school,cid=self.school_fixture()
        admin,uid=self.school_actor(school,cid,'admin')
        other,_=self.school_actor(*self.school_fixture(),'admin')
        path='/schools/vault'
        with self.vault_fixture() as sent:
            for role in ('teacher','student'):
                client,_=self.school_actor(school,cid,role)
                self.assertEqual(client.get(path).status_code,403)
                self.assertNotIn(path.encode(),client.get('/schools/').data)
                self.assertEqual(self.school_post(client,path,action='request').status_code,403)
            self.assertEqual(admin.get(path).status_code,200)
            self.assertIn(path.encode(),admin.get('/schools/').data)
            sample=b'synthetic-private-record'
            def upload(body):
                return self.school_post(admin,path,action='store',category='school',document=(BytesIO(body),'confidential-school.txt'))
            ok=upload(sample)
            self.assertIn(b'Check the status',ok.data)
            self.assertEqual(ok.data,upload(b'\0\0untrusted-binary').data)
            with closing(m.db()) as c:
                rows=c.execute('SELECT name,value FROM state WHERE name LIKE ?',(RECORD+'%',)).fetchall()
                self.assertEqual(len(rows),1)
                name,encrypted=rows[0]
                self.assertNotIn(sample.decode(),encrypted)
                self.assertNotIn('confidential-school.txt',encrypted)
                from portfolio_hub.schools.store import used_bytes
                self.assertEqual(used_bytes(c,school),len(encrypted))
            record=name.split(':school:'+school+':')[1]
            self.assertIn(record.encode(),admin.get(path).data)
            self.assertNotIn(record.encode(),other.get(path).data)
            self.seed(True)
            self.assertNotIn(record.encode(),self.client.get('/confidential-vault').data)
            def post(client,action,**kw):
                return self.school_post(client,path,action=action,record=record,**kw)
            post(other,'request',purpose='download')
            post(admin,'request',purpose='download')
            post(admin,'request',purpose='download')
            code=self.verified_vault_code(sent)
            self.assertEqual(len([s for s in sent if 'confirmation' in s[1]]),1)
            self.assertEqual(len([s for s in sent if 'activity' in s[1]]),5)
            self.assertNotIn(sample.decode(),str(sent))
            self.assertIn(b'Download file',admin.get(path).data)
            with closing(m.db()) as c:
                expiry=m.confidential.load(c,TEMP+'grant:'+m.vault_host.tag('resource',name))['until']
            with patch('time.time',return_value=expiry-0.1):
                response=post(admin,'confirm',code=code)
            with patch('time.time',return_value=expiry+10):
                self.assertEqual(response.data,sample)
            self.assertEqual(post(admin,'confirm',code=code).data,ok.data)
            metrics='/api/server-monitor?vault=1'
            self.assertEqual(admin.get(metrics).status_code,403)
            self.assertNotIn('vault',self.client.get('/api/server-monitor').get_json())
            total=self.client.get(metrics).get_json()['vault']
            self.assertGreater(total['requests'],0)
            with patch('portfolio_hub.vault.time.monotonic',return_value=time.monotonic()+61):
                self.assertEqual(m.confidential.recent_requests(),0)
            self.assertEqual(total['records'],1)
            self.assertEqual(total['stored_bytes'],len(encrypted))
            self.assertEqual(total['today'],dict(uploads=1,downloads=1,upload_bytes=len(sample),download_bytes=len(sample)))
            self.assertEqual(total['month'],total['today'])
            self.assertAlmostEqual(total['transfer_usd'],len(sample)*0.05/1e9,places=14)
            for private in (uid,school,sample.decode(),record):
                self.assertNotIn(private,str(total))
            self.assertNotIn(b'Temporarily locked',admin.get(path).data)
            with closing(m.db()) as c,c:
                c.execute("UPDATE school_people SET role='teacher' WHERE id=?",(uid,))
            self.assertEqual(post(admin,'confirm',code=code).status_code,403)

    def test_vault_failure_locks_only_target_and_sweeps(self):
        m=self.m
        self.seed(True)
        with self.vault_fixture() as sent:
            def post(action,**values):
                return self.client.post('/confidential-vault',data=dict(csrf='test-csrf',action=action,**values))
            for kind in ('source','company'):
                post('store',category=kind,document=(BytesIO(b'inert fixture'),'file.txt'))
            with closing(m.db()) as c:
                records=[n[len(RECORD+'owner:'):] for n, in c.execute('SELECT name FROM state WHERE name LIKE ?',(RECORD+'%',))]
            self.assertEqual(len(records),2)
            post('request',record=records[0],purpose='download')
            code=self.verified_vault_code(sent)
            post('confirm',record=records[0],code='invalid')
            self.assertNotIn(b'inert fixture',post('confirm',record=records[0],code=code).data)
            post('request',record=records[0],purpose='download')
            now=time.time()
            with patch('time.time',return_value=now+62):
                post('request',record=records[1],purpose='delete')
                code=self.verified_vault_code(sent)
                post('confirm',record=records[1],code=code)
            with closing(m.db()) as c:
                self.assertIsNotNone(read(c,RECORD+'owner:'+records[0]))
                self.assertIsNone(read(c,RECORD+'owner:'+records[1]))
            with m.app.app_context(),patch('time.time',return_value=now+3605):
                m.confidential.sweep()
            with closing(m.db()) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM state WHERE name LIKE ?',(TEMP+'%',)).fetchone()[0],0)

    def test_vault_settings_bound_to_owner_and_fresh_factors(self):
        m=self.m
        path='/confidential-vault'
        self.assertEqual(self.client.get(path).status_code,403)
        self.seed(True)
        with self.vault_fixture() as sent:
            def change(action,**values):
                return self.client.post(path,data=dict(csrf='test-csrf',action=action,minutes='30',**values))
            self.assertEqual(change('settings').status_code,200)
            code=self.verified_vault_code(sent)
            with closing(m.db()) as c,c:
                secret=m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode()
                c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(secret,))
            with patch.object(m,'mfa_step',return_value=123) as step:
                change('apply',code=code,authenticator='123456',password='isolated-test-password')
                step.assert_called_once()
            with closing(m.db()) as c:
                self.assertEqual(m.confidential.interval(c),30)
                self.assertEqual(c.execute("SELECT last_step FROM mfa_accounts WHERE kid='owner'").fetchone()[0],123)

    def test_vault_tamper_expiry_and_recovery(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from portfolio_hub.backup import sqlite_snapshot
        m=self.m
        self.seed(True)
        with self.vault_fixture() as sent:
            path='/confidential-vault'
            def post(action,**values):
                return self.client.post(path,data=dict(csrf='test-csrf',action=action,**values))
            post('store',category='source',document=(BytesIO(b'fixture only'),'sample.py'))
            with closing(m.db()) as c:
                name=c.execute('SELECT name FROM state WHERE name LIKE ?',(RECORD+'%',)).fetchone()[0]
            record=name[len(RECORD+'owner:'):]
            post('request',record=record,purpose='download')
            with tempfile.TemporaryDirectory() as work:
                snapshot=Path(work)/'fixture.sqlite3'
                # Exercise a standalone recovery database independent of other test fixtures.
                source=Path(work)/'source.sqlite3'
                with closing(m.db()) as original, closing(sqlite3.connect(source)) as copy, copy:
                    copy.execute('CREATE TABLE state(name TEXT PRIMARY KEY, value TEXT NOT NULL)')
                    copy.executemany('INSERT INTO state VALUES (?,?)',original.execute(
                        "SELECT name,value FROM state WHERE name LIKE 'vault%'"))
                sqlite_snapshot(lambda:sqlite3.connect(source),snapshot)
                with closing(sqlite3.connect(snapshot)) as c:
                    self.assertFalse(c.execute("SELECT 1 FROM state WHERE name LIKE 'vault-temp:%'").fetchone())
                    self.assertFalse(c.execute("SELECT 1 FROM state WHERE name LIKE 'vault-alert:%'").fetchone())
                    m.vault_host.pin(c)
                    self.assertEqual(m.vault_host.open(name,read(c,name)),b'fixture only')
            code=self.verified_vault_code(sent)
            with patch('time.time',return_value=time.time()+1201):
                with closing(m.db()) as c,c:
                    pending=m.confidential.load(c,TEMP+'grant:'+m.vault_host.tag('resource',name))
                    self.assertLess(pending['until'],time.time())
                with m.app.app_context():m.confidential.sweep()
            self.assertNotIn(b'fixture only',post('confirm',record=record,code=code).data)
            with closing(m.db()) as c,c:
                c.execute('UPDATE state SET value=? WHERE name=?',('damaged',name))
                c.execute('DELETE FROM state WHERE name LIKE ?',(TEMP+'%',))
            post('request',record=record,purpose='download')
            self.assertIn(b'Temporarily locked',self.client.get(path).data)

    def test_vault_no_release_when_handoff_is_missing(self):
        m=self.m
        self.seed(True)
        with self.vault_fixture() as sent:
            path='/confidential-vault'
            def post(action,**values):
                return self.client.post(path,data=dict(csrf='test-csrf',action=action,**values))
            post('store',category='company',document=(BytesIO(b'no handoff fixture'),'sample.txt'))
            with closing(m.db()) as c:
                name=c.execute('SELECT name FROM state WHERE name LIKE ?',(RECORD+'%',)).fetchone()[0]
            record=name[len(RECORD+'owner:'):]
            post('request',record=record,purpose='download')
            code=self.verified_vault_code(sent)
            with closing(m.db()) as c,c:
                c.execute('DELETE FROM state WHERE name LIKE ?',(TEMP+'ingress:%',))
            self.assertNotIn(b'no handoff fixture',post('confirm',record=record,code=code).data)
            self.assertIn(b'Temporarily locked',self.client.get(path).data)

    def test_vault_offline_layer(self):
        from ops.offline_vault import keys, seal, unseal, MAX
        from cryptography.exceptions import InvalidTag
        pw = secrets.token_hex(18).encode()
        private, public = keys(pw)
        other_key, _ = keys(pw)
        m = self.m
        admin, _ = self.school_actor(*self.school_fixture(), 'admin')
        other, _ = self.school_actor(*self.school_fixture(), 'admin')
        path = '/schools/vault'
        with self.vault_fixture() as sent:
            scope = re.search(rb'<code[^>]*>([a-f0-9]{32})</code>', admin.get(path).data)[1].decode()
            sample = b'offline example'.ljust(MAX, b'!')
            packet, receipt = seal(public, scope, sample)
            self.assertRaises(ValueError, seal, public, scope, sample+b'x')
            def post(client, data, action='sealed-store', filename='example.nvx'):
                return self.school_post(client, path, action=action, category='school',
                                        document=(BytesIO(data), filename))
            post(other, packet)
            post(admin, b'ordinary text')
            post(admin, private, 'store', 'key.txt')
            post(admin, packet, 'store')
            with closing(m.db()) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM state WHERE name LIKE ?', (RECORD+'%',)).fetchone()[0], 0)
            post(admin, packet)
            with closing(m.db()) as c:
                name, encrypted = c.execute('SELECT name,value FROM state WHERE name LIKE ?', (RECORD+'%',)).fetchone()
                self.assertNotIn(packet.decode(), encrypted)
            record = 'school:' + name.split(':')[-1]
            self.school_post(admin,path,action='request',record=record,purpose='download')
            code = self.verified_vault_code(sent)
            response = self.school_post(admin,path,action='confirm',record=record,code=code)
            self.assertIn('confidential.nvx', response.headers['Content-Disposition'])
            self.assertEqual(response.data, packet)
            self.assertEqual(unseal(private,pw,response.data,receipt), sample)
            self.assertRaises(ValueError,unseal,private,pw,packet,b'bad')
            self.assertRaises((InvalidTag,ValueError),unseal,other_key,pw,packet,receipt)
            self.assertRaises(ValueError,unseal,private,b'wrong',packet,receipt)
            self.assertNotEqual(self.school_post(admin,path,action='confirm',record=record,code=code).data,packet)

    def test_vault_offline_owner(self):
        from ops.offline_vault import keys, seal
        self.seed(True)
        with self.vault_fixture():
            path = '/confidential-vault'
            scope = re.search(rb'<code[^>]*>([a-f0-9]{32})</code>', self.client.get(path).data)[1].decode()
            _, public = keys(secrets.token_hex(18).encode())
            packet, _ = seal(public, scope, b'test')
            self.client.post(path,data=dict(csrf='test-csrf',action='sealed-store',category='source',
                                            document=(BytesIO(packet),'test.nvx')))
            with closing(self.m.db()) as c:
                self.assertEqual(c.execute('SELECT count(*) FROM state WHERE name LIKE ?', (RECORD+'owner:source:%',)).fetchone()[0], 1)

    def test_vault_school_five_minute_grant_and_separate_deletion(self):
        m=self.m
        school,cid=self.school_fixture()
        admin,_=self.school_actor(school,cid,'admin')
        other,_=self.school_actor(*self.school_fixture(),'admin')
        path='/schools/vault'
        with self.vault_fixture() as sent:
            self.school_post(admin,path,action='store',category='school',document=(BytesIO(b'private'),'x.txt'))
            with closing(m.db()) as c:
                name=c.execute('SELECT name FROM state WHERE name LIKE ?',(RECORD+'%',)).fetchone()[0]
            record='school:'+name.split(':')[-1]
            grant=TEMP+'grant:'+m.vault_host.tag('resource',name)
            def post(client,action,**kw):
                return self.school_post(client,path,action=action,record=record,**kw)
            post(admin,'request',purpose='download')
            with closing(m.db()) as c:
                queued=m.confidential.load(c,grant)
            dispatch=queued['until']-40
            with patch('time.time',return_value=dispatch):
                code=self.verified_vault_code(sent)
                self.assertIn(b'Confirm before',admin.get(path).data)
            self.assertIn('5 minutes',next(body for _,s,body in sent if 'confirmation' in s))
            with closing(m.db()) as c:
                active=m.confidential.load(c,grant)
                self.assertNotIn('mail',active)
                self.assertEqual(active['until'],dispatch+300)
                self.assertEqual(m.confidential.load(c,TEMP+'ingress:'+active['nonce'])['until'],active['until'])
            with patch('time.time',return_value=active['until']):
                self.assertNotEqual(post(admin,'confirm',code=code).data,b'private')
                with closing(m.db()) as c:
                    self.assertIsNone(read(c,grant))
                    self.assertIsNone(read(c,TEMP+'ingress:'+active['nonce']))
                post(admin,'request',purpose='delete')
                deletion=self.verified_vault_code(sent)
                self.assertIn(b'name="ack"',admin.get(path).data)
                post(other,'confirm-delete',code=deletion,ack='delete')
                post(admin,'confirm',code=deletion)
                with closing(m.db()) as c:
                    self.assertIsNotNone(read(c,name))
                post(admin,'confirm-delete',code=deletion,ack='delete')
                with closing(m.db()) as c:
                    self.assertIsNone(read(c,name))
                    self.assertIsNone(read(c,grant))

                    held=HELD+name[len(RECORD):]
                    self.assertIsNotNone(read(c,held))
                    from portfolio_hub.schools.store import used_bytes
                    self.assertGreaterEqual(used_bytes(c,school),len(read(c,held)))
                    case=c.execute('SELECT name FROM state WHERE name LIKE ?',(CASE+'%',)).fetchone()[0][len(CASE):]
                self.assertNotIn(record.encode(),admin.get(path).data)
                self.assertNotEqual(post(admin,'confirm',code=deletion).data,b'private')
                self.school_post(admin,path,action='purge-request',case=case,reference='TEST-123',ack='authorised')
                with closing(m.db()) as c:
                    self.assertIsNotNone(read(c,held))
                    self.assertIsNone(read(c,TEMP+'grant:'+m.vault_host.tag('erasure',case)))

    def test_vault_authorised_retention(self):
        m=self.m
        self.seed(True)
        path='/confidential-vault'
        with self.vault_fixture() as sent:
            def post(action,**values):
                return self.client.post(path,data=dict(csrf='test-csrf',action=action,**values))
            with closing(m.db()) as c,c:
                secret=m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode()
                c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(secret,))
            credentials=dict(password='isolated-test-password',authenticator='123456')
            def hide():
                post('store',category='source',document=(BytesIO(b'fixture only'),'sample.py'))
                with closing(m.db()) as c:
                    name=c.execute('SELECT name FROM state WHERE name LIKE ?',(RECORD+'%',)).fetchone()[0]
                    before=read(c,name)
                record=name[len(RECORD+'owner:'):]
                post('request',record=record,purpose='delete')
                post('confirm',record=record,code=self.verified_vault_code(sent))
                held=HELD+name[len(RECORD):]
                with closing(m.db()) as c:
                    self.assertEqual(read(c,held),before)
                    self.assertIsNone(read(c,name))
                    case=next(k[len(CASE):] for k, in c.execute('SELECT name FROM state WHERE name LIKE ?',(CASE+'%',)) if m.confidential.load(c,k)['record']==name)
                self.assertIn(b'Retention reviews',self.client.get(path).data)
                post('request',record=record,purpose='download')
                with closing(m.db()) as c:
                    self.assertIsNone(read(c,TEMP+'grant:'+m.vault_host.tag('resource',name)))
                return dict(case=case,reference='TEST-100',ack='authorised'),held
            start=time.time()
            fields,held=hide()
            with patch('time.time',return_value=start+70),patch.object(m,'mfa_step',return_value=123):
                post('purge-request',**fields)
                code=self.verified_vault_code(sent)
                self.assertIn(b'Permanently erase live copy',self.client.get(path).data)
                post('hold',case=fields['case'],through='2099-12-31',**credentials)
                post('hold',case=fields['case'],through='2098-12-31',**credentials)
                post('purge-confirm',code=code,**fields,**credentials)
                post('purge-request',**fields)
                with closing(m.db()) as c:
                    self.assertIsNotNone(read(c,held))
                    self.assertEqual(m.confidential.load(c,CASE+fields['case'])['through'],'2099-12-31')
                    self.assertIsNone(read(c,TEMP+'grant:'+m.vault_host.tag('erasure',fields['case'])))
            def login():
                self.seed(True)
                with closing(m.db()) as c,c:
                    c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(secret,))
            with patch('time.time',return_value=start+1000):
                login()
                fields,held=hide()
            with patch('time.time',return_value=start+1070),patch.object(m,'mfa_step',return_value=124):
                post('purge-request',**fields)
                code=self.verified_vault_code(sent)
                post('purge-confirm',code=code,**dict(fields,reference='WRONG-REF'),**credentials)
                with closing(m.db()) as c:
                    self.assertIsNotNone(read(c,held))
            with patch('time.time',return_value=start+4800),patch.object(m,'mfa_step',return_value=125):
                login()
                post('purge-request',**fields)
                code=self.verified_vault_code(sent)
                post('purge-confirm',code=code,**fields,**credentials)
                with closing(m.db()) as c:
                    self.assertIsNone(read(c,held))
                    self.assertIsNone(read(c,CASE+fields['case']))
