"""Delayed, account-bound export. Never persist an archive or a usable code."""
from contextlib import closing
from datetime import datetime, timezone
import hmac
import json
import secrets
import time
from zipfile import ZipFile, ZIP_STORED

from flask import abort, render_template, request, Response, session, stream_with_context
from werkzeug.security import check_password_hash

from .age_safety import private_birthday
from .storage_capacity import state_value
from ..web.origin import public_origin

PREFIX = 'personal-export:'
WAIT, WINDOW, CODE_TTL = 8*3600, 24*3600, 600

# Explicit fields only. Never dump a table, authentication state or other users' messages.
COLUMNS = {
    'access_keys': ('id','display,created,last_login,hours,status'),
    'account_credentials': ('kid','username'),
    'account_email': ('kid','address'),
    'account_presets': ('kid','preset'),
    'account_quotas': ('kid','bytes'),
    'age_profiles': ('kid','minor,adult,restrict_contact,restrict_publish'),
    'age_declarations': ('kid','category'),
    'professional_profiles': ('kid','profession,status,updated'),
    'profession_history': ('kid','profession,event,at'),
    'profession_consent': ('kid','profession,agreed'),
    'creator_qualification': ('kid','state,submitted,reviewed'),
    'content_preferences': ('kid','choices'),
    'sidebar_preferences': ('kid','ordering'),
    'social_safety': ('kid','policy,accepted'),
    'social_blocks': ('kid','target'),
    'community_votes': ('kid','pid,poll,choice'),
    'job_applications': ('applicant','position_title,portfolio_title,message,status,created'),
    'team_storage_requests': ('kid','mb,reason,created,status,approved_mb,decided'),
    'portfolio_members': ('kid','pid,role,projects'),
    'team_chat': ('kid','body,created'),
    'team_announcements': ('kid','body,created'),
    'staff_contact_messages': ('sender','body,created'),
    'direct_messages': ('sender','body,created'),
    'sale_messages': ('author','body,created'),
    'sale_listings': ('seller','title,description,cents,kind,items,active'),
    'sale_buy_requests': ('buyer','created,status'),
    'sale_terms_acceptance': ('seller','version,accepted'),
    'favourites': ('kid','pid'),
    'engagement_likes': ('visitor','portfolio'),
    'engagement_views': ('visitor','portfolio,day'),
    'external_identities': ('kid','provider,label,agreed'),
    'github_links': ('kid','login,agreed'),
    'discord_link_profiles': ('kid','display,avatar'),
    'platform_policy_acceptance': ('kid','version,accepted'),
    'website_reviews': ('kid','score,body,named,status,updated'),
    'support_requests': ('actor','subject,body,created,status'),
    'bug_reports': ('actor','subject,body,created,status'),
    'ban_appeals': ('kid','body,status,due'),
    'account_reports': ('reporter','reason,at'),
    'message_reports': ('reporter','reason,created,resolved'),
    'language_requests': ('actor','kind,explanation,background,status,at'),
}


def forget(c, kid):
    c.execute('DELETE FROM state WHERE name IN (?,?)', (PREFIX+kid,'export-rate:'+kid))


def save(c, kid, job):
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (PREFIX+kid,json.dumps(job)))


