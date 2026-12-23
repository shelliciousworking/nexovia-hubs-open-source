"""Isolated regression tests. Run in a fresh Python process, never production."""
import os, tempfile, unittest, time, secrets
from unittest.mock import patch
from werkzeug.security import generate_password_hash

from school_tests import SchoolCases
from vault_tests import VaultCases
from privacy_tests import PrivacyCases

class SecurityTests(PrivacyCases,VaultCases,SchoolCases,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        # Windows OpenSSL needs SystemRoot to access the OS entropy provider.
        system_root=os.environ.get("SystemRoot")
        cls.env=patch.dict(os.environ, {'NEXOVIA_SUPERVISED_SHARING':'0','NEXOVIA_PRIVATE_PREVIEW':'0','DATA_DIR':cls.tmp.name,'LOCAL_DEV':'1','SECRET_KEY':secrets.token_hex(32),'OWNER_PASSWORD_HASH':generate_password_hash('isolated-test-password'),'OWNER_EMERGENCY_PORTAL_PATH':'isolated-test-portal-for-regression-1234','OWNER_LOGIN_FALLBACK':'0'},clear=True)
        cls.env.start()
        if system_root:os.environ["SystemRoot"]=system_root
        # SQLite may need a temporary file for VACUUM on larger Windows fixtures.
        os.environ.update(TEMP=cls.tmp.name,TMP=cls.tmp.name,TMPDIR=cls.tmp.name)
        from portfolio_hub.vault_crypto import configuration
        os.environ.update(configuration())
        import app
        cls.m=app
        app.app.config['TESTING']=True
        app.put('storage_settings',{'limit_bytes':8_000_000_000_000_000})
        worker=patch.object(app,'MAINTENANCE_STARTED',True)
        worker.start()
        cls.addClassCleanup(worker.stop)
    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()
    def setUp(self):
        self.client=self.m.app.test_client()
        self.m.monitor.resume()
        self.m.monitor.running=True
    def seed(self, verified=False, expired=False):
        m=self.m; sid=secrets.token_hex(32)
        m.put('owner_session',{'sid':sid,'expires':time.time()+(-1 if expired else 3600)})
        m.idle_start(sid)
        with m.closing(m.db()) as c,c:
            m.mfa_tables(c)
            c.execute('INSERT OR REPLACE INTO mfa_accounts VALUES (?,?,?,?,?)',('owner','unused-test-secret','test-generation',-1,'[]'))
        with self.client.session_transaction() as s:
            s.update(owner=True,sid=sid,csrf='test-csrf')
            if verified:s.update(mfa_verified=[sid,'test-generation'],mfa_at=time.time())
    def test_cancel_two_factor_returns_to_public_home_without_leaving_a_session(self):
        m=self.m
        creator='cancel-mfa-creator'
        client=self.make_creator_session(creator)
        with client.session_transaction() as state:
            sid=state['access_sid']
        with m.closing(m.db()) as c,c:
            m.mfa_tables(c)
            c.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',(creator,'unused-test-secret','cancel-generation',-1,'[]'))
        self.assertEqual(client.get('/').headers['Location'],'/two-factor')
        screen=client.get('/two-factor')
        self.assertIn(b'Cancel sign-in and go home',screen.data)
        self.assertIn(b'Cancel sign-in and go to Nexovia Hub',screen.data)
        self.assertEqual(client.post('/two-factor',data={'action':'cancel','csrf':'incorrect'}).status_code,403)
        self.assertEqual(client.get('/').headers['Location'],'/two-factor')
        exited=client.post('/two-factor',data={'action':'cancel','csrf':creator+'-csrf'},follow_redirects=True)
        self.assertEqual(exited.status_code,200)
        self.assertEqual(exited.request.path,'/')
        with m.closing(m.db()) as c,c:
            self.assertIsNone(c.execute('SELECT 1 FROM access_sessions WHERE sid=?',(sid,)).fetchone())
        self.assertEqual(client.get('/api/state').json['owner'],False)

    def test_owner_can_cancel_two_factor_during_lockout(self):
        m=self.m
        self.seed()
        with m.closing(m.db()) as c,c:
            m.incident_tables(c)
            c.execute('INSERT OR REPLACE INTO auth_failure_state VALUES (?,?,?,?)',('owner',1,0,time.time()+300))
        def clear_fixture():
            with m.closing(m.db()) as c,c:c.execute("DELETE FROM auth_failure_state WHERE kid='owner'")
        self.addCleanup(clear_fixture)
        locked=self.client.post('/two-factor',data={'csrf':'test-csrf','code':'123456'})
        self.assertEqual(locked.status_code,429)
        self.assertIn(b'Cancel sign-in and go home',locked.data)
        exited=self.client.post('/two-factor',data={'action':'cancel','csrf':'test-csrf'},follow_redirects=True)
        self.assertEqual(exited.status_code,200)
        self.assertEqual(exited.request.path,'/')
        self.assertEqual(self.client.get('/api/state').json['owner'],False)

    def test_workspace_idle_warning_and_confirmation_use_server_deadlines(self):
        m=self.m
        client=self.make_creator_session('idle-warning-fixture')
        with client.session_transaction() as state:
            sid=state['access_sid']
        route='/api/session-activity'
        headers={'X-CSRF-Token':'idle-warning-fixture-csrf'}
        old=m.get('security_policy') or {}
        self.addCleanup(m.put,'security_policy',old)
        m.put('security_policy',{'idle_minutes':15,'grace_minutes':5})
        now=time.time()
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE session_activity SET touched=? WHERE sid=?',(now,sid))
        with patch.object(m.time,'time',return_value=now):
            first=client.get(route).json
            self.assertEqual(first['warning_at'],now+5*60)
            self.assertEqual(first['expires_at'],now+7*60)
            early=client.post(route,headers=headers,json={'action':'confirm'})
            self.assertEqual(early.json['warning_at'],first['warning_at'])
        with patch.object(m.time,'time',return_value=now+5*60+10):
            warned=client.get(route).json
            self.assertEqual(warned['warning_at'],first['warning_at'])
            confirmed=client.post(route,headers=headers,json={'action':'confirm'}).json
            self.assertEqual(confirmed['warning_at'],now+5*60+10+12*60)
            self.assertEqual(confirmed['expires_at'],confirmed['warning_at']+2*60)
        with patch.object(m.time,'time',return_value=now+13*60):
            self.assertEqual(client.get(route).json['warning_at'],confirmed['warning_at'])
        with patch.object(m.time,'time',return_value=confirmed['expires_at']+1):
            self.assertEqual(client.post(route,headers=headers,json={'action':'touch'}).status_code,403)
        with m.closing(m.db()) as c,c:
            self.assertFalse(m.idle_valid(c,'nonexistent-sid'))

    def test_workspace_idle_custom_check_can_be_shorter_and_is_capped(self):
        m=self.m
        client=self.make_creator_session('idle-custom-fixture')
        with client.session_transaction() as state:
            sid=state['access_sid']
        route='/api/session-activity'
        headers={'X-CSRF-Token':'idle-custom-fixture-csrf'}
        old=m.get('security_policy') or {}
        self.addCleanup(m.put,'security_policy',old)
        m.put('security_policy',{'idle_minutes':5,'grace_minutes':2})
        now=time.time()
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE session_activity SET touched=? WHERE sid=?',(now-5*60,sid))

        def confirm(minutes):
            return client.post(route,headers=headers,json={'action':'confirm','next_check_minutes':minutes})

        with patch.object(m.time,'time',return_value=now):
            for invalid in (0,31,1.5,True,'30'):
                self.assertEqual(confirm(invalid).status_code,400)
            short=confirm(1).json
            self.assertEqual(short['warning_at'],now+60)
            self.assertEqual(short['default_minutes'],12)
            self.assertEqual(short['max_minutes'],30)
            self.assertEqual(confirm(30).json['warning_at'],short['warning_at'])
        with patch.object(m.time,'time',return_value=short['warning_at']):
            longest=confirm(30).json
            self.assertEqual(longest['warning_at'],short['warning_at']+30*60)
        with patch.object(m.time,'time',return_value=longest['expires_at']+1):
            self.assertEqual(confirm(30).status_code,403)

    def test_owner_can_verify_one_address_for_security_and_backups(self):
        m=self.m
        self.seed(True)
        with m.closing(m.db()) as connection,connection:
            m.policy_record(connection,'owner')
        for setting in ('owner_email','owner_email_pending'):
            self.addCleanup(m.put,setting,m.get(setting) or {})
        previous={'security':'old-security@example.test','backup':'old-backups@example.test','events':['backup_failed']}
        m.put('owner_email',previous)
        m.put('owner_email_pending',{})
        headers={'X-CSRF-Token':'test-csrf'}
        body={'action':'request','kind':'both','address':'new-work@example.test'}
        def post(data):
            return self.client.post('/api/owner-email',headers=headers,json=data)
        with patch.object(m,'mail_configured',return_value=True),patch.object(m,'mail_send') as send:
            self.assertEqual(post(body).status_code,200)
            self.assertEqual(m.get('owner_email'),previous)
            self.assertEqual(send.call_args.args[0],'new-work@example.test')
            token=send.call_args.args[2].rsplit(' ',1)[1]
            confirm={'action':'confirm','kind':'both','token':token}
            self.assertEqual(post({**confirm,'kind':'security'}).status_code,400)
            self.assertEqual(m.get('owner_email'),previous)
            self.assertEqual(post(confirm).status_code,200)
            self.assertEqual(m.get('owner_email'),{'security':'new-work@example.test',
                                                'backup':'new-work@example.test','events':['backup_failed']})
            self.assertEqual({call.args[0] for call in send.call_args_list[1:]},
                             {'old-security@example.test','old-backups@example.test'})
            self.assertEqual(post(confirm).status_code,400)

    def test_owner_notification_addresses_are_hidden_until_2fa_reveal(self):
        m=self.m
        self.seed(True)
        self.addCleanup(m.put,'owner_email',m.get('owner_email') or {})
        m.put('owner_email',{'security':'owner-private@example.test','events':[]})
        code='e2c36d0b1c91cfdede76'
        with m.closing(m.db()) as connection,connection:
            m.policy_record(connection,'owner')
            connection.execute("UPDATE mfa_accounts SET secret=?,recovery=? WHERE kid='owner'",(
                m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),m.json.dumps([m.mfa_recovery_hash('owner',code)])))
        api='/api/owner-email'
        for url in (api,api+'?reveal=1'):
            page=self.client.get(url)
            self.assertTrue(page.json['config']['has_security'])
            self.assertNotIn(b'owner-private@example.test',page.data)
        verified=self.client.post('/two-factor?return=account-email',data={'csrf':'test-csrf','code':code})
        self.assertEqual(verified.location,'/?management=Settings&panel=owner-email&reveal-email=1')
        self.assertIn(b'owner-private@example.test',self.client.get(api+'?reveal=1').data)
        self.assertNotIn(b'owner-private@example.test',self.client.get(api+'?reveal=1').data)

    def test_resend_reply_to_preserves_sender_and_recipient(self):
        import json
        m=self.m
        env={'RESEND_API_KEY':'unit-test-value','RESEND_FROM':'Nexovia Hub <sender@example.test>',
             'MAIL_REPLY_TO':'work@example.test'}
        with patch.dict(os.environ,env),patch.object(m,'urlopen') as deliver:
            m.mail_send('member@example.test','Subject','Body')
            data=json.loads(deliver.call_args.args[0].data)
            self.assertEqual(data['from'],env['RESEND_FROM'])
            self.assertEqual(data['to'],['member@example.test'])
            self.assertEqual(data['reply_to'],env['MAIL_REPLY_TO'])
        with patch.dict(os.environ,{**env,'MAIL_REPLY_TO':'invalid address'}),patch.object(m,'urlopen') as deliver:
            m.mail_send('member@example.test','Subject','Body')
            self.assertNotIn('reply_to',json.loads(deliver.call_args.args[0].data))

    def test_security_overview_download_notification_uses_only_configured_destination(self):
        m=self.m
        settings={'security':'verified-owner@example.test'}
        with patch.dict(os.environ,SECURITY_OVERVIEW_ALERT_EMAIL='download-alerts@example.test'):
            recipient=m.notification_address(settings,'security_overview_downloaded')
            self.assertEqual(recipient,'download-alerts@example.test')
            self.assertEqual(m.notification_address(settings,'security_overview_denied'),settings['security'])
            with patch.object(m,'mail_send') as send:
                self.assertEqual(m.deliver_notification('security_overview_downloaded',recipient,send),'sent')
                send.assert_called_once_with(recipient,'Nexovia Hub security notification',
                    'A Nexovia Hub security overview download was authorized. If this was unexpected, review Owner activity from your saved owner bookmark.')
        with patch.dict(os.environ,SECURITY_OVERVIEW_ALERT_EMAIL=''):
            self.assertEqual(m.notification_address(settings,'security_overview_downloaded'),settings['security'])

    def test_security_overview_requires_password_mfa_and_one_use_email_code(self):
        import re
        from portfolio_hub.backup import TRANSIENT_STATE
        from portfolio_hub.features.security_overview import CHALLENGE_KEY, PATH

        m=self.m
        self.assertIn(CHALLENGE_KEY,TRANSIENT_STATE)
        self.assertIn(self.client.get(PATH).status_code,(403,404))
        self.seed(True)
        m.put('owner_email',{'security':'private-security-address@example.test'})
        self.addCleanup(m.put,'owner_email',{})
        issue={'csrf':'test-csrf','action':'issue','password':'isolated-test-password'}
        with patch.object(m,'mail_configured',return_value=True),patch.object(m,'mail_send') as send,patch.object(m,'email_alert') as alert:
            with self.client.session_transaction() as state:
                state['mfa_at']=time.time()-301
            self.assertIn('/two-factor',self.client.post(PATH,data=issue).location)
            send.assert_not_called()
            with self.client.session_transaction() as state:
                state['mfa_at']=time.time()
            self.assertEqual(self.client.post(PATH,data=issue).status_code,303)
            body=send.call_args.args[2]
            code=re.search(r'code is ([0-9]{8})',body).group(1)
            reference=re.search(r'reference: ([A-F0-9]{8})',body).group(1)
            state=m.get(CHALLENGE_KEY)
            self.assertNotIn(code,state.values())
            pending=self.client.get(PATH)
            self.assertIn(reference.encode(),pending.data)
            self.assertNotIn(code.encode(),pending.data)
            download={'csrf':'test-csrf','action':'download','reference':reference,'code':code}
            response=self.client.post(PATH,data=download)
            self.assertEqual(response.status_code,200)
            self.assertIn('attachment',response.headers['Content-Disposition'])
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            self.assertIn(b'Nexovia Hub security overview',response.data)
            self.assertNotIn(b'private-security-address@example.test',response.data)
            self.assertNotIn(b'isolated-test-password',response.data)
            alert.assert_called_once_with('security_overview_downloaded')
            self.assertEqual(self.client.post(PATH,data=download).status_code,403)
            self.assertEqual([call.args for call in alert.call_args_list],
                             [('security_overview_downloaded',),('security_overview_denied',)])
            self.assertIn(self.client.get(PATH).status_code,(403,404))
        with m.closing(m.db()) as connection:
            self.assertIsNone(connection.execute("SELECT value FROM state WHERE name='owner_session'").fetchone())
            statuses=[row[0] for row in connection.execute(
                "SELECT status FROM owner_activity WHERE operation='Security overview download' ORDER BY id DESC LIMIT 2")]
            self.assertEqual(statuses,[403,200])

    def test_security_overview_invalid_owner_submission_closes_only_that_session(self):
        from portfolio_hub.features.security_overview import PATH

        m=self.m
        self.seed(True)
        m.put('owner_email',{'security':'security-export-test@example.test'})
        self.addCleanup(m.put,'owner_email',{})
        wrong={'csrf':'test-csrf','action':'issue','password':'wrong-password'}
        with patch.object(m,'mail_configured',return_value=True),patch.object(m,'mail_send') as send,patch.object(m,'email_alert') as alert:
            cross_site=self.client.post(PATH,data=wrong,headers={'Origin':'https://unrelated.example'})
            self.assertEqual(cross_site.status_code,403)
            alert.assert_not_called()
            self.assertEqual(self.client.get(PATH).status_code,200)
            wrong_response=self.client.post(PATH,data=wrong)
            self.assertEqual(wrong_response.status_code,403)
            self.assertIn(b'owner session ended',wrong_response.data)
            self.assertIn(self.client.get(PATH).status_code,(403,404))
            send.assert_not_called()
            alert.assert_called_once_with('security_overview_denied')

    def test_preview_mode_keeps_public_pages_and_signin_available(self):
        creator=self.make_creator_session('private-preview-creator')
        with patch.dict(self.m.app.config, PRIVATE_PREVIEW=True):
            landing=self.client.get('/')
            self.assertIn(b'id="hub-search"',landing.data)
            self.assertEqual(self.client.get('/api/discovery').status_code,200)
            self.assertEqual(self.client.get('/about').status_code,200)
            self.assertEqual(self.client.get('/api/state').json['owner'],False)
            self.assertIn(b'Disallow: /',self.client.get('/robots.txt').data)
            self.assertNotIn('X-Robots-Tag',landing.headers)
            self.assertIn(b'href="/create-account">Create account</a>',landing.data)
            self.assertIn(b'action="/create-account"',self.client.get('/create-account').data)
            self.assertNotIn(b'/public-account',self.client.get('/sign-in').data)
            creator_landing=creator.get('/')
            self.assertIn(b'id="hub-search"',creator_landing.data)
            hero=creator_landing.data.split(b'class="hub-hero-actions"',1)[1].split(b'</nav>',1)[0]
            self.assertNotIn(b'/create-account',hero)
            self.assertIn(b'About us',hero)
            self.assertIn(b'Watch the tour',hero)
            self.assertIn(b'Policies',hero)
            settings=creator.get('/account-settings')
            self.assertEqual(settings.status_code,200)
            self.assertNotIn(b'Compare monthly plans',settings.data)
            self.assertNotIn(b'/membership/checkout',settings.data)
            self.assertEqual(creator.get('/membership').status_code,404)
            self.assertEqual(creator.post('/membership').status_code,404)
            for path in ('/public-account','/browsing-portfolio','/donate','/support/plans'):
                self.assertEqual(creator.get(path).status_code,404,path)
                if path!='/support/plans':
                    self.assertEqual(creator.post(path).status_code,404,path)
            self.assertEqual(creator.post('/membership/checkout').status_code,404)
            self.assertEqual(creator.post('/membership/billing').status_code,404)
            import gzip
            for path in ('/','/sign-in','/assets/app.js','/assets/helpdesk.js','/assets/workspace_tools.js','/assets/bookmark.js','/sitemap.xml'):
                raw=self.client.get(path)
                self.assertEqual(raw.status_code,200,path)
                for route in (b'/owner-login',b'/owner-portal/',b'/donate',b'/membership',b'/finance',b'/support/plans',b'/api/storage-plans',b'/api/owner-checkout'):
                    self.assertFalse(route in raw.data,(path,route))
                if path.endswith('.js'):
                    packed=self.client.get(path,headers={'Accept-Encoding':'gzip'})
                    self.assertTrue(gzip.decompress(packed.data)==raw.data,path)
                    packed.close()
                raw.close()
            self.assertEqual(self.client.get('/policies').status_code,200)
            self.assertEqual(self.client.get('/privacy-policy').status_code,200)
            self.assertEqual(self.client.get('/terms-of-service').status_code,200)

    def test_policy_pages_are_public_and_indexable_during_preview(self):
        with patch.dict(self.m.app.config,PRIVATE_PREVIEW=True),patch.dict(os.environ,{'PUBLIC_DOMAIN':'portfolio.example'}):
            robots=self.client.get('/robots.txt').get_data(as_text=True)
            index_rules=robots.split('User-agent: *',1)[1]
            self.assertIn('User-agent: Google-Extended\nDisallow: /',robots)
            self.assertIn('\nDisallow: /\n',index_rules)
            sitemap=self.client.get('/sitemap.xml')
            llms=self.client.get('/llms.txt')
            self.assertEqual((sitemap.status_code,llms.status_code),(200,200))
            self.assertIn(b'<loc>https://portfolio.example/</loc>',sitemap.data)
            self.assertNotIn(b'https://portfolio.example/about',sitemap.data)
            bing=self.client.get('/',headers={'User-Agent':'bingbot'})
            self.assertEqual(bing.status_code,200)
            self.assertNotIn('X-Robots-Tag',bing.headers)
            self.assertIn(b'href="/updates"',bing.data)
            self.assertNotIn(b'id="showcase-link"',bing.data)
            self.assertIn(self.client.get('/showcase').status_code,(403,404))
            for path in ('/privacy-policy','/terms-of-service','/updates'):
                page=self.client.get(path,headers={'User-Agent':'Googlebot'})
                url=('https://portfolio.example'+path).encode()
                self.assertEqual(page.status_code,200)
                self.assertNotIn('X-Robots-Tag',page.headers)
                self.assertIn(f'Allow: {path}$\n',index_rules)
                self.assertIn(b'<link rel="canonical" href="'+url+b'">',page.data)
                self.assertIn(url,sitemap.data)
                self.assertIn(url,llms.data)
            self.assertIn(b'<h1>Project release notes</h1>',self.client.get('/updates').data)
            self.assertIn(b'class="card release-notes"',self.client.get('/updates').data)
            self.assertIn('noindex',self.client.get('/about').headers['X-Robots-Tag'])
            self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)

    def test_guest_scout_search_shows_only_public_work_for_the_matched_profile(self):
        import json
        m=self.m
        creator='scout-public-fixture'
        other='scout-private-fixture'
        self.make_creator_session(creator)
        self.make_creator_session(other)
        self.addCleanup(m.put,'public',m.get('public') or {'portfolios':[]})
        works=[{'id':pid,'banner':{'title':title},'projects':[]}
               for pid,title in [('scout-work','Scout Example Work'),('scout-link-only','Link Only'),
                                 ('scout-held','Paused Work'),('scout-others','Someone Else Work')]]
        m.put('public',{'portfolios':works})
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c);m.profile_tables(c);m.review_tables(c)
            for kid,name,visibility in ((creator,'Scout Example Creator','public'),(other,'Scout Hidden Creator','private')):
                c.execute('UPDATE access_keys SET display=? WHERE id=?',(name,kid))
                c.execute('INSERT INTO personal_profiles VALUES (?,?)',(kid,json.dumps({'visibility':visibility})))
            for work,mode,kid in zip(works,('public','unlisted','public','public'),(creator,creator,creator,other)):
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(work['id'],kid))
                c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(work['id'],mode,''))
            c.execute('INSERT INTO public_review_holds VALUES (?,?,?)',('scout-held',1,time.time()))
        with patch.dict(m.app.config,PRIVATE_PREVIEW=True):
            search=self.client.get('/api/people-search?q=scout')
            self.assertEqual(search.status_code,200)
            people=search.json['items']
            self.assertEqual([(p['name'],p['work']) for p in people],
                             [('Scout Example Creator',[{'id':'scout-work','title':'Scout Example Work'}])])
            scout=self.client.get('/scout/'+people[0]['token'])
            self.assertEqual(scout.status_code,200)
            self.assertIn(b'Scout Example Work',scout.data)
            self.assertNotIn(b'scout-held',scout.data)
            self.assertNotIn(b'scout-others',scout.data)
            person=self.client.get('/api/public-person?token='+people[0]['token']).json
            self.assertEqual([p['id'] for p in person['library']],['scout-work'])
            self.assertIsNone(person['contact_account'])
            cards={p['id']:p for p in self.client.get('/api/discovery').json['portfolios']}
            self.assertEqual(cards['scout-work']['creatorDisplayName'],'Scout Example Creator')
            self.assertEqual(cards['scout-work']['creatorProfileToken'],people[0]['token'])
            self.assertEqual(cards['scout-others']['creatorProfileToken'],'')
            shared=self.client.get('/api/shared-portfolio?portfolio=scout-work')
            self.assertEqual(shared.json['portfolio']['creatorProfileToken'],people[0]['token'])
            self.assertEqual(cards['scout-others']['creatorDisplayName'],'')
            self.assertEqual(self.client.get('/api/shared-portfolio?portfolio=scout-work').status_code,200)
            self.assertEqual(self.client.get('/api/shared-portfolio?portfolio=scout-held').status_code,404)
            self.assertEqual(self.client.get('/api/shared-portfolio?portfolio=scout-link-only').status_code,404)
            self.client.get('/api/state')
            with self.client.session_transaction() as state:
                csrf=state['csrf']
                state['platform_policy']=m.POLICY_VERSION
            self.assertEqual(self.client.post('/api/engagement',json={'action':'like','portfolio':'scout-work'},
                                              headers={'X-CSRF-Token':csrf}).status_code,403)

    def test_privacy_request_and_custom_profession_verification(self):
        guest=self.m.app.test_client()
        self.assertEqual(guest.get('/privacy-request').status_code,200)
        with guest.session_transaction() as state:
            csrf=state['csrf']
        response=guest.post('/privacy-request',data=dict(
            csrf=csrf, good_faith='1', name='Test user',
            email='privacy-fixture@example.test', reason='Please share a copy of my personal data.'))
        self.assertIn(b'Privacy request received',response.data)
        self.assertEqual(guest.get('/api/support?review=1').status_code,403)
        with self.m.closing(self.m.db()) as c:
            self.assertIsNotNone(c.execute("SELECT id FROM support_requests WHERE subject='Privacy rights request' AND body LIKE ?",('%privacy-fixture@example.test%',)).fetchone())

        kid='grouped-professions-fixture'
        actor=self.make_creator_session(kid)
        form=dict(csrf=kid+'-csrf', action='add', share='1')
        self.assertIn(b'Education &amp; research',actor.get('/professions').data)
        self.assertEqual(actor.post('/professions',data={**form,'profession':'artist'}).status_code,303)
        self.assertEqual(actor.post('/professions',data={**form,'profession':'other','other_name':'Book conservator'}).status_code,303)
        self.assertEqual(actor.post('/professions',data={**form,'profession':'other','other_name':'book conservator'}).status_code,409)
        self.assertEqual(actor.post('/professions',data={**form,'profession':'other:Injected role'}).status_code,400)
        key='other:Book conservator'
        self.assertEqual(actor.post('/professions',data={**form,'profession':key,'action':'request','evidence':'Examples of restored books'}).status_code,303)
        self.seed(True)
        endpoint='/api/management-dashboard'
        previous=self.client.get(endpoint).json['counts']['verified_professions']
        with self.m.closing(self.m.db()) as c:
            stamp=c.execute('SELECT updated FROM professional_profiles WHERE kid=? AND profession=?',(kid,key)).fetchone()[0]
        self.assertEqual(self.client.post('/management/professions',data=dict(
            csrf='test-csrf',kid=kid,profession=key,version=str(stamp),decision='approve')).status_code,303)
        self.assertEqual(self.client.get(endpoint).json['counts']['verified_professions'],previous+1)
        self.assertIn(b'Book conservator',self.client.get('/management/professions?state=verified').data)
        badges=actor.get('/api/personal-profile').json['professions']
        self.assertEqual({badge['name']:badge['verified'] for badge in badges},{'Artist':False,'Book conservator':True})

    def test_account_security_email_add_and_change_with_verification(self):
        import json
        m=self.m
        route='/account-settings?section=email'
        kid='account-email-settings-fixture'
        client=self.make_creator_session(kid)
        def remove_fixture():
            with m.closing(m.db()) as connection,connection:
                connection.execute('DELETE FROM session_activity WHERE sid IN (SELECT sid FROM access_sessions WHERE kid=?)',(kid,))
                connection.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
                connection.execute('DELETE FROM account_email WHERE kid=?',(kid,))
                connection.execute('DELETE FROM access_keys WHERE id=?',(kid,))
        self.addCleanup(remove_fixture)
        form=dict(csrf=kid+'-csrf')
        with patch.dict(m.app.config,PRIVATE_PREVIEW=True),patch.dict(os.environ,RESEND_API_KEY='fixture',RESEND_FROM='sender@example.test'),patch.object(m,'urlopen') as send:
            empty=client.get(route)
            self.assertEqual(empty.status_code,200)
            self.assertIn(b'Add email address',empty.data)
            self.assertIn(b'no-store',empty.headers['Cache-Control'].encode())
            self.assertEqual(client.post(route,data=dict(form,action='email',email='first@example.test')).status_code,303)
            self.assertIn(b'Enter the code sent to the address you entered',client.get(route).data)
            self.assertNotIn(b'first@example.test',client.get(route).data)
            self.assertEqual(client.post(route,data=dict(form,action='confirm',code='wrong')).status_code,400)
            code=json.loads(send.call_args.args[0].data)['text'].rsplit(' ',1)[1]
            self.assertEqual(client.post(route,data=dict(form,action='confirm',code=code)).status_code,303)
            self.assertIn(b'Change email address',client.get(route).data)
            self.assertEqual(client.post(route,data=dict(form,action='confirm',code=code)).status_code,400)
            # Addresses populated by verified sign-on have no previous send timestamp.
            with m.closing(m.db()) as connection,connection:
                connection.execute('UPDATE account_email SET sent=NULL WHERE kid=?',(kid,))
            self.assertEqual(client.post(route,data=dict(form,action='email',email='new@example.test')).status_code,303)
            with m.closing(m.db()) as connection:
                self.assertEqual(connection.execute('SELECT address FROM account_email WHERE kid=?',(kid,)).fetchone()[0],
                                 'first@example.test')
            code=json.loads(send.call_args.args[0].data)['text'].rsplit(' ',1)[1]
            self.assertEqual(client.post(route,data=dict(form,action='confirm',code=code)).status_code,303)
            self.assertNotIn(b'new@example.test',client.get(route).data)
            self.assertIn(b'Verified email on file',client.get(route).data)

    def test_account_email_reveal_requires_a_dedicated_single_use_2fa_check(self):
        from portfolio_hub.features.account_limits import tables
        m=self.m
        route='/account-settings?section=email'
        kid='account-email-reveal-fixture'
        client=self.make_creator_session(kid)
        code='e43566a3e34d28606f67'
        secret=m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode()
        with client.session_transaction() as state:
            sid=state['access_sid']
            state.update(mfa_verified=[sid,'email-generation'],mfa_at=time.time())
        def remove_fixture():
            with m.closing(m.db()) as connection,connection:
                for table in ('mfa_accounts','account_email','access_sessions','access_keys'):
                    column='id' if table=='access_keys' else 'kid'
                    connection.execute(f'DELETE FROM {table} WHERE {column}=?',(kid,))
                connection.execute('DELETE FROM session_activity WHERE sid=?',(sid,))
        self.addCleanup(remove_fixture)
        with m.closing(m.db()) as connection,connection:
            tables(connection)
            m.mfa_tables(connection)
            connection.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',
                               (kid,secret,'email-generation',-1,m.json.dumps([m.mfa_recovery_hash(kid,code)])))
            connection.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,'hidden@example.test'))
        for url in (route,route+'&reveal=1','/account-settings'):
            page=client.get(url)
            self.assertIn(b'Verified email on file',page.data)
            self.assertNotIn(b'hidden@example.test',page.data)
        verify='/two-factor?return=account-email'
        self.assertIn(b'Verify and show email',client.get(verify).data)
        step=client.post(verify,data={'csrf':kid+'-csrf','code':code})
        self.assertEqual(step.location,route+'&reveal=1')
        revealed=client.get(step.location)
        self.assertIn(b'hidden@example.test',revealed.data)
        self.assertIn('no-store',revealed.headers['Cache-Control'])
        self.assertNotIn(b'hidden@example.test',client.get(step.location).data)

    def test_creator_self_deletion_requires_email_code_and_closes_account(self):
        import re
        m=self.m
        from portfolio_hub.features.account_limits import tables
        from portfolio_hub.features.deletion_notices import deliver_due
        kid='self-deletion-fixture'
        client=self.make_creator_session(kid)
        path='/account-deletion'
        form=dict(csrf=kid+'-csrf')
        self.assertIn(b'Verify your email address',client.get(path).data)
        with m.closing(m.db()) as c,c:
            tables(c)
            c.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,'delete-fixture@example.test'))
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,kid,generate_password_hash('fixture-password')))
        admin='deletion-team-admin'
        member='deletion-team-member'
        self.make_creator_session(admin)
        self.make_creator_session(member)
        teams=('deletion-team-choice','deletion-team-fallback','deletion-team-alone')
        previous_draft=m.get('draft') or {'portfolios':[]}
        self.addCleanup(m.put,'draft',previous_draft)
        group=lambda pid:dict(id=pid,kind='group',banner={'title':pid},memberPortfolioIds=[])
        m.put('draft',dict(previous_draft,portfolios=previous_draft.get('portfolios',[])+[group(pid) for pid in teams]))
        with m.closing(m.db()) as c,c:
            c.executemany('INSERT INTO portfolio_owners VALUES (?,?)',[(pid,kid) for pid in teams])
            c.executemany('INSERT INTO portfolio_members(pid,kid,role) VALUES (?,?,?)',
                          [(pid,account,role) for pid in teams[:2] for account,role in ((admin,'Admin'),(member,'Member'))])
        self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(client.post(path,data={**form,'action':'confirm','code':'12345678','understand':'1'}).status_code,400)
        with patch.object(m,'mail_send') as send:
            self.assertEqual(client.post(path,data={**form,'action':'send','password':'wrong'}).status_code,403)
            response=client.post(path,data={**form,'action':'send','password':'fixture-password'})
            self.assertEqual(response.status_code,200)
            address,subject,body=send.call_args.args
            self.assertEqual(address,'delete-fixture@example.test')
            code=re.search(r'code is ([0-9]{8})',body)[1]
        with m.closing(m.db()) as c:
            self.assertIsNotNone(c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone())
        self.assertNotIn(b'transfer_deletion-team-alone',response.data)
        response=client.post(path,data={**form,'action':'confirm','code':code,'understand':'1',
                                       'transfer_'+teams[0]:member})
        self.assertEqual(response.status_code,303)
        self.assertIn(b'Deletion is scheduled',client.get(path).data)
        file_name=secrets.token_hex(20)+'.png'
        upload=m.MEDIA/file_name
        upload.write_bytes(b'photo')
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            c.execute('INSERT INTO account_media VALUES (?,?,?,?,?)',(file_name,kid,5,time.time(),''))
            due=c.execute('SELECT due FROM creator_deletion_requests WHERE kid=?',(kid,)).fetchone()[0]
            self.assertAlmostEqual(due-time.time(),86400,delta=5)
            m.finish_deletions(c)
            self.assertTrue(upload.exists())
            self.assertIsNotNone(c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone())
            c.execute('UPDATE creator_deletion_requests SET due=? WHERE kid=?',(time.time()-1,kid))
            m.finish_deletions(c)
            owners=dict(c.execute("SELECT pid,kid FROM portfolio_owners WHERE pid LIKE 'deletion-team-%'"))
            self.assertEqual(owners,{teams[0]:member,teams[1]:admin,teams[2]:'owner'})

            for table,column in (('access_keys','id'),('access_sessions','kid'),('account_email','kid')):
                self.assertIsNone(c.execute(f'SELECT 1 FROM {table} WHERE {column}=?',(kid,)).fetchone())
        m.maintenance_pass_unlocked()
        self.assertFalse(upload.exists())
        with patch.object(m,'mail_send') as send:
            deliver_due(m.db,m.mail_send,m.access_event)
        notices=[call.args[2] for call in send.call_args_list if call.args[0]=='delete-fixture@example.test']
        self.assertTrue(any('always working to improve' in body for body in notices))

    def test_restore_replays_erasures_from_current_register(self):
        import json
        import sqlite3
        import subprocess
        import sys
        from pathlib import Path
        from backup_crypto import pack
        from portfolio_hub import erasure_register
        m=self.m
        kid='restored-erasure-fixture'
        self.make_creator_session(kid)
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO state VALUES (?,?)',('github_sso:'+kid,'{}'))
            m.access_event(c,'other-fixture','Manager action '+kid+' suspend')
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            snapshot=folder/'snapshot.sqlite3'
            archive=folder/'older.phbackup'
            register=folder/'latest.json'
            restored=folder/'restored.sqlite3'
            m.store.snapshot(snapshot)
            with snapshot.open('rb') as source,archive.open('wb') as output:
                pack(source,output,'disposable test passphrase')
            with m.closing(m.db()) as c,c:
                erasure_register.record(c,kid,'creator')
                register.write_text(json.dumps(erasure_register.snapshot(c)),encoding='utf-8')
            result=subprocess.run([sys.executable,'-c',
                "import getpass, restore_backup; getpass.getpass=lambda prompt: 'disposable test passphrase'; restore_backup.main()",
                str(archive),str(restored),'--erasure-register',str(register)],capture_output=True,text=True,timeout=40)
            self.assertEqual(result.returncode,0,result.stderr)
            with m.closing(sqlite3.connect(restored)) as c:
                self.assertIsNone(c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone())
                self.assertIsNotNone(c.execute('SELECT 1 FROM state WHERE name=?',(erasure_register.PREFIX+kid,)).fetchone())
                self.assertIsNone(c.execute('SELECT 1 FROM state WHERE name=?',('github_sso:'+kid,)).fetchone())
                self.assertIsNone(c.execute('SELECT 1 FROM access_audit WHERE event=?',('Manager action '+kid+' suspend',)).fetchone())
                self.assertEqual(c.execute('SELECT COUNT(*) FROM deletion_email_queue').fetchone()[0],0)

    def test_immediate_safety_notices_are_prioritized(self):
        client=self.m.app.test_client()
        path='/report-illegal-content'
        client.get(path)
        with client.session_transaction() as state:
            csrf=state['csrf']
        form=dict(csrf=csrf,good_faith='1',location='https://nexovia.example/?portfolio=test',
                  reason='Test report without real safety information.',name='Test user',email='example@example.test')
        for kind in ('imminent_harm','illegal'):
            self.assertEqual(client.post(path,data={**form,'kind':kind}).status_code,200)
        self.seed(True)
        items=self.client.get('/api/support?review=1&application=illegal-content').json['items']
        self.assertIn('immediate threat',items[0]['subject'])
        self.assertEqual(client.get('/api/support?review=1&application=illegal-content').status_code,403)

    def test_corroborated_safety_hold_and_edit_ends_report_abuse_protection(self):
        m=self.m
        from portfolio_hub.features.account_limits import tables
        author='safety-author-fixture'
        author_client=self.make_creator_session(author)
        reporters={kid:self.make_creator_session(kid) for kid in
                   ('urgent-reporter-a','urgent-reporter-b','urgent-reporter-c','urgent-reporter-d')}
        pid='automated-safety-fixture'
        portfolio={'id':pid,'banner':{'title':'Safety review example'},'template':'general','projects':[]}
        for key in ('draft','public'):
            self.addCleanup(m.put,key,m.get(key) or {'portfolios':[]})
            m.put(key,{'portfolios':[portfolio]})
        with m.closing(m.db()) as c,c:
            tables(c);m.visibility_tables(c)
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,author))
            c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(pid,'public','test-link'))
            for kid in reporters:
                c.execute('UPDATE access_keys SET created=? WHERE id=?',(time.time()-172800,kid))
                c.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,kid+'@example.test'))
        def report(kid):
            return reporters[kid].post('/api/platform',json=dict(action='report',category='immediate',portfolio=pid,reason='Safety concern fixture'),
                                       headers={'X-CSRF-Token':kid+'-csrf'})
        discover=lambda: [p['id'] for p in m.app.test_client().get('/api/discovery').json['portfolios']]
        self.assertEqual(report('urgent-reporter-a').status_code,200)
        self.assertIn(pid,discover())
        client=reporters['urgent-reporter-b']
        response=client.post('/report-illegal-content',data=dict(
            csrf='urgent-reporter-b-csrf',kind='imminent_harm',good_faith='1',
            location='https://nexovia.example/?portfolio='+pid,reason='Second safety concern fixture',
            name='Example reporter',email='urgent-reporter-b@example.test'))
        self.assertEqual(response.status_code,200)
        self.assertNotIn(pid,discover())
        self.assertEqual(m.app.test_client().get('/api/shared-portfolio?portfolio='+pid+'&key=test-link').status_code,404)
        self.assertEqual(author_client.get('/api/my-publication').status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        case=next(x for x in self.client.get('/api/platform').json['cases'] if x['portfolio']==pid and x['owns_hold'])
        restore=self.client.post('/api/platform',json=dict(action='restore_protected',id=case['id'],confirm=True,reason='Confirmed retaliatory reports'),
                                 headers={'X-CSRF-Token':'test-csrf'})
        self.assertEqual(restore.status_code,200)
        self.assertIn(pid,discover())
        for kid in ('urgent-reporter-c','urgent-reporter-d'):
            self.assertEqual(report(kid).status_code,200)
        self.assertIn(pid,discover())
        # The frozen session was revoked. A new valid session can edit again.
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO access_sessions VALUES (?,?,?)',('restored-safety-session',author,time.time()+900))
            c.execute('INSERT INTO session_activity VALUES (?,?,0)',('restored-safety-session',time.time()))
        with author_client.session_transaction() as state:
            state['access_sid']='restored-safety-session'
            state['csrf']=author+'-csrf'
        before=author_client.get('/api/my-publication').json['portfolios'][0]
        self.assertTrue(before['protected'])
        edited=author_client.post('/api/my-publication',json=dict(action='identity',portfolio=pid,focus='general',revision=before['revision']),
                                  headers={'X-CSRF-Token':author+'-csrf'})
        self.assertEqual(edited.status_code,200,edited.get_data(as_text=True))
        self.assertEqual(edited.headers.get('X-Portfolio-Protection-Expired'),'1')
        after=author_client.get('/api/my-publication').json['portfolios'][0]
        self.assertFalse(after['protected'])
        self.assertTrue(after['safety_review'])
        self.assertNotIn(pid,discover())

    def test_owner_verifies_private_profession_without_exposing_it(self):
        kid='owner-profession-moderation-fixture'
        actor=self.make_creator_session(kid)
        form=dict(csrf=kid+'-csrf',profession='writer')
        path='/management/professions/account/'+kid
        self.assertEqual(actor.post('/professions',data={**form,'action':'add_private'}).status_code,303)
        self.assertEqual(actor.post('/professions',data={**form,'action':'request','evidence':'An example of original writing'}).status_code,303)
        self.assertEqual(actor.get(path).status_code,403)
        self.seed(True)
        with self.m.closing(self.m.db()) as c,c:self.m.policy_record(c,'owner')
        response=self.client.post(path,data=dict(csrf='test-csrf',existing='writer',action='verify_existing',confirmed='1'))
        self.assertEqual(response.status_code,303)
        self.assertIn(b'Verified',self.client.get(path).data)
        self.assertEqual(actor.get('/api/personal-profile').json['professions'],[])
        self.assertEqual(actor.post('/professions',data={**form,'action':'share','share':'1'}).status_code,303)
        self.assertTrue(actor.get('/api/personal-profile').json['professions'][0]['verified'])

    def test_birthday_rotation_is_opt_in_and_migrates_existing_values_once(self):
        from cryptography.fernet import Fernet
        from portfolio_hub.features import age_safety,birthday_rotation
        m=self.m
        kid='birthday-rotation-fixture'
        with m.app.app_context(),m.closing(m.db()) as c,c:
            age_safety.safety_tables(c)
            original=age_safety.birthday_cipher().encrypt(b'2001-02-03')
            c.execute('INSERT INTO private_birthdays VALUES (?,?)',(kid,original))
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(birthday_rotation.CONFIG,'1'))
            key=Fernet.generate_key()
            with patch.dict(os.environ,{'NEXOVIA_BIRTHDAY_KEYS':key.decode()}):
                self.assertEqual(age_safety.birthday_cipher().decrypt(original),b'2001-02-03')
                birthday_rotation.rotate_batch(c,now=7200)
                current=c.execute('SELECT encrypted FROM private_birthdays WHERE kid=?',(kid,)).fetchone()[0]
                self.assertNotEqual(current,original)
                self.assertEqual(Fernet(key).decrypt(current),b'2001-02-03')
                self.assertEqual(birthday_rotation.birthday_cipher(c,now=7499).decrypt(original),b'2001-02-03')
                from cryptography.fernet import InvalidToken
                with self.assertRaises(InvalidToken):
                    birthday_rotation.birthday_cipher(c,now=7500).decrypt(original)
                self.assertEqual(birthday_rotation.birthday_cipher(c,now=7501).decrypt(current),b'2001-02-03')
                birthday_rotation.rotate_batch(c,now=14400)
                self.assertEqual(c.execute('SELECT encrypted FROM private_birthdays WHERE kid=?',(kid,)).fetchone()[0],current)
            c.execute('DELETE FROM private_birthdays WHERE kid=?',(kid,))
            c.execute('DELETE FROM state WHERE name IN (?,?)',(birthday_rotation.CONFIG,birthday_rotation.PROGRESS))

    def test_dmca_declarations_and_counter_notice(self):
        for mode in ('dmca','counter'):
            path='/report-illegal-content?procedure='+mode
            page=self.client.get(path)
            self.assertIn(b'name="signed"',page.data)
            with self.client.session_transaction() as state:
                form=dict(csrf=state['csrf'],good_faith='1',name='Test signer',
                          email='dmca@example.test',reason='Test copyright work',
                          location='https://nexovia.example/?portfolio=test')
            self.assertEqual(self.client.post(path,data=form).status_code,400)
            form['signed']='1'
            if mode=='counter':
                self.assertEqual(self.client.post(path,data=form).status_code,400)
                form.update(address='Example street',phone='555-0100')
            self.assertIn(b'Report received',self.client.post(path,data=form).data)

    def test_illegal_content_notice_is_public_but_enters_private_queue(self):
        client=self.m.app.test_client()
        path='/report-illegal-content'
        self.assertEqual(client.get(path).status_code,200)
        with client.session_transaction() as state:
            csrf=state['csrf']
        report={'csrf':csrf,'kind':'copyright','location':'https://nexovia.example/?portfolio=test',
                'reason':'I own the original drawing and am reporting an unauthorized copy.',
                'name':'Example creator','email':'notice-fixture@example.test','good_faith':'1'}
        self.assertEqual(client.post(path,data={**report,'location':'https://nexovia.example.example.test/'}).status_code,400)
        self.assertEqual(client.post(path,data={**report,'csrf':'wrong'}).status_code,403)
        response=client.post(path,data=report)
        self.assertEqual(response.status_code,200)
        self.assertIn(b'Report received',response.data)
        self.assertEqual(client.get('/api/support?review=1').status_code,403)
        with self.m.closing(self.m.db()) as c,c:
            row=c.execute("SELECT id,body FROM support_requests WHERE subject='Copyright infringement notice' AND body LIKE ?",
                          ('%notice-fixture@example.test%',)).fetchone()
            self.assertIn(row[0].encode(),response.data)
            c.execute('DELETE FROM support_requests WHERE id=?',(row[0],))

    def test_anonymous(self):
        self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)
    def test_image_ocr_rejects_credentials_before_storage(self):
        import hashlib
        from image_ocr_tests import screenshot
        from portfolio_hub.features.image_ocr import OCRUnavailable
        client = self.make_creator_session('image-ocr-fixture')
        fixture = secrets.token_urlsafe(32)
        with self.m.closing(self.m.db()) as c,c:
            c.execute('UPDATE access_keys SET digest=? WHERE id=?',(hashlib.sha256(fixture.encode()).hexdigest(),'image-ocr-fixture'))
        for text, status in (
            (fixture,422), ('-----BEGIN PRIVATE KEY-----',422),
            ('Ordinary portfolio screenshot',200), (OCRUnavailable(),503),
        ):
            behavior = {'side_effect': text} if isinstance(text, Exception) else {'return_value': text}
            with patch.object(self.m,'image_text',**behavior), patch.object(self.m,'store_upload',return_value=('stored',200)) as store:
                response = client.post('/api/media',headers={'X-CSRF-Token':'image-ocr-fixture-csrf'},
                    data={'file':(screenshot('Fictional portfolio example'),'screenshot.png')})
                self.assertEqual(response.status_code,status)
                self.assertNotIn(fixture.encode(),response.data)
                self.assertEqual(store.call_count,int(status==200))
    def test_frontend_assets(self):
        with self.client.session_transaction() as state:
            state['platform_policy']=self.m.POLICY_VERSION
        with self.client.get('/') as page:
            self.assertEqual(page.status_code,200)
            self.assertIn("script-src 'self'",page.headers['Content-Security-Policy'])
            script_names = ('ui.js', 'discovery.js', 'layout-geometry.js', 'section-layout.js', 'photo-gallery.js', 'workspace_tools.js', 'integrations.js', 'helpdesk.js', 'creation.js', 'app.js')
            script_positions = [page.data.index(f'src="/assets/{name}"'.encode()) for name in script_names]
            self.assertEqual(script_positions, sorted(script_positions))
            for name in ('site.css', 'landing.css', 'creation.css', 'section-layout.css', *script_names):
                path='/assets/'+name
                self.assertIn(path.encode(),page.data)
                with self.client.get(path) as asset:
                    self.assertEqual(asset.status_code,200)
                    self.assertIn('javascript' if name.endswith('.js') else 'text/css',asset.content_type)
        self.assertEqual(self.client.get('/assets/app.py').status_code,404)
        self.assertEqual(self.client.get('/assets/scripts/workspace.js').status_code,404)

    def test_compressed_assets_revalidate(self):
        import gzip
        url='/assets/app.js'
        with self.client.get(url) as plain,self.client.get(url,headers={'Accept-Encoding':'gzip'}) as compressed:
            self.assertEqual(gzip.decompress(compressed.data),plain.data)
            self.assertLess(len(compressed.data),len(plain.data))
            etag=compressed.headers['ETag']
        with self.client.get(url,headers={'Accept-Encoding':'gzip','If-None-Match':etag}) as cached:
            self.assertEqual(cached.status_code,304)

    def test_welcome_terms_return(self):
        response=self.client.get('/')
        self.assertEqual(response.status_code,200)
        with self.client.get('/platform-policy') as page:
            self.assertIn(b'Your world starts here.',page.data)
            self.assertIn(b'<details class="policy-review">',page.data)
            self.assertLess(page.data.index(b'Full terms and privacy notice'),page.data.index(b'Agree and explore'))
            self.assertIn(b'/assets/landing.css',page.data)
            self.assertIn(b'<span>Build</span>',page.data)
            self.assertIn(b'<span>Learn</span>',page.data)
            self.assertIn(b'<h2>User Safety</h2>',page.data)
        with self.client.session_transaction() as state:
            token=state['csrf']
        rejected=self.client.post('/platform-policy',data={'csrf':token,'version':'older'})
        self.assertEqual(rejected.status_code,403)
        accepted=self.client.post('/platform-policy',data={'csrf':token,'version':self.m.POLICY_VERSION})
        self.assertEqual((accepted.status_code,accepted.location),(303,'/schools/cookie-preferences'))
        self.assertIsNone(self.client.get_cookie('nx_optional_cookies'))
        choice=self.client.post(accepted.location,data={'csrf':token,'choice':'decline'})
        self.assertEqual(choice.location,'/?welcome=1')
        self.assertEqual(self.client.get_cookie('nx_optional_cookies').value,'decline')
        with self.client.get(choice.location) as landing:
            self.assertIn(b'id="hub-search-start"',landing.data)
            self.assertNotIn(b'id="footer-policy"',landing.data)
        self.assertIn('HttpOnly', next(cookie for cookie in accepted.headers.getlist('Set-Cookie')
                                       if cookie.startswith('ph_platform_policy=')))
        self.client.delete_cookie(self.m.app.config['SESSION_COOKIE_NAME'])
        self.assertEqual(self.client.get('/').status_code,200)
        self.client.set_cookie('ph_platform_policy','tampered')
        self.assertEqual(self.client.get('/').status_code,200)

    def test_sidebar_preferences_migrate_per_account(self):
        self.seed(True)
        m=self.m
        route='/api/sidebar-preferences'
        self.assertEqual(self.client.get(route).status_code,200)
        with m.closing(m.db()) as connection, connection:
            m.policy_record(connection,'owner')
            connection.execute('INSERT OR REPLACE INTO sidebar_preferences VALUES (?,?)', (
                'owner','["streaming-workspace","creator-insights","account-security","account-quotas","youtube-analytics","drawer-friend-preferences"]'))
        self.assertEqual(self.client.get(route).json['order'],
                         ['manage-external-apps','account-security','creator-insights','drawer-contact-quick'])
        legacy=['account-security','account-quotas','creator-insights','manage-external-apps']
        response=self.client.post(route,json={'order':legacy},headers={'X-CSRF-Token':'test-csrf'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['order'],['account-security','creator-insights','manage-external-apps'])
        order=['drawer-contact-quick','manage-external-apps']
        self.assertEqual(self.client.post(route,json={'order':order},
                                          headers={'X-CSRF-Token':'test-csrf'}).status_code,200)
        self.client=m.app.test_client()
        self.assertEqual(self.client.get(route).status_code,403)
        self.seed(True)
        self.assertEqual(self.client.get(route).json['order'],order)
        self.assertEqual(self.client.get('/').status_code,200)

    def test_youtube_is_paused_by_default(self):
        from portfolio_hub.features.youtube_integration import youtube_policy_status
        self.assertEqual(youtube_policy_status()['state'],'disabled')
        self.assertEqual(self.client.get('/youtube-analytics/callback').status_code,503)
        self.assertIn(b'data-youtube-enabled="0"',self.client.get('/').data)

    def test_youtube_connection_survives_login_and_disconnect_withdraws_consent(self):
        from urllib.parse import parse_qs, urlsplit
        from portfolio_hub.features import youtube_integration as feature
        from portfolio_hub.features.youtube_connections import read_connection
        m=self.m
        route='/api/youtube-analytics'
        consent='/api/youtube-policy'
        redirect='https://portfolio.example/youtube-analytics/callback'
        headers={'X-CSRF-Token':'test-csrf'}
        self.seed(True)
        with m.closing(m.db()) as connection, connection:
            m.policy_record(connection,'owner')
        configured={'YOUTUBE_INTEGRATION_ENABLED':'1','YOUTUBE_OAUTH_CLIENT_ID':'test-client','YOUTUBE_OAUTH_CLIENT_SECRET':'test-secret',
                    'YOUTUBE_OAUTH_REDIRECT_URI':redirect}
        report={'from_date':'2026-01-01','to_date':'2026-01-28','rows':[],'totals':{}}
        with (patch.dict(os.environ,configured),
              patch.object(feature,'youtube_policy_status',return_value={'state':'ready','observed':None}),
              patch.object(feature.youtube_oauth,'exchange',return_value=('temporary-access',3600,'test-refresh')),
              patch.object(feature.youtube_oauth,'refresh',return_value=('refreshed-access',3600,None)) as refresh,
              patch.object(feature.youtube_oauth,'channel_report',return_value=report) as query,
              patch.object(feature.youtube_oauth,'revoke',return_value=True) as revoke):
            def post(path, **body):
                return self.client.post(path,json=body,headers=headers)
            self.assertEqual(post(route,action='connect').status_code,428)
            self.assertEqual(post(consent,action='accept',version=feature.YOUTUBE_POLICY_VERSION).status_code,200)
            start=post(route,action='connect')
            self.assertEqual(start.status_code,200,start.json)
            params=parse_qs(urlsplit(start.json['url']).query)
            self.assertEqual(params['access_type'],['offline'])
            with m.app.test_client().get('/youtube-analytics/callback',query_string={
                    'state':params['state'][0],'code':'test-provider-code'}) as callback:
                self.assertEqual(callback.status_code,200)
            self.assertEqual(post(route,action='finish').status_code,200)
            with m.closing(m.db()) as connection, connection:
                saved=read_connection(connection,'owner')
                self.assertNotIn(b'test-refresh',saved[2])
            self.client=m.app.test_client()
            self.assertEqual(self.client.get(route).status_code,403)
            self.assertFalse(self.client.get(consent).json['accepted'])
            self.seed(True)
            self.assertTrue(self.client.get(route).json['connected'])
            self.assertTrue(self.client.get(consent).json['accepted'])
            self.assertEqual(self.client.get(route+'?report=1').json,report)
            refresh.assert_called_once_with(('test-client','test-secret',redirect),'test-refresh')
            query.assert_called_once_with('refreshed-access')
            response=post(route,action='disconnect')
            self.assertEqual(response.status_code,200)
            self.assertFalse(response.json['accepted'])
            revoke.assert_called_once_with('test-refresh')
            self.assertFalse(self.client.get(route).json['connected'])
            self.assertFalse(self.client.get(consent).json['accepted'])
            self.assertEqual(self.client.get(route+'?report=1').status_code,428)

    def test_welcome_preserves_shared_portfolio(self):
        self.assertEqual(self.client.get('/?portfolio=public-port&project=public-proj&redirect=https://example.com').status_code,200)
        self.client.get('/platform-policy')
        with self.client.session_transaction() as state:
            token=state['csrf']
        response=self.client.post('/platform-policy',data={'csrf':token,'version':self.m.POLICY_VERSION})
        self.assertEqual(response.location,'/schools/cookie-preferences')
        response=self.client.post(response.location,data={'csrf':token,'choice':'allow'})
        self.assertEqual(response.location,'/?portfolio=public-port&project=public-proj&welcome=1')

    def test_chat_edits_persist_and_only_author_can_edit(self):
        m=self.m
        first=self.make_creator_session('edit-chat-a')
        second=self.make_creator_session('edit-chat-b')
        with m.closing(m.db()) as c,c:
            m.social_tables(c)
            c.execute('INSERT INTO friends(a,b,requester,accepted) VALUES (?,?,?,1)',('edit-chat-a','edit-chat-b','edit-chat-a'))
            mid=c.execute('INSERT INTO direct_messages(sender,recipient,body,created) VALUES (?,?,?,?) RETURNING id',('edit-chat-a','edit-chat-b','Original',time.time())).fetchone()[0]
        with patch.object(m,'safety_settings',return_value={'version':m.SAFETY_VERSION}):
            def edit(client,key,target,text):
                return client.post('/api/social',headers={'X-CSRF-Token':key+'-csrf'},json={'action':'edit','target':target,'id':mid,'body':text})
            self.assertEqual(edit(second,'edit-chat-b','edit-chat-a','Other author').status_code,409)
            self.assertEqual(edit(first,'edit-chat-a','edit-chat-b','Edited').status_code,200)
            result=second.get('/api/social?target=edit-chat-a').json['items'][-1]
            self.assertTrue(result['edited'])
            self.assertEqual(result['body'],'Edited')
            self.assertEqual(edit(first,'edit-chat-a','edit-chat-b','Second edit').status_code,409)

    def test_public_release_log_keeps_detailed_history_and_safe_tour_highlights(self):
        from portfolio_hub.web.tour_video import release_cards

        with patch.dict(self.m.app.config,PRIVATE_PREVIEW=True):
            page=self.client.get('/updates')
            self.assertEqual(page.status_code,200)
            self.assertIn(b'open-source project',page.data)
            self.assertIn(b'independently operated instance',page.data)
            self.assertNotIn(b'Current preview.',page.data)
            notes=self.client.get('/api/release-notes').json['releases']
            for path in ('/','/about','/intro','/security','/updates'):
                surface=self.client.get(path)
                self.assertIn(notes[0]['version'].split()[0].encode(),surface.data[:150000],path)
                self.assertIn(b'Last updated <time',surface.data,path)
        self.assertEqual(len(notes),1)
        self.assertEqual(notes[0]['version'],'Open-source sharing build · 2026-12-23')
        self.assertIn('What changed?',notes[0]['sections'])
        for surface in (page.get_data(as_text=True),str(notes)):
            for internal in ('OWNER_LOGIN_FALLBACK','SECRET_KEY','decoy recovery','DATA_DIR'):
                self.assertNotIn(internal,surface)
        cards=release_cards(self.m.ROOT)
        self.assertGreater(len(cards),0)
        self.assertLessEqual(len(cards),4)
        self.assertEqual(cards[0][0],notes[0]['version'])

    def test_archive_and_publication_safeguards(self):
        page=self.client.get('/updates')
        self.assertIn(b'Open-source sharing build',page.data)
        self.assertNotIn(b'/assets/update-search.js',page.data)
        for stale in (b'V0.7.0 Beta',b'Current preview',b'public launch date',b'donations are paused'):
            self.assertNotIn(stale,page.data)
        self.assertEqual(self.client.get('/api/release-notes').headers['Cross-Origin-Resource-Policy'],'same-origin')
        valid='https://example.org/works?view=1#detail'
        self.assertTrue(self.m.publishable_link(valid))
        for bad in ('https://user@example.org','https://example.org:90000','https://example.org/\u202etest','https://example.org\\path'):
            self.assertFalse(self.m.publishable_link(bad))
        draft=dict(id='links',modules={'resources':True},resourcesPrivate=False,
                   resources=[dict(url=valid),dict(url=bad)],
                   customSections=[dict(id='custom_links',private=False,items=[dict(url=bad,text='Keep')])])
        self.m.sanitize_public([draft],{'links'})
        self.assertEqual(draft['resources'],[dict(url=valid)])
        self.assertEqual(draft['customSections'][0]['items'],[dict(url='',text='Keep')])

    def test_release_policy_review(self):
        latest=self.client.get('/api/release-notes').json['releases'][0]['version'].split()[0]
        self.assertEqual(latest,'Open-source')
        self.assertIn(b'Integration disclosures',self.client.get('/platform-policy').data)

    def test_creator_application_is_private(self):
        client=self.client
        self.assertIn(b'Review platform terms',client.get('/creator-application').data)
        with client.session_transaction() as state:
            self.assertEqual(state['policy_return_path'],'/creator-application')
            token=state['csrf']
        response=client.post('/platform-policy',data={'csrf':token,'version':self.m.POLICY_VERSION})
        self.assertEqual(response.location,'/schools/cookie-preferences')
        response=client.post(response.location,data={'csrf':token,'choice':'decline'})
        self.assertEqual(response.location,'/creator-application')
        self.assertIn(b'type="email"',client.get(response.location).data)
        import re
        m=self.m
        route=response.location
        self.assertEqual(client.post(route,data={'csrf':token,'action':'apply','email':'bad'}).status_code,400)
        email='creator@example.test'
        form={'csrf':token,'action':'apply','email':email,'note':'I make documentaries.',
              'media':'https://example.test/work','human':'1'}
        with patch.object(m,'mail_send') as send:
            self.assertEqual(client.post(route,data=form).status_code,303)
            code=re.search(r'code is ([0-9]{8})',send.call_args.args[2])[1]
        stranger=m.app.test_client()
        self.assertNotIn(email.encode(),stranger.get('/api/support').data)
        self.assertEqual(stranger.get('/api/support?review=1').status_code,403)
        self.assertEqual(client.post(route,data={'csrf':token,'action':'verify','code':code}).status_code,303)
        self.assertIn(b'Application pending',client.get('/create-account/apply?sent=1').data)
        self.assertEqual(client.post(route,data={'csrf':token,'action':'verify','code':code}).status_code,400)
        self.seed(True)
        with m.closing(m.db()) as connection,connection:
            m.policy_record(connection,'owner')
        queue=client.get('/api/support?review=1&application=creator').json['items']
        item=next(row for row in queue if email in row['body'])
        self.assertTrue(item['email_verified'])
        self.assertIn('https://example.test/work',item['body'])
        approval={'id':item['id'],'reviewed':True}
        with patch.object(m,'mail_send') as send:
            result=client.post('/api/creator-applications/approve',json=approval,headers={'X-CSRF-Token':'test-csrf'})
            self.assertEqual(result.status_code,200,result.data)
            key=re.search(r'Activation key: ([A-Za-z0-9_-]{43})',send.call_args.args[2])[1]
        self.assertEqual(client.post('/api/creator-applications/approve',json=approval,headers={'X-CSRF-Token':'test-csrf'}).status_code,409)
        stranger.get('/create-account/invite')
        with stranger.session_transaction() as state:
            self.assertTrue(state['csrf'])
            key_form={'csrf':state['csrf'],'key':key}
        expiry=stranger.post('/create-account/invite/check',data=key_form).json['expires']
        self.assertAlmostEqual(expiry-time.time(),86400,delta=8)
        signup={**key_form,'username':'documentary-creator','display':'Documentary Creator','new_password':'isolated-fixture-pass',
                'confirm_password':'isolated-fixture-pass','policy_version':m.POLICY_VERSION}
        self.assertEqual(stranger.post('/create-account/invite',data=signup).status_code,302)
        stranger.get('/create-account/invite')
        with stranger.session_transaction() as state:
            key_form['csrf']=state['csrf']
        self.assertIsNone(stranger.post('/create-account/invite/check',data=key_form).json['expires'])
        with m.closing(m.db()) as connection,connection:
            connection.execute('DELETE FROM support_requests WHERE id=?',(item['id'],))
            connection.execute('DELETE FROM creator_application_contacts WHERE id=?',(item['id'],))

    def test_preview_public_copy_and_google_disclosures_agree(self):
        with patch.dict(self.m.app.config,PRIVATE_PREVIEW=True):
            about=self.client.get('/about')
            self.assertIn(b'open-source software',about.data)
            self.assertIn(b'independently operated',about.data)
            self.assertNotIn(b'public launch date',about.data)
            self.assertNotIn(b'We acknowledge sponsors who help improve Nexovia Hub for you.',self.client.get('/').data)
            for path in ('/integration-policies','/policies'):
                policy=self.client.get(path)
                self.assertEqual(policy.status_code,200)
                self.assertIn(b'Google sign-in for invited creators',policy.data)
                self.assertIn(b'YouTube Analytics uses its own connection and consent.',policy.data)
            privacy=self.client.get('/privacy-policy')
            self.assertIn(b'Your existing email stays in place.',privacy.data)
            self.assertIn(b'We discard Google sign-in tokens',privacy.data)
            self.assertIn(b'Creator sign-in',self.client.get('/terms-of-service').data)

    def test_content_rules_are_grouped_in_one_readable_section(self):
        page=self.client.get('/policies')
        self.assertEqual(page.status_code,200)
        content=page.data.split(b'<section id="content">',1)[1].split(b'<section id="terms">',1)[0]
        for heading in (b'Publish responsibly',b'content-reports',b'International copyright and US DMCA',b'Messaging and safety'):
            self.assertIn(heading,content)
        self.assertNotIn(b'Terms of Sale',content)
        self.assertIn(b'International copyright and US DMCA',self.client.get('/content-terms').data)

    def test_privacy_policy_url_opens_the_shared_overview(self):
        self.assertIn(b'href="/privacy-policy">Privacy policy</a>',self.client.get('/').data)
        response=self.client.get('/privacy-policy')
        self.assertEqual(response.status_code,200)
        self.assertLess(response.data.index(b'<section id="privacy">'),response.data.index(b'<section id="content">'))
        self.assertEqual(response.data.count(b'<section id="privacy">'),1)
        _,privacy=response.data.split(b'<section id="privacy">',1)
        privacy=privacy.split(b'<section id="cookies">',1)[0]
        self.assertIn(b'<h2>Privacy policy</h2>',privacy)
        self.assertIn(b'Privacy rights and complaints',privacy)
        self.assertIn(b'/privacy-request',privacy)

    def test_terms_url_and_copyright_notice_use_the_shared_overview(self):
        self.assertIn(b'href="/terms-of-service">Terms of service</a>',self.client.get('/').data)
        response=self.client.get('/terms-of-service')
        self.assertEqual(response.status_code,200)
        self.assertLess(response.data.index(b'<section id="terms">'),response.data.index(b'<section id="content">'))
        self.assertEqual(response.data.count(b'<section id="terms">'),1)
        terms=response.data.split(b'<section id="terms">',1)[1].split(b'<section id="privacy">',1)[0]
        self.assertIn(b'id="copyright"',terms)
        self.assertIn(b'You keep the rights you hold in the work you publish.',terms)
        self.assertIn(b'href="/report-illegal-content"',terms)

    def test_parental_notice_requires_a_creator_session_and_active_restrictions(self):
        self.assertNotIn(b'hub-parental-notice',self.client.get('/').data)
        self.assertFalse(self.client.get('/api/state').json.get('parental_restricted'))
        creator=self.make_creator_session('guardian-notice-creator')
        self.assertIn(b'id="hub-parental-notice" class="card" hidden',creator.get('/').data)
        self.assertFalse(creator.get('/api/state').json['parental_restricted'])

    def test_policy_blueprints(self):
        terms=self.client.get('/api/platform-policy')
        self.assertEqual(terms.get_json()['version'],self.m.POLICY_VERSION)
        catalog=self.client.get('/api/integration-policies')
        self.assertEqual({item['key'] for item in catalog.json['items']},{'youtube','github','twitch','linkedin','discord','spotify'})
        self.assertEqual(self.client.get('/api/youtube-analytics').status_code,403)

    def test_media_and_account_upload_allowances(self):
        from portfolio_hub.features.upload_allowances import file_allowance
        from io import BytesIO
        m=self.m
        limits={'all':95,'image':20,'audio':50,'video':95,'pdf':0}
        self.assertEqual(file_allowance(limits)['limits'],{'image':20,'audio':50,'video':95,'pdf':0})
        self.assertEqual(file_allowance(limits,120)['limits'],{'image':120,'audio':120,'video':120,'pdf':0})
        self.assertEqual(file_allowance(limits,120)['label'],'Limit increased by operator')
        self.assertEqual(file_allowance(limits,10)['label'],'Custom limit set by operator')
        client=self.make_creator_session('upload-override-test')
        with m.closing(m.db()) as c,c:
            m.account_overrides(c,'upload-override-test')
            c.execute('INSERT INTO account_overrides VALUES (?,?)',('upload-override-test','{"upload":0}'))
        self.assertEqual(client.get('/api/account-quota').json['upload_limits']['limits']['image'],0)
        denied=client.post('/api/media',headers={'X-CSRF-Token':'upload-override-test-csrf'},data={'file':(BytesIO(b'file'),'photo.png')})
        self.assertEqual(denied.status_code,413)

    def test_upload_processing_budget_preserves_file_caps_and_releases_slots(self):
        from io import BytesIO
        from portfolio_hub.features import upload_processing
        m=self.m
        client=self.make_creator_session('upload-budget-fixture')
        self.seed(True)
        path='/server-management'
        self.addCleanup(m.put,'upload_processing_mb',m.get('upload_processing_mb') or upload_processing.DEFAULT_PROCESSING_MB)
        cap_before=client.get('/api/account-quota').json['upload_limits']['limits']
        form={'csrf':'test-csrf','section':'upload-processing','processing_mb':'12000'}
        self.assertEqual(client.post(path,data=form).status_code,403)
        self.assertEqual(self.client.post(path,data={**form,'processing_mb':'24001'}).status_code,400)
        self.assertEqual(self.client.post(path,data=form).status_code,303)
        self.assertEqual(client.get('/api/account-quota').json['upload_limits']['limits'],cap_before)
        processing=upload_processing.UploadProcessing()
        with patch.object(upload_processing,'disk_usage',return_value=type('Disk',(),{'free':20_000_000_000})()):
            self.assertTrue(processing.acquire('one',1_000_000_000,7000))
            self.assertFalse(processing.acquire('one',1,7000))
            self.assertFalse(processing.acquire('two',1_000_000_000,5000))
            self.assertTrue(processing.acquire('two',1_000_000_000,7000))
            self.assertFalse(processing.acquire('three',1,7000))
            processing.release('one')
            self.assertTrue(processing.acquire('three',1,7000))
            processing.release('three')
            processing.release('two')
        self.assertEqual(processing.status(),(0,0))
        headers={'X-CSRF-Token':'upload-budget-fixture-csrf'}
        with patch.object(m.UPLOAD_PROCESSING,'acquire',return_value=False):
            response=client.post('/api/media',headers=headers,data={'file':(BytesIO(b'invalid'),'photo.png')})
            self.assertEqual(response.status_code,429)
            self.assertEqual(response.headers['Retry-After'],'10')
        response=client.post('/api/media',headers=headers,data={'file':(BytesIO(b'invalid'),'photo.png')})
        self.assertEqual(response.status_code,400)
        self.assertEqual(m.UPLOAD_PROCESSING.status(),(0,0))

    def test_owner_upload_override_uses_operator_default(self):
        m=self.m
        creator=self.make_creator_session('upload-default-fixture')
        self.seed(True)
        path='/server-management'
        initial=m.get('upload_limits')
        form={'csrf':'test-csrf','section':'owner-upload','owner_upload':'500'}
        self.assertEqual(creator.post(path,data=form).status_code,403)
        self.assertEqual(self.client.post(path,data={**form,'owner_upload':'1001'}).status_code,400)
        self.assertEqual(self.client.post(path,data=form).location,'/server-management#uploads')
        with m.closing(m.db()) as c,c:
            self.assertEqual(m.account_upload_allowance(c,'owner')['limits']['video'],500)
        response=creator.get('/api/account-quota').json['upload_limits']
        self.assertEqual(response['limits']['video'],m.UPLOAD_DEFAULTS['video'])
        self.assertEqual(response['source'],'global')
        self.assertEqual(m.get('upload_limits'),initial)
        with self.client.session_transaction() as state:
            state['mfa_at']=time.time()-400
        self.assertEqual(self.client.post(path,data=form).status_code,403)
        self.seed(True)
        self.assertEqual(self.client.post(path,data={**form,'owner_upload':''}).status_code,303)
        with m.closing(m.db()) as c,c:
            self.assertEqual(m.account_upload_allowance(c,'owner')['limits']['video'],m.upload_limits()['video'])

    def test_owner_2fa_returns_to_allowlisted_dashboard_tab(self):
        import base64
        m=self.m
        self.seed(True)
        with m.closing(m.db()) as c,c:
            valid_secret=base64.b32encode(b'test secret sample!!').decode()
            c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(m.mfa_cipher().encrypt(valid_secret.encode()).decode(),))
        route='/two-factor?return=dashboard&tab=Server'
        with patch.object(m,'mfa_step',return_value=123):
            response=self.client.post(route,data={'csrf':'test-csrf','code':'123456','action':'verify'})
        self.assertEqual(response.location,'/?management=Server')
        review=self.client.get('/management/security?tab=Storage')
        self.assertIn(b'href="/?management=Storage"',review.data)
        self.assertIn(b'href="/two-factor?return=security-review&amp;tab=Storage"',review.data)
        with m.app.test_request_context('/two-factor?return=dashboard&tab=Settings&panel=provider-security'):
            self.assertEqual(m.mfa_return_path('owner'),'/?management=Settings&panel=provider-security')
        with m.app.test_request_context('/two-factor?return=security-review&tab=Storage'):
            self.assertEqual(m.mfa_return_path('owner'),'/management/security?tab=Storage')
        with m.app.test_request_context('/two-factor?return=dashboard&tab=//other.example'):
            self.assertEqual(m.mfa_return_path('owner'),'/?management=Overview')
            self.assertEqual(m.mfa_return_path('creator'),'/')

    def test_pending_mfa(self):
        self.seed()
        self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)
        with self.client.session_transaction() as s: data=dict(s)
        with self.m.app.test_request_context('/'):
            self.m.session.update(data)
            self.assertFalse(self.m.is_owner())

    def test_owner_challenge_assets_during_login_and_maintenance(self):
        import re
        m=self.m
        self.seed()
        self.addCleanup(m.reset_store,{'phase':'normal','deadline':0})
        for maintenance in (False,True):
            if maintenance:
                m.reset_store({'phase':'locked','reason':'manual_maintenance','deadline':0})
            with self.subTest(maintenance=maintenance):
                page=self.client.get('/two-factor?return=dashboard&tab=Server')
                self.assertEqual(page.status_code,200)
                self.assertIn(b'Verify and continue',page.data)
                assets=set(re.findall(r'/assets/[\w.-]+',page.get_data(as_text=True)))
                self.assertIn('/assets/site.css',assets)
                for path in assets:
                    with self.client.get(path) as asset:
                        self.assertEqual(asset.status_code,200,path)
                        self.assertIn('text/css' if path.endswith('.css') else 'javascript',asset.mimetype)
                self.assertIn(self.client.get('/api/owner-accounts').status_code,(403,503))
                self.assertNotEqual(self.client.get('/assets/app.js').status_code,200)
    def test_expired(self):
        self.seed(True,True)
        self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)
    def test_verified(self):
        self.seed(True)
        self.assertEqual(self.client.get('/api/authentication-activity').status_code,200)
    def test_csrf(self):
        self.seed(True)
        self.assertEqual(self.client.post('/api/owner-accounts',json={}).status_code,403)
    def test_write_origin_and_session_token_are_independent(self):
        client=self.make_creator_session('write-origin')
        route='/api/content-preferences'
        token={'X-CSRF-Token':'write-origin-csrf'}
        for headers in ({'Origin':'https://elsewhere.example'},
                        {'Referer':'https://other.localhost/path'},
                        {'Sec-Fetch-Site':'same-site'}, {'Sec-Fetch-Site':'cross-site'}):
            with self.subTest(headers=headers):
                result=client.post(route,json={'preferences':['art']},headers={**token,**headers})
                self.assertEqual(result.status_code,403)
        for headers in ({'Origin':'http://localhost:80'}, {'Referer':'http://localhost/discover'},
                        {'Origin':'null','Sec-Fetch-Site':'same-origin'}, {}):
            with self.subTest(headers=headers):
                self.assertEqual(client.post(route,json={'preferences':['art']},headers=headers).status_code,403)
                self.assertEqual(client.post(route,json={'preferences':['art']},headers={**token,**headers}).status_code,200)
        self.assertEqual(client.post('/access-logout',data={'csrf':'invalid-☀'}).status_code,403)
        self.assertEqual(client.post('/access-logout',data={'csrf':token['X-CSRF-Token']},headers={'Origin':'https://unrelated.example'}).status_code,403)
        self.assertEqual(client.get('/api/content-preferences').status_code,200)

    def test_canonical_write_origin_checks_scheme_host_and_port(self):
        from portfolio_hub.web.origin import trusted_write_source
        expected='https://nexovia.example'
        self.assertTrue(trusted_write_source({'Origin':expected+':443'},expected))
        for origin in ('http://nexovia.example',expected+':8443',expected+'.example',
                       'https://other.nexovia.example','https://user@nexovia.example',
                       expected+'/path',expected+':invalid','https://[invalid'):
            with self.subTest(origin=origin):
                self.assertFalse(trusted_write_source({'Origin':origin,'Referer':expected+'/'},expected))
    def test_stale_step_up(self):
        self.seed(True)
        with self.client.session_transaction() as s:s['mfa_at']=time.time()-301
        with patch.object(self.m,'policy_accepted',return_value=True):
            r=self.client.post('/api/owner-accounts',json={},headers={'X-CSRF-Token':'test-csrf'})
        self.assertEqual(r.status_code,403)
        self.assertIn('Recent verification',r.get_json()['error'])
    def test_fallback_disabled(self):
        self.assertEqual(self.client.get('/login').status_code,404)

    def test_staff_examples_are_drafts_until_published_and_cannot_be_forged(self):
        m=self.m
        for key in ('draft','public','portfolio_meta','publication_meta'):
            self.addCleanup(m.put,key,m.get(key) or {})
            m.put(key,{'portfolios':[]} if key in ('draft','public') else {})
        self.seed(True)
        guest=m.app.test_client()
        manager=self.make_creator_session('sample-manager',['inbox'])
        mod=self.make_creator_session('sample-mod',['inbox'])
        normal=self.make_creator_session('sample-normal')
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.account_overrides(c,'sample-mod')
            c.execute('INSERT INTO account_overrides VALUES (?,?)',('sample-mod',m.json.dumps({'staff':'mod'})))
        def sample(pid):
            return dict(id=pid,template='artist',banner={'title':'Practice gallery'},projects=[],siteExample=True)
        for client,kid in [(mod,'sample-mod'),(normal,'sample-normal')]:
            self.assertFalse(client.get('/api/state').json['can_create_examples'])
            denied=client.put('/api/own-portfolio',json=dict(portfolio=sample(kid),revision='new'),
                headers={'X-CSRF-Token':kid+'-csrf','X-Example-Portfolio':kid})
            self.assertEqual(denied.status_code,403)
        self.assertTrue(manager.get('/api/state').json['can_create_examples'])
        for client,kid,pid in [(self.client,'owner','sample-owner'),(manager,'sample-manager','sample-team'),(normal,'sample-normal','sample-regular')]:
            headers={'X-CSRF-Token':'test-csrf' if kid=='owner' else kid+'-csrf'}
            extra={'X-Example-Portfolio':pid} if client!=normal else {}
            if kid=='owner':
                response=client.put('/api/draft',json={'portfolios':[sample(pid)]},
                    headers={**headers,**extra,'X-Draft-Revision':client.get('/api/state').json['revision']})
            else:
                response=client.put('/api/own-portfolio',json=dict(portfolio=sample(pid),revision='new'),headers={**headers,**extra})
            self.assertEqual(response.status_code,200,response.data[:200])
            self.assertNotIn(pid,[p['id'] for p in guest.get('/api/discovery').json['portfolios']])
            revision=next(p['revision'] for p in client.get('/api/my-publication').json['portfolios'] if p['id']==pid)
            response=client.post('/api/my-publication',json=dict(action='publish',portfolio=pid,revision=revision,
                visibility='public',projects=[]),headers=headers)
            self.assertEqual(response.status_code,200,response.data[:200])
            published=next(p for p in guest.get('/api/discovery').json['portfolios'] if p['id']==pid)
            self.assertEqual(published.get('siteExample',False),client!=normal)

    def test_discovery_refresh_scopes_private_metadata(self):
        m=self.m
        creator=self.make_creator_session('refresh-author')
        guest=m.app.test_client()
        for key in ('draft','public','portfolio_meta'):
            self.addCleanup(m.put,key,m.get(key) or {})
        ids=['refresh-public','refresh-own','refresh-other']
        data={'portfolios':[dict(id=pid,banner={'title':pid},projects=[]) for pid in ids]}
        m.put('draft',data)
        m.put('public',data)
        m.put('portfolio_meta',{pid:{'created_at':'2026-01-01'} for pid in ids})
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            c.execute("INSERT INTO portfolio_owners VALUES ('refresh-own','refresh-author')")
            c.execute("INSERT INTO portfolio_visibility VALUES ('refresh-public','public','')")
            c.execute('CREATE TABLE IF NOT EXISTS favourites (kid TEXT,pid TEXT,PRIMARY KEY(kid,pid))')
            c.executemany("INSERT INTO favourites VALUES ('refresh-author',?)",[(pid,) for pid in ids])
        self.assertEqual(guest.get('/api/workspace-discovery').status_code,403)
        public=guest.get('/api/discovery').json
        self.assertNotIn('refresh-own',public['dates'])
        self.assertNotIn('favourites',public)
        with patch.object(m,'visible_snapshot',wraps=m.visible_snapshot) as snapshots:
            result=creator.get('/api/workspace-discovery')
            self.assertEqual(snapshots.call_count,1)
        self.assertIn('no-store',result.headers['Cache-Control'])
        self.assertEqual(result.json['favourites'],['refresh-public'])
        self.assertNotIn('refresh-other',result.json['dates'])
        self.assertIn('refresh-own',result.json['dates'])
        self.assertEqual(result.json['dates'],creator.get('/api/creation-dates').json['dates'])
        with creator.session_transaction() as state:
            state['portfolio_grants']={'refresh-other':'invalid'}
        self.assertIsNone(creator.get('/api/workspace-discovery').json['dates'])

    def test_directory_excludes_frozen_creators_without_per_account_queries(self):
        m=self.m
        with m.closing(m.db()) as c,c:
            m.access_tables(c);m.profile_tables(c);m.incident_tables(c)
            for kid in ('bulk-open','bulk-incident','bulk-held'):
                c.execute('INSERT INTO access_keys(id,digest,label,display,used,created,hours,portfolios) VALUES (?,?,?,?,?,?,?,?)',
                          (kid,secrets.token_hex(32),kid,kid,1,time.time(),1,'[]'))
                c.execute('INSERT INTO personal_profiles VALUES (?,?)',(kid,m.json.dumps(dict(visibility='public'))))
            c.execute("INSERT INTO moderation_holds VALUES ('bulk-held',0)")
            c.execute("INSERT INTO auth_incidents(kid,opened,updated,failures,restriction) VALUES ('bulk-incident',0,0,1,'hold')")
            with patch.object(m,'account_status',side_effect=AssertionError):
                self.assertEqual([kid for kid,_,_ in m.discoverable_people(c) if kid.startswith('bulk-')],['bulk-open'])
            c.rollback()

    def test_discovery(self):
        with patch.dict(os.environ,{'PUBLIC_DOMAIN':'portfolio.example'}):
            for path in ('robots.txt','llms.txt','sitemap.xml'):
                response=self.client.get('/'+path)
                self.assertEqual(response.status_code,200)
                self.assertIn(b'https://portfolio.example/',response.data)
                self.assertNotIn(b'isolated-test-portal-for-regression-1234',response.data)
        self.assertIn('noindex',self.client.get('/api/owner-accounts').headers['X-Robots-Tag'])

    def test_public_language_review_is_version_bound_and_limits_submissions(self):
        m=self.m
        kid,pid='language-author','language-story'
        author=self.make_creator_session(kid)
        story=dict(id=pid,template='journalist',banner={'title':'An article about KkR'},projects=[])
        for key in ('draft','public','publication_meta','portfolio_meta'):
            self.addCleanup(m.put,key,m.get(key) or {})
        m.put('draft',{'portfolios':[story]})
        m.put('public',{'portfolios':[]})
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,kid))
        def publish(mode):
            route='/api/my-publication'
            revision=author.get(route).json['portfolios'][0]['revision']
            return author.post(route,headers={'X-CSRF-Token':kid+'-csrf'},json=dict(
                action='publish',portfolio=pid,projects=[],revision=revision,visibility=mode))
        self.assertEqual(publish('private').status_code,200)
        blocked=publish('unlisted')
        self.assertEqual(blocked.status_code,423)
        url=blocked.json['language_review']
        self.assertIn('kkr',blocked.json['error'])
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertIn(b'Reporting on a real event',author.get(url).data)
        def submit():
            with m.closing(m.db()) as c:
                version=c.execute('SELECT version FROM language_attempts WHERE pid=?',(pid,)).fetchone()[0]
            form={'version':version,'term-kkr':'A quotation in the news article','kind':'journalism','csrf':kid+'-csrf'}
            return author.post(url,data=form),version
        response,version=submit()
        self.assertEqual(response.status_code,303)
        self.assertEqual(submit()[0].status_code,409)
        self.seed(True)
        queue='/management/publication-language'
        self.assertIn(b'A quotation',self.client.get(queue).data)
        self.assertEqual(self.client.post(queue,data=dict(version=version,pid=pid,decision='approved',csrf='test-csrf')).status_code,303)
        self.assertEqual(publish('public').status_code,200)
        self.assertIn(pid,[x['id'] for x in self.client.get('/api/discovery').json['portfolios']])
        draft=m.get('draft')
        draft['portfolios'][0]['banner']['title']='Updated quote: KKR'
        m.put('draft',draft)
        self.assertEqual(publish('public').status_code,423)
        self.assertEqual(submit()[0].status_code,429)

    def test_dropped_portfolio_expires_from_discovery_and_shared_links(self):
        m=self.m
        from portfolio_hub.features.dropped_portfolios import DROP_WINDOW_SECONDS
        kid='drop-countdown-creator'
        client=self.make_creator_session(kid)
        visitor=m.app.test_client()
        self.addCleanup(m.put,'draft',m.get('draft') or {'portfolios':[]})
        self.addCleanup(m.put,'public',m.get('public') or {'portfolios':[]})
        pid='drop-countdown-portfolio'
        media='/media/video/'+'a'*40+'.mp4'
        draft={'id':pid,'kind':'individual','status':'dropped','offlineAt':1,
               'template':'blank','banner':{'title':'Example portfolio','preview':media},'projects':[]}
        m.put('draft',{'portfolios':[draft]})
        with m.closing(m.db()) as connection,connection:
            m.visibility_tables(connection)
            connection.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,kid))
        route='/api/my-publication'
        headers={'X-CSRF-Token':kid+'-csrf'}

        def publish(visibility):
            item=client.get(route).json['portfolios'][0]
            return client.post(route,json=dict(portfolio=pid,revision=item['revision'],action='publish',
                                              visibility=visibility),headers=headers)

        started=int(time.time())
        self.assertEqual(publish('public').status_code,200)
        first=client.get(route).json['portfolios'][0]
        self.assertGreaterEqual(first['offline_at'],started+DROP_WINDOW_SECONDS)
        self.assertEqual(publish('unlisted').status_code,200)
        self.assertEqual(client.get(route).json['portfolios'][0]['offline_at'],first['offline_at'])
        token=client.get('/api/shareable',query_string={'portfolio':pid}).json['key']
        path='/api/shared-portfolio'
        params={'portfolio':pid,'key':token}
        self.assertEqual(visitor.get(path,query_string=params).status_code,200)
        with patch.object(m,'BUCKET_ENABLED',True),patch.object(m,'bucket_client') as bucket,patch.object(m,'bucket_name',return_value='fixture'):
            bucket.return_value.get_object.return_value={'Body':unittest.mock.Mock(iter_chunks=lambda _:iter([b'private'])),'ContentLength':7}
            response=visitor.get(media)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.data,b'private')
            bucket.return_value.generate_presigned_url.assert_not_called()
            self.assertEqual(m.app.test_client().get(media).status_code,404)
        self.assertEqual(publish('public').status_code,200)
        self.assertIn(pid,{p['id'] for p in visitor.get('/api/discovery').json['portfolios']})
        snapshot=m.get('public')
        snapshot['portfolios'][0]['offlineAt']=int(time.time())+30
        m.put('public',snapshot)
        with patch.object(m,'BUCKET_ENABLED',True),patch.object(m,'bucket_client') as bucket,patch.object(m,'bucket_name',return_value='fixture'):
            sign=bucket.return_value.generate_presigned_url
            sign.return_value='https://example.test/temporary-media'
            self.assertEqual(visitor.get(media).status_code,302)
            self.assertIn(sign.call_args.kwargs['ExpiresIn'],range(1,31))
        snapshot['portfolios'][0]['offlineAt']=int(time.time())-1
        m.put('public',snapshot)
        self.assertEqual(visitor.get(path,query_string=params).status_code,404)
        self.assertFalse(visitor.get('/api/shareable',query_string={'portfolio':pid}).json['available'])
        self.assertNotIn(pid,{p['id'] for p in visitor.get('/api/discovery').json['portfolios']})
        self.assertFalse(client.get(route).json['portfolios'][0]['published'])
        self.assertEqual(publish('public').status_code,409)
        self.assertEqual(m.get('draft')['portfolios'][0]['id'],pid)

    def test_recent_discovery_tracks_first_global_publication_only(self):
        m=self.m
        kid='recent-discovery-creator'
        client=self.make_creator_session(kid)
        headers={'X-CSRF-Token':kid+'-csrf'}
        old=dict(id='recent-old',kind='individual',template='blank',banner={'title':'Older portfolio'},projects=[])
        team=dict(id='recent-team',kind='group',template='development-team',banner={'title':'New team'},projects=[],
                  discoverAddedAt='2099-01-01T00:00:00+00:00')
        for key in ('draft','public','portfolio_meta','publication_meta'):
            self.addCleanup(m.put,key,m.get(key) or {})
        def remove_fixture():
            with m.closing(m.db()) as connection,connection:
                for pid in (old['id'],team['id']):
                    connection.execute('DELETE FROM portfolio_owners WHERE pid=?',(pid,))
                    connection.execute('DELETE FROM portfolio_visibility WHERE pid=?',(pid,))
                connection.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
                connection.execute('DELETE FROM access_keys WHERE id=?',(kid,))
        self.addCleanup(remove_fixture)
        m.put('draft',{'portfolios':[old,team]})
        m.put('public',{'portfolios':[old]})
        created='2025-01-01T00:00:00+00:00'
        m.put('portfolio_meta',{old['id']:{'created_at':created,'first_discovered_at':created}})
        with m.closing(m.db()) as connection,connection:
            m.visibility_tables(connection)
            connection.executemany('INSERT INTO portfolio_owners VALUES (?,?)',[(p['id'],kid) for p in (old,team)])
            connection.execute("INSERT INTO portfolio_visibility VALUES (?,'public','test-link')",(old['id'],))

        def discovery():
            return {p['id']:p['discoverAddedAt'] for p in self.client.get('/api/discovery').json['portfolios']}
        route='/api/my-publication'
        def recent():
            return {p['id']:p.get('discoverRecentAt') for p in self.client.get('/api/discovery').json['portfolios']}
        def publish(portfolio, visibility=None, action='publish', recent_opt_in=None):
            item=next(p for p in client.get(route).json['portfolios'] if p['id']==portfolio['id'])
            data=dict(portfolio=portfolio['id'],revision=item['revision'],action=action)
            if visibility:data['visibility']=visibility
            if recent_opt_in is not None:data['recent_opt_in']=recent_opt_in
            response=client.post(route,json=data,headers=headers)
            self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(discovery(),{old['id']:None})
        publish(team,'members')
        self.assertEqual(discovery(),{old['id']:None})
        result=client.post('/api/visibility',json=dict(pid=team['id'],mode='public'),headers=headers)
        self.assertEqual(result.status_code,200,result.json)
        first=discovery()[team['id']]
        self.assertGreater(first,created)
        self.assertNotEqual(first,team['discoverAddedAt'])
        publish(team,action='save')
        publish(team,action='unpublish')
        self.assertNotIn(team['id'],discovery())
        publish(team,'public')
        publish(old,'public')
        self.assertEqual(discovery(),{old['id']:None,team['id']:first})
        self.assertEqual(recent(),{old['id']:None,team['id']:None})
        current=next(p for p in client.get(route).json['portfolios'] if p['id']==team['id'])
        self.assertFalse(current['recent_opt_in'])
        invalid=client.post(route,json=dict(portfolio=team['id'],revision=current['revision'],action='publish',
            visibility='members',recent_opt_in=True),headers=headers)
        self.assertEqual(invalid.status_code,400)
        publish(team,'public',recent_opt_in=True)
        self.assertEqual(recent()[team['id']],first)
        publish(old,action='recent-setting',recent_opt_in=True)
        legacy=recent()[old['id']]
        self.assertIsNotNone(legacy)
        self.assertIsNone(discovery()[old['id']])
        publish(old,'public',recent_opt_in=False)
        self.assertIsNone(recent()[old['id']])
        publish(old,'public',recent_opt_in=True)
        self.assertEqual(recent()[old['id']],legacy)
        publish(team,action='unpublish')
        self.assertNotIn(team['id'],recent())
        publish(team,'public')
        self.assertEqual(recent()[team['id']],first)


    def make_creator_session(self,kid,permissions=()):
        import json
        m=self.m
        sid=secrets.token_urlsafe(24)
        with m.closing(m.db()) as c,c:
            m.access_tables(c); m.platform_tables(c); m.idle_tables(c)
            c.execute('INSERT INTO access_keys(id,digest,label,display,used,created,hours,portfolios) VALUES (?,?,?,?,?,?,?,?)',
                      (kid,secrets.token_hex(32),'Creator','Same name',1,time.time(),1,'[]'))
            c.execute('INSERT INTO access_sessions VALUES (?,?,?)',(sid,kid,time.time()+3600))
            c.execute('INSERT INTO session_activity VALUES (?,?,0)',(sid,time.time()))
            if permissions:
                c.execute('INSERT INTO managers VALUES (?,?)',(kid,json.dumps(permissions)))
                m.mfa_tables(c)
                c.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',(kid,'unused-test-secret','staff-test',-1,'[]'))
            m.policy_record(c,kid)
        client=m.app.test_client()
        with client.session_transaction() as state:
            state.update(access_sid=sid,csrf=kid+'-csrf')
            if permissions:
                state.update(mfa_verified=[sid,'staff-test'],mfa_at=time.time())
        return client

    def test_team_project_locks_scope_and_keep_parallel_edits(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        m=self.m
        team='lock-education-team'
        a,b,admin,stranger=('lock-member-a','lock-member-b','lock-admin','lock-stranger')
        clients={actor:self.make_creator_session(actor) for actor in (a,b,admin,stranger)}
        original=m.get('draft')
        self.addCleanup(m.put,'draft',original)
        before={key:m.get(key) or {} for key in (m.project_locks.LEASES,m.project_locks.PROTECTIONS)}
        for key,value in before.items():
            self.addCleanup(m.put,key,value)
        first=dict(id='robot',title='Robot',description='First')
        second=dict(id='research',title='Research',description='Second')
        m.put('draft',{'portfolios':[dict(id=team,kind='group',template='education',projects=[first,second])]})
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,admin))
            c.executemany('INSERT INTO portfolio_members VALUES (?,?,?,?)',[
                (team,a,'Member','["robot"]'),(team,b,'Outside Collaborator','["robot","research"]'),
            ])

        def post(actor,project,action,**payload):
            return clients[actor].post('/api/project-edit-lock',json=dict(
                portfolio=team,project=project,action=action,**payload),headers={'X-CSRF-Token':actor+'-csrf'})

        def save(actor,project,lock,title):
            return clients[actor].put('/api/collaboration',json=dict(
                portfolio=team,project=project,title=title,description='Saved',revision=lock['revision'],
                lease=lock['lease']),headers={'X-CSRF-Token':actor+'-csrf'})

        self.assertEqual(post(stranger,'robot','acquire').status_code,403)
        self.assertEqual(post(a,'research','acquire').status_code,403)
        self.assertEqual(clients[a].post('/api/project-edit-lock',json=dict(portfolio=team,project='robot',action='acquire')).status_code,403)

        barrier=Barrier(2)
        def concurrent_claim(actor):
            barrier.wait(timeout=5)
            return actor,post(actor,'robot','acquire')

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=dict(pool.map(concurrent_claim,(a,b)))
        self.assertEqual(sorted(r.status_code for r in outcomes.values()),[200,423])
        holder=next(actor for actor,r in outcomes.items() if r.status_code==200)
        self.assertEqual(post(holder,'robot','release',lease=outcomes[holder].json['lease']).status_code,200)

        locked_first=post(a,'robot','acquire')
        locked_second=post(b,'research','acquire')
        self.assertEqual((locked_first.status_code,locked_second.status_code),(200,200))
        self.assertEqual(post(b,'robot','acquire').status_code,423)
        self.assertFalse(post(b,'robot','release',lease=locked_first.json['lease']).json['mine'])
        self.assertEqual(post(b,'robot','acquire').status_code,423)
        current=m.get('draft')['portfolios'][0]
        changed={**current,'projects':[dict(first,title='Stale admin title'),second]}
        admin_headers={'X-CSRF-Token':admin+'-csrf'}
        blocked=clients[admin].put('/api/own-portfolio',json=dict(portfolio=changed,revision=m.project_revision(current)),headers=admin_headers)
        self.assertEqual(blocked.status_code,423)
        self.assertEqual(save(a,'robot',locked_first.json,'Robot updated').status_code,200)
        self.assertEqual(save(b,'research',locked_second.json,'Research updated').status_code,200)
        self.assertEqual(save(a,'robot',locked_first.json,'Duplicate').status_code,409)
        self.assertEqual([p['title'] for p in m.get('draft')['portfolios'][0]['projects']],
                         ['Robot updated','Research updated'])

        with m.closing(m.db()) as c,c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM project_events WHERE portfolio=?',(team,)).fetchone()[0],2)
            c.execute('INSERT INTO project_holds VALUES (?,?,?)',(team,'robot','Review'))
        self.assertEqual(post(admin,'robot','acquire').status_code,423)
        with m.closing(m.db()) as c,c:
            c.execute('DELETE FROM project_holds WHERE portfolio=?',(team,))

        self.assertEqual(post(a,'robot','protect').status_code,200)
        self.assertEqual(post(b,'robot','acquire').status_code,423)
        self.assertEqual(post(b,'robot','unprotect').status_code,403)
        admin_lock=post(admin,'robot','acquire').json
        project_edit=dict(admin_lock['project'],progress=40)
        scoped_save=clients[admin].put('/api/own-portfolio',json=dict(
            portfolio=team,project='robot',project_edit=project_edit,revision=admin_lock['revision'],
            lease=admin_lock['lease']),headers=admin_headers)
        self.assertEqual(scoped_save.status_code,200,scoped_save.json)
        self.assertEqual(scoped_save.json['portfolio']['projects'][1]['title'],'Research updated')
        self.assertEqual(post(b,'robot','acquire').status_code,423)
        self.assertEqual(post(admin,'robot','unprotect').status_code,200)

        old_lock=post(a,'robot','acquire').json
        with patch.object(m.project_locks,'LEASE_SECONDS',-1):
            self.assertEqual(post(a,'robot','refresh',lease=old_lock['lease']).status_code,200)
        new_lock=post(b,'robot','acquire').json
        self.assertIn('lease',new_lock)
        post(a,'robot','release',lease=old_lock['lease'])
        self.assertEqual(post(a,'robot','acquire').status_code,423)
        post(b,'robot','release',lease=new_lock['lease'])

    def test_team_draft_merges_independent_changes_and_freezes_layout(self):
        m=self.m
        team='shared-delta-team'
        a,b,member='shared-delta-a','shared-delta-b','shared-delta-member'
        clients={actor:self.make_creator_session(actor) for actor in (a,b,member)}
        original=m.get('draft')
        self.addCleanup(m.put,'draft',original)
        m.put('draft',{'portfolios':[dict(id=team,kind='group',template='education',
            banner=dict(title='Old title',subtitle='Old subtitle'),sectionOrder=['about','projects'],
            projects=[dict(id='assignment',title='Assignment')])]})
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,a))
            c.executemany('INSERT INTO portfolio_members VALUES (?,?,?,?)',[
                (team,b,'Admin','[]'),(team,member,'Outside Collaborator','["assignment"]')])
        def save(actor,changes):
            return clients[actor].put('/api/own-portfolio',json=dict(portfolio=team,changes=changes),
                                      headers={'X-CSRF-Token':actor+'-csrf'})
        first=dict(path=['banner','title'],before='Old title',after='New title')
        second=dict(path=['banner','subtitle'],before='Old subtitle',after='New subtitle')
        self.assertEqual(save(member,[first]).status_code,403)
        self.assertEqual(save(a,[first]).status_code,200)
        result=save(b,[second])
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(result.json['portfolio']['banner'],dict(title='New title',subtitle='New subtitle'))
        self.assertEqual(save(a,[dict(first,after='Overwrite')]).status_code,409)
        self.assertEqual(save(a,[first]).status_code,200)
        scoped=clients[member].get('/api/team-draft?portfolio='+team).json['portfolio']
        self.assertEqual(set(scoped),{'id','kind','banner','projects'})
        lock=clients[member].post('/api/project-edit-lock',json=dict(portfolio=team,project='assignment',action='acquire'),
                                  headers={'X-CSRF-Token':member+'-csrf'})
        self.assertEqual(lock.status_code,200)
        order=dict(path=['sectionOrder'],before=['about','projects'],after=['projects','about'])
        self.assertEqual(save(b,[order]).status_code,423)
        self.assertEqual(save(b,[dict(second,before='New subtitle',after='Another subtitle')]).status_code,200)
        status=clients[b].get('/api/team-draft?portfolio='+team+'&status=1')
        self.assertEqual(status.json,{'layout_locked':True})
        release=clients[member].post('/api/project-edit-lock',json=dict(portfolio=team,project='assignment',
            action='release',lease=lock.json['lease']),headers={'X-CSRF-Token':member+'-csrf'})
        self.assertEqual(release.status_code,200)
        self.assertEqual(save(b,[order]).status_code,200)

    def test_team_member_capacity_reserves_last_seat_and_moderators_can_raise_it(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        m=self.m
        team='capacity-test-team'
        founder,admin,first,second,mod=('capacity-founder','capacity-admin','capacity-first','capacity-second','capacity-mod')
        clients={actor:self.make_creator_session(actor,('inbox',) if actor==mod else ())
                 for actor in (founder,admin,first,second,mod)}
        original=m.get('draft')
        self.addCleanup(m.put,'draft',original)
        m.put('draft',{'portfolios':[dict(id=team,kind='group',banner={'title':'Capacity team'},projects=[])]})
        with m.closing(m.db()) as c,c:
            m.social_tables(c)
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,founder))
            c.execute('INSERT INTO portfolio_members VALUES (?,?,?,?)',(team,admin,'Admin','[]'))
            for index in range(7):
                member='capacity-member-'+str(index)
                c.execute('INSERT INTO portfolio_members VALUES (?,?,?,?)',(team,member,'Member','[]'))
            c.executemany('INSERT INTO friends VALUES (?,?,?,1)',[(*sorted((founder,first)),founder),
                                                                 (*sorted((admin,second)),admin)])

        def command(actor,path,**payload):
            return clients[actor].post(path,json=payload,headers={'X-CSRF-Token':actor+'-csrf'})

        limit_path='/api/team-member-limit'
        invite_path='/api/team-invitations'
        info=clients[founder].get(limit_path+'?portfolio='+team).json
        self.assertEqual((info['members'],info['limit']),(9,10))
        self.assertEqual(clients[first].get(limit_path+'?portfolio='+team).status_code,403)
        self.assertEqual(command(first,limit_path,portfolio=team,action='request',limit=11,reason='Other team').status_code,403)
        self.assertEqual(command(founder,limit_path,portfolio=team,action='request',limit=11,reason='One extra member').status_code,200)
        self.assertEqual(command(admin,limit_path,portfolio=team,action='request',limit=12,reason='Duplicate').status_code,409)
        self.assertEqual(clients[mod].get('/api/management-dashboard').json['moderation']['team-limit-requests'],1)
        self.assertEqual(clients[mod].get('/api/moderation-portfolios?team_limits=1').json['portfolios'][0]['id'],team)

        barrier=Barrier(2)
        def try_invite(pair):
            actor,target=pair
            barrier.wait(timeout=5)
            return pair,command(actor,invite_path,portfolio=team,action='send',target=target,role='Member',projects=[])
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=dict(pool.map(try_invite,((founder,first),(admin,second))))
        self.assertEqual(sorted(response.status_code for response in outcomes.values()),[200,409])
        blocked=next(pair for pair,response in outcomes.items() if response.status_code==409)
        self.assertEqual(outcomes[blocked].json['reason'],'team_capacity')
        winner=second if blocked[1]==first else first
        self.assertEqual(clients[founder].get(limit_path+'?portfolio='+team).json['request_pending'],True)
        invite_id=clients[winner].get(invite_path).json['items'][0]['id']
        self.assertEqual(command(winner,invite_path,action='accept',id=invite_id).status_code,200)
        self.assertEqual(command(founder,'/api/team-activation-key',portfolio=team,label='Invitee',preset='collaborator').status_code,409)

        pending=clients[mod].get(limit_path+'?portfolio='+team).json['request']
        self.assertEqual(pending['requested'],11)
        settings=dict(portfolio=team,action='set',limit=11,expected_limit=10,request_id=pending['id'])
        self.assertEqual(command(founder,limit_path,**settings).status_code,403)
        approved=command(mod,limit_path,**settings)
        self.assertEqual(approved.status_code,200,approved.json)
        self.assertEqual((approved.json['limit'],approved.json['request_pending']),(11,False))
        actor,target=blocked
        self.assertEqual(command(actor,invite_path,portfolio=team,action='send',target=target,role='Member',projects=[]).status_code,200)
        invite_id=clients[target].get(invite_path).json['items'][0]['id']
        reset=command(mod,limit_path,portfolio=team,action='set',limit=None,expected_limit=11,request_id=None)
        self.assertEqual((reset.status_code,reset.json['members'],reset.json['limit']),(200,10,10))
        self.assertEqual(command(target,invite_path,action='accept',id=invite_id).json['reason'],'team_capacity')

    def test_creator_admin_can_promote_existing_members_without_reinviting(self):
        import json
        m=self.m
        creator='promotion-creator'
        member='promotion-member'
        extra='promotion-extra-member'
        readonly='promotion-readonly'
        stranger='promotion-stranger'
        other_admin='promotion-admin'
        legacy='promotion-legacy'
        clients={kid:self.make_creator_session(kid) for kid in
                 (creator,member,extra,readonly,stranger,other_admin,legacy)}
        team='promotion-team'
        original=m.get('draft')
        self.addCleanup(m.put,'draft',original)
        m.put('draft',{'portfolios':[{'id':team,'kind':'group','banner':{'title':'Education team'},
                                     'projects':[{'id':'assigned-project','title':'Class project'}]}]})
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,creator))
            c.executemany('INSERT INTO portfolio_members VALUES (?,?,?,?)',[
                (team,member,'Member','["assigned-project"]'),(team,extra,'Outside Collaborator','[]'),
                (team,readonly,'Collaborator','[]'),(team,other_admin,'Admin','[]'),
            ])
            c.execute("INSERT INTO account_presets VALUES (?,'readonly')",(readonly,))
            c.execute('UPDATE access_keys SET portfolios=? WHERE id=?',(json.dumps([team]),legacy))
            m.team_invite_tables(c)
            c.execute('INSERT INTO team_invites VALUES (?,?,?,?,?,?,?,?,?)',
                      ('old-promotion-invite',team,creator,member,'Member','[]',time.time(),time.time()+900,'pending'))

        endpoint='/api/portfolio-access'
        def promote(actor,target):
            return clients[actor].post(endpoint,json={'action':'promote-admin','portfolio':team,'kid':target},
                                       headers={'X-CSRF-Token':actor+'-csrf'})

        roster=clients[creator].get(endpoint+'?portfolio='+team).json
        self.assertEqual(roster['role'],'Creator Admin')
        self.assertEqual({row['id'] for row in roster['members'] if row['can_promote']},{member,extra,legacy})
        self.assertEqual(promote(other_admin,member).status_code,403)
        self.assertEqual(promote(member,extra).status_code,403)
        self.assertEqual(promote(creator,stranger).status_code,403)
        self.assertEqual(promote(creator,readonly).status_code,403)
        self.assertEqual(promote(creator,creator).status_code,400)
        for target in (member,extra,legacy):
            self.assertEqual(promote(creator,target).json['role'],'Team Admin')
        self.assertEqual(promote(creator,member).status_code,200)
        roster=clients[member].get(endpoint+'?portfolio='+team).json
        self.assertEqual(roster['role'],'Team Admin')
        self.assertFalse(any(row['can_promote'] for row in roster['members']))
        self.assertEqual(clients[member].get('/api/state').json['roles'][team],'Admin')
        with m.closing(m.db()) as c,c:
            self.assertEqual(c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(team,)).fetchone()[0],creator)
            self.assertEqual(c.execute('SELECT projects FROM portfolio_members WHERE pid=? AND kid=?',(team,member)).fetchone()[0],
                             '["assigned-project"]')
            self.assertEqual(c.execute('SELECT status FROM team_invites WHERE id=?',('old-promotion-invite',)).fetchone()[0],
                             'cancelled')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM access_audit WHERE kid=? AND event=?',
                                      (creator,'team administrator appointed '+team+' '+member)).fetchone()[0],1)

    def test_courses_validate_and_preserve_public_visibility(self):
        from copy import deepcopy
        m=self.m
        entry=dict(id='course-one',title='Drawing fundamentals',description='A short lesson',
                   video='/media/video/'+'a'*40+'.mp4')
        portfolio=dict(id='course-portfolio',modules={'courses':True},courses=[entry],coursesPrivate=False)
        self.assertTrue(m.valid_draft({'portfolios':[portfolio]}))
        legacy=deepcopy(portfolio)
        legacy['courses'][0]['checkout']='https://checkout.example/products/drawing'
        self.assertTrue(m.valid_draft({'portfolios':[legacy]}))
        self.assertNotIn('checkout',legacy['courses'][0])
        for settings in ({'coursesPrivate':True},{'hiddenSections':['courses']},{'modules':{}}):
            snapshot={**deepcopy(portfolio),**settings}
            m.sanitize_public([snapshot],{portfolio['id']})
            self.assertNotIn('courses',snapshot)
        snapshot=deepcopy(portfolio)
        m.sanitize_public([snapshot],{portfolio['id']})
        refs=set()
        m.media_refs(snapshot,refs)
        self.assertEqual(refs,{'a'*40+'.mp4'})
        self.assertNotIn('checkout',snapshot['courses'][0])

    def test_classroom_requires_membership_and_keeps_submissions_private(self):
        from datetime import datetime, timedelta, timezone
        from portfolio_hub.features.classroom import classroom_tables
        m=self.m
        teacher=self.make_creator_session('class-teacher')
        student=self.make_creator_session('class-student')
        outsider=self.make_creator_session('class-outsider')
        team='education-fixture'
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        m.put('draft',{'portfolios':[dict(id=team,kind='group',template='education')]})
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,'class-teacher'))
            c.execute('INSERT INTO portfolio_members VALUES (?,?,?,?)',(team,'class-student','Member','[]'))
        path='/classroom/'+team
        self.assertEqual(outsider.get(path).status_code,403)
        due=(datetime.now(timezone.utc)+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        self.assertEqual(teacher.post(path,data=dict(csrf='class-teacher-csrf',action='assign',title='Week one',due=due,students='class-student')).status_code,303)
        with m.closing(m.db()) as c,c:
            classroom_tables(c)
            lesson=c.execute('SELECT id FROM lessons WHERE team=?',(team,)).fetchone()[0]
        self.assertEqual(student.post(path,data=dict(csrf='class-student-csrf',action='submit',lesson=lesson,answer='Private answer')).status_code,303)
        self.assertIn(b'Private answer',teacher.get(path).data)
        self.assertNotIn(b'Private gradebook',student.get(path).data)
        self.assertEqual(student.post(path,data=dict(csrf='class-student-csrf',action='grade',lesson=lesson,score=50)).status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE lessons SET due=? WHERE id=?',(time.time()-1,lesson))
        self.assertEqual(student.post(path,data=dict(csrf='class-student-csrf',action='submit',lesson=lesson,answer='Late')).status_code,409)

    def test_storage_capacity_reserves_invitations_and_rolls_back_overages(self):
        m=self.m
        from portfolio_hub.features import storage_capacity
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            old=storage_capacity.summary(c)
        previous=m.get('storage_settings')
        self.addCleanup(m.put,'storage_settings',previous)
        new_limit=(old['reserved']+old['creator_bytes'])*100//80
        m.put('storage_settings',{'limit_bytes':new_limit})
        headers={'X-CSRF-Token':'test-csrf'}
        body={'action':'create','label':'Storage budget invitation','hours':8}
        made=self.client.post('/api/access-keys',headers=headers,json=body)
        self.assertEqual(made.status_code,200)
        after=self.client.get('/api/storage-capacity').json['media']
        self.assertEqual(after['headroom'],0)
        self.assertEqual(after['pending'],old['pending']+1)
        defaults=after['default_estimates']
        for field in ('standard_personal','standard_shared'):
            self.assertEqual(defaults[field]['recipients'],old['default_estimates'][field]['recipients']+1)
            self.assertEqual(defaults[field]['increase_mb'],0)
            self.assertEqual(defaults[field]['max_mb'],defaults[field]['current_mb'])
        self.assertEqual(defaults['verified_pool']['recipients'],old['default_estimates']['verified_pool']['recipients'])
        self.assertNotIn('plan_estimates',after)
        self.assertEqual(self.client.post('/api/access-keys',headers=headers,json=body).status_code,409)
        aid=made.json['id']
        self.assertEqual(self.client.post('/api/account-quota',headers=headers,json={'account':aid,'mb':1000}).status_code,409)
        with m.closing(m.db()) as c,c:
            self.assertIsNone(c.execute('SELECT 1 FROM account_quotas WHERE kid=?',(aid,)).fetchone())
            c.execute('INSERT INTO account_quotas VALUES (?,?)',(aid,defaults['standard_personal']['current_mb']*storage_capacity.MB))
            custom=storage_capacity.summary(c)['default_estimates']
            self.assertEqual(custom['standard_personal']['recipients'],defaults['standard_personal']['recipients']-1)
            self.assertEqual(custom['standard_shared']['recipients'],defaults['standard_shared']['recipients'])
            c.execute('UPDATE activation_keys SET expires=0 WHERE kid=?',(aid,))
        restored=self.client.get('/api/storage-capacity').json['media']
        self.assertGreater(restored['headroom'],0)
        for row in restored['default_estimates'].values():
            count=row['recipients']
            self.assertEqual(row['increase_mb'],restored['headroom']//(count*storage_capacity.MB) if count else None)

    def test_storage_capacity_uses_owner_confirmation_and_safe_emergency_pause(self):
        import re
        m=self.m
        from portfolio_hub.features import storage_capacity
        from werkzeug.exceptions import Conflict
        self.assertEqual(storage_capacity.parse_size('1.5','TB'),1_500_000_000_000)
        self.assertEqual(storage_capacity.parse_size('1','PB'),1_000_000_000_000_000)
        with self.assertRaises(ValueError):storage_capacity.parse_size('99999999999','PB')
        keys=('storage_settings','storage_allocation_paused','storage_allocation_percent',
              'storage_host_capacity','storage_capacity_verification','owner_email')
        previous={key:m.get(key) for key in keys}
        def restore():
            with m.closing(m.db()) as c,c:
                for key,value in previous.items():
                    if value is None:c.execute('DELETE FROM state WHERE name=?',(key,))
                    else:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,m.json.dumps(value)))
        self.addCleanup(restore)
        m.put('storage_capacity_verification',{})
        m.put('storage_allocation_paused',False)
        m.put('storage_host_capacity',None)
        m.put('owner_email',{'security':'capacity-test@example.test'})
        headers={'X-CSRF-Token':'test-csrf'}
        route='/api/storage-capacity'
        base=dict(action='request',media_amount='20',media_unit='MB',
                  percent=80,password='isolated-test-password')
        self.seed()
        self.assertEqual(self.client.post(route,json=base,headers=headers).status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        self.assertEqual(self.client.post('/api/storage-manager',json={'action':'limit','limit_bytes':20_000_000},headers=headers).status_code,403)

        def confirm(**changes):
            m.put('storage_capacity_verification',{})
            with patch.object(m,'mail_configured',return_value=True),patch.object(m,'mail_send') as send:
                started=self.client.post(route,json={**base,**changes},headers=headers)
                self.assertEqual(started.status_code,200,started.get_data(as_text=True))
                code=re.search(r'Confirmation code: ([0-9]{8})',send.call_args.args[2])[1]
            form=dict(action='confirm',code=code,reference=started.json['reference'])
            with patch.object(m,'storage_inventory',return_value=({'file':30_000_000},{})):
                result=self.client.post(route,json=form,headers=headers)
            self.assertEqual(self.client.post(route,json=form,headers=headers).status_code,403)
            return result
        self.assertEqual(confirm().status_code,409)
        self.assertFalse(self.client.get(route).json['paused'])
        emergency=confirm(emergency=True,reason='Fixture for emergency capacity.')
        self.assertEqual(emergency.status_code,200)
        self.assertTrue(emergency.json['paused'])
        self.assertEqual(self.client.post('/api/media',headers=headers).status_code,409)
        staff_chat='/api/moderation-chat'
        self.assertEqual(self.client.post(staff_chat,headers=headers,json={'action':'post','body':'While paused'}).status_code,409)
        self.assertEqual(self.client.get(staff_chat).status_code,200)
        with m.closing(m.db()) as c,c:
            with self.assertRaises(Conflict):storage_capacity.pause_writes(c)
        safe=confirm(media_amount='8',media_unit='PB',resume=True)
        self.assertEqual(safe.status_code,200)
        self.assertFalse(safe.json['paused'])
        self.assertEqual(set(safe.json),{'media','paused'})
        self.assertFalse(safe.json['media']['over'])
        low_host=confirm(media_amount='8',media_unit='PB',host_amount='60',host_unit='TB')
        self.assertEqual(low_host.status_code,200)
        limited=low_host.json
        self.assertEqual(limited['media']['host_target'],54_000_000_000_000)
        self.assertEqual(limited['media']['limit'],54_000_000_000_000)
        high_host=confirm(media_amount='8',media_unit='PB',host_amount='8',host_unit='PB')
        self.assertEqual(high_host.status_code,200)
        self.assertEqual(high_host.json['media']['limit'],6_400_000_000_000_000)

    def test_combined_team_reservations(self):
        m=self.m
        kid='pool-fixture'
        client=self.make_creator_session(kid)
        other=self.make_creator_session('pool-other')
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        m.put('draft',{'portfolios':[{'id':'pool-a','kind':'group'},{'id':'pool-b','kind':'group'}]})
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            c.executemany('INSERT INTO portfolio_owners VALUES (?,?)',[('pool-a',kid),('pool-b',kid)])
            c.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
            c.execute('INSERT INTO account_media(name,kid,size,created,team) VALUES (?,?,?,?,?)',('pool-file',kid,1500001,time.time(),'pool-a'))
        def save(team,amount):
            return client.post('/api/team-reservation',json=dict(team=team,mb=amount),headers={'X-CSRF-Token':kid+'-csrf'})
        self.assertEqual(save('pool-a',1).status_code,409)
        self.assertEqual(save('pool-a',200).status_code,200)
        self.assertEqual(save('pool-b',1801).status_code,409)
        self.assertEqual(save('pool-b',1800).status_code,200)
        self.assertEqual(other.post('/api/team-reservation',json=dict(team='pool-a',mb=2),headers={'X-CSRF-Token':'pool-other-csrf'}).status_code,403)
        with m.closing(m.db()) as c,c:
            self.assertEqual(m.account_quota(c,kid),0)
            self.assertEqual(m.team_quota_mb(c,'pool-a'),200)
            self.assertEqual(m.team_quota_mb(c,'pool-b'),1800)
        personal=dict(team='',personal=True,mb=100)
        headers={'X-CSRF-Token':kid+'-csrf'}
        self.assertEqual(client.post('/api/team-reservation',json=personal,headers=headers).status_code,409)
        self.assertEqual(save('pool-b',None).status_code,200)
        self.assertEqual(client.post('/api/team-reservation',json=personal,headers=headers).status_code,200)
        with m.closing(m.db()) as c,c:
            self.assertEqual(m.account_quota(c,kid),1_800_000_000)
            self.assertEqual(m.team_quota_mb(c,'pool-b'),1_700)
        self.assertEqual(client.post('/api/team-reservation',json=dict(personal,mb=None),headers=headers).status_code,200)
        self.assertEqual(save('pool-a',None).status_code,200)
        self.assertEqual(client.get('/api/team-limits').json['combined']['free'],1_998_499_999)

    def test_reviewed_customer_report_is_deleted_unless_requested(self):
        m=self.m
        for keep in (False,True):
            kid='report-retention-'+str(keep)
            author=self.make_creator_session(kid)
            with m.closing(m.db()) as connection,connection:
                m.policy_record(connection,kid)
            created=author.post('/api/support',json={'action':'create','subject':'Help','body':'Private report','keep':keep},
                                headers={'X-CSRF-Token':kid+'-csrf'})
            self.assertEqual(created.status_code,200)
            item=author.get('/api/support').json['items'][0]
            self.seed(True)
            with m.closing(m.db()) as connection,connection:
                m.policy_record(connection,'owner')
            closed=self.client.post('/api/support',json={'action':'close','id':item['id'],'revision':item['revision']},
                                    headers={'X-CSRF-Token':'test-csrf'})
            self.assertEqual(closed.status_code,200)
            rows=author.get('/api/support').json['items']
            self.assertEqual(bool(rows),keep)

    def test_verified_creator_shares_two_gb_and_cannot_select_basic(self):
        from portfolio_hub.features.verification import basic_available
        m=self.m
        kid='verified-storage-fixture'
        self.make_creator_session(kid)
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            c.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',('verified-storage-team',kid))
            c.execute('INSERT INTO account_media(name,kid,size,created,team) VALUES (?,?,?,?,?)',
                      ('verified-storage-fixture.pdf',kid,300_000_000,time.time(),'verified-storage-team'))
            self.assertEqual(m.account_quota(c,kid),1_700_000_000)
            self.assertFalse(basic_available(c,kid))

    def test_verified_workspace_benefits_and_profile_safeguard_expiry(self):
        m=self.m
        kid='verified-workspace-fixture'
        member=self.make_creator_session(kid)
        fields={'visibility':'public','headline':'Workspace fixture','bio':'','skills':'','featured':[]}
        self.assertEqual(member.put('/api/personal-profile',json=fields,
                                    headers={'X-CSRF-Token':kid+'-csrf'}).status_code,200)
        application=member.get('/account/creator-verification')
        self.assertNotIn(b'unlimited portfolios',application.data)
        self.assertIn(b'shared 2 GB media pool',application.data)
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            m.profile_review.tables(c)
            self.assertEqual(m.team_limits(c,kid)['memberships'],8)
            portfolios=[{'id':f'verified-fixture-{i}','kind':'group' if i<8 else 'individual'} for i in range(24)]
            for p in portfolios:
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(p['id'],kid))
            draft={'portfolios':portfolios}
            self.assertTrue(m.at_creation_limit(c,kid,{'kind':'group'},draft))
            self.assertTrue(m.at_creation_limit(c,kid,{'kind':'individual'},draft))
            c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
            self.assertEqual(m.team_limits(c,kid)['memberships'],8)
            self.assertEqual(m.team_limits(c,kid)['created'],8)
            self.assertTrue(m.at_creation_limit(c,kid,{'kind':'group'},draft))
            self.assertTrue(m.at_creation_limit(c,kid,{'kind':'individual'},draft))
            self.assertEqual(m.account_quota(c,kid),2_000_000_000)
            expires=time.time()+7*86400
            c.execute('INSERT INTO profile_report_protection VALUES (?,?,?)',(kid,'owner',expires))
        profile=member.get('/api/personal-profile').json
        self.assertTrue(profile['report_protected'])
        self.assertEqual(profile['report_protection_expires'],expires)
        token=profile['scout_token']
        guest=m.app.test_client()
        self.assertIn(b'Profile protected by Nexovia Hub',guest.get('/scout/'+token).data)
        public=guest.get('/api/public-person',query_string={'token':token}).json
        self.assertTrue(public['report_protected'])
        self.assertNotIn('report_protection_expires',public)
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE profile_report_protection SET expires=? WHERE kid=?',(time.time()-1,kid))
        self.assertNotIn(b'Profile protected by Nexovia Hub',guest.get('/scout/'+token).data)
        self.assertFalse(guest.get('/api/public-person',query_string={'token':token}).json['report_protected'])

    def test_verified_creator_can_use_shared_storage_in_third_team(self):
        from io import BytesIO
        from werkzeug.datastructures import FileStorage
        from flask import session
        m=self.m
        kid='verified-three-teams-fixture'
        member=self.make_creator_session(kid)
        with member.session_transaction() as state:
            signed_session=dict(state)
        teams=[f'verified-pool-team-{i}' for i in range(3)]
        draft=m.get('draft') or {}
        self.addCleanup(m.put,'draft',draft)
        m.put('draft',{'portfolios':[{'id':team,'kind':'group'} for team in teams]})
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            for i,team in enumerate(teams):
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team,kid))
                if i<2:
                    c.execute('INSERT INTO account_media(name,kid,size,created,team) VALUES (?,?,?,?,?)',
                              (team+'-asset',kid,10_000_000,time.time(),team))

        def store():
            with m.app.test_request_context():
                session.update(signed_session)
                return m.app.make_response(m.store_upload(FileStorage(stream=BytesIO(b'%PDF-preview')),
                                                            '.pdf',kid,teams[2]))

        limited=store()
        self.assertEqual(limited.status_code,413)
        self.assertIn(b'allocate shared storage to two teams',limited.data)
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
        with patch.object(FileStorage,'save'):
            self.assertEqual(store().status_code,200)
        with m.closing(m.db()) as c:
            self.assertEqual(m.pooled_usage(c,kid)[1],3)

    def test_creator_verification_requires_moderation(self):
        m=self.m
        account='verification-candidate'
        candidate=self.make_creator_session(account)
        moderator=self.make_creator_session('verification-moderator',('inbox',))
        route='/api/creator-verification'
        headers={'X-CSRF-Token':'verification-moderator-csrf'}
        self.assertEqual(candidate.get(route).status_code,403)
        self.assertEqual(moderator.post(route,json={'id':'verification-moderator','verified':True},headers=headers).status_code,403)
        self.assertEqual(moderator.post(route,json={'id':account,'verified':True},headers=headers).status_code,200)
        self.assertTrue(candidate.get('/api/state').json['verified_creator'])
        self.assertEqual(moderator.get(route+'?q='+account).json['items'][0]['verified'],True)
        self.assertEqual(moderator.post(route,json={'id':account,'verified':False},headers=headers).status_code,200)
        self.assertFalse(candidate.get('/api/state').json['verified_creator'])

    def test_team_chat_identifies_authors_without_exposing_private_avatars(self):
        import json
        m=self.m
        first='chat-avatar-public'
        second='chat-avatar-private'
        client=self.make_creator_session('chat-viewer')
        self.make_creator_session(first)
        self.make_creator_session(second)
        team='chat-identity-team'
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        m.put('draft',{'portfolios':[{'id':team,'kind':'group'}]})
        route='/api/team-chat?portfolio='+team
        with m.closing(m.db()) as c,c:
            m.profile_tables(c)
            c.execute('INSERT INTO portfolio_members VALUES (?,?,?,?)',(team,'chat-viewer','Member','[]'))
            c.execute('CREATE TABLE IF NOT EXISTS team_chat (id INTEGER PRIMARY KEY AUTOINCREMENT,pid TEXT,kid TEXT,author TEXT,body TEXT,created REAL)')
            for account,visibility in ((first,'public'),(second,'private')):
                c.execute('INSERT INTO personal_profiles VALUES (?,?)',(account,json.dumps(
                    {'avatar':'/media/image/'+'1'*40+'.png','visibility':visibility})))
                c.execute('INSERT INTO team_chat(pid,kid,author,body,created) VALUES (?,?,?,?,?)',
                          (team,account,'Same name','Hello',time.time()))
        with client.get(route) as result:
            self.assertEqual(result.status_code,200)
            visible={row['account']:row for row in result.json['items']}
        self.assertEqual(visible[second]['avatar'],'')
        self.assertTrue(visible[first]['avatar'])
        self.assertNotEqual(visible[first]['short_id'],visible[second]['short_id'])
        self.assertEqual(len(visible[first]['short_id']),8)

    def test_public_repo_and_download_agreement(self):
        from io import BytesIO
        from portfolio_hub.features import repositories
        repo='fixture-owner/fixture-repo'
        route='/github-repository?repo='+repo
        with patch.object(repositories,'urlopen',side_effect=[
                BytesIO(b'{"private":false,"visibility":"public","full_name":"fixture-owner/fixture-repo","description":"Example"}'),
                BytesIO(b'{"private":false,"visibility":"public","full_name":"fixture-owner/fixture-repo"}'),
                BytesIO(b'{"private":true,"visibility":"private","full_name":"fixture-owner/fixture-repo"}')]) as lookup:
            self.assertEqual(self.client.get(route).status_code,200)
            self.assertEqual(self.client.post(route,data={'agree':'1'}).status_code,403)
            with self.client.session_transaction() as state:token=state['csrf']
            self.assertEqual(self.client.post(route,data={'csrf':token}).status_code,403)
            allowed=self.client.post(route,data={'csrf':token,'agree':'1'})
            self.assertEqual(allowed.location,'https://api.github.com/repos/'+repo+'/zipball')
            self.assertEqual(self.client.post(route,data={'csrf':token,'agree':'1'}).status_code,404)
            self.assertEqual(lookup.call_count,3)
        self.assertEqual(self.client.get('/api/github-repository?repo=../x').status_code,404)

    def test_storage_override_clear_restores_verified_creator_shared_quota(self):
        m=self.m
        kid='verified-storage-reset-fixture'
        creator=self.make_creator_session(kid)
        self.seed(True)
        path='/api/account-quota'
        headers={'X-CSRF-Token':'test-csrf'}
        with m.closing(m.db()) as c,c:
            m.workspace_tables(c)
            m.policy_record(c,'owner')
            c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',('storage-test-team',kid))
            self.assertEqual(m.account_quota(c,kid),2_000_000_000)
            self.assertEqual(m.team_quota_mb(c,'storage-test-team'),2_000)
            c.execute('INSERT INTO account_media(name,kid,size,created,team) VALUES (?,?,?,?,?)',
                      ('quota-fixture',kid,300_000_000,time.time(),'storage-test-team'))

        def set_quota(value):
            return self.client.post(path,json={'account':kid,'mb':value},headers=headers)

        self.assertEqual(creator.get(path).json['accounts'][0]['limit'],1_700_000_000)
        self.assertEqual(set_quota(600).json['limit'],600_000_000)
        self.assertEqual(set_quota(0).json['limit'],0)
        self.assertEqual(set_quota(100_001).status_code,400)
        reset=set_quota(None)
        self.assertEqual(reset.json,{'ok':True,'override_mb':None,'limit':1_700_000_000})
        with m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM account_quotas WHERE kid=?',(kid,)).fetchone())
        self.assertEqual(creator.post(path,json={'account':kid,'mb':0},
                                      headers={'X-CSRF-Token':kid+'-csrf'}).status_code,403)

    def test_signin_choices_and_staff_history(self):
        m=self.m
        guest=m.app.test_client()
        for path,marker,absent in (
            ('/sign-in',b'id="password"',b'id="access-key"'),
            ('/create-account',b'id="access-key"',b'id="password"'),
            ('/sign-in/providers',b'action="/sign-in/sso"',b'id="password"'),
            ('/schools/login',b'aria-current="page">School',b'id="access-key"'),
        ):
            with patch.dict(m.app.config,PRIVATE_PREVIEW=True):
                response=guest.get(path)
            self.assertEqual(response.status_code,200)
            self.assertIn(marker,response.data)
            self.assertNotIn(absent,response.data)
            self.assertIn(b'Account options',response.data)
        history='/management/account-history'
        kid='report-search-fixture'
        creator=self.make_creator_session(kid)
        self.assertEqual(creator.get(history).status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE access_keys SET display=? WHERE id=?',('Report Search Fixture',kid))
            m.platform_tables(c)
            c.execute('INSERT INTO account_reports VALUES (?,?,?,?)',(kid,'reporter','private report body',time.time()))
        response=self.client.get(history,query_string={'q':'Report Search Fixture','account':kid})
        self.assertEqual(response.status_code,200)
        self.assertIn(b'Account reports',response.data)
        self.assertIn(kid.encode(),response.data)
        self.assertNotIn(b'private report body',response.data)
        reference=self.client.get(history,query_string={'q':kid})
        self.assertEqual(reference.status_code,200)
        self.assertIn(b'Account reports',reference.data)
        self.assertNotIn(b'private report body',reference.data)
        embedded=self.client.get('/management/security',headers={'X-Dashboard-Panel':'1'})
        self.assertEqual(embedded.status_code,200)
        self.assertNotIn(b'<h2>Requests</h2>',embedded.data)
        self.assertIn(b'Download security overview',embedded.data)
        self.assertNotEqual(guest.get('/management/security',headers={'X-Dashboard-Panel':'1'}).status_code,200)

    def test_invitation_expiry_consumption_and_reissue_requirements(self):
        m=self.m
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        headers={'X-CSRF-Token':'test-csrf'}
        route='/api/access-keys'
        options={'action':'create','label':'Activation test','hours':13,'preset':'special_creator'}
        for invalid in (0,25,1.5):
            self.assertEqual(self.client.post(route,headers=headers,json={**options,'hours':invalid}).status_code,400)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-301
        self.assertEqual(self.client.post(route,headers=headers,json=options).status_code,403)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()
        invite=self.client.post(route,headers=headers,json=options).json
        saved=self.client.post(route,headers=headers,json={'action':'settings','id':invite['id'],'label':'Activation test','hours':19})
        self.assertEqual(saved.status_code,200)
        with m.closing(m.db()) as c:
            self.assertEqual(m.account_preset(c,invite['id']),m.VERIFIED_CREATOR)
        row=next(row for row in self.client.get(route).json['keys'] if row['id']==invite['id'])
        self.assertEqual(row['hours'],19)
        self.assertAlmostEqual(row['activation_expires']-row['created'],86400,delta=2)
        with m.closing(m.db()) as c,c:c.execute('UPDATE activation_keys SET expires=? WHERE kid=?',(time.time()-1,invite['id']))
        guest=m.app.test_client()
        legacy=guest.get('/access-login?mode=key')
        self.assertIn(b'action="/create-account"',legacy.data)
        login='/create-account'
        self.assertIn(b'<title>Create a creator account',guest.get(login).data)
        guest.get(login)
        with guest.session_transaction() as state:csrf=state['csrf']
        data={'csrf':csrf,'policy_version':m.POLICY_VERSION,'display':'Activation test','username':'activationtest','new_password':'temporary-password','confirm_password':'temporary-password'}
        self.assertEqual(guest.post(login,data={**data,'key':invite['key']}).status_code,200)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-301
        body={'action':'reactivate-key','id':invite['id']}
        self.assertEqual(self.client.post(route,headers=headers,json=body).status_code,403)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()
        replacement=self.client.post(route,headers=headers,json=body).json['key']
        invite_page='/create-account/invite'
        with patch.dict(m.app.config,PRIVATE_PREVIEW=True):
            landing=guest.get(invite_page)
            self.assertEqual(landing.status_code,200)
            self.assertIn(b'/assets/creator-invitation.js',landing.data)
            self.assertNotIn(b'creator-signin',landing.data)
            self.assertNotIn(replacement.encode(),landing.data)
            retry=guest.post(invite_page,data={**data,'key':replacement,'confirm_password':'mistyped-password'})
            self.assertIn(b'matching passwords',retry.data)
            self.assertEqual(guest.post(invite_page,data={**data,'key':replacement,'focus':['art','music','engineering/ftc','engineering/frc','engineering/fll'],'remember_signin':'1'}).status_code,302)
        self.assertEqual(guest.get('/api/content-preferences').json['preferences'],['art','engineering/ftc','engineering/frc','engineering/fll','music'])
        first_page=guest.get('/').data
        self.assertIn(b'Want a quick introduction?',first_page)
        self.assertIn(b'/policies#content',first_page)
        self.assertNotIn(b'Want a quick introduction?',guest.get('/').data)
        self.assertEqual(guest.get('/access-login').location,'/collaborator')
        guest.get(login)
        with guest.session_transaction() as state:data['csrf']=state['csrf']
        self.assertEqual(guest.post(login,data={**data,'key':replacement}).status_code,200)
        settings='/schools/cookie-preferences'
        self.assertEqual(guest.post(settings,data={'csrf':data['csrf'],'choice':'decline'}).status_code,303)
        self.assertIsNone(guest.get_cookie('nx_signin_creator'))
        self.assertEqual(guest.post(settings,data={'csrf':data['csrf'],'choice':'allow'}).status_code,303)
        self.assertIsNotNone(guest.get_cookie('nx_signin_creator'))
        guest.delete_cookie(m.app.config['SESSION_COOKIE_NAME'])
        self.assertIn(b'value="activationtest"',guest.get('/access-login').data)
        with guest.session_transaction() as state:token=state['csrf']
        self.assertEqual(guest.post('/schools/cookie-preferences',data={'csrf':token,'choice':'decline'}).status_code,303)
        self.assertIsNone(guest.get_cookie('nx_signin_creator'))
        self.assertNotIn(b'value="activationtest"',guest.get('/access-login').data)

    def test_moderator_preview_and_google_provider_hold(self):
        m=self.m
        moderator=self.make_creator_session('dashboard-mod-fixture',('inbox',))
        with m.closing(m.db()) as c,c:
            m.account_overrides(c,'dashboard-mod-fixture')
            c.execute('INSERT INTO account_overrides VALUES (?,?)',
                      ('dashboard-mod-fixture','{"staff":"mod"}'))
        route='/api/management-dashboard'
        live=moderator.get(route)
        self.assertEqual(live.status_code,200)
        self.assertEqual(moderator.get(route+'?preview=moderator').status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        preview=self.client.get(route+'?preview=moderator').json
        self.assertTrue(preview.pop('preview'))
        self.assertEqual(preview.pop('preview_role'),'moderator')
        normal=live.json
        self.assertFalse(normal.pop('preview'))
        self.assertEqual(preview,normal)
        guest=m.app.test_client()
        self.assertNotIn('providers',guest.get('/api/provider-status').json)
        self.assertIn({'id':'google','label':'Google sign-in'},self.client.get('/api/provider-status').json['providers'])
        headers={'X-CSRF-Token':'test-csrf'}
        hold='/api/owner-provider-status'
        self.assertEqual(self.client.post(hold,headers=headers,json={'provider':'google','hacked':True}).status_code,200)
        self.addCleanup(self.client.post,hold,headers=headers,json={'provider':'google','hacked':False})
        self.assertEqual(guest.get('/sign-in/google/callback').status_code,503)
        self.assertEqual(guest.get('/account/google-sign-in').status_code,503)
        self.assertNotEqual(guest.get('/sign-in').status_code,503)

    def test_owner_can_preview_website_manager_dashboard(self):
        m=self.m
        kid='dashboard-manager-fixture'
        manager=self.make_creator_session(kid,('inbox','remove'))
        with m.closing(m.db()) as c,c:
            m.account_overrides(c,kid)
            c.execute('INSERT INTO account_overrides VALUES (?,?)',(kid,'{"staff":"manager"}'))
        route='/api/management-dashboard'
        live=manager.get(route)
        self.assertEqual(live.status_code,200)
        self.assertEqual(manager.get(route+'?preview=manager').status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        self.assertEqual(self.client.post(route+'?preview=manager',
                                        headers={'X-CSRF-Token':'test-csrf'},json={'enabled':True,'hours':24}).status_code,403)
        response=self.client.get(route+'?preview=manager')
        self.assertEqual(response.status_code,200)
        preview=response.json
        self.assertTrue(preview.pop('preview'))
        self.assertEqual(preview.pop('preview_role'),'manager')
        actual=live.json
        self.assertFalse(actual.pop('preview'))
        self.assertEqual(preview,actual)
        self.assertTrue(preview['school_approval'])
        self.assertTrue(preview['security_review'])
        self.assertNotIn('authentication-activity',preview['moderation'])

    def test_mixed_age_requires_minor_consent_and_disables_direct_chat(self):
        m=self.m
        adult='adult-contact-fixture'
        minor='minor-contact-fixture'
        older=self.make_creator_session(adult)
        younger=self.make_creator_session(minor)
        with m.closing(m.db()) as c,c:
            m.social_tables(c)
            m.safety_tables(c)
            c.execute('INSERT INTO adult_key_labels VALUES (?)',(adult,))
            c.execute('INSERT INTO age_profiles(kid,minor) VALUES (?,1)',(minor,))
            for user in (adult,minor):
                m.safety_settings(c,user)
                c.execute('INSERT OR REPLACE INTO social_safety VALUES (?,?,?,?)',(user,'both',m.SAFETY_VERSION,time.time()))
            c.execute('INSERT INTO friends VALUES (?,?,?,0)',(adult,minor,adult))
        def action(client,user,target,op,**kwargs):
            return client.post('/api/social',headers={'X-CSRF-Token':user+'-csrf'},json={'action':op,'target':target,**kwargs})
        self.assertEqual(action(younger,minor,adult,'accept').json['reason'],'adult_consent_required')
        self.assertEqual(action(younger,minor,adult,'accept',adult_contact_confirmed=True).status_code,200)
        self.assertEqual(action(older,adult,minor,'post',body='Hi').status_code,403)
        self.assertEqual(younger.get('/api/social?target='+adult).status_code,403)
        self.assertEqual(action(younger,minor,adult,'remove').status_code,200)
        with m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM adult_friend_consent WHERE a=? AND b=?',(adult,minor)).fetchone())

    def test_friend_directory_permissions_and_age_labels(self):
        m=self.m
        sender=self.make_creator_session('directory-sender')
        target=self.make_creator_session('directory-target')
        def post(client,kid,path,**payload):
            return client.post(path,json=payload,headers={'X-CSRF-Token':kid+'-csrf'})
        for client,kid in ((sender,'directory-sender'),(target,'directory-target')):
            self.assertEqual(post(client,kid,'/api/social-safety',policy='everyone',accept=True).status_code,200)
        lookup=lambda:sender.get('/api/social?search=Directory-Target').json['people'][0]
        self.assertTrue(lookup()['can_request'])
        with m.closing(m.db()) as c,c:
            c.execute("UPDATE access_keys SET display='Samantha' WHERE id='directory-target'")
        suggestions=sender.get('/api/social?search=Samnatha').json['people']
        self.assertEqual([r['id'] for r in suggestions],['directory-target'])
        self.assertTrue(suggestions[0]['can_request'])
        self.assertEqual(target.post('/age-safety',data=dict(csrf='directory-target-csrf',action='birthday',
            birthday='1990-04-03',age_choice='review')).status_code,303)
        self.assertEqual(lookup()['age'],'Self-declared adult')
        self.assertNotIn('1990',str(lookup()))
        self.assertEqual(target.get('/sensitive-posts').status_code,403)
        for setting in ('none','team','code'):
            post(target,'directory-target','/api/social-safety',policy=setting,accept=True)
            self.assertFalse(lookup()['can_request'])
            self.assertEqual(post(sender,'directory-sender','/api/social',action='request',target='directory-target').status_code,403)
        post(target,'directory-target','/api/social-safety',policy='everyone',accept=True)
        self.assertEqual(post(sender,'directory-sender','/api/social',action='request',target='directory-target').status_code,200)
        self.assertFalse(lookup()['can_request'])
        post(target,'directory-target','/api/social',action='block',target='directory-sender')
        self.assertEqual(sender.get('/api/social?search=directory-target').json['people'],[])

    def test_birthday_rollover_is_not_verification(self):
        from datetime import date
        from portfolio_hub.features import age_safety as age
        kid='birthday-rollover'
        with self.m.app.app_context(), self.m.closing(self.m.db()) as c,c:
            with patch.object(age,'date',wraps=date) as clock:
                clock.today.return_value=date(2026,1,1)
                age.save_age_declaration(c,kid,'2008-01-02')
                self.assertEqual(age.contact_age(c,kid),'Under 18')
                clock.today.return_value=date(2026,1,2)
                self.assertEqual(age.contact_age(c,kid),'Self-declared adult')
                self.assertFalse(age.age_access(c,kid))

    def test_friend_code_requires_opt_in_and_preserves_invite(self):
        m=self.m
        sender=self.make_creator_session('invite-opt-sender')
        recipient=self.make_creator_session('invite-opt-target')
        def post(client,user,route,**body):
            return client.post(route,json=body,headers={'X-CSRF-Token':user+'-csrf'})
        def pref(client,user,policy):
            return post(client,user,'/api/social-safety',policy=policy,accept=True)
        self.assertEqual(post(recipient,'invite-opt-target','/api/contact-code',action='create').json['reason'],'contact_preferences_required')
        self.assertEqual(pref(recipient,'invite-opt-target','code').status_code,200)
        code=post(recipient,'invite-opt-target','/api/contact-code',action='create').json['code']
        for policy in ('none','team'):
            self.assertEqual(pref(sender,'invite-opt-sender',policy).status_code,200)
            result=post(sender,'invite-opt-sender','/api/social',action='request_code',code=code)
            self.assertEqual((result.status_code,result.json['reason']),(409,'contact_preferences_required'))
            self.assertTrue(recipient.get('/api/contact-code').json['active'])
            self.assertEqual(sender.get('/api/social-safety').json['policy'],policy)
        self.assertEqual(pref(sender,'invite-opt-sender','both').status_code,200)
        self.assertEqual(post(sender,'invite-opt-sender','/api/social',action='request_code',code=code).status_code,200)
        self.assertFalse(recipient.get('/api/contact-code').json['active'])
        post(sender,'invite-opt-sender','/api/social',action='remove',target='invite-opt-target')
        self.assertEqual(pref(recipient,'invite-opt-target','none').status_code,200)
        self.assertEqual(pref(sender,'invite-opt-sender','none').status_code,200)
        quick=post(recipient,'invite-opt-target','/api/contact-code',action='quick').json['code']
        with m.closing(m.db()) as c:
            expiry=c.execute('SELECT expires FROM contact_codes WHERE kid=?',('invite-opt-target',)).fetchone()[0]
            self.assertTrue(3590<expiry-time.time()<=3600)
        self.assertEqual(pref(sender,'invite-opt-sender','code').status_code,200)
        self.assertEqual(post(sender,'invite-opt-sender','/api/social',action='request_code',code=quick).status_code,404)
        self.assertEqual(pref(sender,'invite-opt-sender','none').status_code,200)
        self.assertEqual(post(sender,'invite-opt-sender','/api/social',action='preview_quick_friend',code=quick).status_code,200)
        self.assertEqual(post(sender,'invite-opt-sender','/api/social',action='quick_friend',code=quick).status_code,200)
        self.assertEqual(post(sender,'invite-opt-sender','/api/social',action='quick_friend',code=quick).status_code,404)
        with m.closing(m.db()) as c:
            self.assertTrue(m.is_friend(c,'invite-opt-target','invite-opt-sender'))

    def test_managed_age_status_and_scoped_moderation_preview(self):
        m=self.m
        target='manage-age-target'
        client=self.make_creator_session(target)
        staff=self.make_creator_session('manage-age-staff',('inbox',))
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.access_tables(c)
            c.execute('INSERT INTO account_reports VALUES (?,?,?,?)',(target,'fixture-person','Fixture report',time.time()))
        route='/api/owner-accounts'
        preview='/api/account-reports?preview='+target
        def change(actor,csrf,status,confirmed=False):
            return actor.post(route,json={'action':'age','id':target,'status':status,'confirmed':confirmed},
                              headers={'X-CSRF-Token':csrf})
        self.assertEqual(change(staff,'manage-age-staff-csrf','minor').status_code,403)
        self.assertEqual(change(client,target+'-csrf','adult',True).status_code,403)
        self.assertEqual(staff.get(preview).status_code,403)
        self.assertEqual(self.client.get(preview).json['items'][0]['reason'],'Fixture report')
        self.assertEqual(change(self.client,'test-csrf','adult-label',True).json['age_status'],'adult-label')
        self.assertEqual(client.get('/sensitive-posts').status_code,403)
        self.assertEqual(change(self.client,'test-csrf','minor').json['age_status'],'minor')
        self.assertEqual(change(self.client,'test-csrf','unverified').status_code,409)
        self.assertEqual(change(self.client,'test-csrf','adult').status_code,400)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-400
        self.assertEqual(change(self.client,'test-csrf','adult',True).status_code,403)
        self.seed(True)
        self.assertEqual(change(self.client,'test-csrf','adult',True).json['age_status'],'adult')
        self.assertEqual(client.get('/sensitive-posts').status_code,200)
        self.assertEqual(change(self.client,'test-csrf','unverified').json['age_status'],'unverified')
        self.assertEqual(client.get('/sensitive-posts').status_code,403)
        self.assertNotIn('birthday',self.client.get(route+'?id='+target).json)

    def test_age_review_guardian_controls_and_sensitive_content(self):
        m=self.m
        teen=self.make_creator_session('teen-review')
        guardian=self.make_creator_session('adult-guardian',('inbox',))
        author=self.make_creator_session('adult-author')
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        def change(client,kid,action,**fields):
            return client.post('/age-safety',data={'csrf':kid+'-csrf','action':action,**fields})
        self.assertEqual(change(teen,'teen-review','declare-minor').status_code,303)
        self.assertEqual(change(teen,'teen-review','apply',purpose='education').status_code,303)
        self.assertEqual(change(teen,'teen-review','confirm',target='teen-review',confirmed='1').status_code,403)
        self.assertEqual(teen.get('/sensitive-posts').status_code,403)
        self.assertEqual(change(teen,'teen-review','request-guardian').status_code,303)
        for client,kid in ((guardian,'adult-guardian'),(author,'adult-author')):
            self.assertEqual(change(client,kid,'apply',purpose='personal').status_code,303)
            self.assertEqual(change(self.client,'test','confirm',target=kid,confirmed='1').status_code,303)
        self.assertEqual(change(self.client,'test','link',target='teen-review',guardian='adult-guardian',confirmed='1').status_code,303)
        with m.closing(m.db()) as c,c:
            self.assertTrue(m.guardian_restriction(c,'teen-review','publish'))
            self.assertTrue(m.guardian_restriction(c,'teen-review','contact'))
        self.assertEqual(change(teen,'teen-review','guards',target='teen-review').status_code,403)
        self.assertEqual(change(guardian,'adult-guardian','guards',target='teen-review',contact='1').status_code,303)
        with m.closing(m.db()) as c,c:
            self.assertFalse(m.guardian_restriction(c,'teen-review','publish'))
            self.assertTrue(m.guardian_restriction(c,'teen-review','contact'))
        self.assertEqual(author.post('/sensitive-posts',data={'csrf':'adult-author-csrf','action':'submit','topic':'Grief and loss','body':'Private review fixture'}).status_code,303)
        with m.closing(m.db()) as c,c:post=c.execute("SELECT id FROM sensitive_posts WHERE author='adult-author'").fetchone()[0]
        self.assertEqual(guardian.post('/sensitive-posts',data={'csrf':'adult-guardian-csrf','action':'approve','post':post}).status_code,303)
        self.assertNotIn(b'Private review fixture',teen.get('/sensitive-posts').data)
        self.assertIn(b'Private review fixture',author.get('/sensitive-posts').data)
        self.assertEqual(change(self.client,'test','ban',target='adult-author',confirmed='1').status_code,303)
        self.assertNotIn(b'Private review fixture',guardian.get('/sensitive-posts').data)

    def test_staff_search_exact_id_and_public_domain_configuration(self):
        from portfolio_hub.features.identity_connections import callback
        m=self.m
        staff=self.make_creator_session('directory-moderator',('inbox',))
        guest=self.make_creator_session('directory-person')
        self.assertEqual(guest.get('/api/staff-account-search?q=directory-person').status_code,403)
        results=staff.get('/api/staff-account-search?q=directory-person').json['items']
        self.assertEqual([x['id'] for x in results],['directory-person'])
        with patch.dict(os.environ,{'PUBLIC_DOMAIN':'nexovia.example.com'}):
            self.assertEqual(callback('twitch'),'https://nexovia.example.com/external/twitch/callback')
        with patch.dict(os.environ,{'PUBLIC_DOMAIN':'example.com/unsafe'}):
            self.assertEqual(callback('twitch'),'https://nexovia.example/external/twitch/callback')

    def test_manual_maintenance_keeps_recovery_open_after_restart(self):
        import subprocess
        import sys

        m=self.m
        self.addCleanup(m.reset_store,{'phase':'normal','deadline':0})
        self.seed(True)
        headers={'X-CSRF-Token':'test-csrf'}
        visitor=m.app.test_client()
        self.assertEqual(self.client.post('/api/server-maintenance',json={'action':'manual_pause'},headers=headers).status_code,200)
        for path in ('/','/about','/api/discovery','/access-login','/donate'):
            self.assertEqual(visitor.get(path).status_code,503,path)
        self.assertEqual(self.client.get('/').status_code,503)
        self.assertIn(b'Enable server activity',self.client.get('/server-management').data)
        self.assertEqual(visitor.get('/owner-portal/'+m.OWNER_PORTAL_PATH).status_code,200)
        boot=subprocess.check_output([sys.executable,'-c',
            "import app; print(app.app.test_client().get('/').status_code)"],text=True,timeout=12)
        self.assertEqual(boot.strip(),'503')
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-301
        self.assertEqual(self.client.post('/server-management',data={'csrf':'test-csrf','action':'reopen','confirmed':'1'}).status_code,403)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()
        self.assertEqual(self.client.post('/server-management',data={'csrf':'test-csrf','action':'reopen','confirmed':'1'}).status_code,303)
        self.assertEqual(visitor.get('/').status_code,200)

    def test_server_overload_message_and_owner_recovery(self):
        m=self.m
        self.addCleanup(m.monitor.resume)
        self.seed(True)
        visitor=m.app.test_client()
        with m.monitor.lock:m.monitor.locked=True
        reply=visitor.get('/api/discovery')
        self.assertEqual(reply.status_code,503)
        self.assertEqual(reply.json['reason'],'traffic')
        self.assertEqual(visitor.get('/status').status_code,503)
        self.assertEqual(visitor.get('/owner-portal/'+m.OWNER_PORTAL_PATH).status_code,200)
        self.assertEqual(self.client.get('/server-management').status_code,200)
        self.assertEqual(self.client.post('/server-management',data={'csrf':'test-csrf','action':'reopen','confirmed':'1'}).status_code,303)
        self.assertEqual(visitor.get('/api/discovery').status_code,200)

    def test_automatic_overload_clears_after_sustained_quiet(self):
        from portfolio_hub.web.monitor import Monitor
        monitor=Monitor(self.tmp.name,{'enabled':True,'threshold':100,'duration':2})
        monitor.update_admission(2,2,110)
        self.assertTrue(monitor.locked)
        for now in range(4,12,2):
            monitor.update_admission(now,2,60)
            self.assertTrue(monitor.locked)
        monitor.update_admission(12,2,60)
        self.assertFalse(monitor.locked)
        monitor.update_admission(14,2,110)
        monitor.configure({'enabled':False})
        self.assertFalse(monitor.locked)

    def test_adaptive_traffic_requires_a_sustained_surge_and_server_pressure(self):
        from portfolio_hub.web.monitor import Monitor
        monitor=Monitor(self.tmp.name,{'restricted':1})
        for now in range(2,42,2):
            monitor.update_admission(now,2,15)
        for now in (42,44,46):
            monitor.update_admission(now,2,50,pressure=True)
        self.assertIsNone(monitor.public_pause_reason())  # Above the floor but below the learned limit.
        monitor.update_admission(48,2,90,pressure=True)
        monitor.update_admission(50,2,90)
        self.assertIsNone(monitor.public_pause_reason())  # Unconfirmed spike.
        for now in (52,54,56):
            monitor.update_admission(now,2,90,pressure=True)
        self.assertEqual(monitor.public_pause_reason(),'suspected_flood')
        self.assertFalse(monitor.enter())  # Adaptive mode pauses even with fixed-mode trickle enabled.
        self.assertTrue(monitor.enter(exempt=True))
        for now in (58,60,62):
            monitor.update_admission(now,2,0)
        monitor.update_admission(64,2,90)  # Restart the quiet period even when rejected requests are cheap.
        for now in range(66,84,2):
            monitor.update_admission(now,2,0)
            self.assertTrue(monitor.locked)
        monitor.update_admission(84,2,0)
        self.assertFalse(monitor.locked)
        self.assertEqual(len(monitor.snapshot(0)['events']),2)

    def test_traffic_watch_distinguishes_continuing_requests_from_status_checks(self):
        from portfolio_hub.web.monitor import Monitor
        monitor=Monitor(self.tmp.name)
        for now in (2,4,6):
            monitor.update_admission(now,2,80,pressure=True)
        self.assertEqual(monitor.snapshot(0)['traffic_watch']['state'],'measuring')
        for now in (8,10,12,14):
            self.assertFalse(monitor.enter())
            monitor.record_status_check()
            monitor.update_admission(now,2,80)
        watch=monitor.snapshot(0)['traffic_watch']
        self.assertEqual(watch['state'],'continuing')
        self.assertEqual(watch['blocked'],4)
        self.assertEqual(watch['initial_rate'],80)
        self.assertTrue(watch['sustained_observed'])
        self.assertEqual(monitor.public_incoming,4)
        self.assertEqual(monitor.status_checks,4)
        for now in range(16,36,2):
            for _ in range(10):
                monitor.record_status_check()
            # Meaningful decline even though some public requests still arrive.
            monitor.update_admission(now,2,29)
        watch=monitor.snapshot(0)['traffic_watch']
        self.assertFalse(monitor.locked)
        self.assertEqual(watch['state'],'ended')
        self.assertEqual(watch['pause_rate'],29)
        self.assertIsNotNone(watch['ended_at'])

    def test_traffic_pause_preserves_sessions_and_does_not_clear_manual_maintenance(self):
        from portfolio_hub.web.monitor import Monitor
        m=self.m
        monitor=Monitor(self.tmp.name)
        monitor.running=True  # Drive samples explicitly so the diagnostics thread cannot race the fixture.
        self.enterContext(patch.object(m,'monitor',monitor))
        creator=self.make_creator_session('traffic-pause-creator')
        guest=m.app.test_client()
        self.seed(True)
        self.addCleanup(m.reset_store,{'phase':'normal','deadline':0})
        with creator.session_transaction() as state:
            sid=state['access_sid']
        with monitor.lock:
            for now in (2,4,6):
                monitor.update_admission(now,2,100,pressure=True)
        self.assertEqual(guest.get('/traffic-status').json,{'paused':True,'suspected':True})
        self.assertFalse(self.client.get('/traffic-status').json['paused'])
        self.assertEqual(guest.get('/api/server-monitor').status_code,503)
        self.assertIn(b'Traffic watch',self.client.get('/server-management').data)
        data=self.client.get('/api/server-monitor').json
        self.assertEqual(data['traffic_watch']['state'],'measuring')
        self.assertEqual(data['traffic_watch']['blocked'],1)
        with guest.get('/assets/traffic-pause.js') as asset:
            self.assertEqual(asset.status_code,200)
        self.assertEqual(guest.get('/health/ready').status_code,200)
        landing=guest.get('/')
        self.assertEqual(landing.status_code,503)
        self.assertIn(b'data-traffic-retry',landing.data)
        self.assertIn(b'could be a DDoS attack',landing.data)
        self.assertNotIn(b'data-traffic-retry',guest.post('/sign-in').data)
        paused=creator.post('/api/portfolio-state',json={},headers={'X-CSRF-Token':'traffic-pause-creator-csrf'})
        self.assertEqual(paused.status_code,503)
        self.assertEqual(paused.json['reason'],'suspected_flood')
        with creator.session_transaction() as state:
            self.assertEqual(state['access_sid'],sid)
        m.reset_store({'phase':'locked','reason':'manual_maintenance','deadline':0})
        with monitor.lock:
            for now in range(8,28,2):
                monitor.update_admission(now,2,0)
        self.assertFalse(monitor.locked)
        self.assertEqual(guest.get('/traffic-status').status_code,503)
        self.assertEqual(guest.get('/').status_code,503)
        m.reset_store({'phase':'normal','deadline':0})
        self.assertFalse(guest.get('/traffic-status').json['paused'])
        self.assertTrue(creator.get('/api/state').json['collaborator'])

    def test_public_login_budget_is_separate_from_signup_and_other_sources(self):
        from portfolio_hub.features.reader_protection import ReaderProtection
        protection=ReaderProtection()
        with self.m.app.test_request_context(environ_overrides={'REMOTE_ADDR':'192.0.2.1'}):
            for _ in range(30):
                self.assertIsNone(protection.retry_after('login'))
            self.assertGreater(protection.retry_after('login'),0)
            self.assertIsNone(protection.retry_after('signup'))
            self.assertIsNone(protection.retry_after('activate'))
        with self.m.app.test_request_context(environ_overrides={'REMOTE_ADDR':'192.0.2.2'}):
            self.assertIsNone(protection.retry_after('login'))

    def test_compromise_recovery_requires_email_and_a_new_password(self):
        m=self.m
        kid='recovery-email-fixture'
        signed_in=self.make_creator_session(kid)
        self.seed(True)
        old='fixture-old-password'
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.incident_tables(c)
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,'fixture-recovery',generate_password_hash(old)))
            from portfolio_hub.features.account_limits import tables
            tables(c)
            c.execute('INSERT INTO account_email VALUES (?,?,?,?,?,?)',(kid,'fixture@example.com',None,None,0,0))
            c.execute('INSERT INTO auth_incidents(kid,opened,updated,failures) VALUES (?,?,?,?)',(kid,time.time(),time.time(),1))
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',('recovery-work',kid))
        with patch.object(m,'mail_send'):
            start=self.client.post('/api/auth-incidents',json={'action':'recover','kid':kid},headers={'X-CSRF-Token':'test-csrf'})
            self.assertEqual(start.status_code,200)
        self.assertNotEqual(signed_in.get('/api/personal-profile').status_code,200)
        guest=m.app.test_client()
        self.assertEqual(guest.get('/account-recovery').status_code,200)
        with guest.session_transaction() as state:csrf=state['csrf']
        endpoint='/account-recovery'
        form={'username':'fixture-recovery','csrf':csrf}
        with patch.object(m,'mail_send'), patch('portfolio_hub.features.compromise_recovery.secrets.randbelow',return_value=12345678):
            self.assertEqual(guest.post(endpoint,data={**form,'action':'send'}).status_code,200)
        confirm=lambda password:guest.post(endpoint,data={**form,'action':'recover','code':'12345678','password':password,'confirmation':password})
        self.assertEqual(confirm(old).status_code,400)
        self.assertEqual(confirm('fixture-new-password').status_code,303)
        with m.closing(m.db()) as c:
            self.assertFalse(m.incident_restricted(c,kid))
            self.assertEqual(c.execute('SELECT mode FROM portfolio_visibility WHERE pid=?',('recovery-work',)).fetchone()[0],'private')
            self.assertIsNone(c.execute('SELECT 1 FROM state WHERE name=?',('compromise_recovery:'+kid,)).fetchone())

    def test_public_age_settings_offer_only_guardian_sign_in(self):
        m=self.m
        client=self.client
        with patch.dict(m.app.config, PRIVATE_PREVIEW=True), patch.object(m,'mail_send') as send:
            home=client.get('/')
            self.assertIn(b'href="/parent">Parent and guardian sign-in</a>',home.data)
            page=client.get('/age-safety',follow_redirects=True)
            self.assertEqual(page.status_code,200)
            self.assertEqual(page.request.path,'/parent')
            self.assertIn(b'Continue to parent sign-in',page.data)
            self.assertNotIn(b'name="birthday"',page.data)
            self.assertNotIn(b'name="code"',page.data)
            self.assertEqual(page.headers['Cache-Control'],'no-store')
            self.assertEqual(page.headers['Referrer-Policy'],'no-referrer')
            with client.session_transaction() as state:
                token=state['csrf']
            address=m.guardian_portal.public_origin()
            entry='x'*32
            invitation=address+'/parent/'+entry
            statement={'csrf':token,'action':'declare-minor'}
            rejected=client.post('/age-safety',data=statement)
            self.assertEqual(rejected.status_code,303)
            self.assertEqual(rejected.headers['Location'],'/platform-policy')
            self.assertEqual(client.post('/parent',data={'invitation':invitation}).status_code,403)
            invalid=client.post('/parent',data={'csrf':token,'invitation':'https://example.test/parent/'+entry})
            self.assertEqual(invalid.status_code,400)
            self.assertNotIn(entry.encode(),invalid.data)
            opened=client.post('/parent',data={'csrf':token,'invitation':invitation})
            self.assertEqual(opened.status_code,303)
            self.assertEqual(opened.headers['Location'],'/parent/'+entry)
            self.assertEqual(client.get(opened.headers['Location']).status_code,404)
            send.assert_not_called()

    def test_guardian_email_access_is_limited_and_adult_removal_does_not_verify_age(self):
        from datetime import date
        m=self.m
        kid='guardian-child-fixture'
        child=self.make_creator_session(kid)
        form={'csrf':kid+'-csrf'}
        with m.app.app_context(),m.closing(m.db()) as c,c:
            m.save_age_declaration(c,kid,date(date.today().year-15,1,1).isoformat())
            m.guardian_portal.signup_guardian(c,kid,'parent@example.test')
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',('guardian-work',kid))
            m.visibility_tables(c)
            c.execute("INSERT INTO portfolio_visibility VALUES (?,'public','test')",('guardian-work',))
        with patch.object(m,'mail_send') as send:
            self.assertEqual(child.post('/account/guardian',data={**form,'action':'invite','email':'parent@example.test'}).status_code,303)
            entry=send.call_args.args[2].split('/parent/')[1].split('.')[0]
        self.assertEqual(child.post('/account/guardian',data={**form,'action':'remove'}).status_code,403)
        parent=m.app.test_client()
        path='/parent/'+entry
        self.assertIn(b'name="birthday"',child.get('/age-safety').data)
        self.assertEqual(parent.get('/parent').status_code,200)
        with parent.session_transaction() as state:csrf=state['csrf']
        opened=parent.post('/parent',data={'csrf':csrf,'invitation':m.guardian_portal.public_origin()+path},follow_redirects=True)
        self.assertEqual(opened.status_code,200)
        self.assertIn(b'Send my sign-in code',opened.data)
        self.assertNotIn(b'Save parental controls',opened.data)
        self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'hide','portfolio':'guardian-work'}).status_code,403)
        with patch.object(m,'mail_send') as send,patch('portfolio_hub.features.guardian_portal.secrets.randbelow',return_value=12345678):
            self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'send'}).status_code,200)
            self.assertIn('12345678',send.call_args.args[2])
        self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'verify','code':'12345678'}).status_code,303)
        self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'hide','portfolio':'wrong'}).status_code,404)
        self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'hide','portfolio':'guardian-work'}).status_code,303)
        self.assertEqual(parent.post(path,data={'csrf':csrf,'action':'restrictions','publish':'1','contact':'1'}).status_code,303)
        self.assertEqual(parent.get('/api/personal-profile').status_code,404)
        self.assertTrue(child.get('/api/state').json['parental_restricted'])
        with m.app.app_context(),m.closing(m.db()) as c,c:
            self.assertEqual(c.execute("SELECT mode FROM portfolio_visibility WHERE pid='guardian-work'").fetchone()[0],'private')
            from portfolio_hub.features.birthday_rotation import birthday_cipher
            c.execute('UPDATE private_birthdays SET encrypted=? WHERE kid=?',(birthday_cipher(c).encrypt(b'2000-01-01'),kid))
        self.assertEqual(child.post('/account/guardian',data={**form,'action':'remove'}).status_code,303)
        self.assertEqual(parent.get(path).status_code,404)
        with m.closing(m.db()) as c:
            from portfolio_hub.features.age_safety import age_access
            self.assertFalse(age_access(c,kid))

    def test_existing_creator_can_open_google_setup_without_using_sso(self):
        m=self.m
        kid='existing-google-option'
        creator=self.make_creator_session(kid)
        with patch.dict(os.environ,GOOGLE_OAUTH_CLIENT_ID='isolated-test.apps.googleusercontent.com',
                        GOOGLE_OAUTH_CLIENT_SECRET='isolated-config-value'),patch.dict(m.app.config,PRIVATE_PREVIEW=True):
            self.assertIn(b'data-google-signin-available="1"',creator.get('/').data)
            self.assertIn(b'href="/account/google-sign-in"',creator.get('/account-settings').data)
            setup=creator.get('/account/google-sign-in')
            self.assertIn(b'Set a Nexovia password',setup.data)
            with m.closing(m.db()) as connection,connection:
                connection.execute('INSERT INTO account_credentials VALUES (?,?,?)',
                                   (kid,'existing-google-option',generate_password_hash('existing-test-password')))
            setup=creator.get('/account/google-sign-in')
            self.assertIn(b'Continue with Google',setup.data)
            with creator.session_transaction() as state:
                token=state['csrf']
            authorization=creator.post('/account/google-sign-in',data={
                'csrf':token,'password':'existing-test-password','action':'link',
            })
            self.assertIn(b'https://accounts.google.com/o/oauth2/v2/auth',authorization.data)

    def test_google_signin_gates_linking_and_preserves_invited_account_access(self):
        from html import unescape
        from urllib.parse import parse_qs, urlencode, urlsplit
        from portfolio_hub.features import google_signin

        m=self.m
        password='isolated-google-fallback-password'
        subject='123456789012345678901'
        claims=dict(sub=subject,email='google-creator@example.test',email_verified=True,hd='example.test')
        self.seed(True)
        with m.closing(m.db()) as connection,connection:
            m.policy_record(connection,'owner')
        invitation=self.client.post('/api/access-keys',headers={'X-CSRF-Token':'test-csrf'},
                                  json={'action':'create','label':'Google sign-in','hours':8}).json
        creator=m.app.test_client()

        def csrf_for(client):
            with client.session_transaction() as state:
                return state['csrf']

        def begin(client, route, **fields):
            response=client.post(route,data={'csrf':csrf_for(client),**fields})
            self.assertEqual(response.status_code,200)
            self.assertIn("form-action 'self'",response.headers['Content-Security-Policy'])
            link=response.get_data(as_text=True).split('href="https://accounts.google.com/',1)[1].split('"',1)[0]
            authorization=urlsplit('https://accounts.google.com/'+unescape(link))
            self.assertEqual(authorization.netloc,'accounts.google.com')
            values=parse_qs(authorization.query)
            self.assertEqual(values['scope'],['openid email'])
            self.assertTrue(values['redirect_uri'][0].endswith(google_signin.CALLBACK_PATH))
            self.assertEqual(values['code_challenge_method'],['S256'])
            query=dict(state=values['state'][0],code='temporary-code')
            landing=m.app.test_client().get(google_signin.CALLBACK_PATH+'?'+urlencode(query))
            self.assertEqual(landing.status_code,200)
            self.assertIn(b'action="/sign-in/google/finish"',landing.data)
            return query

        with patch.dict(os.environ,GOOGLE_OAUTH_CLIENT_ID='isolated-test.apps.googleusercontent.com',
                        GOOGLE_OAUTH_CLIENT_SECRET='isolated-config-value'),patch.dict(m.app.config,PRIVATE_PREVIEW=True):
            self.assertEqual(creator.get('/account/google-sign-in').status_code,404)
            self.assertIn(b'Set up Google sign-in',creator.get('/create-account').data)
            activation=creator.post('/create-account',data=dict(
                csrf=csrf_for(creator),key=invitation['key'],policy_version=m.POLICY_VERSION,display='Google creator',
                username='google-test-creator',new_password=password,confirm_password=password,setup_google='1',
            ))
            self.assertEqual(activation.location,'/account/google-sign-in')
            self.assertEqual(creator.get(activation.location).status_code,200)
            self.assertEqual(creator.post(activation.location,data=dict(csrf=csrf_for(creator),password='wrong',action='link')).status_code,403)
            complete=begin(creator,activation.location,password=password,action='link')
            finish='/sign-in/google/finish'
            self.assertEqual(creator.post(finish,data={**complete,'state':'wrong'}).status_code,403)
            self.assertEqual(m.app.test_client().post(finish,data=complete).status_code,403)
            from werkzeug.exceptions import Forbidden
            with patch.object(google_signin,'verify_google_identity',side_effect=Forbidden):
                self.assertEqual(creator.post(finish,data=complete).location,'/account/google-sign-in?retry=1')
            manual=m.app.test_client()
            manual.get('/sign-in')
            self.assertEqual(manual.post('/sign-in',data={
                'csrf':csrf_for(manual),'username':'google-test-creator','password':password,
                'replace_session':'1',
            }).status_code,302)
            creator=manual
            complete=begin(creator,activation.location,password=password,action='link')
            with patch.object(google_signin,'verify_google_identity',return_value=claims):
                self.assertEqual(creator.post(finish,data=complete).location,'/account/google-sign-in?linked=1')
                self.assertEqual(creator.post(finish,data=complete).status_code,403)
            with m.closing(m.db()) as connection:
                email=connection.execute('SELECT address FROM account_email WHERE kid=?',(invitation['id'],)).fetchone()
                self.assertEqual(email[0],claims['email'])
            self.assertIsNone(google_signin.verified_email(dict(email='name@example.com',email_verified=True)))
            self.assertIsNone(google_signin.verified_email(dict(email='name@example.test',email_verified=False)))

            visitor=m.app.test_client()
            visitor.get('/sign-in')
            with patch.object(google_signin,'verify_google_identity',return_value={**claims,'sub':'other-subject'}):
                response=visitor.post(finish,data=begin(visitor,'/sign-in/google',replace_session='1'))
                self.assertIn(b'Credentials unavailable or invalid',response.data)
                self.assertFalse(visitor.get('/api/state').json.get('collaborator'))
            with patch.object(google_signin,'verify_google_identity',return_value=claims):
                response=visitor.post(finish,data=begin(visitor,'/sign-in/google',replace_session='1'))
                self.assertEqual(response.status_code,302)
                self.assertTrue(visitor.get('/api/state').json['collaborator'])
            with m.closing(m.db()) as connection,connection:
                connection.execute('UPDATE account_credentials SET password_hash=? WHERE kid=?',
                                   (generate_password_hash('rotated-test-password'),invitation['id']))
            newcomer=m.app.test_client()
            newcomer.get('/sign-in')
            with patch.object(google_signin,'verify_google_identity',return_value=claims):
                response=newcomer.post(finish,data=begin(newcomer,'/sign-in/google',replace_session='1'))
                self.assertIn(b'Credentials unavailable or invalid',response.data)
                self.assertFalse(newcomer.get('/api/state').json.get('collaborator'))

    def test_invited_github_sso_rechecks_key_identity_and_session(self):
        import re
        m=self.m
        kid='creator-sso-test'
        account=self.make_creator_session(kid)
        secret='long-example-fixture-only'
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,'ssotest',generate_password_hash(secret)))
            c.execute('CREATE TABLE IF NOT EXISTS github_links(kid TEXT PRIMARY KEY,github_id INTEGER,login TEXT,agreed REAL)')
            c.execute('INSERT INTO github_links VALUES (?,?,?,?)',(kid,345,'example',time.time()))
        guest=m.app.test_client()
        guest.get('/sign-in')
        with guest.session_transaction() as state:csrf=state['csrf']
        with patch.dict(os.environ,{'GITHUB_CLIENT_ID':'fixture-client','GITHUB_CLIENT_SECRET':'fixture-secret'}):
            setup=account.post('/account/sso',data=dict(csrf=kid+'-csrf',action='issue',password=secret))
            key=re.search(rb'<code[^>]*>([A-Za-z0-9_-]{43})</code>',setup.data).group(1).decode()
            def start(value):
                return guest.post('/sign-in/sso',data=dict(username='ssotest',key=value,csrf=csrf))
            def finish(identity):
                with guest.session_transaction() as jar:state=jar['sso_pending'][2]
                with patch('portfolio_hub.features.sso.github_identity',return_value={'id':identity}):
                    return guest.post('/sign-in/sso/finish',data=dict(state=state,code='example',replace_session='1'))
            self.assertEqual(start('a'*43).status_code,403)
            self.assertEqual(start(key).status_code,200)
            self.assertNotEqual(finish(346).status_code,302)
            with guest.session_transaction() as jar:self.assertNotIn('access_sid',jar)
            self.assertEqual(start(key).status_code,200)
            with guest.session_transaction() as jar:
                pending=jar['sso_pending'];pending[4]=time.time()-1;jar['sso_pending']=pending
            self.assertEqual(finish(345).status_code,403)
            self.assertEqual(start(key).status_code,200)
            self.assertEqual(finish(345).status_code,302)
            with guest.session_transaction() as jar:self.assertIn('access_sid',jar)
            with m.closing(m.db()) as c:
                stored=c.execute('SELECT value FROM state WHERE name=?',('github_sso:'+kid,)).fetchone()[0]
                self.assertNotIn(key,stored)

    def test_security_review_delegation_requires_explicit_manager_and_recent_mfa(self):
        m=self.m
        who='delegation-manager'
        manager=self.make_creator_session(who,('inbox',))
        member='delegation-member'
        self.make_creator_session(member)
        self.assertEqual(manager.get('/management/security').status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute('INSERT OR REPLACE INTO account_overrides VALUES (?,?)',(who,'{"staff":"manager"}'))
        self.assertEqual(manager.get('/management/security').status_code,200)
        self.assertEqual(manager.get('/api/security-review').status_code,200)
        def pause(target):
            return manager.post('/api/access-keys',headers={'X-CSRF-Token':who+'-csrf'},json={'action':'suspend','id':target})
        self.assertEqual(pause(who).status_code,403)
        with patch.object(m,'email_alert') as alert:
            self.assertEqual(pause(member).status_code,200)
            alert.assert_called_once_with('manager_change')
            self.seed(True)
            with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
            self.assertGreater(self.client.get('/api/security-review').json['counts']['New manager changes'],0)
            self.assertEqual(self.client.post('/management/security',data={'csrf':'test-csrf','action':'seen'}).status_code,303)
            self.assertEqual(self.client.get('/api/security-review').json['counts']['New manager changes'],0)
            self.assertEqual(self.client.post('/api/access-keys',headers={'X-CSRF-Token':'test-csrf'},json={'action':'activate','id':member}).status_code,200)
            with m.closing(m.db()) as c:
                self.assertEqual(m.account_status(c,member),'Active')
        with manager.session_transaction() as state:state['mfa_at']=time.time()-301
        self.assertEqual(pause(member).status_code,403)
        self.assertEqual(manager.post('/api/owner-checks',headers={'X-CSRF-Token':who+'-csrf'},json={'code':'000000'}).status_code,403)

    def test_server_management_traffic_limits_apply_without_restart(self):
        m=self.m
        self.seed(True)
        previous=m.SERVER_RATE_LIMITS.copy()
        def restore():
            m.SERVER_RATE_LIMITS.update(previous)
            with m.closing(m.db()) as c,c:c.execute("DELETE FROM state WHERE name='server_rate_limits'")
        self.addCleanup(restore)
        change=self.client.post('/server-management',data={'csrf':'test-csrf','section':'traffic','reads':'10','writes':'5'})
        self.assertEqual(change.status_code,303)
        with patch.object(m,'api_limiter',m.ApiBudget()):
            visitor=m.app.test_client()
            for _ in range(10):self.assertEqual(visitor.get('/api/discovery').status_code,200)
            result=visitor.get('/api/discovery')
            self.assertEqual(result.status_code,429)
            self.assertEqual(result.json['reason'],'traffic')

    def test_github_import_excludes_private_and_unrelated_repositories(self):
        from io import BytesIO
        import json
        m=self.m
        client=self.make_creator_session('github-import-fixture')
        self.assertEqual(client.get('/api/github-import').status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO github_links VALUES (?,?,?,?)',('github-import-fixture',123,'example',time.time()))
        def row(name,private=False):
            return {'full_name':name,'private':private,'visibility':'private' if private else 'public'}
        data=[row('example/demo'),row('example/private',True),row('different/project')]
        with patch('portfolio_hub.features.github_connection.urlopen',return_value=BytesIO(json.dumps(data).encode())):
            result=client.get('/api/github-import').json
        self.assertEqual([repo['slug'] for repo in result['items']],['example/demo'])

    def test_discord_start_uses_identity_scope_and_pkce(self):
        from urllib.parse import parse_qs,urlsplit
        client=self.make_creator_session('discord-pkce-fixture')
        with patch.dict(os.environ,{'DISCORD_CLIENT_ID':'discord-fixture','DISCORD_CLIENT_SECRET':'fixture-secret'}):
            reply=client.post('/api/external-identity/discord',json={'action':'connect','accepted':True},
                              headers={'X-CSRF-Token':'discord-pkce-fixture-csrf'})
            args=parse_qs(urlsplit(reply.json['url']).query)
            self.assertEqual(args['scope'],['identify'])
            self.assertEqual(args['code_challenge_method'],['S256'])
            self.assertEqual(len(args['code_challenge'][0]),43)
            from portfolio_hub.features import identity_connections
            discord_user={'id':'123456789012345678','username':'test-discord',
                          'global_name':'Discord Display','avatar':'a'*32}
            with patch.object(identity_connections,'provider_json',side_effect=[
                {'access_token':'temporary-token','scope':'identify'},discord_user
            ]):
                response=client.post('/external/discord/finish',data={'state':args['state'][0],'code':'fixture-code'})
            self.assertEqual(response.status_code,200)
            state=client.get('/api/external-identity/discord').json
            self.assertEqual(state['profile']['display'],'Discord Display')
            endpoint='/api/profile/import-discord'
            headers={'X-CSRF-Token':'discord-pkce-fixture-csrf'}
            self.assertEqual(client.post(endpoint,json={'name':True,'avatar':True}).status_code,403)
            self.assertEqual(client.post(endpoint,headers=headers,json={'name':True,'avatar':True}).status_code,200)
            profile=client.get('/api/personal-profile').json
            self.assertEqual(profile['name'],'Discord Display')
            self.assertEqual(profile['profile']['avatar'],state['profile']['avatar'])
            self.assertEqual(client.post('/api/external-identity/discord',headers=headers,json={'action':'disconnect'}).status_code,200)
            self.assertEqual(client.post(endpoint,headers=headers,json={'name':False,'avatar':True}).status_code,409)


    def test_focus_mismatch_blocks_publication_until_reclassified(self):
        m=self.m
        kid='focus-fixture'
        client=self.make_creator_session(kid)
        headers={'X-CSRF-Token':kid+'-csrf'}
        self.addCleanup(m.put,'draft',m.get('draft') or {'portfolios':[]})
        self.addCleanup(m.put,'public',m.get('public') or {'portfolios':[]})
        draft={'id':'focus-art','template':'art','kind':'individual','banner':{'title':'Robot engineering'},'projects':[]}
        m.put('draft',{'portfolios':[draft]})
        with m.closing(m.db()) as c,c:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(draft['id'],kid))
            m.visibility_tables(c)
            c.execute("INSERT INTO portfolio_visibility VALUES (?,'unlisted','test-link')",(draft['id'],))
        route='/api/my-publication'
        choose=lambda items:client.post('/api/content-preferences',json={'preferences':items},headers=headers)
        self.assertEqual(choose(['art','engineering']).status_code,200)
        current=client.get(route).json['portfolios'][0]
        self.assertEqual(current['focus']['identity'],'art')
        self.assertEqual(current['focus']['detected'],'engineering')
        self.assertFalse(current['focus']['eligible'])
        body={'portfolio':draft['id'],'revision':current['revision']}
        self.assertEqual(current['visibility'],'unlisted')
        self.assertEqual(client.post(route,json={**body,'action':'publish','visibility':'public'},headers=headers).status_code,409)
        self.assertEqual(client.get(route).json['portfolios'][0]['visibility'],'unlisted')
        fixed=client.post(route,json={**body,'action':'identity','focus':'engineering'},headers=headers).json
        self.assertTrue(fixed['focus']['eligible'])
        body['revision']=fixed['revision']
        self.assertEqual(client.post(route,json={**body,'action':'publish','visibility':'members'},headers=headers).status_code,400)
        response=client.post(route,json={**body,'action':'publish','visibility':'public'},headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['visibility'],'public')
        revision=response.json['revision']
        self.assertEqual(client.post(route,json={**body,'revision':revision,'action':'publish','sections':['bad/topic']},headers=headers).status_code,400)
        response=client.post(route,json={**body,'revision':revision,'action':'publish','sections':['engineering/robotics','education']},headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(client.get(route).json['portfolios'][0]['sections'],['engineering/robotics','education'])
        with m.closing(m.db()) as c:
            token=c.execute('SELECT token FROM portfolio_visibility WHERE pid=?',(draft['id'],)).fetchone()[0]
        response=client.post(route,json={**body,'revision':response.json['revision'],'action':'publish','visibility':'public'},headers=headers)
        self.assertEqual(response.status_code,200)
        with m.closing(m.db()) as c:
            self.assertEqual(c.execute('SELECT token FROM portfolio_visibility WHERE pid=?',(draft['id'],)).fetchone()[0],token)
        self.assertEqual(client.get('/api/discovery').json['preferences'],['art','engineering'])
        public=m.app.test_client().get('/api/discovery').json
        self.assertEqual(public['preferences'],[])
        published=next(p for p in public['portfolios'] if p['id']==draft['id'])
        self.assertEqual(published['contentFocus'],'engineering')
        self.assertEqual(published['discoveryInterests'],['engineering','engineering/robotics','education'])
        self.assertEqual(choose(['art']).status_code,200)
        revision=client.get(route).json['portfolios'][0]['revision']
        self.assertEqual(client.post(route,json={**body,'revision':revision,'action':'save'},headers=headers).status_code,409)
        self.assertEqual(choose([]).json['preferences'],[])

    def test_first_preferences_match_individual_programs(self):
        from portfolio_hub.features.content_focus import focus_status, INTEREST_TEMPLATES
        form=self.m.app.test_client().get('/create-account').text
        for code in ('ftc','frc','fll'):
            key='engineering/'+code
            self.assertIn('value="'+key+'" data-interest-child',form)
            self.assertIn(key,INTEREST_TEMPLATES[code+'-team'])
            for other in ('ftc','frc','fll'):
                team={'template':other+'-team'}
                self.assertEqual(focus_status(team,[key])['eligible'],other==code)
                self.assertTrue(focus_status(team,['engineering/robotics'])['eligible'])

    def test_discovery_interest_topics_preserve_whole_categories(self):
        from portfolio_hub.features.content_focus import focus_status, normalize_preferences
        m=self.m
        creator=self.make_creator_session('topics-creator')
        route='/api/content-preferences'
        headers={'X-CSRF-Token':'topics-creator-csrf'}
        self.assertEqual(normalize_preferences(['art','art/manga','education/research']),
                         ['art','education/research'])
        self.assertEqual(creator.post(route,json={'preferences':['art/unknown']},headers=headers).status_code,400)
        result=creator.post(route,json={'preferences':['art/manga']},headers=headers)
        self.assertEqual(result.json['preferences'],['art/manga'])
        manga={'id':'topics-manga','template':'mangaka','banner':{'title':'Manga sketches'},'projects':[]}
        photo={'id':'topics-photo','template':'photography','banner':{'title':'Camera collection'},'projects':[]}
        self.assertTrue(focus_status(manga,['art/manga'])['eligible'])
        self.assertFalse(focus_status(photo,['art/manga'])['eligible'])
        self.assertTrue(focus_status(photo,['art'])['eligible'])
        self.addCleanup(m.put,'public',m.get('public') or {'portfolios':[]})
        m.put('public',{'portfolios':[manga,photo]})
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            c.executemany("INSERT INTO portfolio_visibility VALUES (?,'public','')",[(manga['id'],),(photo['id'],)])
        discovery=creator.get('/api/discovery').json
        self.assertEqual(discovery['preferences'],['art/manga'])
        tags={portfolio['id']:portfolio['discoveryInterests'] for portfolio in discovery['portfolios']}
        self.assertIn('art/manga',tags[manga['id']])
        self.assertEqual(tags[photo['id']],['art','art/photography'])

    def test_sponsor_listings_are_not_available(self):
        guest=self.m.app.test_client()
        self.assertEqual(guest.get('/sponsors').status_code,404)
        discovery=guest.get('/api/discovery').json
        self.assertNotIn('sponsors',discovery)
        self.assertFalse(any('sponsored' in portfolio for portfolio in discovery['portfolios']))

    def test_safety_report_can_pause_public_access_without_deleting_draft(self):
        m=self.m
        kid='report-focus-fixture'
        reporter=self.make_creator_session(kid)
        author='reviewed-author-fixture'
        self.make_creator_session(author)
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        for section in ('public','draft'):self.addCleanup(m.put,section,m.get(section) or {'portfolios':[]})
        portfolio={'id':'focus-review-fixture','banner':{'title':'Public work'},'projects':[]}
        m.put('draft',{'portfolios':[portfolio]});m.put('public',{'portfolios':[portfolio]})
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            c.execute("INSERT INTO portfolio_visibility VALUES ('focus-review-fixture','public','')")
            c.execute("INSERT INTO portfolio_owners VALUES ('focus-review-fixture',?)",(author,))
        report=reporter.post('/api/platform',json={'action':'report','category':'unlabelled','portfolio':portfolio['id'],'reason':'Review the project description'},headers={'X-CSRF-Token':kid+'-csrf'})
        self.assertEqual(report.status_code,200)
        case=next(x for x in self.client.get('/api/platform').json['cases'] if x['portfolio']==portfolio['id'])
        self.assertGreater(case['priority'],0)
        data={'id':case['id'],'confirm':True}
        headers={'X-CSRF-Token':'test-csrf'}
        self.assertEqual(self.client.post('/api/platform',json={**data,'action':'hold_public'},headers=headers).status_code,200)
        self.assertFalse(m.app.test_client().get('/api/discovery').json['portfolios'])
        self.assertEqual(m.get('draft')['portfolios'],[portfolio])
        self.assertEqual(self.client.post('/api/platform',json={**data,'action':'resolve'},headers=headers).status_code,409)
        self.assertEqual(self.client.post('/api/platform',json={**data,'action':'restore_public'},headers=headers).status_code,200)
        self.assertEqual(self.client.post('/api/platform',json={**data,'action':'resolve'},headers=headers).status_code,200)
        self.assertEqual(m.app.test_client().get('/api/discovery').json['portfolios'][0]['id'],portfolio['id'])

    def test_owner_tour_publishing_and_current_release(self):
        from io import BytesIO
        from portfolio_hub.web.tour_video import release_cards
        from portfolio_hub.web.tour import captions_text
        m=self.m
        guest=m.app.test_client()
        self.assertEqual(guest.get('/intro/edit').status_code,403)
        self.assertEqual(guest.post('/intro/edit',data={'action':'restore'}).status_code,403)
        creator=self.make_creator_session('tour-creator')
        self.assertEqual(creator.get('/intro/edit').status_code,403)
        self.seed(True)
        self.assertIn(b'Publish tour',self.client.get('/intro/edit').data)
        caps='WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nWelcome to the preview.\n'
        src=(m.ROOT/'static'/'intro'/'nexovia-tour.mp4').read_bytes()
        fields={'revision':'0','blurb':'A new tour','captions':caps,'csrf':'test-csrf','matched':'1'}
        self.assertEqual(self.client.post('/intro/edit',data={**fields,'csrf':'wrong'}).status_code,403)
        self.assertEqual(self.client.post('/intro/edit',data={**fields,'movie':(BytesIO(b'unrecognized'),'movie.mp4')}).status_code,400)
        with self.client.post('/intro/edit',data={**fields,'movie':(BytesIO(src),'movie.mp4')}) as published:
            published.request.input_stream.close()
            self.assertEqual(published.status_code,303)
        self.assertEqual(self.client.post('/intro/edit',data=fields).status_code,409)
        self.assertIn(b'Welcome to the preview.',guest.get('/intro').data)
        self.assertEqual(guest.get('/intro-captions').data.decode(),caps)
        with guest.get('/intro-video',headers={'Range':'bytes=200-231'}) as clip:
            self.assertEqual((clip.status_code,clip.data),(206,src[200:232]))
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-400
        self.assertEqual(self.client.post('/intro/edit',data={**fields,'revision':'1'}).status_code,403)
        self.seed(True)
        self.assertEqual(self.client.post('/intro/edit',data={'revision':'1','csrf':'test-csrf','action':'restore'}).status_code,303)
        self.assertTrue(captions_text(guest.get('/intro-captions').data.decode()))
        from markupsafe import escape
        highlight=escape(release_cards(m.ROOT)[0][1])
        self.assertIn(str(highlight).encode(),guest.get('/intro').data)
        with guest.get('/intro-updates.mp4?theme=dark',headers={'Range':'bytes=0-31'}) as clip:
            self.assertEqual(clip.status_code,206)
            self.assertIn(b'ftyp',clip.data)

    def test_private_birthday_and_background_validation(self):
        m=self.m
        teen=self.make_creator_session('birthday-account')
        form={'csrf':'birthday-account-csrf','action':'birthday','birthday':'2012-02-29'}
        self.assertEqual(teen.post('/age-safety',data={**form,'birthday':'2099-12-01'}).status_code,400)
        self.assertEqual(teen.post('/age-safety',data=form).status_code,303)
        self.assertIn(b'2012-02-29',teen.get('/age-safety').data)
        with m.closing(m.db()) as c:
            self.assertEqual(c.execute('SELECT minor,adult FROM age_profiles WHERE kid=?',('birthday-account',)).fetchone(),(1,0))
            self.assertNotIn(b'2012',c.execute('SELECT encrypted FROM private_birthdays WHERE kid=?',('birthday-account',)).fetchone()[0])
        self.assertEqual(teen.post('/age-safety',data={**form,'action':'clear-birthday'}).status_code,303)
        self.assertNotIn(b'2012-02-29',teen.get('/age-safety').data)
        self.assertEqual(teen.get('/sensitive-posts').status_code,403)
        for bg,expected in [('',True),('/media/image/'+'0'*40+'.jpg',True),('https://example.com/image.jpg',False)]:
            self.assertEqual(m.valid_draft({'portfolios':[{'id':'bg','settings':{'backgroundImage':bg}}]}),expected)
        for name in ('app.py','.env','workspace.js.map','portfolio.sqlite3','Backup%20Codes'):
            self.assertEqual(self.client.get('/assets/'+name).status_code,404)
        overview=self.client.get('/policies')
        for fragment in (b'id="terms"',b'id="content"',b'id="connections"'):self.assertIn(fragment,overview.data)

    def test_removing_base_sections_only_prunes_published_copy(self):
        from copy import deepcopy
        draft=dict(id='example',projects=[dict(id='live',onlinePublic=True),dict(id='done',onlinePublic=True,status='completed')],
                   goals=['draft'],interests=['draft'],upcoming=['draft'],musicTracks=['draft'],
                   modules=dict(music=True),hiddenSections=['goals','interests','upcoming','music','projects'])
        public=deepcopy(draft)
        self.m.sanitize_public([public],{'example'})
        self.assertEqual([p['id'] for p in public['projects']],['done'])
        for key in ('goals','interests','upcoming','musicTracks'):
            self.assertNotIn(key,public)
            self.assertEqual(draft[key],['draft'])
        draft['hiddenSections']=['archive']
        self.m.sanitize_public([draft],{'example'})
        self.assertEqual([p['id'] for p in draft['projects']],['live'])
        self.assertEqual(draft['musicTracks'],['draft'])

    def test_template_guide_and_first_ten_login_shortcut(self):
        import re
        m=self.m
        from portfolio_hub.web.template_guide import GUIDE
        guest=m.app.test_client()
        shortcut=b'New here? Read what you can do'
        sidebar_link=b'<a href="/guide">How to use Nexovia Hub</a>'
        with patch.dict(m.app.config,PRIVATE_PREVIEW=True):
            guide=guest.get('/guide')
            self.assertEqual(guide.status_code,200)
            self.assertEqual(guide.data.count(b'class="practice-card"'),3)
            self.assertEqual(guide.data.count(b'data-action='),9)
            with guest.get('/assets/guide.js') as script:
                self.assertEqual(script.status_code,200)
            self.assertIn(b'href="/guide"',guest.get('/about').data)
            public_page=guest.get('/').data
            self.assertNotIn(shortcut,public_page)
            self.assertNotIn(b'data-examples=',public_page)
            self.assertNotIn(b'/assets/walkthrough.js',public_page)
            with guest.get('/assets/walkthrough.js') as walkthrough:
                self.assertEqual(walkthrough.status_code,200)
            entries=[(name,examples) for _,entries in GUIDE for name,_,examples in entries]
            self.assertTrue(all(len(examples)==3 for _,examples in entries))
            source=(m.ROOT/'static/scripts/creation.js').read_text(encoding='utf-8')
            offered=set(re.findall(r'name:\s*[\x27"]([^\x27"]+)[\x27"]',source.split('    function caseStudyItems')[0]))
            offered.update(re.findall(r'^\s*\["[^"]+", "[^"]+", "[^"]+", "([^"]+)"',source,re.M))
            self.assertEqual({name for name,_ in entries},offered)

            kid='guide-login-fixture'
            member=self.make_creator_session(kid)
            for count,visible in ((1,True),(10,True),(11,False)):
                with m.closing(m.db()) as connection,connection:
                    connection.execute('UPDATE access_keys SET used=? WHERE id=?',(count,kid))
                page=member.get('/').data
                import html, json
                self.assertIn(b'/assets/walkthrough.js',page)
                data=re.search(r'data-examples="([^"]+)"',page.decode()).group(1)
                self.assertEqual(json.loads(html.unescape(data)),
                                 {name:[description,list(examples)] for _,group in GUIDE for name,description,examples in group})
                self.assertEqual(shortcut in page,visible)
                self.assertIn(sidebar_link,page)
            page=guest.get('/').data
            self.assertNotIn(shortcut,page)
            self.assertIn(sidebar_link,page)

    def test_intro_video_and_content_terms_are_public(self):
        example={'id':'showcase-fixture','showcased':True,'banner':{'title':'Community showcase fixture'}}
        with patch.object(self.m,'visible_snapshot',return_value={'portfolios':[example]}):
            intro=self.client.get('/intro')
        self.assertIn(b'Read the tour transcript',intro.data)
        self.assertIn(b'Community showcase fixture',intro.data)
        self.assertIn(b'id="tour-showcase"',intro.data)
        self.assertNotIn(b'tour-video-showcase',intro.data)
        self.assertIn(b'FIRST Tech Challenge',intro.data)
        self.assertIn(b'srclang="en"',intro.data)
        self.assertNotIn(b'Terms of Sale',self.client.get('/content-terms').data)
        with self.client.get('/intro-video',headers={'Range':'bytes=0-31'}) as video:
            self.assertEqual(video.status_code,206)
            self.assertIn(b'ftyp',video.data)
            self.assertEqual(video.mimetype,'video/mp4')

    def test_school_application_stays_in_private_review(self):
        m=self.m
        preview=patch.dict(m.app.config,PRIVATE_PREVIEW=True)
        preview.start()
        self.addCleanup(preview.stop)
        client=m.app.test_client()
        page=client.get('/school-application')
        self.assertEqual(page.status_code,200)
        for text in (b'Review the terms',b'Assignments, submissions and private grades',b'Setup and costs',
                     b'Enrol a student, a class or a named group'):
            self.assertIn(text,page.data)
        self.assertNotIn(b'coordinator@example.test',page.data)
        with client.session_transaction() as state:token=state['csrf']
        response=client.post('/platform-policy',data={'csrf':token,'version':m.POLICY_VERSION})
        self.assertEqual(response.location,'/schools/cookie-preferences')
        response=client.post(response.location,data={'csrf':token,'choice':'decline'})
        self.assertEqual(response.location,'/school-application')
        details={'csrf':token,'email':'coordinator@example.test','school_name':'Example Learning School',
                 'school_site':'https://example.test','role':'School coordinator','represent':'1','note':'Pilot classroom'}
        self.assertEqual(client.post('/school-application',data={**details,'school_site':'https://example.test@evil.test'}).status_code,400)
        self.assertEqual(client.post('/school-application',data=details).location,'/school-application?sent=1')
        with m.closing(m.db()) as c,c:
            row=c.execute("SELECT id,body FROM support_requests WHERE subject='School application' AND body LIKE '%Example Learning School%'").fetchone()
            self.assertIn('coordinator@example.test',row[1])
            c.execute('DELETE FROM support_requests WHERE id=?',(row[0],))
        self.assertNotIn(b'Example Learning School',m.app.test_client().get('/about').data)

    def test_creator_deletion_queues_selected_reason(self):
        m=self.m
        from portfolio_hub.features.account_limits import tables
        kid='delete-notice-creator'
        self.make_creator_session(kid)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            tables(c)
            m.policy_record(c,'owner')
            c.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,'creator@example.test'))
        send=lambda reason:self.client.post('/api/access-keys',headers={'X-CSRF-Token':'test-csrf'},json={'action':'delete','id':kid,'reason':reason})
        self.assertEqual(send('invalid').status_code,400)
        self.assertEqual(send('requested').status_code,200)
        with m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT id FROM access_keys WHERE id=?',(kid,)).fetchone())
            self.assertEqual(c.execute('SELECT address,reason FROM deletion_email_queue WHERE account=?',(kid,)).fetchone(),('creator@example.test','requested'))

    def test_committed_deletion_notices_retry_only_to_verified_addresses(self):
        import sqlite3
        from pathlib import Path
        from contextlib import closing
        from unittest.mock import Mock
        from portfolio_hub.features import deletion_notices as notices
        with tempfile.TemporaryDirectory() as folder:
            db=lambda:sqlite3.connect(Path(folder)/'notice.sqlite')
            log=lambda c,k,e:c.execute('INSERT INTO events VALUES (?,?)',(k,e))
            with closing(db()) as c,c:
                c.execute('CREATE TABLE events(account TEXT,event TEXT)')
                c.execute('CREATE TABLE account_email(kid TEXT,address TEXT,proposed TEXT)')
                c.execute("INSERT INTO account_email VALUES ('one','verified@example.test','pending@example.test')")
                c.execute("INSERT INTO account_email VALUES ('two',NULL,'unconfirmed@example.test')")
            with closing(db()) as c:
                with self.assertRaises(RuntimeError),c:
                    c.execute('BEGIN')
                    notices.enqueue_creator(c,'one','sales',log)
                    raise RuntimeError('Deletion rolled back')
            with closing(db()) as c,c:
                notices.enqueue_creator(c,'one','sales',log)
                notices.enqueue_creator(c,'two','administrative',log)
                before=c.execute('SELECT due FROM deletion_email_queue').fetchone()[0]
                self.assertEqual(c.execute('SELECT count(*) FROM deletion_email_queue').fetchone()[0],1)
            mail=Mock(side_effect=[OSError('provider offline'),None])
            notices.deliver_due(db,mail,log,before+1)
            notices.deliver_due(db,mail,log,before+2)
            self.assertEqual(mail.call_count,1)
            notices.deliver_due(db,mail,log,before+302)
            notices.deliver_due(db,mail,log,before+303)
            self.assertEqual(mail.call_count,2)
            self.assertEqual(mail.call_args_list[0],mail.call_args_list[1])
            self.assertEqual(mail.call_args.args[0],'verified@example.test')
            self.assertIn('confirmed scam or harmful activity',mail.call_args.args[2])
            with closing(db()) as c,c:
                self.assertEqual(c.execute('SELECT COUNT(*) FROM deletion_email_queue').fetchone()[0],0)
                notices.enqueue(c,'three','other@example.test','recovery',log)
                notices.enqueue(c,'four','expired@example.test','privacy',log)
                c.execute("UPDATE deletion_email_queue SET created=0 WHERE account='four'")
            notices.deliver_due(db,mail2:=Mock(),log,time.time()+1)
            mail2.assert_called_once()
            self.assertIn('security recovery period expired',mail2.call_args.args[2])
            self.assertNotIn('violation',mail2.call_args.args[2])

    def test_browsing_portfolio_review_publishes_only_the_submitted_text(self):
        m=self.m
        self.seed(True)
        kid='reader_portfolio_fixture'
        sid=secrets.token_urlsafe(32)
        buyer=m.app.test_client()
        visitor=m.app.test_client()
        with m.app.app_context(),m.closing(m.db()) as c,c:
            m.readers.tables(c)
            c.execute("INSERT INTO reader_accounts VALUES (?,?,?,'public',?,?)",
                      (kid,'portfolio-preview@example.test','unused',time.time(),m.POLICY_VERSION))
            c.execute('INSERT INTO reader_sessions VALUES (?,?,?)',
                      (m.readers.digest('reader-session',sid),kid,time.time()+900))
        def clean_fixture():
            with m.closing(m.db()) as c,c:
                c.execute('DELETE FROM state WHERE name=?',('reader_portfolio:'+kid,))
                c.execute('DELETE FROM reader_sessions WHERE kid=?',(kid,))
                c.execute('DELETE FROM reader_accounts WHERE id=?',(kid,))
        self.addCleanup(clean_fixture)
        with buyer.session_transaction() as state:
            state.update(reader_session=sid,csrf='buyer-csrf')

        review='/management/browsing-portfolios'
        editor='/browsing-portfolio'
        def submit(action,revision='',body='Reviewed work'):
            return buyer.post(editor,data=dict(csrf='buyer-csrf',action=action,title='Reader workspace',revision=revision,body=body))
        self.assertEqual(visitor.get(review).status_code,403)
        self.assertEqual(buyer.get(review).status_code,403)
        self.assertEqual(buyer.post(editor,data={'action':'save'}).status_code,403)
        self.assertEqual(submit('request').status_code,303)
        entry=m.get('reader_portfolio:'+kid)
        pid=entry['pid']
        shared='/api/shared-portfolio?portfolio='+pid
        self.assertEqual(visitor.get(shared).status_code,404)
        self.assertEqual(submit('save').status_code,409)
        self.assertEqual(submit('save',entry['revision'],'New private edit').status_code,303)
        self.assertEqual(buyer.post('/api/media',data={'csrf':'buyer-csrf'}).status_code,403)
        self.assertEqual(self.client.post(review,data=dict(csrf='test-csrf',action='approve',pid=pid,review='stale')).status_code,409)
        self.assertEqual(self.client.post(review,data=dict(csrf='test-csrf',action='approve',pid=pid,review=entry['review'])).status_code,303)
        approved=visitor.get(shared)
        self.assertIn(b'Reviewed work',approved.data)
        self.assertNotIn(b'New private edit',approved.data)
        self.assertIn(pid,{p['id'] for p in visitor.get('/api/discovery').json['portfolios']})
        self.assertEqual(submit('withdraw').status_code,303)
        self.assertEqual(visitor.get(shared).status_code,404)

    def test_browsing_profile_lifecycle_and_credential_rotation(self):
        import re
        from portfolio_hub.features.owner_guard import digest
        m=self.m
        self.seed(True)
        kid='reader_profile_lifecycle'
        address='reader-lifecycle@example.test'
        sid=secrets.token_urlsafe(32)
        buyer=m.app.test_client()
        visitor=m.app.test_client()
        with m.app.app_context(),m.closing(m.db()) as c,c:
            m.access_tables(c); m.readers.tables(c)
            c.execute("INSERT INTO reader_accounts VALUES (?,?,?,'public',?,?)",
                      (kid,address,generate_password_hash('initial-password'),time.time(),m.POLICY_VERSION))
            c.execute('INSERT INTO reader_sessions VALUES (?,?,?)',(digest('reader-session',sid),kid,time.time()+900))
        with buyer.session_transaction() as state:state.update(reader_session=sid,csrf='buyer-csrf')
        def save(name,**extra):
            return buyer.post('/public-account',data=dict(action='profile',csrf='buyer-csrf',name=name,**extra))
        self.assertEqual(save('Lemon sketch').status_code,303)
        search=lambda:visitor.get('/api/people-search?q=Lemon').json['items']
        self.assertEqual(search(),[])
        self.assertEqual(save('Lemon artist',searchable='1').status_code,303)
        self.assertEqual(save('Lemon prints',searchable='1').status_code,303)
        self.assertEqual(save('Lemon studio',searchable='1').status_code,429)
        self.assertEqual(save('Lemon prints',avatar='photo').status_code,400)
        public=visitor.get('/api/public-person?token='+search()[0]['token'])
        self.assertEqual(public.json['name'],'Lemon prints')
        self.assertNotIn(address,public.get_data(as_text=True))
        route='/management/browsing-accounts'
        def manage(action,**fields):
            return self.client.post(route,data={'csrf':'test-csrf','kid':kid,'action':action,**fields})
        self.assertEqual(buyer.get(route).status_code,403)
        with self.client.session_transaction() as state:state['mfa_at']=time.time()-360
        self.assertEqual(manage('ban').status_code,403)
        self.seed(True)
        for action in ('ban','revoke'):
            self.assertEqual(manage(action).status_code,303)
            self.assertEqual(search(),[])
            self.assertNotIn(b'My profile</h2>',buyer.get('/public-account').data)
            self.assertEqual(manage('restore').status_code,303)
            self.assertEqual(len(search()),1)
        self.assertEqual(manage('reset-name').status_code,303)
        self.assertEqual(search(),[])
        first=manage('rotate')
        self.assertEqual(first.status_code,200)
        code=re.search(r'<code[^>]*>([\w-]{43})</code>',first.get_data(as_text=True)).group(1)
        buyer.get('/public-account')
        with buyer.session_transaction() as state:token=state['csrf']
        retry=lambda:buyer.post('/public-account',data=dict(action='rotate',csrf=token,code=code,password='replacement-password'))
        self.assertEqual(retry().status_code,303)
        buyer.get('/public-account')
        with buyer.session_transaction() as state:token=state['csrf']
        self.assertEqual(retry().status_code,400)
        self.assertEqual(manage('delete',confirm=kid,reason='scam').status_code,303)
        with m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT id FROM reader_accounts WHERE id=?',(kid,)).fetchone())
            self.assertEqual(c.execute('SELECT address,reason FROM deletion_email_queue WHERE account=?',(kid,)).fetchone(),(address,'scam'))

    def test_profession_badges_require_independent_review(self):
        m=self.m
        kid='profession-review-example'
        creator=self.make_creator_session(kid)
        self.seed(True)
        manage='/management/professions'
        select=lambda action,**fields:creator.post('/professions',data=dict(csrf=kid+'-csrf',action=action,profession='researcher',**fields))
        self.assertEqual(creator.get('/professions').status_code,200)
        import io,zipfile
        self.assertEqual(select('add').status_code,400)
        self.assertEqual(select('add',share='1').status_code,303)
        doc=io.BytesIO()
        with zipfile.ZipFile(doc,'w') as archive:
            archive.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:t>My public methods and papers</w:t></w:document>')
        doc.seek(0)
        self.assertEqual(select('request',document=(io.BytesIO(b'invalid'),'bad.docx')).status_code,400)
        self.assertEqual(select('request',method='certificate',evidence='I have a diploma').status_code,400)
        self.assertEqual(select('request',method='certificate',document=(doc,'reference.docx')).status_code,303)
        self.assertEqual(select('remove').status_code,409)
        self.assertEqual(select('request',evidence='Another reference').status_code,429)
        self.assertEqual(select('hide').status_code,303)
        self.assertEqual(creator.get('/api/personal-profile').json['professions'],[])
        self.assertEqual(select('share',share='1').status_code,303)
        self.assertEqual(creator.get(manage).status_code,403)
        self.assertIn(b'My public methods and papers',self.client.get(manage).data)
        with m.closing(m.db()) as c:
            stamp=c.execute('SELECT updated FROM professional_profiles WHERE kid=?',(kid,)).fetchone()[0]
        form=dict(csrf='test-csrf',kid=kid,profession='researcher',version=str(stamp),decision='approve')
        self.assertEqual(self.client.post(manage,data=form).status_code,303)
        self.assertEqual(self.client.post(manage,data=form).status_code,409)
        badge=creator.get('/api/personal-profile').json['professions'][0]
        self.assertTrue(badge['verified'])
        self.assertTrue(badge['certified'])
        self.assertEqual(badge['name'],'Researcher')
        self.assertRegex(badge['reviewed'],r'^\d{4}-\d{2}-\d{2}$')
        self.assertEqual(select('remove').status_code,409)
        self.assertIn(b'approve',self.client.get(manage+'?state=history').data)
        with m.closing(m.db()) as c:
            self.assertEqual(c.execute('SELECT evidence FROM professional_profiles WHERE kid=?',(kid,)).fetchone()[0],'')
        self.assertEqual(select('hide').status_code,303)
        self.assertEqual(creator.get('/api/personal-profile').json['professions'],[])

    def test_layout_formatting_and_module_pair_privacy(self):
        from copy import deepcopy
        from portfolio_hub.features import public_language
        box=dict(id='a',kind='text',x=0,y=0,w=480,h=128,overlay=False,flipX=True,flipY=True,
                 text='violetstone',size=16,color='',align='center',valign='end',marks=[[1,4,7]],clearBox=True)
        pair=dict(id='b',kind='import',ref='custom_hidden',secondRef='custom_open',shape='g2',
                  x=0,y=150,w=900,h=300,overlay=False)
        blank=dict(pair,id='c',ref='',y=470)
        del blank['secondRef']
        board=dict(height=900,boxes=[box,pair,blank])
        p=dict(id='example',sectionLayout=dict(enabled=True,snap=True,sections=dict(about=board)),
               customSections=[dict(id='custom_hidden',title='Private',private=True,items=[]),
                               dict(id='custom_open',title='Public',private=False,items=[])])
        self.assertTrue(self.m.valid_draft({'portfolios':[p]}))
        hits,_=public_language.inspect(None,p,('violetstone',))
        self.assertIn('violetstone',hits)
        for obj,key,bad in [(box,'flipX',1),(box,'marks',[[0,99,1]]),(box,'marks',[[0,2,8]]),
                            (box,'marks',[[0,4,1],[2,5,4]]),(box,'marks',[[0,1,'html']]),
                            (pair,'secondRef','custom_hidden'),(pair,'secondRef','about'),(box,'clearBox','yes')]:
            old=obj[key]
            obj[key]=bad
            self.assertFalse(self.m.valid_draft({'portfolios':[p]}),key)
            obj[key]=old
        for reverse in [False, True]:
            if reverse:
                pair['ref'],pair['secondRef']=pair['secondRef'],pair['ref']
            published=deepcopy(p)
            self.m.sanitize_public([published],{'example'})
            boxes=published['sectionLayout']['sections']['about']['boxes']
            self.assertEqual(len(boxes),2)
            self.assertEqual(boxes[1]['ref'],'custom_open')
            self.assertNotIn('secondRef',boxes[1])
            self.assertEqual(boxes[0],box)

    def test_experimental_layout_bounds_groups_and_publication(self):
        from copy import deepcopy
        box = dict(id='body', kind='text', text='Public note', size=16, color='#ffffff',
                   align='left', valign='end', x=0, y=0, w=480, h=192, overlay=False)
        title = dict(box, id='heading', kind='title', parent='body', w=200, h=64)
        box['backgroundImage']='/media/image/'+'a'*40+'.webp'
        board = dict(height=480, boxes=[box, title])
        ref = dict(id='original', kind='project', ref='unpublished', x=0, y=200, w=480, h=96, overlay=False)
        p = dict(id='example', customSections=[dict(id='custom_private', title='Notes', private=True, items=[])],
                 sectionLayout=dict(enabled=True, snap=True, sections=dict(about=board, todos=board,
                     custom_private=board, projects=dict(height=480, boxes=[ref]))))
        self.assertTrue(self.m.valid_draft({'portfolios':[p]}))
        for field, value in [('color','url(example)'), ('w',961), ('y',480), ('overlay',True), ('size',100), ('backgroundImage','https://example.test/image.png'), ('backgroundImage','/media/pdf/'+'a'*40+'.pdf')]:
            copy = deepcopy(p)
            copy['sectionLayout']['sections']['about']['boxes'][0][field] = value
            self.assertFalse(self.m.valid_draft({'portfolios':[copy]}))
        published = deepcopy(p)
        self.m.sanitize_public([published], {'example'})
        public_boards = published['sectionLayout']['sections']
        self.assertEqual(set(public_boards), {'about','projects'})
        self.assertEqual(public_boards['projects']['boxes'], [])
        self.assertEqual(public_boards['about'], board)
        refs=set()
        self.m.media_refs(published,refs)
        self.assertIn('a'*40+'.webp',refs)
        p['sectionLayout']['enabled'] = False
        self.m.sanitize_public([p], {'example'})
        self.assertNotIn('sectionLayout',p)

    def test_photo_canvas_draft_and_public_visibility(self):
        from copy import deepcopy
        source = '/media/image/' + 'a'*40 + '.jpg'
        gallery = {'layout':'custom','width':1200,'height':800,'photos':[
            {'src':source,'alt':'A portrait','x':20,'y':25,'w':60,'h':75}
        ]}
        photo = dict(id='custom_gallery',title='Portraits',private=True,items=[],photoGallery=gallery)
        text = dict(id='custom_text',title='Notes',private=False,items=[
            {'title':'Detail','text':'Example','url':'','shape':'soft'}])
        portfolio = dict(id='photo-portfolio',template='photography',customSections=[photo,text],
                         sectionOrder=['custom_gallery','custom_text'])
        self.assertTrue(self.m.valid_draft({'portfolios':[portfolio]}))
        for field,value in (('src','https://example.test/portrait.jpg'),('x',50),('w',True)):
            candidate = deepcopy(portfolio)
            candidate['customSections'][0]['photoGallery']['photos'][0][field] = value
            self.assertFalse(self.m.valid_draft({'portfolios':[candidate]}))
        for value in (None, 'triangle', []):
            malformed = deepcopy(portfolio)
            malformed['customSections'][1]['items'][0]['shape'] = value
            self.assertFalse(self.m.valid_draft({'portfolios':[malformed]}))
        private = deepcopy(portfolio)
        self.m.sanitize_public([private],['photo-portfolio'])
        self.assertEqual(private['customSections'],[text])
        self.assertNotIn('custom_gallery',private['sectionOrder'])
        photo['private'] = False
        public = deepcopy(portfolio)
        self.m.sanitize_public([public],['photo-portfolio'])
        refs = set()
        self.m.media_refs(public,refs)
        self.assertIn('a'*40+'.jpg',refs)
        self.assertEqual(public['customSections'][0]['photoGallery'],gallery)

    def test_professional_revision_types_and_limits(self):
        from portfolio_hub.features.spreadsheets import valid_revision_module
        dataset=dict(revisionKind='dataset',items=[],versions=[dict(label='Baseline',note='First survey',book=dict(sheets=[dict(name='Survey',rows=[['10']])]))])
        drawing=dict(revisionKind='drawing',items=[],versions=[dict(label='Elevation',note='',image='/media/image/'+'a'*40+'.png')])
        self.assertTrue(valid_revision_module(dataset,'researcher'))
        self.assertTrue(valid_revision_module(drawing,'architect'))
        self.assertFalse(valid_revision_module(drawing,'researcher'))
        self.assertFalse(valid_revision_module(dict(dataset,versions=dataset['versions']*6),'researcher'))
        self.assertFalse(valid_revision_module(dict(drawing,versions=[dict(drawing['versions'][0],image='https://example.com/image.png')]),'architect'))

    def test_dormancy_requires_both_reminders_and_a_still_inactive_account(self):
        from portfolio_hub.features import dormancy
        from portfolio_hub.features.account_limits import tables
        m=self.m
        kid='creator-dormancy-regression'
        self.make_creator_session(kid)
        now=time.time()
        activity=now-4*365*dormancy.DAY
        with m.closing(m.db()) as c,c:
            m.incident_tables(c)
            m.deletion_tables(c)
            tables(c)
            c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
            c.execute('UPDATE access_keys SET last_login=? WHERE id=?',(activity,kid))
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',(kid,kid,'fixture'))
            c.execute('INSERT INTO account_email(kid,address) VALUES (?,?)',(kid,'dormancy@example.test'))
        send=lambda *_args,**_options:None
        can_expire=lambda _c,target:target==kid
        def due(at):
            with m.closing(m.db()) as c:
                return dormancy.due(c,at,can_expire)
        dormancy.reminders(m.db,send,can_expire,clock=lambda:now)
        second=now+23*dormancy.DAY
        self.assertEqual(due(second),[])
        dormancy.reminders(m.db,send,can_expire,clock=lambda:second)
        expiry=second+7*dormancy.DAY
        self.assertEqual(due(expiry-1),[])
        self.assertEqual(due(expiry),[kid])
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE access_keys SET last_login=? WHERE id=?',(expiry-1,kid))
        self.assertEqual(due(expiry),[])

    def test_public_security_and_retention_are_discoverable_during_preview(self):
        m=self.m
        with patch.dict(m.app.config,{'PRIVATE_PREVIEW':True}):
            for path in ('/security','/data-retention'):
                response=self.client.get(path)
                self.assertEqual(response.status_code,200)
                self.assertNotIn('noindex',response.headers.get('X-Robots-Tag',''))
                self.assertIn(path.encode(),self.client.get('/sitemap.xml').data)
                self.assertIn(f'Allow: {path}$'.encode(),self.client.get('/robots.txt').data)

    def test_traffic_restart_hold_requires_owner_resume(self):
        from portfolio_hub.web.monitor import Monitor
        with tempfile.TemporaryDirectory() as folder:
            original=Monitor(folder)
            original.pause_limit=40
            for second in range(0,34,2):
                original.measure_severity(second,2,200,100)
            restarted=Monitor(folder)
            self.assertEqual(restarted.public_pause_reason(),'restart_review')
            restarted.update_admission(400,2,0)
            self.assertTrue(restarted.locked)
            restarted.resume()
            self.assertFalse(Monitor(folder).locked)

    def test_twitch_dashboard_reads_only_linked_channel_and_caches(self):
        from portfolio_hub.features.identity_connections import link_tables
        route='/external/twitch/analytics'
        client=self.make_creator_session('stream-owner')
        other=self.make_creator_session('stream-other')
        self.assertEqual(self.m.app.test_client().get(route).status_code,403)
        with self.m.closing(self.m.db()) as c,c:
            link_tables(c)
            c.execute("INSERT INTO external_identities VALUES (?,'twitch',?,?,?)",
                      ('stream-owner','98765','linkedchannel',time.time()))
        video=dict(id='123',user_id='98765',viewable='public',type='archive',title='Studio session',
                   created_at='2026-12-01T10:00:00Z',duration='1h',view_count=150)
        payloads=[{'access_token':'app-token','expires_in':3600},
                  {'data':[dict(user_id='98765',title='Live studio',game_name='Art',viewer_count=12)]},
                  {'data':[video,{**video,'user_id':'42','title':'Other channel'}]}]
        with patch.dict(os.environ,{'TWITCH_CLIENT_ID':'client','TWITCH_CLIENT_SECRET':'secret'}),patch(
                'portfolio_hub.features.twitch_analytics.provider_json',side_effect=payloads) as provider:
            self.assertEqual(client.get('/api/my-connected-platforms').json['items'],[
                {'provider':'Twitch','label':'linkedchannel','url':'https://www.twitch.tv/linkedchannel'}])
            provider.assert_not_called()
            self.assertEqual(other.get(route+'?user_id=98765').status_code,409)
            page=client.get(route+'?user_id=42')
            self.assertEqual(page.status_code,200)
            for label in (b'12 viewers',b'150 replay views',b'Studio session'):self.assertIn(label,page.data)
            self.assertNotIn(b'Other channel',page.data)
            self.assertIn('user_id=98765',provider.call_args_list[1].args[0])
            self.assertEqual(client.get(route).status_code,200)
            self.assertEqual(provider.call_count,3)
            client.post('/api/external-identity/twitch',headers={'X-CSRF-Token':'stream-owner-csrf'},json={'action':'disconnect'})
            self.assertEqual(client.get(route).status_code,409)

    def test_linkedin_profile_import(self):
        from urllib.parse import parse_qs,urlsplit
        from portfolio_hub.features import identity_connections as providers
        client=self.make_creator_session('linkedin-profile-fixture')
        other=self.make_creator_session('linkedin-profile-other')
        route='/api/external-identity/linkedin'
        headers={'X-CSRF-Token':'linkedin-profile-fixture-csrf'}
        self.assertFalse(client.get(route).json['configured'])
        photo='https://media.licdn.com/dms/image/example?e=123&v=1'
        with patch.dict(os.environ,{'LINKEDIN_CLIENT_ID':'test-id','LINKEDIN_CLIENT_SECRET':'test-secret'}):
            start=client.post(route,json={'action':'connect','accepted':True},headers=headers)
            args=parse_qs(urlsplit(start.json['url']).query)
            self.assertEqual(args['scope'],['openid profile'])
            with patch.object(providers,'provider_json',side_effect=[
                {'access_token':'test-token'},{'sub':'test-member','name':'Example Member','picture':photo}]):
                result=client.post('/external/linkedin/finish',data={'state':args['state'][0],'code':'test-code'})
                self.assertIn(b'Import from LinkedIn',result.data)
            self.assertEqual(client.get(route).json['profile'],{'display':'Example Member','avatar':photo})
            self.assertIsNone(other.get(route).json['profile'])
            self.assertNotIn(photo.encode(),client.get('/api/my-connected-platforms').data)
            self.assertEqual(client.post(route,json={'action':'disconnect'},headers=headers).status_code,200)
            self.assertIsNone(client.get(route).json['profile'])
            with self.m.closing(self.m.db()) as c:
                self.assertIsNone(c.execute('SELECT url FROM linkedin_link_pictures WHERE kid=?',('linkedin-profile-fixture',)).fetchone())
        self.assertEqual(providers.linkedin_picture({'picture':'https://media.licdn.com.example.com/a'}),'')
        offers=self.client.get('/api/integration-policies').json['items']
        self.assertTrue(all(item['offers'] for item in offers))

    def test_external_provider_configuration_and_identity(self):
        from urllib.parse import parse_qs,urlsplit
        from portfolio_hub.features import identity_connections as providers
        client=self.make_creator_session('external-links-test')
        headers={'X-CSRF-Token':'external-links-test-csrf'}
        callbacks={'twitch':{'client_id':'fixture-app','user_id':'42','login':'example','scopes':[]},
                   'linkedin':{'sub':'identity-1','name':'Example Member'},
                   'discord':{'id':'1234','username':'example'}}
        for provider,user in callbacks.items():
            with self.subTest(provider=provider):
                route='/api/external-identity/'+provider
                self.assertFalse(client.get(route).json['configured'])
                self.assertEqual(client.post(route,headers=headers,json={'action':'connect','accepted':True}).status_code,503)
                prefix=provider.upper()+'_CLIENT_'
                with patch.dict(os.environ,{prefix+'ID':'fixture-app',prefix+'SECRET':'fixture-secret'}):
                    start=client.post(route,headers=headers,json={'action':'connect','accepted':True})
                    state=parse_qs(urlsplit(start.json['url']).query)['state'][0]
                    complete='/external/'+provider+'/finish'
                    self.assertEqual(client.post(complete,data={'state':'invalid','code':'fixture-code'}).status_code,403)
                    with patch.object(providers,'provider_json',side_effect=[{'access_token':'fixture-token'},user]):
                        good=client.post(complete,data={'state':state,'code':'fixture-code'})
                        self.assertEqual(good.status_code,200)
                    self.assertTrue(client.get(route).json['connected'])
                    self.assertEqual(len(client.get('/api/my-connected-platforms').json['items']),1)
                    self.assertEqual(client.post(complete,data={'state':state,'code':'fixture-code'}).status_code,403)
                    self.assertEqual(client.post(route,headers=headers,json={'action':'disconnect'}).status_code,200)
                    self.assertFalse(client.get(route).json['connected'])
        self.assertEqual(client.get('/api/external-identity/spotify').status_code,404)

    def test_legacy_domain_moves_bookmarks_and_keeps_writes_on_their_origin(self):
        from portfolio_hub.web import origin
        old='https://old.nexovia.example'
        new='https://nexovia.example'
        with patch.object(origin,'LEGACY_HOST','old.nexovia.example'):
            for method,path in [('get','/?portfolio=art&project=sketch'),('head','/about'),('get','/owner-login'),('get','/schools/login')]:
                response=getattr(self.client,method)(path,base_url=old)
                self.assertEqual((response.status_code,response.location),(308,new+path))
                self.assertNotIn('Set-Cookie',response.headers)
            callback=self.client.get('/github/callback?code=example&state=fixture',base_url=old)
            self.assertEqual((callback.status_code,callback.location),(302,new+'/github/callback?moved=1'))
            self.assertIn(b'previous address',self.client.get(callback.location).data)
            old_form=self.client.post('/access-login',base_url=old)
            self.assertEqual(old_form.status_code,409)
            self.assertNotIn('Location',old_form.headers)
            for endpoint in ('/security/provider-incident',):
                self.assertEqual(self.client.post(endpoint,base_url=old).status_code,self.client.post(endpoint,base_url=new).status_code)
            self.assertIn(b'Nexovia Hub open-source project',self.client.get('/',base_url=new).data)
            self.assertNotIn(b'nexovia.example',self.client.get('/owner-login',base_url=new).data)

    def test_github_identity_connection(self):
        from io import BytesIO
        from urllib.parse import parse_qs,urlsplit
        from portfolio_hub.features import github_connection
        client=self.make_creator_session('github-tester')
        route='/api/github-connection'
        headers={'X-CSRF-Token':'github-tester-csrf'}
        self.assertEqual(self.client.get(route).status_code,403)
        with patch.dict(os.environ,{'GITHUB_CLIENT_ID':'test-client','GITHUB_CLIENT_SECRET':'test-secret'}):
            self.assertEqual(client.post(route,headers=headers,json={'action':'connect','accepted':False}).status_code,400)
            start=client.post(route,headers=headers,json={'action':'connect','accepted':True})
            authorization=parse_qs(urlsplit(start.json['url']).query)
            state=authorization['state'][0]
            callback='https://nexovia.example/github/callback'
            self.assertEqual(authorization['redirect_uri'],[callback])
            self.assertEqual(self.client.get('/github/callback?state=test&code=test').status_code,200)
            self.assertEqual(client.post('/github/finish',data={'state':'invalid-☀','code':'test'}).status_code,403)
            with patch.object(github_connection,'urlopen',side_effect=[
                BytesIO(b'{"access_token":"placeholder","scope":""}'),BytesIO(b'{"id":123,"login":"example"}')]) as github:
                self.assertEqual(client.post('/github/finish',data={'state':state,'code':'test'}).status_code,200)
                self.assertEqual(parse_qs(github.call_args_list[0].args[0].data.decode())['redirect_uri'],[callback])
            self.assertEqual(client.get(route).json['login'],'example')
            self.assertEqual(client.post('/github/finish',data={'state':state,'code':'test'}).status_code,403)
            client.post(route,headers=headers,json={'action':'disconnect'})
            self.assertFalse(client.get(route).json['accepted'])

    def test_creator_engagement_window_and_insights(self):
        m=self.m
        author=self.make_creator_session('analytics-author')
        reader=self.make_creator_session('analytics-reader')
        pid='analytics-test'
        for name in ('draft','public'):
            self.addCleanup(m.put,name,m.get(name) or {})
            m.put(name,dict(portfolios=[dict(id=pid,kind='individual',banner=dict(title='Camera work'))]))
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(pid,'public',''))
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,'analytics-author'))
            c.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',('analytics-author',m.VERIFIED_CREATOR))
        def post(client,who,action):
            return client.post('/api/engagement',json=dict(portfolio=pid,action=action),headers={'X-CSRF-Token':'analytics-'+who+'-csrf'})
        self.assertEqual(post(author,'author','like').status_code,403)
        result=post(reader,'reader','like').json
        self.assertEqual((result['likes'],result['views']),(1,1))
        self.assertEqual(post(reader,'reader','view').json['views'],1)
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE engagement_views SET day=day-1 WHERE portfolio=?',(pid,))
        self.assertEqual(post(reader,'reader','view').json['views'],1)
        with m.closing(m.db()) as c,c:
            c.execute('UPDATE view_clock SET at=at-86400 WHERE portfolio=?',(pid,))
        self.assertEqual(post(reader,'reader','view').json['views'],2)
        self.assertEqual(reader.get('/creator-insights').status_code,403)
        self.assertIn(b'2 views',author.get('/creator-insights').data)
        self.assertEqual(author.get('/creator-insights?portfolio=unowned').status_code,404)

    def test_poll_vote_changes_after_first_hour_without_incrementing_count(self):
        m=self.m
        voter=self.make_creator_session('poll-update-voter')
        self.seed(True)
        pid='vote-window'
        pf=dict(id=pid,kind='individual',hiddenSections=[])
        for name in ('draft','public'):
            self.addCleanup(m.put,name,m.get(name) or {})
            m.put(name,dict(portfolios=[pf]))
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.visibility_tables(c)
            c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(pid,'public',''))
        payload=dict(pid=pid,action='configure',enabled=True,polls=[dict(poll='Choose',options=['One','Two'],results=True)])
        self.assertEqual(self.client.post('/api/community',json=payload,headers={'X-CSRF-Token':'test-csrf'}).status_code,200)
        route='/api/community?pid='+pid
        poll=voter.get(route).json['polls'][0]
        self.assertGreater(poll['change_after'],time.time()+3500)
        def vote(choice):
            return voter.post('/api/community',json=dict(pid=pid,action='vote',poll_id=poll['poll_id'],choice=choice),headers={'X-CSRF-Token':'poll-update-voter-csrf'})
        self.assertEqual(vote(0).status_code,200)
        self.assertEqual(vote(1).status_code,409)
        with m.closing(m.db()) as c,c:
            cfg=m.json.loads(c.execute('SELECT data FROM community_config WHERE pid=?',(pid,)).fetchone()[0])
            cfg['polls'][0]['published_at']-=3601
            c.execute('UPDATE community_config SET data=? WHERE pid=?',(m.json.dumps(cfg),pid))
        self.assertEqual(vote(1).status_code,200)
        result=voter.get(route).json['polls'][0]
        self.assertEqual((result['choice'],result['counts']),(1,{'1':1}))

    def test_showcase_expires_without_unpublishing_work(self):
        from datetime import datetime, timezone
        from portfolio_hub.features.publication_review import showcase_expiry, showcase_status

        approved=datetime(2026,1,31,12,tzinfo=timezone.utc).timestamp()
        limit=datetime(2026,4,30,12,tzinfo=timezone.utc)
        self.assertEqual(showcase_expiry(approved),limit)
        self.assertEqual(showcase_status('featured',approved,limit.timestamp()-1),'featured')
        self.assertEqual(showcase_status('featured',approved,limit.timestamp()),'expired')

        m=self.m
        kid='showcase-expiry-creator'
        member=self.make_creator_session(kid)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.visibility_tables(c)
            m.review_tables(c)
            for pid,age_days in (('expired-placement',100),('active-placement',20)):
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,kid))
                c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(pid,'public',''))
                c.execute('INSERT INTO showcase VALUES (?,?,?)',(pid,'featured',time.time()-age_days*86400))
        self.addCleanup(m.put,'public',m.get('public') or {})
        m.put('public',{'portfolios':[dict(id=pid,banner=dict(title=pid)) for pid in ('expired-placement','active-placement')]})
        snapshot={p['id']:p['showcased'] for p in m.app.test_client().get('/api/discovery').json['portfolios']}
        self.assertEqual(snapshot,{'expired-placement':False,'active-placement':True})
        page=member.get('/showcase').data
        self.assertIn(b'Expired',page)
        self.assertIn(b'Featured until',page)
        self.assertEqual(self.client.post('/showcase',data=dict(pid='active-placement',action='featured',csrf='test-csrf')).status_code,409)
        self.assertEqual(member.post('/showcase',data=dict(pid='expired-placement',action='request',csrf=kid+'-csrf')).status_code,303)
        self.assertEqual(self.client.post('/showcase',data=dict(pid='expired-placement',action='featured',csrf='test-csrf')).status_code,303)
        self.assertNotIn(b'Expired',member.get('/showcase').data)

    def test_publisher_features_only_opted_in_public_portfolios(self):
        m=self.m
        writer=self.make_creator_session('publisher-test-writer')
        publisher=self.make_creator_session('publisher-test-house')
        works=[dict(id='novel-test',template='writer',banner=dict(title='Novel sample')),dict(id='imprint-test',template='publisher',banner=dict(title='Press'))]
        for name in ('draft','public'):
            self.addCleanup(m.put,name,m.get(name) or {})
            m.put(name,dict(portfolios=works))
        with m.closing(m.db()) as c,c:
            m.visibility_tables(c)
            for work,kid in zip(works,('publisher-test-writer','publisher-test-house')):
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(work['id'],kid))
                c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(work['id'],'public',''))
        index='/publishing-network?portfolio=imprint-test'
        opt='/publishing-network?portfolio=novel-test'
        anonymous=m.app.test_client()
        self.assertNotIn(b'Novel sample',anonymous.get(index).data)
        feature=dict(action='feature',target='novel-test',csrf='publisher-test-house-csrf')
        self.assertEqual(publisher.post(index,data=feature).status_code,404)
        self.assertEqual(writer.post(opt,data=dict(action='opt_in',csrf='publisher-test-writer-csrf')).status_code,303)
        self.assertIn(b'Novel sample',publisher.get(index).data)
        self.assertEqual(publisher.post(index,data=feature).status_code,303)
        self.assertIn(b'Novel sample',anonymous.get(index).data)
        self.assertEqual(writer.post(opt,data=dict(action='opt_out',csrf='publisher-test-writer-csrf')).status_code,303)
        self.assertNotIn(b'Novel sample',anonymous.get(index).data)

    def test_owner_login_emails_once_and_can_lock_public_access(self):
        m=self.m
        self.addCleanup(m.reset_store,{'phase':'normal','deadline':0})
        self.seed(False)
        code='e'*20
        again='f'*20
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            c.execute("UPDATE mfa_accounts SET secret=?,recovery=? WHERE kid='owner'",(m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),m.json.dumps([m.mfa_recovery_hash('owner',v) for v in (code,again)])))
        with patch.object(m,'email_alert') as email:
            self.assertEqual(self.client.post('/two-factor',data={'csrf':'test-csrf','code':code}).status_code,302)
            self.assertEqual(self.client.post('/two-factor',data={'csrf':'test-csrf','code':again}).status_code,302)
            self.assertEqual([x.args[0] for x in email.call_args_list],['owner_new_device','recovery'])
        header={'X-CSRF-Token':'test-csrf'}
        self.assertEqual(self.client.post('/api/server-maintenance',json={'action':'security_lock'},headers=header).status_code,200)
        self.assertEqual(m.app.test_client().get('/').status_code,503)
        self.assertEqual(self.client.post('/api/server-maintenance',json={'action':'reopen'},headers=header).status_code,200)

    def test_owner_decoy_blocks_source_and_keeps_public_site_online(self):
        m=self.m
        decoy='DecoyFixtureABCDEFGHIJKLMNOPQRSTUVWXYZ123'
        genuine='c'*20
        self.addCleanup(m.reset_store,{'phase':'normal','deadline':0})
        self.addCleanup(m.put,'owner_email',m.get('owner_email') or {})
        self.addCleanup(m.put,'owner_decoy_recovery','')
        m.put('owner_email',{'security':'owner@example.invalid','events':[]})
        m.reset_store({'phase':'normal','deadline':0})
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            c.execute("UPDATE mfa_accounts SET secret=?,recovery=? WHERE kid='owner'",\
                      (m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),m.json.dumps([m.mfa_recovery_hash('owner',genuine)])))
        with patch.object(m,'mail_configured',return_value=True):
            rejected=self.client.post('/owner-decoy',data={'csrf':'test-csrf','action':'arm','code':genuine})
            self.assertIn(b'actual recovery code cannot be used',rejected.data)
            armed=self.client.post('/owner-decoy',data={'csrf':'test-csrf','action':'arm','code':decoy})
            self.assertEqual(armed.status_code,303)
        self.assertNotEqual(m.get('owner_decoy_recovery'),decoy)
        outsider=m.app.test_client()
        self.assertEqual(outsider.post('/two-factor',data={'code':decoy}).status_code,302)
        self.assertEqual(m.reset_state()['phase'],'normal')
        with self.client.session_transaction() as state:
            state.pop('mfa_verified',None)
        with patch.object(m,'email_alert') as email:
            self.client.post('/two-factor',data={'csrf':'test-csrf','code':decoy.lower()})
            self.assertEqual(m.reset_state()['phase'],'normal')
            email.assert_not_called()
            with patch.object(m,'mail_send') as send:
                response=self.client.post('/two-factor',data={'csrf':'test-csrf','code':decoy})
            self.assertEqual(response.status_code,423)
            self.assertNotIn(decoy.encode(),response.data)
            email.assert_called_once_with('decoy_recovery')
        self.assertEqual(m.reset_state()['phase'],'normal')
        self.assertEqual(outsider.get('/api/discovery').status_code,200)
        with self.client.session_transaction() as state:self.assertNotIn('owner',state)
        proof=send.call_args.args[2].split('code is ')[1].split('.')[0]
        portal='/owner-portal/'+m.OWNER_PORTAL_PATH
        self.client.get(portal)
        with self.client.session_transaction() as state:token=state['csrf']
        credentials={'csrf':token,'password':'isolated-test-password'}
        self.assertEqual(self.client.post(portal,data=credentials).status_code,429)
        self.assertEqual(self.client.post(portal,data=credentials,environ_overrides={'REMOTE_ADDR':'192.0.2.2'}).status_code,302)
        self.client.get(portal)
        with self.client.session_transaction() as state:token=state['csrf']
        restored=self.client.post(portal,data={'csrf':token,'action':'unlock','unlock':proof})
        self.assertIn(b'Sign-in restored',restored.data)
        self.assertNotIn(b'Sign-in restored',self.client.post(portal,data={'csrf':token,'action':'unlock','unlock':proof}).data)
        self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)

    def test_public_signin_choices_and_delivery_feedback(self):
        m=self.m
        client=m.app.test_client()
        for path in ('/access-login','/public-account','/schools/login'):
            with client.get(path) as reply:
                self.assertEqual(reply.status_code,200)
                self.assertIn(b'aria-label="Account options"',reply.data)
        with client.session_transaction() as state:
            csrf=state['csrf']
        rejected=client.post('/public-account',data={'csrf':csrf,'action':'login','email':'first-visit@example.test','password':'sample'})
        self.assertEqual(rejected.status_code,401)
        self.assertIn(b'href="/public-account?mode=signup">Create account</a>',rejected.data)
        self.assertIn(b'href="/#hub-search-start">Browse as guest</a>',rejected.data)
        with client.session_transaction() as state:
            self.assertNotIn('reader_session',state)
        with patch.object(m.readers,'PUBLIC_ACCOUNT_LIMIT',100),patch.object(m,'mail_send',side_effect=RuntimeError('test provider refused')):
            failure=client.post('/public-account',data={'csrf':csrf,'action':'signup','email':'unavailable@example.invalid'})
        self.assertEqual(failure.status_code,503)
        self.assertIn(b'We could not send an activation email',failure.data)
        self.assertIn(b'Request an activation key',failure.data)
        self.assertNotIn(b'test provider refused',failure.data)
        self.assertEqual(client.get('/api/server-latency').status_code,403)
        self.seed(True)
        self.assertEqual(self.client.get('/api/server-latency').json,{'ok':True})

    def test_typo_search_rank_and_literal_identifiers(self):
        from portfolio_hub.features.text_search import Search
        for query in ('desginer','desiner','desiigner','desugner'):
            self.assertEqual(Search(query).rank('Designer'),1)
        self.assertEqual(Search('cafe desginer').rank('Designer Café'),1)
        self.assertEqual(Search('artist').ranked(['Artst','Artist'],lambda v:(v,)),['Artist','Artst'])
        self.assertIsNone(Search('cat').rank('car'))
        self.assertIsNone(Search('4422').rank('4423'))
        self.assertIsNone(Search('designer').rank('unrelated','desginer'))
        self.assertIsNone(Search('desxxner').rank('designer'))

    def test_people_search_opens_public_profile_without_private_fields(self):
        m=self.m
        kid='people-profile-fixture'
        creator=self.make_creator_session(kid)
        fields={'headline':'Maker','bio':'Restores analogue instruments','skills':'Audio',
                'visibility':'public','featured':[]}
        self.assertEqual(creator.put('/api/personal-profile',json=fields,
                                    headers={'X-CSRF-Token':kid+'-csrf'}).status_code,200)
        guest=m.app.test_client()
        with m.closing(m.db()) as connection,connection:
            m.professions.tables(connection)
            for profession,state in (('artist','verified'),('writer','claimed'),('designer','verified')):
                connection.execute('INSERT INTO professional_profiles VALUES (?,?,?,?,?)',(kid,profession,state,'',time.time()))
                if profession!='designer':
                    connection.execute('INSERT INTO profession_consent VALUES (?,?,?)',(kid,profession,time.time()))
        result=guest.get('/api/people-search?q=analogue').json['items']
        self.assertEqual(guest.get('/api/people-search?q=anlaogue').json['items'],result)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['professions'],['verified Artist','Writer'])
        self.assertEqual(guest.get('/api/people-search?q=writer').json['items'][0]['token'],result[0]['token'])
        route='/api/public-person?token='+result[0]['token']
        data=guest.get(route).json
        self.assertEqual(data['profile']['bio'],fields['bio'])
        self.assertIsNone(data['contact_account'])
        self.assertFalse(data['editable'])
        self.assertEqual(creator.put('/api/personal-profile',json={**fields,'visibility':'private'},
                                    headers={'X-CSRF-Token':kid+'-csrf'}).status_code,200)
        self.assertEqual(guest.get(route).status_code,404)

    def test_people_directory_requires_published_profession_verification(self):
        m=self.m
        directory='/api/people-search?q=directoryfixture'
        for status in ('work','certificate','hidden','unreviewed','creator'):
            kid='directoryfixture-'+status
            client=self.make_creator_session(kid)
            response=client.put('/api/personal-profile',json={'visibility':'public','headline':'directoryfixture','bio':'','skills':'','featured':[]},
                                headers={'X-CSRF-Token':kid+'-csrf'})
            self.assertEqual(response.status_code,200)
            with m.closing(m.db()) as c,c:
                m.professions.tables(c)
                c.execute('UPDATE access_keys SET display=? WHERE id=?',(kid,kid))
                if status=='creator':
                    c.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',(kid,m.VERIFIED_CREATOR))
                    continue
                c.execute('INSERT INTO professional_profiles VALUES (?,?,?,?,?)',
                          (kid,'artist','pending' if status=='unreviewed' else 'verified','',1))
                if status!='hidden':
                    c.execute('INSERT INTO profession_consent VALUES (?,?,?)',(kid,'artist',1))
                if status=='certificate':
                    c.execute('INSERT INTO profession_history(kid,profession,event,at) VALUES (?,?,?,?)',
                              (kid,'artist','certificate_approved',1))
        self.assertEqual(len(self.client.get(directory).json['items']),5)
        names={p['name'] for p in self.client.get(directory+'&trust=profession').json['items']}
        self.assertEqual(names,{'directoryfixture-work','directoryfixture-certificate'})

    def test_readiness_probe_is_read_only_and_recovers(self):
        from portfolio_hub.web import readiness
        from werkzeug.test import Client
        from unittest.mock import Mock
        check=Mock(side_effect=[RuntimeError('private database details'),None])
        probe=Client(readiness.with_readiness(Mock(),check))
        with patch.object(readiness,'monotonic',return_value=10):
            failed=probe.get('/health/ready')
            self.assertEqual(failed.status_code,503)
            self.assertEqual(failed.data,b'unavailable')
            self.assertEqual(probe.head('/health/ready').status_code,503)
            self.assertEqual(probe.post('/health/ready').status_code,405)
            self.assertEqual(check.call_count,1)
        with patch.object(readiness,'monotonic',return_value=13):
            self.assertEqual(probe.get('/health/ready').status_code,200)
        live=self.client.get('/health/ready')
        self.assertEqual(live.status_code,200)
        self.assertNotIn('Set-Cookie',live.headers)

    def test_owner_profile_requires_attributed_ownership(self):
        m=self.m
        self.seed(True)
        ids=['profile-owner-public','profile-owner-draft','profile-other','profile-unknown']
        data={'portfolios':[{'id':i,'kind':'group','banner':{'title':i}} for i in ids]}
        for key in ('draft','public'):
            self.addCleanup(m.put,key,m.get(key) or {})
            m.put(key,data)
        with m.closing(m.db()) as c,c:
            m.platform_tables(c);m.visibility_tables(c);m.profile_tables(c)
            c.executemany('INSERT INTO portfolio_owners VALUES (?,?)',zip(ids,['owner','owner','other']))
            c.executemany('INSERT INTO portfolio_visibility VALUES (?,?,?)',[(i,'public','test') for i in (ids[0],*ids[2:])])
            previous=c.execute("SELECT data FROM personal_profiles WHERE kid='owner'").fetchone()
            c.execute("INSERT OR REPLACE INTO personal_profiles VALUES ('owner',?)",(m.json.dumps({'visibility':'public','featured':ids}),))
        try:
            route='/api/personal-profile?account=owner'
            private=self.client.get(route).get_json()
            for field in ('teams','library'):self.assertEqual({p['id'] for p in private[field]},set(ids[:2]))
            public=m.app.test_client().get(route).get_json()
            self.assertEqual([p['id'] for p in public['library']],[ids[0]])
            self.assertEqual(public['profile']['featured'],[ids[0]])
            self.assertEqual(public['teams'],[])
        finally:
            with m.closing(m.db()) as c,c:
                c.execute("DELETE FROM personal_profiles WHERE kid='owner'")
                if previous:c.execute("INSERT INTO personal_profiles VALUES ('owner',?)",previous)

    def test_dashboard_application_queues_and_activity(self):
        m=self.m
        self.seed(True)
        with m.closing(m.db()) as c,c:m.policy_record(c,'owner')
        route='/api/management-dashboard'
        before=self.client.get(route).get_json()['applications']
        with m.closing(m.db()) as c,c:
            for key,subject in [('creator','Creator account application'),('school','School application')]:
                c.execute("INSERT INTO support_requests VALUES (?,?,?,?,?,?,'open',1,0)",('dashboard-'+key,'visitor:test',subject,'test',time.time(),time.time()))
        after=self.client.get(route).get_json()
        self.assertEqual(after['applications'],{k:v+1 for k,v in before.items()})
        self.assertEqual(self.client.get('/api/notification-counts').json['applications'],after['applications'])
        self.assertEqual(after['counts']['active_people'],self.client.get('/api/server-active-users').json['total'])
        queue='/api/support?review=1&application=creator'
        self.assertEqual(m.app.test_client().get(queue).status_code,403)
        self.assertTrue(all(i['subject']=='Creator account application' for i in self.client.get(queue).json['items']))
        self.assertEqual(self.client.post('/api/support',headers={'X-CSRF-Token':'test-csrf'},json={'action':'close','id':'dashboard-creator','revision':1}).status_code,200)
        self.assertEqual(self.client.get(route).json['applications']['creator'],before['creator'])

    def test_book_publication_filters_full_pages_and_media_by_audience(self):
        from copy import deepcopy
        from portfolio_hub.features import creative_library
        m=self.m
        reader=self.make_creator_session('creative-book-member')
        guest=m.app.test_client()
        image='1'*40+'.png'
        def page(title,body,sample=False,src=''):
            return dict(title=title,text=body,image=src,sample=sample)
        def book(title,audience,pages):
            return dict(title=title,audience=audience,website='https://example.test/books',
                        chapters=[dict(title='Chapter one',pages=pages)])
        library=dict(id='custom_books',title='Book library',private=False,items=[],
                     creativeWork=dict(kind='book',entries=[
                         book('Account title','account',[page('Sample','Public sample',True),
                             page('Locked','Account-only text',src='/media/image/'+image)]),
                         book('Private title','private',[page('Excerpt','Private book sample',True),
                             page('Draft page','Private draft text')]),
                         book('Public title','public',[page('Public chapter','Public full text')]),
                     ]))
        snapshot=dict(id='creative-book-portfolio',template='mangaka',kind='individual',
                      banner=dict(title='Library'),customSections=[library])
        self.assertTrue(m.valid_draft({'portfolios':[snapshot]}))
        unsafe=deepcopy(library)
        unsafe['creativeWork']['entries'][0]['website']='javascript:alert(1)'
        self.assertFalse(creative_library.valid_module(unsafe))
        self.addCleanup(m.put,'public',m.get('public') or {})
        m.sanitize_public([snapshot],{snapshot['id']})
        m.put('public',{'portfolios':[snapshot]})
        with m.closing(m.db()) as connection,connection:
            m.visibility_tables(connection)
            connection.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',
                               (snapshot['id'],'public',''))
        media=m.MEDIA/image
        media.write_bytes(b'local reader sample')
        self.addCleanup(media.unlink,missing_ok=True)
        for endpoint in ('/api/state','/api/discovery','/api/shared-portfolio?portfolio='+snapshot['id']):
            data=guest.get(endpoint).data
            self.assertIn(b'Public sample',data)
            self.assertIn(b'Private book sample',data)
            self.assertIn(b'Public full text',data)
            self.assertNotIn(b'Account-only text',data)
            self.assertNotIn(b'Private draft text',data)
        member=reader.get('/api/shared-portfolio?portfolio='+snapshot['id'])
        self.assertIn(b'Account-only text',member.data)
        self.assertNotIn(b'Private draft text',member.data)
        self.assertEqual(guest.get('/media/image/'+image).status_code,404)
        with reader.get('/media/image/'+image) as response:
            self.assertEqual(response.status_code,200)

    def test_platform_review_routes_are_not_exposed(self):
        guest = self.m.app.test_client()
        self.assertEqual(guest.get('/reviews').status_code,404)
        self.assertEqual(guest.post('/reviews/write').status_code,404)
        self.assertEqual(guest.get('/management/website-reviews').status_code,404)

    def test_dashboard_feedback_badges_stay_until_resolution_and_are_scoped(self):
        m=self.m
        staff=self.make_creator_session('feedback-dashboard-staff',('inbox',))
        member=self.make_creator_session('feedback-dashboard-member')
        now=time.time()
        with m.closing(m.db()) as c,c:
            m.support_tables(c)
            for ref,subject in (('dash-feature','Feature request'),('dash-review','Website review'),('dash-private','Account and access')):
                c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',
                          (ref,'feedback-dashboard-member',subject,'Private example',now,now,'open',1))
        self.assertEqual(staff.get('/api/management-dashboard').json['moderation']['feature-requests'],1)
        self.assertEqual(staff.get('/api/notification-counts').json['moderation']['website-reviews'],1)
        self.assertEqual(member.get('/api/notification-counts').json['moderation'],{})
        route='/api/support?review=1&application=feature-requests'
        items=staff.get(route).json['items']
        self.assertEqual([x['id'] for x in items if x['id'].startswith('dash-')],['dash-feature'])
        headers={'X-CSRF-Token':'feedback-dashboard-staff-csrf'}
        self.assertEqual(staff.post(route,headers=headers,json={'action':'close','id':'dash-private','revision':1}).status_code,403)
        self.assertEqual(staff.post(route,headers=headers,json={'action':'read','id':'dash-feature','revision':1}).status_code,200)
        self.assertEqual(staff.get('/api/management-dashboard').json['moderation']['feature-requests'],1)
        self.assertEqual(staff.post(route,headers=headers,json={'action':'close','id':'dash-feature','revision':2}).status_code,200)
        self.assertEqual(staff.get('/api/management-dashboard').json['moderation']['feature-requests'],0)
        self.assertEqual(member.get(route).status_code,403)
        self.assertEqual(staff.get('/api/support?review=1').status_code,403)

    def test_active_users_counts_distinct_recent_accounts(self):
        from portfolio_hub.schools.store import connection, digest, identifier

        m=self.m
        route='/api/server-active-users'
        self.assertEqual(self.client.get(route).status_code,403)
        self.make_creator_session('recent-creator')
        self.make_creator_session('idle-creator')
        school,cid=self.school_fixture()
        _,student=self.school_actor(school,cid,'student')
        now=time.time()
        with m.app.app_context(), connection(m.db,True) as c:
            c.execute("UPDATE session_activity SET touched=? WHERE sid=(SELECT sid FROM access_sessions WHERE kid='idle-creator')",(now-301,))
            c.execute('INSERT INTO school_sessions VALUES (?,?,?,?)',(digest(identifier()),student,now+600,now))
            m.readers.tables(c)
            m.mfa_tables(c)
            c.execute("INSERT INTO reader_accounts VALUES ('reader_activity_example','test@example.test','unused','public',?,?)",
                      (now,m.POLICY_VERSION))
            raw=secrets.token_urlsafe(32)
            c.execute("INSERT INTO reader_sessions VALUES (?,'reader_activity_example',?)",(m.readers.digest('reader-session',raw),now+600))
        def cleanup_reader():
            with m.closing(m.db()) as c,c:
                c.execute("DELETE FROM reader_activity WHERE sid IN (SELECT sid FROM reader_sessions WHERE kid='reader_activity_example')")
                c.execute("DELETE FROM reader_sessions WHERE kid='reader_activity_example'")
                c.execute("DELETE FROM reader_accounts WHERE id='reader_activity_example'")
        self.addCleanup(cleanup_reader)
        reader=m.app.test_client()
        with reader.session_transaction() as state:
            state['reader_session']=raw
        self.assertEqual(reader.get('/public-account').status_code,200)
        self.assertEqual(reader.get(route).status_code,403)
        self.seed(True)
        self.assertEqual(self.client.get(route).json,
                         dict(total=3,groups=dict(creator=1,reader=1,school=1),window_minutes=5))
        dashboard='/api/management-dashboard'
        totals=self.client.get(dashboard).json['counts']
        with m.closing(m.db()) as c,c:
            c.executemany("INSERT INTO account_credentials VALUES (?,?,'unused')",
                          [('recent-creator','recent-creator'),('idle-creator','idle-creator')])
            c.execute('INSERT INTO account_presets VALUES (?,?)',('idle-creator',m.VERIFIED_CREATOR))
        totals_after=self.client.get(dashboard).json['counts']
        self.assertEqual(totals_after['active_people'],3)
        self.assertEqual(totals_after['browsing_accounts'],totals['browsing_accounts'])
        self.assertEqual(totals_after['creators'],totals['creators']+1)
        self.assertEqual(totals_after['verified_creators'],totals['verified_creators']+1)
        with m.closing(m.db()) as c,c:
            c.execute("DELETE FROM account_credentials WHERE kid IN ('recent-creator','idle-creator')")
            c.execute("DELETE FROM account_presets WHERE kid='idle-creator'")

    def test_public_reader_activation_mfa_preferences_and_capacity(self):
        m=self.m
        client=self.client
        def post(action,**fields):
            with client.session_transaction() as state:token=state['csrf']
            return client.post('/public-account',data=dict(fields,action=action,csrf=token))
        client.get('/public-account')
        email='reader-fixture@example.test'
        password='reader-fixture-password'
        with patch.object(m,'mail_send') as send:
            self.assertEqual(post('signup',email=email).status_code,200)
            first=send.call_args.args[2].split()[-1]
            self.assertIn(b'failed',post('activate',key='wrong',password=password,terms=m.POLICY_VERSION).data)
            self.assertIn(b'failed',post('activate',key=first,password=password,terms=m.POLICY_VERSION).data)
            self.assertEqual(post('signup',email=email).status_code,200)
            second=send.call_args.args[2].split()[-1]
            self.assertEqual(post('activate',key=second,password=password,terms=m.POLICY_VERSION,role='owner',remember_signin='1').status_code,303)
        self.assertIn(('value="'+email+'"').encode(),client.get('/public-account?mode=login').data)
        self.assertEqual(post('login',email=email,password=password,remember_signin='1').status_code,303)
        self.assertEqual(client.get('/api/owner-accounts').status_code,403)
        self.assertEqual(client.post('/api/media').status_code,403)
        client.get('/public-account')
        self.assertEqual(post('preferences',focus='art').status_code,303)
        self.assertEqual(client.get('/api/discovery',environ_overrides={'REMOTE_ADDR':'192.0.2.77'}).json['preferences'],['art'])
        with m.closing(m.db()) as c,c:
            kid,role=c.execute('SELECT id,role FROM reader_accounts WHERE email=?',(email,)).fetchone()
            self.assertEqual(role,'public')
            self.assertIsNone(c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone())
        setup_page=client.get('/two-factor')
        self.assertIn(b'id="reader-2fa-notice"',setup_page.data)
        with client.get('/assets/reader-2fa-notice.js') as asset:
            self.assertEqual(asset.status_code,200)
        with client.session_transaction() as state:token=state['csrf'];sid=state['reader_session']
        with m.closing(m.db()) as c:
            secret=m.mfa_cipher().decrypt(c.execute('SELECT secret FROM mfa_pending WHERE sid=?',(sid,)).fetchone()[0].encode())
        import base64,hmac,struct
        digest=hmac.digest(base64.b32decode(secret),struct.pack('>Q',int(time.time()//30)),'sha1')
        code=str((struct.unpack_from('>I',digest,digest[-1]&15)[0]&0x7fffffff)%1000000).zfill(6)
        self.assertIn(b'Save these recovery codes',client.post('/two-factor',data={'csrf':token,'password':password,'code':code}).data)
        self.assertEqual(post('logout').status_code,303)
        client.get('/public-account')
        self.assertEqual(post('login',email=email,password=password).status_code,303)
        self.assertTrue(client.get('/public-account').location.endswith('/two-factor'))
        reset='/browsing-authenticator-reset'
        self.assertIn(reset.encode(),client.get('/two-factor').data)
        with client.session_transaction() as state:
            token=state['csrf']; previous_session=state['reader_session']
        with m.closing(m.db()) as c:
            original=c.execute('SELECT generation,recovery FROM mfa_accounts WHERE kid=?',(kid,)).fetchone()
        def reset_post(action,**fields):
            return client.post(reset,data=dict(fields,action=action,csrf=token))
        self.assertEqual(client.post(reset,data={'action':'send','password':password}).status_code,403)
        with patch.object(m,'mail_send') as send:
            self.assertEqual(reset_post('send',password='incorrect').status_code,401)
            send.assert_not_called()
            self.assertEqual(reset_post('send',password=password).status_code,303)
            self.assertEqual(send.call_args.args[0],email)
            email_code=send.call_args.args[2].splitlines()[0].split()[-1]
        self.assertEqual(reset_post('finish',code='000000').status_code,400)
        self.assertEqual(reset_post('verify-email',code='invalid').status_code,400)
        self.assertEqual(reset_post('verify-email',code=email_code).status_code,303)
        self.assertEqual(reset_post('verify-email',code=email_code).status_code,400)
        with m.closing(m.db()) as c:
            self.assertEqual(c.execute('SELECT generation,recovery FROM mfa_accounts WHERE kid=?',(kid,)).fetchone(),original)
            encrypted=c.execute('SELECT secret FROM reader_mfa_resets WHERE kid=?',(kid,)).fetchone()[0]
            secret=m.mfa_cipher().decrypt(encrypted.encode())
        digest=hmac.digest(base64.b32decode(secret),struct.pack('>Q',int(time.time()//30)),'sha1')
        code=str((struct.unpack_from('>I',digest,digest[-1]&15)[0]&0x7fffffff)%1000000).zfill(6)
        finished=reset_post('finish',code=code)
        self.assertIn(b'Save your new recovery codes',finished.data)
        self.assertEqual(finished.headers['Cache-Control'],'no-store')
        with client.session_transaction() as state:
            self.assertNotEqual(state['reader_session'],previous_session)
        with m.closing(m.db()) as c:
            self.assertNotEqual(c.execute('SELECT generation,recovery FROM mfa_accounts WHERE kid=?',(kid,)).fetchone(),original)
            self.assertIsNone(c.execute('SELECT 1 FROM reader_mfa_resets WHERE kid=?',(kid,)).fetchone())
        self.assertIn(b'id="reader-logout"',client.get('/').data)
        self.assertEqual(post('logout').status_code,303)
        self.assertNotIn(b'id="reader-logout"',client.get('/').data)
        client.get('/public-account')
        with patch.object(m,'mail_send') as send:
            self.assertEqual(post('signup',email='waitlisted@example.test').status_code,200)
            key=send.call_args.args[2].split()[-1]
        with m.closing(m.db()) as c,c:
            for i in range(23):c.execute("INSERT INTO reader_accounts VALUES (?,?,?,'public',?,?)",('reader_cap'+str(i),'cap'+str(i),'unused',time.time(),m.POLICY_VERSION))
        final_reader=m.app.test_client()
        self.assertIn(b'25 browsing accounts',final_reader.get('/public-account?mode=signup').data)
        with final_reader.session_transaction() as state:final_token=state['csrf']
        with patch.object(m,'mail_send') as send:
            response=final_reader.post('/public-account',data=dict(action='signup',email='last@example.test',csrf=final_token))
            self.assertEqual(response.status_code,200)
            final_key=send.call_args.args[2].split()[-1]
        response=final_reader.post('/public-account',data=dict(action='activate',csrf=final_token,key=final_key,password=password,terms=m.POLICY_VERSION))
        self.assertEqual(response.status_code,303)
        self.assertEqual(post('activate',key=key,password=password,terms=m.POLICY_VERSION).status_code,409)
        self.assertEqual(post('signup',email='another@example.test').status_code,409)
        self.assertEqual(post('login',email=email,password=password).status_code,303)
        with m.closing(m.db()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM reader_accounts').fetchone()[0],25)

    def test_owner_email_confirmation_is_private_limited_and_one_time(self):
        m=self.m
        self.addCleanup(m.put,'owner_email',m.get('owner_email') or {})
        self.addCleanup(m.put,'entry_mail_window',{})
        m.put('entry_mail_window',{})
        m.put('owner_email',dict(security='example@example.invalid'))
        with patch.object(m,'OWNER_PORTAL_PATH',''),patch.object(m,'entry_mail') as send:
            visitor=m.app.test_client()
            path='/sign-in/email'
            self.assertEqual(visitor.get('/owner-login').status_code,404)
            self.assertIn(b'data-email-hint',visitor.get('/sign-in').data)
            with visitor.session_transaction() as s:token=s['csrf']
            def issue(address):
                return visitor.post(path,data=dict(username=address,action='send',csrf=token))
            def submit(code):
                return visitor.post(path,data=dict(code=code,csrf=token))
            self.assertEqual(visitor.post(path,data=dict(action='send')).status_code,403)
            self.assertEqual(issue('unknown@example.invalid').location,path)
            send.assert_not_called()
            for _ in range(4):self.assertEqual(issue('EXAMPLE@example.invalid').location,path)
            send.assert_called_once()
            code=send.call_args.args[1]
            other=m.app.test_client()
            other.get(path)
            with other.session_transaction() as s:other_token=s['csrf']
            self.assertEqual(other.post(path,data=dict(csrf=other_token,action='send',username='example@example.invalid')).status_code,303)
            self.assertEqual(other.post(path,data=dict(csrf=other_token,code=code)).status_code,200)
            send.assert_called_once()
            self.assertEqual(submit(code).location,'/owner-login')
            self.assertFalse(m.get('entry_mail_window')['active'])
            self.assertIn(b'type="password"',visitor.get('/owner-login').data)
            with visitor.session_transaction() as s:
                self.assertNotIn('owner',s)
                token=s['csrf']
            self.assertEqual(submit(code).status_code,200)
            self.assertEqual(visitor.post('/owner-login',data=dict(csrf=token,password='isolated-test-password')).location,'/two-factor')
            self.assertEqual(visitor.get('/api/owner-accounts').status_code,403)
            self.assertEqual(len(m.get('entry_mail_window')['sent']),1)
            with m.closing(m.db()) as c,c:
                m.mfa_tables(c)
                c.execute('INSERT OR REPLACE INTO mfa_accounts VALUES (?,?,?,?,?)',
                          ('owner',m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),'test-generation',-1,'[]'))
            with visitor.session_transaction() as s:token=s['csrf']
            with patch.object(m,'mfa_step',return_value=123),patch.object(m,'email_alert'):
                self.assertEqual(visitor.post('/two-factor',data=dict(csrf=token,code='123456')).status_code,302)
            self.assertFalse(m.get('entry_mail_window'))
            other.post(path,data=dict(csrf=other_token,action='send',username='example@example.invalid'))
            self.assertEqual(send.call_count,2)

    def test_owner_passkey_slots_and_individual_revocation(self):
        self.seed(True)
        m=self.m
        pk=m.passkeys
        from fido2.cose import ES256
        from cryptography.hazmat.primitives.asymmetric import ec
        public=ES256.from_cryptography_key(ec.generate_private_key(ec.SECP256R1()).public_key())
        def entry(slot):
            cred=pk.AttestedCredentialData.create(bytes(16),slot.encode(),public)
            return dict(credential=pk.websafe_encode(cred),counter=1)
        route='/two-factor?passkey=1'
        def post(action,**fields):
            return self.client.post(route,data=dict(csrf='test-csrf',action=action,**fields))
        def clean():
            with m.closing(m.db()) as c,c:pk.forget(c,pk.OWNER)
        self.addCleanup(clean)
        with m.closing(m.db()) as c,c:
            c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),))
            data=dict(binding=pk.bound('test-generation'),handle=pk.websafe_encode(bytes(32)))
            pk.save(c,pk.key(pk.OWNER),dict(data,**entry('laptop')))
        self.assertIn(b'Laptop 1',self.client.get(route).data)
        self.assertEqual(post('passkey-start-add',slot='laptop').status_code,409)
        self.assertEqual(len(post('passkey-start-add',slot='phone').json['publicKey']['excludeCredentials']),1)
        with m.closing(m.db()) as c,c:
            keys={slot:entry(slot) for slot in pk.OWNER_SLOTS}
            pk.save(c,pk.key(pk.OWNER),dict(data,keys=keys))
        self.assertNotIn(b'Add passkey',self.client.get(route).data)
        self.assertEqual(post('passkey-start-add',slot='extra').status_code,409)
        with patch.object(m,'mfa_step',return_value=123):
            result=post('passkey-remove',remove_key=pk.bound(keys['second']['credential']),code='123456')
        self.assertEqual(result.status_code,303)
        with m.closing(m.db()) as c:
            self.assertEqual(set(pk.read(c,pk.key(pk.OWNER))['keys']),{'laptop','phone'})

    def test_private_bookmark_only_reveals_form_after_entry(self):
        client=self.m.app.test_client()
        path='/owner-login'
        page=client.get(path)
        self.assertIn(b'bookmark.js',page.data)
        self.assertIn('noindex',page.headers['X-Robots-Tag'])
        self.assertNotIn(b'Owner login',page.data)
        self.assertNotIn(b'type="password"',page.data)
        with client.session_transaction() as state:token=state['csrf']
        fields=dict(csrf=token,action='open-bookmark',entry='invalid')
        self.assertEqual(client.post(path,data=fields).status_code,404)
        fields['entry']=self.m.OWNER_PORTAL_PATH
        response=client.post(path,data=fields)
        self.assertEqual(response.status_code,303)
        self.assertEqual(response.location,path)
        self.assertIn(b'type="password"',client.get(path).data)
        with client.session_transaction() as state:
            self.assertNotIn('owner',state)
            state['owner_entry_until']=0
        self.assertNotIn(b'type="password"',client.get(path).data)

    def test_expired_owner_can_sign_in_from_a_fresh_bookmark_form(self):
        self.seed(expired=True)
        url='/owner-login'
        page=self.client.get(url)
        with self.client.session_transaction() as state:
            token=state['csrf']
            self.assertNotIn('owner',state)
        self.assertIn(token.encode(),page.data)
        self.client.get('/favicon.ico')
        response=self.client.post(url,data={'entry':self.m.OWNER_PORTAL_PATH,'csrf':token,
                                            'password':'isolated-test-password'})
        self.assertEqual((response.status_code,response.location),(302,'/two-factor'))
        self.assertEqual(self.client.get('/api/owner-accounts').status_code,403)

    def test_stale_owner_form_returns_retry_and_never_checks_password(self):
        url='/owner-login'
        self.client.get(url)
        with patch.object(self.m,'check_password_hash') as verify:
            response=self.client.post(url,data={'entry':self.m.OWNER_PORTAL_PATH,'csrf':'expired'})
            self.assertEqual(response.status_code,403)
            self.assertIn(b'This sign-in form expired',response.data)
            verify.assert_not_called()
        with self.client.session_transaction() as state:
            self.assertNotIn('owner',state)
            self.assertNotIn('owner_entry_until',state)

    def test_owner_bookmark_password_hold_and_trusted_cookie(self):
        m=self.m
        client=self.client
        m.put('login_attempts',[])
        self.addCleanup(m.put,'owner_email',m.get('owner_email') or {})
        m.put('owner_email',{'security':'owner@example.invalid'})
        url='/owner-login'
        self.assertEqual(client.get(url).status_code,200)
        with client.session_transaction() as state:token=state['csrf']
        fields={'csrf':token,'entry':m.OWNER_PORTAL_PATH,'password':'incorrect'}
        with patch.object(m,'mail_send') as send:
            for _ in range(9):self.assertEqual(client.post(url,data=fields).status_code,200)
            self.assertEqual(client.post(url,data=fields).status_code,429)
        proof=send.call_args.args[2].split('code is ')[1].split('.')[0]
        self.assertEqual(client.post(url,data={**fields,'password':'isolated-test-password'}).status_code,429)
        self.assertIn(b'Sign-in restored',client.post(url,data={**fields,'action':'unlock','unlock':proof}).data)
        self.assertEqual(client.get('/api/owner-accounts').status_code,403)
        self.assertEqual(client.post(url,data={**fields,'password':'isolated-test-password','remember':'1'}).status_code,302)
        with client.session_transaction() as state:token=state['csrf']
        code='7'*20
        with m.closing(m.db()) as c,c:
            m.mfa_tables(c)
            c.execute('INSERT OR REPLACE INTO mfa_accounts VALUES (?,?,?,?,?)',('owner',m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),'fixture',-1,m.json.dumps([m.mfa_recovery_hash('owner',code)])))
        with patch.object(m,'email_alert') as email:
            response=client.post('/two-factor',data={'csrf':token,'code':code})
        self.assertEqual(response.status_code,302)
        cookie=next(value for value in response.headers.getlist('Set-Cookie') if value.startswith('nx_owner_device='))
        self.assertIn('HttpOnly',cookie)
        self.assertIn('SameSite=Strict',cookie)
        email.assert_called_once_with('owner_new_device')
        self.assertEqual(client.get_cookie('nx_optional_cookies').value,'allow')
        self.assertEqual(client.get(url).status_code,302)
        with client.session_transaction() as state:token=state['csrf']
        client.post('/schools/cookie-preferences',data={'csrf':token,'choice':'decline'})
        self.assertIsNone(client.get_cookie('nx_owner_device'))
        with m.app.app_context(),m.closing(m.db()) as c:
            self.assertIsNone(c.execute('SELECT 1 FROM owner_devices WHERE digest=?',(m.owner_guard.digest('device',cookie.split(';',1)[0].split('=',1)[1]),)).fetchone())
        with client.session_transaction() as state:state.clear()
        self.assertEqual(client.get('/api/owner-accounts').status_code,403)

    def test_backup_compression_preserves_oversize_database_and_legacy_support(self):
        from backup_crypto import LIMIT, MAGIC, SIGNATURES, cipher, pack, unpack
        from io import BytesIO
        from pathlib import Path
        import sqlite3
        password='isolated archive passphrase'
        source=Path(self.tmp.name)/'large-fixture.sqlite3'
        destination=Path(self.tmp.name)/'recovered-fixture.sqlite3'
        with self.m.closing(sqlite3.connect(source)) as database,database:
            database.execute('CREATE TABLE state (name TEXT PRIMARY KEY, value BLOB)')
            database.execute("INSERT INTO state VALUES ('content',zeroblob(?))",(LIMIT+1,))
        self.assertGreater(source.stat().st_size,LIMIT)
        archive=BytesIO()
        with source.open('rb') as raw:
            self.assertLess(pack(raw,archive,password),LIMIT)
        with destination.open('wb') as output:
            self.assertEqual(unpack(archive,output,password),('sqlite',source.stat().st_size))
        with self.m.closing(sqlite3.connect(destination)) as database:
            self.assertEqual(database.execute("SELECT length(value) FROM state").fetchone()[0],LIMIT+1)
        salt=b'0123456789abcdef'
        small=SIGNATURES[b'S']+b'legacy'
        legacy=BytesIO(MAGIC+salt+cipher(password,salt).encrypt(small))
        output=BytesIO()
        self.assertEqual(unpack(legacy,output,password),('sqlite',len(small)))
        self.assertEqual(output.getvalue(),small)
        pg=BytesIO(SIGNATURES[b'P']+b'native container fixture')
        archive=BytesIO();pack(pg,archive,password,kind='postgres')
        output=BytesIO()
        self.assertEqual(unpack(archive,output,password)[0],'postgres')
        self.assertEqual(output.getvalue(),pg.getvalue())

    def test_database_backup_verifies_without_restoring_and_rejects_tampering(self):
        from io import BytesIO
        from backup_crypto import unpack
        import sqlite3
        from pathlib import Path
        m=self.m
        client=self.client
        self.seed(True)
        password='backup verification fixture'
        header={'X-CSRF-Token':'test-csrf'}
        archive=client.post('/api/database-backup',headers=header,json={'passphrase':password})
        self.assertEqual(archive.status_code,200)
        sealed=archive.data
        archive.close()
        with tempfile.TemporaryDirectory() as work:
            snapshot=Path(work)/'check.sqlite3'
            with snapshot.open('wb') as output:
                unpack(BytesIO(sealed),output,password)
            with m.closing(sqlite3.connect(snapshot)) as database:
                self.assertIsNone(database.execute("SELECT 1 FROM state WHERE name='owner_session'").fetchone())
        def inspect(payload):
            return client.post('/api/database-backup-inspect',headers=header,data={
                'passphrase':password,'backup':(BytesIO(payload),'fixture.phbackup')})
        current=m.get('owner_session')
        self.assertTrue(inspect(sealed).json['sqlite_checked'])
        self.assertEqual(m.get('owner_session'),current)
        self.assertEqual(inspect(sealed[:-1]+bytes([sealed[-1]^1])).status_code,400)
        with client.session_transaction() as state:
            state['mfa_at']=time.time()-400
        self.assertEqual(inspect(sealed).status_code,403)

    def test_owner_known_device_does_not_send_routine_email(self):
        m=self.m
        trusted=m.secrets.token_urlsafe(32)
        with m.app.test_request_context(headers={'Cookie':'nx_optional_cookies=allow; nx_owner_device='+trusted}):
            with m.closing(m.db()) as c,c:
                m.owner_guard.tables(c)
                c.execute('INSERT INTO owner_devices VALUES (?,?)',
                          (m.owner_guard.digest('device',trusted),time.time()+600))
            m.g.owner_login_alert=True
            with patch.object(m,'email_alert') as email:
                m.headers(m.app.response_class())
            email.assert_not_called()
        with m.app.test_request_context(headers={'Cookie':'nx_owner_device='+trusted}):
            m.g.owner_login_alert=True
            with patch.object(m,'email_alert') as email:
                m.headers(m.app.response_class())
                email.assert_called_once_with('owner_new_device')

    def test_railway_decoy_network_attribution(self):
        m=self.m
        def scope(address='',browser='a'):
            with m.app.test_request_context(headers={'X-Real-IP':address,'Cookie':'nx_owner_source='+browser*43}):
                return m.owner_guard.network_scope()
        with patch.dict(os.environ,{'RAILWAY_ENVIRONMENT_ID':'fixture','TRUST_RAILWAY_CLIENT_IP':'1'}):
            self.assertEqual(scope('192.0.2.1','a'),scope('192.0.2.1','b'))
            self.assertNotEqual(scope('192.0.2.1'),scope('192.0.2.2'))
            self.assertNotEqual(scope('','a'),scope('','b'))
        with patch.dict(os.environ,{'RAILWAY_ENVIRONMENT_ID':'fixture','TRUST_RAILWAY_CLIENT_IP':'0'}):
            self.assertEqual(scope('192.0.2.1'),scope('192.0.2.2'))

    def disable_optional_offer_reviews(self):
        previous=self.m.get('offer_review_settings')
        self.m.put('offer_review_settings',{'listing':False,'commission':False})
        self.addCleanup(self.m.put,'offer_review_settings',previous or {})

    def test_bilingual_abuse_phrases_and_idea_shortcuts(self):
        from portfolio_hub.features import chat_language, public_language
        m=self.m
        client=self.make_creator_session('idea-submitter')
        self.assertEqual(client.get('/').text.count('data-suggest-idea'),2)
        self.assertNotIn('data-suggest-idea',m.app.test_client().get('/').text)
        with m.closing(m.db()) as c,c:
            for term in ('I WILL   DOXX YOU', 'ik ga je pijn doen', 'KKHOND', 'you piece of garbage'):
                self.assertTrue(public_language.blocked_text(c,term))
                self.assertEqual(chat_language.mask_existing(term,True,None),'****')
            for term in ('I will help you','We cleared a piece of garbage','De robot doet het goed','ik hoop dat je wint','a loser bracket'):
                self.assertFalse(public_language.blocked_text(c,term))
                self.assertEqual(chat_language.mask_existing(term,False,None),term)

    def test_language_filter_preserves_ordinary_expression(self):
        from portfolio_hub.features import content_language
        slur=content_language.BLOCKED_TERMS[0]
        self.assertEqual(content_language.mask_message('This '+slur),'This ****')
        self.assertEqual(content_language.mask_message('fuck and a photo'),'fuck and a photo')
        self.assertFalse(content_language.blocked('a'+slur+'x'))
        self.assertEqual(self.client.get('/api/people-search',query_string={'q':slur}).status_code,400)

    def test_chat_language_checks_age_support_strikes_and_owner_settings(self):
        from portfolio_hub.features import chat_language

        m=self.m
        sender,recipient='chat-rules-a','chat-rules-b'
        first=self.make_creator_session(sender)
        with first.session_transaction() as state:
            sid=state['access_sid']
        self.make_creator_session(recipient)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.social_tables(c)
            m.safety_tables(c)
            c.execute('INSERT INTO friends VALUES (?,?,?,1)',(sender,recipient,sender))
            c.execute('INSERT INTO age_profiles(kid,adult) VALUES (?,1)',(sender,))
        self.assertEqual(first.get('/api/chat-word-filter').status_code,403)
        edit={'term':'New   insult','action':'add'}
        self.assertEqual(self.client.post('/api/chat-word-filter',json=edit).status_code,403)
        result=self.client.post('/api/chat-word-filter',json=edit,headers={'X-CSRF-Token':'test-csrf'})
        self.assertEqual(result.status_code,200)
        self.assertIn('new insult',result.json['custom'])
        self.addCleanup(self.client.post,'/api/chat-word-filter',json={**edit,'action':'remove'},headers={'X-CSRF-Token':'test-csrf'})

        def send(body,client=first,**fields):
            return client.post('/api/social',headers={'X-CSRF-Token':sender+'-csrf'},
                               json={'action':'post','target':recipient,'body':body,**fields})

        with m.closing(m.db()) as c,c:
            policy={**m.security_policy(c),'member_seconds':0}
        with patch.object(m,'safety_settings',return_value={'version':m.SAFETY_VERSION}), patch.object(m,'security_policy',return_value=policy):
            self.assertEqual(send('fuck').status_code,422)
            with m.closing(m.db()) as c,c:
                c.execute('INSERT INTO age_profiles(kid,adult) VALUES (?,1)',(recipient,))
            self.assertEqual(send('fuck').status_code,200)
            for expected in ('chat_support_held','chat_support_held','chat_support'):
                self.assertEqual(send('I feel suicidal.').json['reason'],expected)
            self.assertEqual(send('NEW insult').json['reason'],'chat_language')
            with m.closing(m.db()) as c,c:
                mid=c.execute('SELECT id FROM direct_messages WHERE sender=?',(sender,)).fetchone()[0]
            self.assertEqual(send('kys',action='edit',id=mid).status_code,422)
            self.assertEqual(send('I changed my message',action='edit',id=mid).status_code,200)
            self.assertEqual(send('kys').status_code,422)
            self.assertEqual(send('kys').json['reason'],'chat_warning')
            for _ in range(4):self.assertEqual(send('kill yourself').status_code,422)
            self.assertEqual(send('kys').json['reason'],'chat_restriction')
            self.assertEqual(send('A normal message').status_code,403)
            with m.closing(m.db()) as c,c:
                count,until=c.execute('SELECT violations,suspended_until FROM chat_language_state WHERE kid=?',(sender,)).fetchone()
                self.assertEqual(count,10)
                self.assertGreater(until,time.time()+47*3600)
                chat_language.restore_expired(c,until-1,sender)
                self.assertEqual(c.execute('SELECT status FROM access_keys WHERE id=?',(sender,)).fetchone()[0],'chat-suspended')
                chat_language.restore_expired(c,until,sender)
                self.assertEqual(c.execute('SELECT status FROM access_keys WHERE id=?',(sender,)).fetchone()[0],'active')
                self.assertEqual(c.execute('SELECT body FROM direct_messages WHERE sender=?',(sender,)).fetchall(),[('I changed my message',)])
                c.execute('UPDATE chat_language_state SET violations=13 WHERE kid=?',(sender,))
                c.execute('INSERT INTO access_sessions VALUES (?,?,?)',(sid,sender,time.time()+3600))
            with first.session_transaction() as state:
                state.update(access_sid=sid,csrf=sender+'-csrf')
            self.assertEqual(send('kys').json['reason'],'chat_language')
            self.assertEqual(send('kys').json['reason'],'chat_restriction')
            with m.closing(m.db()) as c:
                self.assertEqual(c.execute('SELECT status FROM access_keys WHERE id=?',(sender,)).fetchone()[0],'banned')
                self.assertIsNone(c.execute('SELECT 1 FROM access_sessions WHERE kid=?',(sender,)).fetchone())

    def test_chat_repetition_context_and_fast_send_suspension(self):
        from portfolio_hub.features import chat_language, public_language
        m=self.m
        sender,recipient='chat-speed-a','chat-speed-b'
        client=self.make_creator_session(sender)
        self.make_creator_session(recipient)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.social_tables(c)
            c.execute('INSERT INTO friends VALUES (?,?,?,1)',(sender,recipient,sender))
            policy={**m.security_policy(c),'member_seconds':0}
        owner_headers={'X-CSRF-Token':'test-csrf'}
        word_filter='/api/chat-word-filter'
        settings=self.client.post(word_filter,headers=owner_headers,json={'action':'settings','repeat_limit':3})
        self.assertEqual(settings.json['repeat_limit'],3)
        rule=self.client.post(word_filter,headers=owner_headers,json={'action':'add','term':'haha','context':'repeat'})
        self.assertEqual(rule.json['contexts']['haha'],'repeat')
        with m.closing(m.db()) as c,c:
            self.assertNotIn('haha',public_language.rules(c))
        push=lambda body:client.post('/api/social',headers={'X-CSRF-Token':sender+'-csrf'},
                                     json={'action':'post','target':recipient,'body':body})
        with patch.object(m,'safety_settings',return_value={'version':m.SAFETY_VERSION}), patch.object(m,'security_policy',return_value=policy):
            self.assertEqual(push('Lmao, nice one').status_code,200)
            self.assertEqual(push('haha').status_code,200)
            self.assertEqual(push('HAHA').status_code,200)
            self.assertEqual(push('Haha!').json['reason'],'chat_repetition')
            self.assertEqual(push('lmao lmao').json['reason'],'chat_repetition')
            self.assertEqual(push('This is fine.').status_code,200)
            with m.closing(m.db()) as c,c:
                self.assertIsNone(c.execute('SELECT violations FROM chat_language_state WHERE kid=?',(sender,)).fetchone())
            policy['member_seconds']=60
            with patch.object(chat_language.time,'time',return_value=time.time()):
                for _ in range(chat_language.FAST_SEND_LIMIT-1):
                    denied=push('Another message')
                    self.assertEqual(denied.json['reason'],'chat_cooldown')
                    self.assertEqual(denied.json['remaining'],1)
                denied=push('Another message')
                self.assertEqual(denied.status_code,429)
                self.assertEqual(denied.json['reason'],'chat_speed_suspended')
                self.assertEqual(denied.json['remaining'],1800)
            details=client.get('/api/social',query_string={'target':recipient})
            self.assertTrue(details.json['chat_suspended'])
            self.assertEqual(client.get('/api/state').json['collaborator'],True)
            with m.closing(m.db()) as c,c:
                c.execute('DELETE FROM state WHERE name=?',('chat_send_throttle:'+sender,))
                c.execute('UPDATE direct_messages SET created=? WHERE sender=?',(time.time()-2,sender))
            self.assertEqual(push('Sending works again.').status_code,200)

    def test_robotics_programs_scope_numbers_notes_and_awards(self):
        from portfolio_hub.features import ftc_challenges as robotics
        from copy import deepcopy
        m=self.m
        teams=[]
        for code,field in [('ftc','controls'),('frc','impact'),('fll','missions')]:
            info=dict(number='91822',season='Season',summary='Robot',pdf='',notes={field:'Test results'})
            section=dict(id='custom_'+code,title='Our team',private=False,items=[],ftcTeam=info)
            teams.append(dict(id='test_'+code,kind='group',template=code+'-team',banner={'title':'Our team'},customSections=[section]))
        self.assertTrue(m.valid_draft({'portfolios':teams}))
        for team in teams:
            self.assertEqual(robotics.unique_claims([team,dict(team,id='other-team')]),team['template']=='ftc-team')
            changed=deepcopy(team)
            robotics.profile(changed)['number']='100'
            self.assertFalse(robotics.same_team(team,changed))
            robotics.profile(changed)['notes']={'unsupported':'Not allowed'}
            self.assertFalse(m.valid_draft({'portfolios':[changed]}))
        self.seed(True)
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        m.put('draft',{'portfolios':teams})
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.platform_tables(c)
            robotics.tables(c)
            for team in teams:
                c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(team['id'],'owner'))
        for team in teams:
            payload=dict(portfolio=team['id'],action='award',name='Team award',count=2,evidence='https://www.firstinspires.org/')
            self.assertEqual(self.client.post('/api/ftc-team',json=payload).status_code,403)
            res=self.client.post('/api/ftc-team',json=payload,headers={'X-CSRF-Token':'test-csrf'})
            self.assertEqual(res.status_code,200,res.data[:150])
            self.assertEqual(self.client.get('/api/ftc-team?portfolio='+team['id']).json['program'],robotics.program(team))
        with m.closing(m.db()) as c,c:
            robotics.public_awards(c,teams)
            self.assertFalse(any('ftcAwardSummary' in team for team in teams))
            c.execute("UPDATE ftc_awards SET status='approved' WHERE pid='test_frc'")
            robotics.public_awards(c,teams)
            self.assertEqual([x.get('ftcAwardSummary') for x in teams],[None,[dict(name='Team award',count=2)],None])
            c.execute("DELETE FROM ftc_awards WHERE pid IN ('test_ftc','test_frc','test_fll')")
            c.execute("DELETE FROM portfolio_owners WHERE pid IN ('test_ftc','test_frc','test_fll')")

    def test_first_maker_and_member_entitlements(self):
        m=self.m
        self.seed(True)
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        maker=self.make_creator_session('first-maker')
        member=self.make_creator_session('first-helper')
        teams=[dict(id='first'+code,template=code+'-team',kind='group',banner={'title':'Our team'},projects=[],customSections=[
            dict(id='custom_team',title='Team',private=False,items=[],ftcTeam=dict(number='142',season='Season',summary='Robot',pdf=''))]) for code in ('ftc','frc','fll')]
        m.put('draft',dict(portfolios=teams))
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.workspace_tables(c)
            c.execute("INSERT INTO account_presets VALUES ('first-helper','first_member')")
            for p in teams:
                c.execute("INSERT INTO portfolio_owners VALUES (?,'first-maker')",(p['id'],))
                c.execute("INSERT INTO portfolio_members VALUES (?,'first-helper','Member','[]')",(p['id'],))
        for p in teams:
            resp=maker.post('/api/ftc-team',json=dict(action='maker',portfolio=p['id'],email='team@example.org',evidence='https://example.org/team'),
                            headers={'X-CSRF-Token':'first-maker-csrf'})
            self.assertEqual(resp.status_code,200,resp.data[:160])
            with m.closing(m.db()) as c:
                i=c.execute("SELECT id FROM ftc_awards WHERE pid=?",(p['id'],)).fetchone()[0]
            resp=self.client.post('/management/ftc-awards',data=dict(csrf='test-csrf',id=i,action='approved',confirmed='1'))
            self.assertEqual(resp.status_code,303,resp.data[:160])
        with m.closing(m.db()) as c,c:
            self.assertEqual(m.account_quota(c,'first-helper'),0)
            self.assertEqual(m.account_quota(c,'first-maker'),2_000_000_000)
            self.assertFalse(m.first_roles.badges(c,set()))
            self.assertIn('Verified FTC Team Maker',m.first_roles.badges(c)['first-maker'])
            m.first_roles.transfer(c,'firstftc')
            self.assertNotIn('Verified FTC Team Maker',m.first_roles.badges(c)['first-maker'])
            c.rollback()
        result=member.get('/api/workspace-discovery').json
        self.assertEqual(result['firstPrograms'],['FLL','FRC','FTC'])
        self.assertEqual(len(result['firstBadges']),3)
        response=maker.post('/api/portfolio-access',json=dict(action='position',portfolio='firstftc',kid='first-helper',position='Driver'),
                            headers={'X-CSRF-Token':'first-maker-csrf'})
        self.assertEqual(response.status_code,200,response.data[:150])
        rows=maker.get('/api/portfolio-access?portfolio=firstftc').json['members']
        self.assertTrue(any(x['position']=='Driver' and x['name']=='Same name' for x in rows))
        for n in range(4):
            resp=member.put('/api/own-portfolio',json=dict(portfolio=dict(id='firstshare'+str(n),kind='personal',projects=[],banner={'title':'Notes'}),revision='new'),
                            headers={'X-CSRF-Token':'first-helper-csrf'})
            self.assertEqual(resp.status_code,200 if n<3 else 409,resp.data[:120])

    def test_first_mentor_and_activation(self):
        m=self.m
        self.seed(True)
        mentor=self.make_creator_session('adultcoach')
        other=self.make_creator_session('othercoach')
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        team=dict(id='mentor-team',template='ftc-team',kind='group',projects=[dict(id='one'),dict(id='two')])
        m.put('draft',dict(portfolios=[team]))
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
            m.safety_tables(c)
            c.execute("INSERT INTO portfolio_owners VALUES ('mentor-team','owner')")
        headers={'X-CSRF-Token':'test-csrf'}
        created=self.client.post('/api/team-activation-key',json=dict(portfolio='mentor-team',label='Driver',preset='collaborator'),headers=headers)
        self.assertEqual(created.status_code,200)
        with m.closing(m.db()) as c,c:
            kid=created.json['id']
            self.assertEqual(m.account_preset(c,kid),'first_member')
            m.join_first_team(c,kid,time.time())
            self.assertEqual(c.execute("SELECT role FROM portfolio_members WHERE kid=?",(kid,)).fetchone()[0],'Member')
        payload=dict(action='send',portfolio='mentor-team',target='adultcoach',role='Mentor',projects=['one'])
        self.assertEqual(self.client.post('/api/team-invitations',json=payload,headers=headers).status_code,403)
        resp=self.client.post('/api/team-invitations',json=dict(payload,confirmed=True),headers=headers)
        self.assertEqual(resp.status_code,200,resp.data[:160])
        invitation=resp.json['mentor_link'].split('#mentor=')[1]
        def accept(client=mentor,user='adultcoach'):
            return client.post('/api/team-invitations',json=dict(action='accept',id=invitation,confirmed=True),headers={'X-CSRF-Token':user+'-csrf'})
        self.assertEqual(accept(other,'othercoach').status_code,403)
        self.assertEqual(accept().status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute("INSERT INTO age_profiles(kid,adult) VALUES ('adultcoach',1)")
        self.assertEqual(accept().status_code,200)
        self.assertNotEqual(accept().status_code,200)
        summary=mentor.get('/api/collaboration').json['portfolios']
        self.assertEqual([j['id'] for j in summary[0]['projects']],['one'])
        with m.closing(m.db()) as c,c:
            m.profile_review.tables(c)
            c.execute("INSERT INTO sensitive_portfolios VALUES ('mentor-team','owner',0)")
            c.execute("INSERT INTO portfolio_members VALUES ('mentor-team','othercoach','Member','[]')")
        self.assertFalse(other.get('/api/collaboration').json['portfolios'])
        with m.closing(m.db()) as c,c:
            r=('adultcoach','Coach','[]',1)
            self.assertEqual(m.scoped_portfolios(c,r,{'portfolios':[team]})[0]['projects'],[dict(id='one')])
            c.execute("UPDATE age_profiles SET adult=0 WHERE kid='adultcoach'")
            self.assertFalse(m.portfolio_roles(c,r))

    def test_ftc_numbers_wait_for_review_and_archive_links_require_membership(self):
        m=self.m
        self.seed(True)
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        m.put('draft',{'portfolios':[]})
        clients={k:self.make_creator_session(k) for k in ('alpha','bravo','charlie')}
        with m.closing(m.db()) as c,c:
            m.policy_record(c,'owner')
        def team(pid,num='80800',template='ftc-team'):
            return dict(id=pid,template=template,kind='group' if template=='ftc-team' else 'individual',banner={'title':'Robot'},
                        projects=[],customSections=[dict(id='custom_team',title='Team',private=False,items=[],
                        ftcTeam=dict(number=num,season='2026',summary='Robot',pdf=''))])
        def create(k,p):
            return clients[k].put('/api/own-portfolio',json=dict(portfolio=p,revision='new'),headers={'X-CSRF-Token':k+'-csrf'})
        def apply(k,**extra):
            return clients[k].post('/api/ftc-team',json=dict(action='maker',portfolio='team'+k,evidence='https://example.org/team',**extra),
                                   headers={'X-CSRF-Token':k+'-csrf'})
        def decision(k,action):
            with m.closing(m.db()) as c:
                rid=c.execute("SELECT id FROM ftc_awards WHERE pid=? AND status='pending'",('team'+k,)).fetchone()[0]
            return self.client.post('/management/ftc-awards',data=dict(csrf='test-csrf',id=rid,action=action,confirmed='1'))
        self.assertEqual(m.app.test_client().get('/api/ftc-number?number=80800').status_code,403)
        for k in ('alpha','bravo'):
            response=create(k,team('team'+k))
            self.assertEqual(response.status_code,200,response.data[:200])
            self.assertEqual(apply(k).status_code,400)
            self.assertEqual(apply(k,email='review@example.org',discord='team_contact').status_code,200)
            revision=clients[k].get('/api/my-publication').json['portfolios'][0]['revision']
            published=clients[k].post('/api/my-publication',json=dict(action='publish',portfolio='team'+k,
                revision=revision,visibility='public'),headers={'X-CSRF-Token':k+'-csrf'})
            self.assertEqual(published.status_code,200,published.data[:160])
        self.assertFalse(clients['alpha'].get('/api/ftc-number?number=80800').json['taken'])
        self.assertEqual(create('alpha',team('another','80801')).status_code,409)
        self.assertNotIn(b'team_contact',self.client.get('/management/ftc-awards').data)
        with m.closing(m.db()) as c:
            self.assertNotIn('team_contact',c.execute("SELECT evidence FROM ftc_awards WHERE pid='teamalpha'").fetchone()[0])
        self.assertIn(b'team_contact',decision('alpha','review-contact').data)
        self.assertEqual(decision('alpha','approved').status_code,303)
        self.assertTrue(clients['alpha'].get('/api/ftc-number?number=80800').json['taken'])
        self.assertEqual(decision('bravo','approved').status_code,409)
        for k in ('alpha','bravo'):
            shared=m.app.test_client().get('/api/shared-portfolio?portfolio=team'+k)
            self.assertEqual(shared.status_code,200)
            self.assertEqual(shared.json['portfolio'].get('ftcVerified',False),k=='alpha')
            self.assertNotIn(b'team_contact',shared.data)
        self.assertEqual(create('charlie',team('third')).status_code,409)
        self.assertEqual(create('charlie',team('past',template='ftc-archive')).status_code,200)
        self.assertEqual(create('alpha',team('pastalpha',template='ftc-archive')).status_code,200)
        custom=team('extra',template='engineering')
        custom['customSections'][0]['ftcTeam']['linkTeam']=True
        self.assertEqual(create('charlie',custom).status_code,200)
        with m.closing(m.db()) as c,c:
            self.assertEqual(c.execute("SELECT evidence FROM ftc_awards WHERE pid='teamalpha'").fetchone()[0],'')
            archive=team('past',template='ftc-archive')
            portfolio=team('teamalpha')
            archive.update(ftcLinks={'80800':'fake'},ftcVerified=True)
            m.ftc_challenges.public_connections(c,[portfolio,archive,custom])
            self.assertTrue(portfolio['ftcVerified'])
            self.assertNotIn('ftcLinks',archive)
            self.assertNotIn('ftcVerified',archive)
            self.assertNotIn('ftcLinks',custom)
            c.execute("INSERT INTO portfolio_members VALUES ('teamalpha','charlie','Member','[]')")
            m.ftc_challenges.public_connections(c,[portfolio,archive,custom])
            self.assertEqual(archive['ftcLinks'],{'80800':'teamalpha'})
            self.assertEqual(custom['ftcLinks'],archive['ftcLinks'])
            m.ftc_challenges.public_connections(c,[archive])
            self.assertNotIn('ftcLinks',archive)
            c.execute("UPDATE portfolio_members SET role='Removed' WHERE pid='teamalpha'")
            m.ftc_challenges.public_connections(c,[portfolio,custom])
            self.assertNotIn('ftcLinks',custom)

    def test_owner_can_publish_and_remove_discord_community_link(self):
        m = self.m
        self.seed(True)
        self.addCleanup(m.put, m.DISCORD_COMMUNITY_SETTING, m.get(m.DISCORD_COMMUNITY_SETTING))
        path = '/server-management'
        invite = 'https://discord.gg/nexovia-test'
        fields = {'csrf': 'test-csrf', 'section': 'discord-community', 'invite': invite}
        guest = m.app.test_client()
        self.assertNotEqual(guest.post(path, data=fields).status_code, 303)
        self.assertEqual(self.client.post(path, data={**fields, 'invite': 'https://discord.gg.example.org/fake'}).status_code, 400)
        self.assertEqual(self.client.post(path, data={**fields, 'csrf': 'invalid'}).status_code, 403)
        self.assertEqual(self.client.post(path, data=fields).status_code, 303)
        self.assertIn(invite.encode(), guest.get('/about').data)
        self.assertIn(b'Clear Discord link', self.client.get(path).data)
        self.assertEqual(self.client.post(path, data={**fields, 'discord_action': 'clear'}).status_code, 303)
        self.assertNotIn(b'>Clear Discord link</button>', self.client.get(path).data)
        self.assertNotIn(b'Open Discord community', guest.get('/about').data)

    def test_security_signals_persist_and_keep_categories_separate(self):
        import sqlite3
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from portfolio_hub.web.security_signals import SecuritySignals
        from portfolio_hub.web.monitor import Monitor

        with TemporaryDirectory() as root:
            file = Path(root) / 'signals.db'
            def connect():
                return sqlite3.connect(file)
            with self.m.closing(connect()) as conn, conn:
                conn.execute('CREATE TABLE state (name TEXT PRIMARY KEY, value TEXT)')
            signals = SecuritySignals(connect)
            monitor = Monitor(root, {'threshold': 50}, signals=signals)
            monitor.update_admission(1, 2, 60, True)
            monitor.update_admission(8, 2, 60, True)
            self.assertFalse(monitor.enter())
            self.assertFalse(monitor.enter())
            signals.record('owner_password')
            signals.flush()
            signals.flush()
            with self.m.closing(connect()) as conn:
                counts = {row['label']: row['count'] for row in SecuritySignals(connect).summary(conn)}
            self.assertEqual(counts['Suspected DDoS pauses'], 1)
            self.assertEqual(counts['Requests blocked during suspected DDoS'], 2)
            self.assertEqual(counts['Failed owner password checks'], 1)
            self.assertEqual(counts['Failed account two-factor checks'], 0)
        self.assertNotEqual(self.m.app.test_client().get('/server-management').status_code, 200)

    def test_optional_supervised_group_sharing(self):
        import json
        m=self.m
        self.seed(True)
        flags=patch.dict(m.app.config,SUPERVISED_SHARING=True,PRIVATE_PREVIEW=True)
        flags.start()
        self.addCleanup(flags.stop)
        for key in ('draft','public',m.supervised_sharing.KEY,m.supervised_sharing.LEGACY_KEY):
            self.addCleanup(m.put,key,m.get(key) or {})
        maker=self.make_creator_session('sharing-maker')
        moderator=self.make_creator_session('sharing-moderator')
        member=self.make_creator_session('sharing-member')
        pid='sharing-group'
        group=dict(id=pid,template='development-team',kind='group',banner={'title':'Robots','subtitle':'A shared group project.'},
                   projects=[],customSections=[dict(id='custom_team',title='Private details',private=True,items=[
                       dict(title='Private history',text='Keep this out of the public summary')])])
        unrelated=dict(id='unrelated-group',template='development-team',kind='group',banner={'title':'Unrelated group'},
                       projects=[],customSections=[])
        m.put('draft',{'portfolios':[group,unrelated]})
        m.put('public',{'portfolios':[group,unrelated]})
        self.assertIsNone(m.supervised_sharing.summary(dict(group,banner={'title':'Robots','subtitle':'mail member@example.org'})))
        with m.closing(m.db()) as c,c:
            m.supervised_sharing_tables(c);m.policy_record(c,'owner');m.safety_tables(c);m.social_tables(c);m.visibility_tables(c)
            c.execute("INSERT INTO portfolio_owners VALUES (?,'sharing-maker')",(pid,))
            c.execute("INSERT INTO portfolio_visibility VALUES (?,'public','test')",(pid,))
            c.execute("INSERT INTO portfolio_owners VALUES ('unrelated-group','sharing-maker')")
            c.execute("INSERT INTO portfolio_visibility VALUES ('unrelated-group','public','test')")
            c.execute("INSERT INTO friends VALUES ('sharing-maker','sharing-member','sharing-maker',1)")
        def command(client,kid,action,**kw):
            return client.post('/supervised-sharing',data=dict(csrf='test-csrf' if client==self.client else 'sharing-'+kid+'-csrf',action=action,confirm='yes',**kw))
        def appoint():
            return command(self.client,'','nominate',pid=pid,moderator='sharing-moderator')
        def view():
            return m.app.test_client().get('/api/shared-portfolio?portfolio='+pid)
        def view_unrelated():
            return m.app.test_client().get('/api/shared-portfolio?portfolio=unrelated-group')
        def post(client,kid,path,**kw):
            return client.post('/api/'+path,json=kw,headers={'X-CSRF-Token':'sharing-'+kid+'-csrf'})
        self.assertEqual(view().status_code,200)
        self.assertEqual(view_unrelated().status_code,200)
        self.assertEqual(appoint().status_code,403)
        with m.closing(m.db()) as c,c:
            c.execute("INSERT INTO age_profiles(kid,adult) VALUES ('sharing-moderator',1)")
        self.assertEqual(appoint().status_code,303)
        self.assertEqual(post(maker,'maker','team-activation-key',portfolio=pid,preset='collaborator',label='Test').status_code,403)
        self.assertEqual(view().status_code,404)
        self.assertEqual(view_unrelated().status_code,200)
        self.assertIn(b'adult-supervised sharing',maker.get('/guide').data)
        self.assertIn(b'Confirm your moderation role',moderator.get('/supervised-sharing').data)
        self.assertEqual(maker.get('/supervised-sharing').status_code,200)
        self.assertNotEqual(m.app.test_client().get('/supervised-sharing').status_code,200)
        self.assertEqual(maker.get('/ftc-pilot').status_code,200)
        self.assertEqual(command(member,'member','accept').status_code,403)
        self.assertEqual(command(moderator,'moderator','accept').status_code,303)
        self.assertNotEqual(view().status_code,200)
        panel=moderator.get('/supervised-sharing')
        self.assertIn(b'Summary sharing controls',panel.data)
        self.assertNotIn(b'Private history',panel.data)
        version=m.supervised_sharing.stamp(m.supervised_sharing.summary(group))
        self.assertEqual(command(moderator,'moderator','approve',version='wrong').status_code,409)
        self.assertEqual(command(moderator,'moderator','approve',version=version).status_code,303)
        self.assertEqual(view().status_code,404)
        def shared(client):
            return client.get('/api/shared-portfolio?portfolio='+pid)
        self.assertEqual(shared(member).status_code,404)
        self.assertFalse(member.get('/api/shareable?portfolio='+pid).json['available'])
        self.assertEqual(member.get('/api/team-presentation?portfolio='+pid).status_code,404)
        self.assertIn(b'Request public sharing',maker.get('/supervised-sharing').data)
        self.assertNotIn(b'Sponsors and scouts',self.client.get('/supervised-sharing').data)
        guest=m.app.test_client()
        self.assertEqual(guest.get('/sharing/read').status_code,200)
        self.assertEqual(guest.get('/ftc/read').status_code,200)
        with guest.get('/assets/supervised-read.js') as script:self.assertEqual(script.status_code,200)
        def read(token):
            return guest.get('/sharing/read',headers={'X-Share-Read':token})
        self.assertEqual(read('a'*64).status_code,404)
        def issue():
            self.assertEqual(command(maker,'maker','request-link',risk='yes',version=version).status_code,303)
            self.assertEqual(command(moderator,'moderator','approve-link',risk='yes',version=version).status_code,303)
            link=maker.get('/api/shareable?portfolio='+pid).json['readLink']
            self.assertIn(link.encode(),maker.get('/supervised-sharing').data)
            return link.split('#')[1]
        self.assertEqual(command(moderator,'moderator','approve-link',risk='yes',version=version).status_code,409)
        token=issue()
        self.assertEqual(read(token).json,dict(title='Robots',summary='A shared group project.'))
        self.assertEqual(view().status_code,404)
        self.assertFalse(member.get('/api/shareable?portfolio='+pid).json['available'])
        self.assertEqual(command(maker,'maker','revoke-link').status_code,303)
        self.assertEqual(read(token).status_code,404)
        next_token=issue()
        self.assertNotEqual(token,next_token)
        self.assertEqual(read(token).status_code,404)
        normal=dict(id='sharingregular',template='blank',kind='personal',banner={'title':'Normal work'},projects=[],customSections=[])
        with m.closing(m.db()) as c,c:
            c.execute("INSERT INTO portfolio_owners VALUES ('sharingregular','sharing-maker')")
            c.execute("INSERT INTO portfolio_visibility VALUES ('sharingregular','public','test')")
        m.put('public',{'portfolios':[group,normal,unrelated]})
        self.assertIn(b'Normal work',guest.get('/api/discovery').data)
        self.assertIn(b'Unrelated group',guest.get('/api/discovery').data)
        self.assertEqual(guest.get('/api/shared-portfolio?portfolio=sharingregular').status_code,200)
        res=post(maker,'maker','team-invitations',action='send',role='Member',target='sharing-member',portfolio=pid,projects=[])
        self.assertEqual(res.status_code,200,res.data[:120])
        invite=member.get('/api/team-invitations').json['items'][0]['id']
        def accept():
            return post(member,'member','team-invitations',action='accept',id=invite)
        self.assertEqual(accept().status_code,403)
        self.assertEqual(command(moderator,'moderator','join',invite=invite).status_code,303)
        self.assertEqual(accept().status_code,200)
        self.assertIn(b'A shared group project.',member.get('/api/workspace-discovery').data)
        self.assertEqual(post(member,'member','social',action='post',target='sharing-maker',body='Hi').status_code,403)
        def message():
            return post(member,'member','team-chat?portfolio='+pid,action='post',body='Gear ratio test')
        with m.closing(m.db()) as c:
            chat_policy={**m.security_policy(c),'member_seconds':0}
        with patch.object(m,'security_policy',return_value=chat_policy):
            self.assertEqual(message().status_code,200)
        self.assertIn(b'Gear ratio test',moderator.get('/supervised-sharing').data)
        self.assertEqual(command(moderator,'moderator','approve-public',risk='yes',version=version).status_code,409)
        self.assertEqual(command(maker,'maker','request-public',risk='yes',version=version).status_code,303)
        self.assertEqual(view().status_code,404)
        self.assertEqual(command(moderator,'moderator','approve-public',risk='yes',version=version).status_code,303)
        self.assertEqual(view().status_code,200)
        self.assertNotIn(b'Private history',view().data)
        group['banner']['title']='Changed'
        m.put('public',{'portfolios':[group]})
        self.assertNotEqual(view().status_code,200)
        self.assertEqual(read(next_token).status_code,404)
        self.assertEqual(command(moderator,'moderator','stop').status_code,303)
        with patch.object(m,'security_policy',return_value=chat_policy):
            self.assertEqual(message().status_code,200)
        self.assertEqual(view().status_code,200)
        with m.closing(m.db()) as c,c:
            c.execute('DELETE FROM state WHERE name=?',(m.supervised_sharing.KEY,))
            c.execute('INSERT INTO state VALUES (?,?)',(m.supervised_sharing.LEGACY_KEY,json.dumps(
                dict(pid=pid,maker='sharing-maker',coach='sharing-moderator',accepted=time.time()))))
            migrated=m.supervised_sharing.read_record(c)
            self.assertEqual(migrated['coach'],'sharing-moderator')
            self.assertIsNotNone(c.execute('SELECT 1 FROM state WHERE name=?',(m.supervised_sharing.KEY,)).fetchone())
            self.assertIsNone(c.execute('SELECT 1 FROM state WHERE name=?',(m.supervised_sharing.LEGACY_KEY,)).fetchone())

    def test_ftc_contact_needs_current_membership_and_public_approved_target(self):
        from portfolio_hub.features import ftc_challenges as ftc
        m=self.m
        self.seed(True)
        self.addCleanup(m.put,'draft',m.get('draft') or {})
        teams=[dict(id='network'+n,kind='group',template='ftc-team',customSections=[
            dict(ftcTeam=dict(number=n,season='',summary='',pdf=''))]) for n in ('111','222')]
        m.put('draft',dict(portfolios=teams))
        member=self.make_creator_session('network-member')
        staff=self.make_creator_session('network-staff',('inbox',))
        target=self.make_creator_session('network-creator')
        with m.closing(m.db()) as c,c:
            ftc.tables(c)
            m.policy_record(c,'owner')
            c.executemany('INSERT INTO portfolio_owners VALUES (?,?)',[('network111','owner'),('network222','network-creator')])
            c.execute("INSERT INTO portfolio_members VALUES ('network111','network-member','Collaborator','[]')")
        def request(client,key,pid,action='contact'):
            return client.post('/api/ftc-team',json=dict(action=action,portfolio=pid,evidence='https://example.org/contact'),
                               headers={'X-CSRF-Token':key})
        def contact(client=member,key='network-member-csrf'):
            return client.post('/api/ftc-contact',json={'portfolio':'network222'},headers={'X-CSRF-Token':key})
        self.assertEqual(request(member,'network-member-csrf','network111').status_code,403)
        self.assertEqual(request(self.client,'test-csrf','network111').status_code,200)
        self.assertEqual(request(target,'network-creator-csrf','network222').status_code,200)
        self.assertEqual(member.get('/api/workspace-discovery').json['ftcTeams'],['111'])
        self.assertEqual(contact().status_code,403)
        self.assertIn(b'Contact request',staff.get('/management/ftc-awards').data)
        with m.closing(m.db()) as c:
            ids=list(c.execute("SELECT id FROM ftc_awards WHERE pid IN ('network111','network222')"))
        for rid, in ids:
            form=dict(id=rid,action='approved',csrf='network-staff-csrf')
            self.assertEqual(staff.post('/management/ftc-awards',data=form).status_code,400)
            self.assertEqual(staff.post('/management/ftc-awards',data=dict(form,confirmed='1')).status_code,303)
        self.assertEqual(contact().status_code,403)
        with patch.object(m,'visible_snapshot',return_value=dict(portfolios=teams)):
            self.assertEqual(contact().json['url'],'https://example.org/contact')
            self.assertEqual(contact(staff,'network-staff-csrf').status_code,403)
            with m.closing(m.db()) as c,c:
                c.execute("UPDATE portfolio_members SET role='Removed' WHERE pid='network111'")
            self.assertEqual(contact().status_code,403)
            self.assertEqual(contact(self.client,'test-csrf').status_code,200)
            self.assertEqual(request(target,'network-creator-csrf','network222','withdraw_contact').status_code,200)
            self.assertEqual(contact(self.client,'test-csrf').status_code,403)
        with m.closing(m.db()) as c,c:
            for table in ('ftc_awards','portfolio_members','portfolio_owners'):
                c.execute("DELETE FROM "+table+" WHERE pid IN ('network111','network222')")

    def test_ftc_sponsorship_is_disabled(self):
        creator=self.make_creator_session('offer-creator')
        guest=self.m.app.test_client()
        self.assertEqual(guest.get('/ftc/sponsor/offerteam').status_code,404)
        self.assertEqual(guest.get('/sponsors').status_code,404)
        self.assertNotIn('sponsors',guest.get('/api/discovery').json)
        self.assertNotIn('sponsorTeams',guest.get('/api/discovery').json)
        team=dict(id='offerteam',kind='group',template='ftc-team',
                  customSections=[dict(ftcTeam=dict(number='31231',season='Season',summary='Robot',pdf=''))])
        self.addCleanup(self.m.put,'draft',self.m.get('draft') or {'portfolios':[]})
        self.m.put('draft',{'portfolios':[team]})
        with self.m.closing(self.m.db()) as c,c:
            c.execute("INSERT INTO portfolio_owners VALUES ('offerteam','offer-creator')")
        response=creator.get('/api/ftc-team?portfolio=offerteam')
        self.assertEqual(response.status_code,200)
        self.assertNotIn('offers',response.json)
        self.assertEqual(creator.post('/api/ftc-team',
            headers={'X-CSRF-Token':'offer-creator-csrf'},
            json={'portfolio':'offerteam','action':'offers','enabled':True}).status_code,400)

    def test_profile_api_does_not_expose_business_or_supporter_controls(self):
        creator=self.make_creator_session('profile-sharing-only')
        response=creator.get('/api/personal-profile')
        self.assertEqual(response.status_code,200)
        for field in ('business','sponsored','plan','show_support'):
            self.assertNotIn(field,response.json)
        invalid=creator.put('/api/personal-profile',json={
            'visibility':'private','headline':'','bio':'','skills':'','featured':[],
            'business':True,
        },headers={'X-CSRF-Token':'profile-sharing-only-csrf'})
        self.assertEqual(invalid.status_code,400)

    def test_report_threads_are_separate_and_close_on_resolution(self):
        m=self.m
        a=self.make_creator_session('room-a')
        b=self.make_creator_session('room-b')
        mod=self.make_creator_session('room-mod',('inbox',))
        with m.closing(m.db()) as c,c:
            m.social_tables(c)
            c.execute("INSERT INTO message_reports(reporter,message,sender,body,reason,created) VALUES ('room-a',120001,'room-b','test','test',?)",(time.time(),))
        def room(client):
            return next(r['id'] for r in client.get('/api/team-notifications').json['special'] if 'Chat' in r['title'])
        ra,rb=room(a),room(b)
        self.assertNotEqual(ra,rb)
        url='/api/private-room?room='+ra
        self.assertEqual(b.get(url).status_code,403)
        self.assertEqual(a.post(url,json=dict(action='post',body='Hi')).status_code,403)
        self.assertEqual(mod.post(url,json=dict(action='post',body='Can you clarify?'),headers={'X-CSRF-Token':'room-mod-csrf'}).status_code,200)
        self.assertEqual(a.get(url).json['items'][0]['author'],'Nexovia Hub moderation')
        self.assertEqual(b.get('/api/private-room?room='+rb).json['items'],[])
        self.assertEqual(a.get('/api/notification-counts').json['rooms'][ra],1)
        with m.closing(m.db()) as c,c:
            c.execute("DELETE FROM message_reports WHERE reporter='room-a'")
            m.outreach.cleanup(c,m.app.secret_key)
        self.assertEqual(a.get(url).status_code,403)
        self.assertEqual(mod.get(url).status_code,403)

    def test_ftc_claims_and_optional_downloads(self):
        from portfolio_hub.features import ftc_challenges, media_downloads
        pdf='/media/pdf/'+'a'*40+'.pdf'
        ftc={'number':'12345','season':'2026','summary':'My team','pdf':pdf,'allowDownload':True}
        section={'id':'custom_ftc','title':'FTC team','private':False,'items':[],'ftcTeam':ftc}
        portfolio={'id':'team-ftc-1','kind':'group','template':'ftc-team','banner':{'title':'Robotics'},
                   'customSections':[section]}
        self.assertTrue(self.m.valid_draft({'portfolios':[portfolio]}))
        self.assertTrue(ftc_challenges.unique_claims([portfolio,dict(portfolio,id='team-ftc-2')]))
        self.assertTrue(media_downloads.allowed(portfolio,pdf))
        ftc['allowDownload']=False
        self.assertFalse(media_downloads.allowed(portfolio,pdf))

    def test_vault_checks_are_owner_only_and_isolated(self):
        m=self.m
        def run(**extra):
            return self.client.post('/api/owner-checks',headers={'X-CSRF-Token':'test-csrf'},
                                    json=dict(suite='vault',code='123456',**extra))
        self.assertEqual(run().status_code,403)
        self.seed(True)
        with m.closing(m.db()) as c,c:
            c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",
                      (m.mfa_cipher().encrypt(b'JBSWY3DPEHPK3PXP').decode(),))
        with patch.object(m,'policy_accepted',return_value=True), patch.object(m,'mail_send') as send:
            self.assertEqual(run(record='forbidden').status_code,400)
            with patch('portfolio_hub.features.testing_centre.run_signup_races',side_effect=AssertionError):
                with patch('portfolio_hub.features.testing_centre.check_backup_recovery',side_effect=AssertionError):
                    import base64, hmac, struct
                    step=int(time.time()//30)
                    digest=hmac.digest(base64.b32decode('JBSWY3DPEHPK3PXP'),struct.pack('>Q',step),'sha1')
                    code=str((struct.unpack_from('>I',digest,digest[-1]&15)[0]&0x7fffffff)%1000000).zfill(6)
                    def submit():
                        return self.client.post('/api/owner-checks',headers={'X-CSRF-Token':'test-csrf'},
                                                json=dict(suite='vault',code=code))
                    response=submit()
                    self.assertEqual(response.status_code,200)
                    self.assertTrue(response.cache_control.no_store)
                    report=response.get_json()
                    self.assertGreaterEqual(len(report['checks']),13)
                    self.assertTrue(all(r['passed'] for r in report['checks']))
                    self.assertFalse(report['examples'])
                    self.assertNotIn(b'example.invalid',response.data)
                    self.assertNotIn(b'local sample',response.data)
                    self.assertEqual(submit().status_code,403)
            send.assert_not_called()

    def test_security_intro_after_mfa_only_once(self):
        m=self.m
        self.export_actor('intro-mfa')
        def login():
            visitor=m.app.test_client()
            visitor.get('/sign-in')
            with visitor.session_transaction() as state:token=state['csrf']
            response=visitor.post('/sign-in',data=dict(csrf=token,username='intro-mfa',
                                  password='temporary-password',replace_session='1'))
            return visitor,response.location
        visitor,path=login()
        self.assertEqual(path,'/sign-in/security')
        with visitor.session_transaction() as state:token=state['csrf']
        self.assertEqual(visitor.post(path,data=dict(csrf=token)).location,'/two-factor')
        with m.closing(m.db()) as c:
            self.assertFalse(m.passkeys.introduced(c,'intro-mfa'))
        with patch.object(m,'mfa_step',return_value=123):
            response=visitor.post('/two-factor',data=dict(csrf=token,code='123456'))
        self.assertEqual(response.location,path)
        with visitor.session_transaction() as state:token=state['csrf']
        self.assertEqual(visitor.post(path,data=dict(csrf=token)).status_code,303)
        with m.closing(m.db()) as c:
            self.assertTrue(m.passkeys.introduced(c,'intro-mfa'))
        visitor,path=login()
        self.assertNotIn(path,(None,'/sign-in/security'))
        self.assertEqual(visitor.get('/').location,'/two-factor')

    def test_regular_passkey_does_not_replace_required_mfa(self):
        from portfolio_hub import passkeys
        m=self.m
        client=self.make_creator_session('regular-key')
        with m.closing(m.db()) as c,c:
            m.mfa_tables(c)
            c.execute('INSERT INTO account_credentials VALUES (?,?,?)',
                      ('regular-key','regular-key',generate_password_hash('regular-password')))
        path='/two-factor?passkey=1'
        blocked=client.get(path)
        self.assertNotIn(b'Create passkey',blocked.data)
        self.assertIn(b'Before setting up a passkey',blocked.data)
        for action in ('passkey-start-add','passkey-add'):
            self.assertEqual(client.post(path,data=dict(csrf='regular-key-csrf',action=action)).status_code,403)
        self.assertNotEqual(client.post('/sign-in/security',data=dict(csrf='regular-key-csrf')).location,'/collaborator')
        visitor=m.app.test_client()
        visitor.get('/sign-in')
        with visitor.session_transaction() as state:token=state['csrf']
        body=dict(username='regular-key',password='regular-password',replace_session='1')
        with patch.object(m,'first_birthday_prompt',return_value=False):
            response=visitor.post('/sign-in?portfolio=example',data=dict(body,csrf=token))
        self.assertEqual(response.location,'/sign-in/security')
        self.assertEqual(visitor.get('/').location,'/sign-in/security')
        self.assertIn(b'Continue',visitor.get(response.location).data)
        self.assertEqual(visitor.post(response.location,data=dict(csrf='bad')).status_code,403)
        with visitor.session_transaction() as state:token=state['csrf']
        self.assertEqual(visitor.post(response.location,data=dict(csrf=token)).location,'/?portfolio=example')
        client=visitor
        page=client.get(path)
        self.assertIn(b'Current password',page.data)
        self.assertIn(b'Create passkey',page.data)
        self.assertNotIn(b'Fresh authenticator code',page.data)
        def post(**fields):
            return client.post(path,data=dict(csrf=token,**fields))
        self.assertEqual(post(action='passkey-start-add').status_code,200)
        self.assertIn(b'Check your current password',post(action='passkey-add',password='wrong').data)
        with m.closing(m.db()) as c,c:
            self.assertFalse(passkeys.read(c,'passkey:user:regular-key'))
            self.assertTrue(m.ordinary_passkey_allowed(c,'regular-key'))
            self.assertTrue(passkeys.introduced(c,'regular-key'))
            self.assertFalse(m.ordinary_passkey_allowed(c,'owner'))
            c.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',('regular-key','unused','new',-1,'[]'))
            self.assertFalse(m.ordinary_passkey_allowed(c,'regular-key'))
        guest=m.app.test_client()
        self.assertIn(b'Sign in with a passkey',guest.get('/sign-in').data)
        with guest.session_transaction() as state:token=state['csrf']
        body=dict(csrf=token,username='regular-key',replace_session='1')
        options=guest.post('/sign-in',data=dict(body,action='passkey-start')).json
        self.assertEqual(options['publicKey']['userVerification'],'required')
        with patch.object(passkeys,'complete') as complete:
            guest.post('/sign-in',data=dict(body,action='passkey-login'))
            complete.assert_not_called()
        with guest.session_transaction() as state:self.assertNotIn('access_sid',state)
        with m.closing(m.db()) as c:
            self.assertFalse(passkeys.read(c,passkeys.challenge('login:'+token)))

    def test_passkey_bound_to_session_and_generation(self):
        from portfolio_hub import passkeys
        m=self.m
        client=self.export_actor('passkey-fixture')
        route='/two-factor'
        def post(**fields):
            return client.post(route,data={'csrf':'passkey-fixture-csrf',**fields})
        with client.session_transaction() as browser:sid=browser['access_sid']
        self.assertNotIn(b'Create passkey',client.get(route).data)
        with m.closing(m.db()) as c,c:
            c.execute("INSERT INTO state VALUES ('security-intro:passkey-fixture','1')")
        self.assertIn(b'Create passkey',client.get(route).data)
        with patch.dict(os.environ,{'PUBLIC_DOMAIN':'portfolio.example'}):
            configured=post(action='passkey-start-add').json['publicKey']
        self.assertEqual(configured['rp']['id'],'portfolio.example')
        options=post(action='passkey-start-add').json['publicKey']
        self.assertEqual(options['authenticatorSelection']['userVerification'],'required')
        self.assertEqual(options['rp']['id'],'nexovia.example')
        self.assertNotEqual(options['challenge'],post(action='passkey-start-add').json['publicKey']['challenge'])
        self.assertEqual(post(action='passkey-add',code='wrong').status_code,200)
        with m.closing(m.db()) as c,c:
            scope='user:passkey-fixture'
            self.assertFalse(passkeys.available(c,scope,'gen'))
            self.assertFalse(passkeys.complete(c,scope,'gen','wrong-session',True))
            self.assertFalse(passkeys.complete(c,scope,'old-generation',sid,True))
            self.assertFalse(passkeys.read(c,passkeys.challenge(sid)))
        with client.session_transaction() as browser:browser.pop('mfa_verified')
        self.assertEqual(post(action='passkey-start-add').status_code,403)
        self.assertEqual(post(action='passkey-remove').status_code,403)
        self.assertEqual(post(action='passkey-start').status_code,403)

    def test_owner_checks(self):
        import base64, hmac, struct
        m=self.m
        url='/api/owner-checks'
        self.assertEqual(self.client.post(url,json={}).status_code,403)
        self.seed(True)
        key=secrets.token_bytes(20)
        encrypted=m.mfa_cipher().encrypt(base64.b32encode(key)).decode()
        with m.closing(m.db()) as c,c:
            c.execute("UPDATE mfa_accounts SET secret=? WHERE kid='owner'",(encrypted,))
        step=int(time.time()//30)
        digest=hmac.digest(key,struct.pack('>Q',step),'sha1')
        code=str((struct.unpack_from('>I',digest,digest[-1]&15)[0]&0x7fffffff)%1000000).zfill(6)
        with patch.object(m,'policy_accepted',return_value=True):
            self.assertEqual(self.client.post(url,json=dict(code=code)).status_code,403)
            def run():
                return self.client.post(url,json=dict(code=code),headers={'X-CSRF-Token':'test-csrf'})
            response=run()
            self.assertEqual(response.status_code,200,response.data)
            report=response.get_json()
            self.assertGreaterEqual(len(report['checks']),29)
            reported = {(row['account'],row['action']):row['actual'] for row in report['checks']}
            self.assertEqual(reported['School files','Classmate opening a private submission'],404)
            self.assertEqual(reported['School files','Suspended opening a private shared resource'],403)
            self.assertEqual(reported['Recovery','Restore an encrypted backup without carrying over the owner session'],
                             ['sqlite',[['draft','{}']]])
            self.assertEqual([row for row in report['checks'] if not row['passed']],[])
            self.assertEqual(run().status_code,403)
            self.assertNotEqual(report['run'],m.owner_checks()['run'])
            with m.closing(m.db()) as c:
                for table, in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                    name = '"' + table.replace('"','""') + '"'
                    self.assertFalse(any(report['run'] in str(tuple(row)) for row in c.execute('SELECT * FROM '+name)))

    def test_portal(self):
        self.assertEqual(self.client.get('/owner-portal/isolated-test-portal-for-regression-1234').status_code,200)

if __name__=='__main__':unittest.main()
