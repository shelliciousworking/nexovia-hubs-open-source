"""Isolated privacy and storage regression tests. No real files, email or providers."""
import io
import json
import re
import secrets
import time
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image, PngImagePlugin
from werkzeug.datastructures import FileStorage
from werkzeug.security import generate_password_hash


class PrivacyCases:
    def test_scanner_requires_clean_complete_response(self):
        scan=self.m.upload_scan
        file=FileStorage(stream=io.BytesIO(b'sample'),filename='example.txt')
        with patch.dict(self.m.os.environ,{'NEXOVIA_CLAMAV_REQUIRED':'1','NEXOVIA_CLAMAV_HOST':''}), \
                patch.object(scan.socket,'create_connection') as connect:
            for host in ('','example.invalid','scanner.railway.internal.example.invalid'):
                self.m.os.environ['NEXOVIA_CLAMAV_HOST']=host
                self.assertRaises(scan.ScanUnavailable,scan.scan_upload,file,10)
            connect.assert_not_called()
            self.m.os.environ['NEXOVIA_CLAMAV_HOST']='scanner.railway.internal'
            self.assertRaises(scan.RequestEntityTooLarge,scan.scan_upload,file,3)
            connect.assert_not_called()
            conn=connect.return_value.__enter__.return_value
            for reply in (b'',b'stream: OK',b'stream: failure ERROR\0',b'stream: OK\0extra'):
                conn.recv.side_effect=[reply,b'']
                self.assertRaises(scan.ScanUnavailable,scan.scan_upload,file,10)
                self.assertEqual(file.stream.tell(),0)
            conn.recv.side_effect=[b'stream: O',b'K\0']
            scan.scan_upload(file,10)
            self.assertEqual(file.read(),b'sample')

    def test_scanner_blocks_before_media_storage(self):
        m=self.m
        client=self.make_creator_session('scanner-case')
        def upload():
            buf=io.BytesIO()
            Image.new('RGB',(3,5),'white').save(buf,'PNG')
            buf.seek(0)
            return client.post('/api/media',headers={'X-CSRF-Token':'scanner-case-csrf'},
                                    data={'file':(buf,'example.png')})
        with patch.dict(m.os.environ,{'NEXOVIA_CLAMAV_HOST':'127.0.0.1'}), \
             patch.object(m,'store_upload') as store, patch.object(m,'image_text',return_value=''), \
             patch.object(m.upload_scan,'check_stream') as scan:
            scan.side_effect=TimeoutError
            unavailable=upload()
            self.assertEqual(unavailable.status_code,503)
            self.assertIn('Retry-After',unavailable.headers)
            self.assertEqual(unavailable.json['error'],m.upload_scan.UNAVAILABLE)
            scan.side_effect=m.upload_scan.ScanRejected()
            rejected=upload()
            self.assertEqual(rejected.status_code,422)
            self.assertEqual(rejected.json['error'],m.upload_scan.REJECTED)
            store.assert_not_called()
            scan.side_effect=None
            store.return_value=('ok',200)
            self.assertEqual(upload().status_code,200)
            store.assert_called_once()

    def export_actor(self,kid):
        m=self.m
        client=self.make_creator_session(kid)
        from portfolio_hub.features.membership import tables
        with m.closing(m.db()) as c,c:
            tables(c)
            m.mfa_tables(c)
            m.workspace_tables(c)
            m.profile_tables(c)
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,kid,generate_password_hash('temporary-password')))
            c.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,kid+'@example.invalid'))
            c.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',(kid,m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),'gen',-1,'[]'))
        with client.session_transaction() as s:
            s['mfa_verified']=[s['access_sid'],'gen']
        return client

    def test_privacy_export_flow(self):
        kid='personalcopy'
        m=self.m
        client=self.export_actor(kid)
        sent=[]
        def submit(action,**fields):
            return client.post('/account-data',data=dict(csrf=kid+'-csrf',action=action,**fields))
        def deliver():
            m.data_export.deliver_due(m.db,m.app.secret_key,m.mail_send)
        self.assertIn(self.client.get('/account-data').status_code,(403,404))
        self.assertEqual(self.client.get('/account-data/open').status_code,200)
        self.assertIn('no-store',client.get('/account-data').headers['Cache-Control'])
        from cryptography.hazmat.primitives.twofactor.totp import TOTP
        from cryptography.hazmat.primitives.hashes import SHA1
        from base64 import b32decode
        generator=TOTP(b32decode('JBSWY3DPEHPK3PXP'),6,SHA1(),30,enforce_key_length=False)
        with patch.object(m,'mail_send',side_effect=lambda *a,**kw:sent.append(a)), \
                patch.object(m.data_export,'time') as clock:
            clock.time.return_value=time.time()
            self.assertEqual(submit('request',password='incorrect',otp='123456').status_code,403)
            self.assertEqual(submit('request',password='temporary-password',otp='wrong').status_code,403)
            otp=generator.generate(time.time()).decode()
            self.assertEqual(submit('request',password='temporary-password',otp=otp).status_code,200)
            deliver()
            self.assertEqual(len(sent),1)
            key='personal-export:'+kid
            job=m.get(key)
            self.assertGreater(job['ready'],time.time()+28790)
            self.assertEqual(job['expires']-job['ready'],86400)
            self.assertEqual(submit('code',proof='not-ready').status_code,403)
            clock.time.return_value=job['ready']-1
            deliver()
            self.assertEqual(len(sent),1)
            clock.time.return_value=job['ready']+1
            deliver()
            self.assertEqual(len(sent),2)
            self.assertEqual(sent[-1][0],kid+'@example.invalid')
            token=sent[-1][2].split('#')[1].splitlines()[0]
            clock.time.return_value=job['expires']
            self.assertEqual(submit('code',proof=token).status_code,403)
            clock.time.return_value=job['ready']+2
            self.assertEqual(submit('code',proof=token).status_code,200)
            code=re.search(r'code is (\d+)',sent[-1][2])[1]
            self.assertEqual(len(code),10)
            self.assertEqual(submit('download',code=code).status_code,403)
            name=secrets.token_hex(20)+'.png'
            (m.MEDIA/name).write_bytes(b'photo')
            self.addCleanup((m.MEDIA/name).unlink,missing_ok=True)
            def cleanup(n):
                with m.closing(m.db()) as c,c:
                    c.execute('DELETE FROM account_media WHERE name=?',(n,))
            with m.closing(m.db()) as c,c:
                for who,team,n in ((kid,'',name),(kid,'team',secrets.token_hex(20)+'.png'),('other','',secrets.token_hex(20)+'.png')):
                    c.execute('INSERT INTO account_media VALUES (?,?,?,?,?)',(n,who,5,time.time(),team))
                    self.addCleanup(cleanup,n)
            response=submit('download',code=code,confirm='yes')
            self.assertEqual(response.status_code,200)
            with ZipFile(io.BytesIO(response.data)) as archive:
                self.assertEqual(set(archive.namelist()),{'README.txt','account.json','uploads/'+name})
                self.assertEqual(archive.read('uploads/'+name),b'photo')
                self.assertNotIn(b'password_hash',archive.read('account.json'))
                self.assertIn(kid+'@example.invalid',archive.read('account.json').decode())
            self.assertEqual(submit('download',code=code,confirm='yes').status_code,403)

    def test_privacy_business_and_deletion_block_export(self):
        m=self.m
        kid='businesscopy'
        client=self.export_actor(kid)
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO personal_profiles VALUES (?,?)',(kid,json.dumps(dict(business=True))))
        self.assertIn(b'Business and school',client.get('/account-data').data)
        self.assertEqual(client.post('/account-data',data={'csrf':kid+'-csrf','action':'request'}).status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute('DELETE FROM personal_profiles WHERE kid=?',(kid,))
            m.deletion_tables(c)
            c.execute('INSERT INTO creator_deletion_requests VALUES (?,?,?,?)',(kid,time.time()+86400,'none','{}'))
            self.assertIsNone(m.data_export.eligibility(c,kid))
            c.execute('DELETE FROM creator_deletion_requests WHERE kid=?',(kid,))

    def test_privacy_school_boundary(self):
        sid,cid=self.school_fixture()
        for role in ('student','teacher','admin'):
            client,_=self.school_actor(sid,cid,role)
            for url in ('/account-data','/account-deletion'):
                self.assertEqual(client.get(url).status_code,403)
                self.assertEqual(self.school_post(client,url,action='request').status_code,403)
            home=client.get('/schools/')
            self.assertEqual(home.status_code,200)
            self.assertIn(b'nx-private',home.data)
            self.assertEqual(home.headers['CDN-Cache-Control'],'no-store')
            self.assertEqual(b'Closing a school workspace' in home.data,role=='admin')
        self.assertIn(b'independently verified number',client.get('/privacy-request').data)

    def test_privacy_images_and_links(self):
        from portfolio_hub.features.upload_images import clean_image
        from portfolio_hub.web.outbound import public_socket,urlopen
        for ext,fmt in (('.jpg','JPEG'),('.png','PNG'),('.webp','WEBP'),('.gif','GIF')):
            original=io.BytesIO()
            img=Image.new('RGB',(3,5),'white')
            meta=PngImagePlugin.PngInfo()
            meta.add_text('Author','private-marker')
            exif=Image.Exif()
            exif[270]='private-marker'
            img.save(original,fmt,pnginfo=meta,exif=exif,comment=b'private-marker')
            original.write(b'private-marker')
            with clean_image(original,ext) as f:
                self.assertNotIn(b'private-marker',f.read())
                self.assertEqual(Image.open(f).size,(3,5))
        self.assertTrue(self.m.validate_tree({'url':'https://example.org','bio':'plain words'}))
        for value in ({'url':'file:///unavailable'},{'link':'//invalid'},{'bio':'<script>'},{'txt':'<img onload="invalid">'}):
            self.assertFalse(self.m.validate_tree(value))
        with self.assertRaises(OSError):urlopen('https://unlisted.invalid/')
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]),patch('socket.socket') as sock:
            with self.assertRaises(OSError):public_socket(('api.github.com',443))
            sock.assert_not_called()

    def test_privacy_deleted_project_shared_file(self):
        m=self.m
        kid='project-removal'
        self.make_creator_session(kid)
        name=secrets.token_hex(20)+'.png'
        path=m.MEDIA/name
        path.write_bytes(b'example')
        work=dict(id='remove-me',photo='/media/image/'+name)
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            c.execute('INSERT INTO account_media VALUES (?,?,?,?,?)',(name,kid,7,time.time(),''))
            c.execute('INSERT INTO state VALUES (?,?)',('recycle_'+kid,json.dumps(work)))
            old=dict(portfolios=[dict(id=kid,projects=[work])])
            new=dict(portfolios=[dict(id=kid,projects=[])])
            m.record_projects(c,old,new,kid,'Test')
        m.maintenance_pass_unlocked()
        self.assertTrue(path.exists())
        with m.closing(m.db()) as c,c:
            c.execute('DELETE FROM state WHERE name=?',('recycle_'+kid,))
        m.maintenance_pass_unlocked()
        self.assertFalse(path.exists())

    def test_privacy_revoked_during_upload(self):
        m=self.m
        kid='upload-removal'
        client=self.make_creator_session(kid)
        with client.session_transaction() as s:sid=s['access_sid']
        def revoke(*args,**kwargs):
            with m.closing(m.db()) as c,c:
                c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
        with m.app.test_request_context('/api/upload',method='POST'),patch.object(m,'BUCKET_ENABLED',True),\
                patch.object(m,'storage_inventory',return_value=({},{})),patch.object(m,'bucket_name',return_value='tests'),\
                patch.object(m,'bucket_client') as bucket:
            m.session['access_sid']=sid
            bucket.return_value.upload_fileobj.side_effect=revoke
            result=m.store_upload(FileStorage(stream=io.BytesIO(b'image')),'.png',kid,'')
            self.assertEqual(result[1],403)
            bucket.return_value.delete_object.assert_called_once()
        with m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT name FROM account_media WHERE kid=?',(kid,)).fetchone())