def tables(c):
    return {name for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def eligibility(c, kid):
    names=tables(c)
    if not kid or kid=='owner' or kid.startswith('reader_'):
        return None
    if 'moderation_holds' in names and c.execute('SELECT 1 FROM moderation_holds WHERE kid=?',(kid,)).fetchone():
        return None
    if 'auth_incidents' in names and c.execute("SELECT 1 FROM auth_incidents WHERE kid=? AND restriction!='none'",(kid,)).fetchone():
        return None
    if 'subscription_payments' in names and c.execute("""SELECT 1 FROM subscription_payments
            WHERE kid=? AND plan='business' AND paid<=? AND expires>? AND refund!='refunded'""",
            (kid,time.time(),time.time())).fetchone():return None
    if 'verified_companies' in names and c.execute('SELECT 1 FROM verified_companies WHERE kid=?',(kid,)).fetchone():
        return None
    if 'personal_profiles' in names:
        row=c.execute('SELECT data FROM personal_profiles WHERE kid=?',(kid,)).fetchone()
        if row and json.loads(row[0]).get('business'):
            return None
    if 'creator_deletion_requests' in names and c.execute('SELECT 1 FROM creator_deletion_requests WHERE kid=?',(kid,)).fetchone():
        return None
    if not {'account_credentials','account_email','mfa_accounts'} <= names:
        return None
    return c.execute("""SELECT e.address,a.password_hash,m.generation,m.secret,m.last_step
        FROM access_keys k JOIN account_email e ON e.kid=k.id
        JOIN account_credentials a ON a.kid=k.id JOIN mfa_accounts m ON m.kid=k.id
        WHERE k.id=? AND k.status='active' AND e.address IS NOT NULL AND e.address!=''
        AND (k.expires IS NULL OR k.expires>?)""",(kid,time.time())).fetchone()


def tag(secret,*args):
    return hmac.digest(secret.encode(),json.dumps(('account-copy-v1',*args)).encode(),'sha256').hex()


def binding(secret,kid,row):
    return tag(secret,kid,*row[:3])


def utc(stamp):
    return datetime.fromtimestamp(stamp,timezone.utc).strftime('%d %b %Y, %H:%M UTC')


def deliver_due(db, secret, mail):
    now=time.time()
    with closing(db()) as c:
        keys=c.execute('SELECT name,value FROM state WHERE name LIKE ?', (PREFIX+'%',)).fetchall()
        stale=[(key,raw) for key,raw in c.execute("SELECT name,value FROM state WHERE name LIKE 'export-rate:%'")
               if max(json.loads(raw),default=0)<=now-900]
    if stale:
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            for key,raw in stale:
                c.execute('DELETE FROM state WHERE name=? AND value=?',(key,raw))
    for key,raw in keys:
        job=json.loads(raw)
        if now < job['ready'] or (now < job['expires'] and (job.get('sent') or now < job.get('retry',0))):
            continue
        kid=key[len(PREFIX):]
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if state_value(c,key)!=job:
                continue
            row=eligibility(c,kid)
            if not row or job.get('cancelled') or now >= job['expires'] or not hmac.compare_digest(job['bind'],binding(secret,kid,row)):
                forget(c,kid)
                continue
            job['retry']=now+600
            save(c,kid,job)
        # A fragment keeps the link secret out of HTTP requests and access logs.
        link=public_origin()+'/account-data/open#'+tag(secret,'link',kid,job['id'])
        try:
            mail(row[0],'Your Nexovia Hub data request is ready',
                 'Sign in to your account first. Then open this link in the same browser and request a code.\n'
                 +link+'\nExpires '+utc(job['expires'])+'. Never forward this link. If you did not ask for it, cancel in Account & security.',
                 idempotency_key='data-ready-'+job['id'])
        except Exception:
            continue
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if state_value(c,key)==job:
                job['sent']=True
                save(c,kid,job)


class ZipSink:
    """A non-seekable ZIP output. At most one media chunk is queued per write."""
    def __init__(self):
        self.parts=[]
    def write(self, data):
        if data:self.parts.append(bytes(data))
        return len(data)
    def flush(self):
        pass
    def drain(self):
        data,self.parts=self.parts,[]
        return data


def personal_data(c,kid,valid_name):
    names=tables(c)
    data={'format':'Nexovia Hub personal copy 1', 'created':utc(time.time())}
    for table,(column,fields) in COLUMNS.items():
        if table not in names:continue
        value='account:'+kid if column=='visitor' else kid
        rows=c.execute(f'SELECT {fields} FROM {table} WHERE {column}=?',(value,))
        data[table]=[dict(zip(fields.split(','),row)) for row in rows]
    if 'private_birthdays' in names:
        born=private_birthday(c,kid)
        if born:data['birthday']=born.isoformat()
    if 'personal_profiles' in names:
        row=c.execute('SELECT data FROM personal_profiles WHERE kid=?',(kid,)).fetchone()
        if row:
            fields=('bio','headline','skills','visibility','featured','theme','pronouns','banner','avatar','show_support')
            data['profile']={k:v for k,v in json.loads(row[0]).items() if k in fields}
    if 'portfolio_owners' in names:
        owned={p for p, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,))}
        for name in ('draft','public'):
            state=state_value(c,name,{}) or {}
            data[name]=[p for p in state.get('portfolios',[]) if p.get('id') in owned and p.get('kind')!='group']
    if 'friends' in names:
        data['friendships']=[dict(accepted=bool(accepted),requested_by_me=requester==kid,
            account=b if a==kid else a) for a,b,requester,accepted in c.execute(
            'SELECT a,b,requester,accepted FROM friends WHERE a=? OR b=?',(kid,kid))]
    if {'sale_review_content','sale_confirmations','sale_buy_requests'} <= names:
        data['product_reviews']=[dict(text=body,stars=stars,edited=edited) for body,stars,edited in c.execute(
            """SELECT r.body,s.stars,r.edited FROM sale_review_content r
            JOIN sale_confirmations s ON s.enquiry=r.enquiry JOIN sale_buy_requests b ON b.enquiry=r.enquiry
            WHERE b.buyer=?""",(kid,))]
    if 'portfolio_recycle' in names:
        data['recycled']=[]
        for raw, in c.execute('SELECT data FROM portfolio_recycle WHERE kid=? AND COALESCE(original_owner,kid)=?',(kid,kid)):
            entry=json.loads(raw)
            if entry.get('kind')!='group':data['recycled'].append(entry)
    files=[]
    if 'account_media' in names:
        files=[(n,size,at) for n,size,at in c.execute(
            "SELECT name,size,created FROM account_media WHERE kid=? AND team=''",(kid,)) if valid_name(n)]
    data['uploads']=[dict(file='uploads/'+n,bytes=size,created=at) for n,size,at in files]
    return data,files


def archive(data,files,open_file,authorized):
    sink=ZipSink()
    missing=[]
    with ZipFile(sink,'w',compression=ZIP_STORED,allowZip64=True) as output:
        output.writestr('account.json',json.dumps(data,ensure_ascii=False,indent=2).encode())
        yield from sink.drain()
        for name,size,_ in files:
            if not authorized(name):return
            try:
                with closing(open_file(name,size)) as source,output.open('uploads/'+name,'w',force_zip64=True) as target:
                    remaining=size
                    while remaining:
                        block=source.read(min(remaining,128*1024))
                        if not block:raise OSError()
                        remaining-=len(block)
                        target.write(block)
                        yield from sink.drain()
            except Exception:
                missing.append(name)
        output.writestr('README.txt','Keep this unencrypted copy private. Dates are UTC or Unix seconds. '
            'Team and school records, credentials, private records of others and internal security material '
            'are excluded. For additional personal information or missing files contact '+public_origin()+'/privacy-request.\n'
            'Missing or incomplete files: '+(', '.join(missing) or 'none'))
    yield from sink.drain()


def register(app,db,identity,csrf,verify,send,valid_name,open_file):
    secret=app.secret_key

    @app.get('/account-data/open')
    def account_data_open():
        # A same-site navigation from here restores SameSite=Strict session cookies.
        return render_template('accounts/data.html',title='Open my request',landing=True)

    @app.route('/account-data',methods=['GET','POST'])
    def account_data():
        now=time.time()
        def page(error='',status=200,**details):
            return render_template('accounts/data.html',title='Download my data',csrf=csrf(),error=error,**details),status
        if request.method=='POST':
            request.max_content_length=8192
            if (request.mimetype!='application/x-www-form-urlencoded' or not hmac.compare_digest(
                    request.form.get('csrf','').encode(),csrf().encode())
                    or any(len(request.form.getlist(k))!=1 for k in request.form)):
                abort(403)
        with closing(db()) as c,c:
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
            actor=identity(c)
            if not actor:abort(403)
            kid=actor[0]
            key=PREFIX+kid
            row=eligibility(c,kid)
            sid=session['access_sid']
            if not row or session.get('mfa_verified')!=[sid,row[2]]:
                return page(manual=True,status=403 if request.method=='POST' else 200)
            fingerprint=binding(secret,kid,row)
            job=state_value(c,key)
            if job and (job['expires']<=now or not hmac.compare_digest(job['bind'],fingerprint)):
                job=None
            if request.method=='GET':
                return page(ready=utc(job['ready']) if job else None,sent=job and job.get('sent'),
                            code=job and job.get('until',0)>now and job.get('session')==tag(secret,'session',sid))
            action=request.form.get('action')
            if action=='cancel':
                if job:
                    forget(c,kid)
                    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('export-rate:'+kid,json.dumps([now]*5)))
                return page('Cancelled. Wait 15 minutes before making a new request.')
            if action=='request':
                if job:return page('A request is already active. Check its status or wait before trying again.',429)
                rate='export-rate:'+kid
                attempts=[t for t in state_value(c,rate,[]) if t>now-900]
                if len(attempts)>=5:return page('Wait 15 minutes before trying again.',429)
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(rate,json.dumps(attempts+[now])))
                password=request.form.get('password','')
                if (not 1<=len(password)<=128 or not check_password_hash(row[1],password)
                        or not verify(c,kid,row,request.form.get('otp',''))):
                    return page('Check your password and use a fresh authenticator code.',403)
                job=dict(id=secrets.token_hex(24),bind=fingerprint,ready=now+WAIT,expires=now+WAIT+WINDOW)
                save(c,kid,job)
                c.execute('DELETE FROM state WHERE name=?',(rate,))
                notice='request'
            elif not job or job.get('cancelled') or not job.get('sent') or now<job['ready']:
                abort(403)
            elif action=='code':
                expected=tag(secret,'link',kid,job['id'])
                if not hmac.compare_digest(expected.encode(),request.form.get('proof','').encode()):abort(403)
                if job.get('next',0)>now or job.get('tries',0)>=3:
                    return page('Please wait before requesting another code. A maximum of three codes is available.',429)
                code=f'{secrets.randbelow(10**10):010d}'
                job.update(proof=tag(secret,'code',job['id'],code),session=tag(secret,'session',sid),
                           until=min(now+CODE_TTL,job['expires']),next=now+90,tries=job.get('tries',0)+1,misses=0)
                save(c,kid,job)
                notice='code'
            elif action=='download':
                if (request.form.get('confirm')!='yes' or job.get('session')!=tag(secret,'session',sid)
                        or job.get('until',0)<=now or not job.get('proof')):abort(403)
                if not hmac.compare_digest(job['proof'],tag(secret,'code',job['id'],request.form.get('code',''))):
                    job['misses']+=1
                    if job['misses']>=5:
                        job.pop('proof')
                        job['until']=0
                    save(c,kid,job)
                    return page('Incorrect code. Request a new one from your email link after five incorrect attempts.',403,code=job['misses']<5)
                forget(c,kid)
                data,files=personal_data(c,kid,valid_name)
                def authorized(name):
                    with closing(db()) as check:
                        actor=identity(check)
                        latest=eligibility(check,kid)
                        return (actor and actor[0]==kid and latest and hmac.compare_digest(binding(secret,kid,latest),fingerprint)
                                and check.execute("SELECT 1 FROM account_media WHERE name=? AND kid=? AND team=''",(name,kid)).fetchone())
                return Response(stream_with_context(archive(data,files,open_file,authorized)),mimetype='application/zip',
                         headers={'Content-Disposition':'attachment; filename="nexovia-personal-data.zip"',
                                  'X-Accel-Buffering':'no','Cache-Control':'private, no-store'})
            else:
                abort(400)
        try:
            if notice=='request':
                send(row[0],'Nexovia Hub personal copy requested',
                     'A download link will be sent after '+utc(job['ready'])+'. If this was not you, cancel in Account & security and contact support.')
            else:
                send(row[0],'Your Nexovia Hub download code',
                     'Your single-use code is '+code+'. It expires within 10 minutes. Never share it.')
        except Exception:
            with closing(db()) as c,c:
                c.execute('BEGIN IMMEDIATE')
                if state_value(c,key)==job:
                    if notice=='request':forget(c,kid)
                    else:
                        job.pop('proof',None)
                        job['until']=0
                        save(c,kid,job)
            return page('Email delivery failed. Please try again later or use a privacy request.',503)
        return page(ready=utc(job['ready']),code=notice=='code')
