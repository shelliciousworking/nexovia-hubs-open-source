"""Monthly entitlements and account settings. Storage values use decimal MB."""
import calendar
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import unicodedata
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from .upload_allowances import BASIC_UPLOAD_MB, FREE_UPLOAD_MB, MEDIA_FILE_MAX_MB
from .verification import basic_available
from . import first_roles
from . import email_reveal
from .payments import payment_tables,payments_published,plan_checkout_enabled
from flask import abort, request, redirect, render_template, current_app, session

PLANS={
    'free':('Personal','Free',0,100,300),
    'basic':('Personal','Basic',799,5000,10000),
    'pro':('Professional','Pro',1999,300000,300000),
    'creator':('Professional','Pro Creator',5999,2250000,2250000),
    'business':('Organization','Business',19999,12000000,12000000),
    'world':('Organization','World',99999,60000000,60000000),
}
COMBINED_PLANS = frozenset(('pro','creator','business','world'))
VERIFIED_CREATOR_POOL_MB=2_000
VERIFIED_CREATOR_POOL_BYTES=VERIFIED_CREATOR_POOL_MB*1_000_000
REFUND_WINDOW=48*3600
NAME_WINDOW=14*86400
BILLING_ZONE=ZoneInfo('Europe/Amsterdam')


def next_billing_month(stamp, anchor=None):
    start=datetime.fromtimestamp(stamp,BILLING_ZONE)
    year,month=(start.year+1,1) if start.month==12 else (start.year,start.month+1)
    day=min(anchor or start.day,calendar.monthrange(year,month)[1])
    return start.replace(year=year,month=month,day=day).timestamp()


def tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS subscription_payments(ref TEXT PRIMARY KEY,kid TEXT NOT NULL,plan TEXT NOT NULL,paid REAL NOT NULL,expires REAL NOT NULL,refund TEXT NOT NULL DEFAULT '')")
    c.execute('CREATE TABLE IF NOT EXISTS invoiced_rates(ref TEXT PRIMARY KEY, cents INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS plan_billing_anchors (kid TEXT PRIMARY KEY, day INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS subscription_periods (ref TEXT PRIMARY KEY, starts REAL NOT NULL)')
    c.execute("CREATE INDEX IF NOT EXISTS subscriptions_by_account ON subscription_payments(kid,expires)")
    c.execute("CREATE TABLE IF NOT EXISTS display_changes(kid TEXT NOT NULL,at REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS account_email(kid TEXT PRIMARY KEY,address TEXT,proposed TEXT,digest TEXT,sent REAL,attempts INTEGER)")


def student_rate(c,actor):
    c.execute('CREATE TABLE IF NOT EXISTS verified_students(kid TEXT PRIMARY KEY, approved REAL NOT NULL)')
    return bool(actor and c.execute('SELECT 1 FROM verified_students WHERE kid=?',(actor,)).fetchone())


def subscription_cents(plan,student):
    cents=PLANS[plan][2]
    return (cents*80+50)//100 if student and plan=='pro' else cents


def plan_catalog(c):
    c.execute('CREATE TABLE IF NOT EXISTS plan_growth (id INTEGER PRIMARY KEY CHECK(id=1), unlocked REAL NOT NULL)')
    unlocked=bool(c.execute('SELECT 1 FROM plan_growth WHERE id=1').fetchone())
    return {
        key: (group, name, cents, personal if unlocked else personal*9//10,
              shared if unlocked else shared*9//10)
        for key,(group,name,cents,personal,shared) in PLANS.items()
    },unlocked


def unlock_plan_growth(c,now):
    c.execute('CREATE TABLE IF NOT EXISTS plan_growth (id INTEGER PRIMARY KEY CHECK(id=1), unlocked REAL NOT NULL)')
    c.execute('INSERT OR IGNORE INTO plan_growth VALUES (1,?)',(now,))


def revoke_refunded_world_growth(c):
    if not c.execute("SELECT 1 FROM subscription_payments WHERE plan='world' AND refund!='refunded' LIMIT 1").fetchone():
        plan_catalog(c)
        c.execute('DELETE FROM plan_growth WHERE id=1')


def active_entitlement(c,kid,now=None):
    tables(c)
    now=time.time() if now is None else now
    return c.execute("""SELECT p.ref,p.plan,COALESCE(s.starts,p.paid),p.expires
        FROM subscription_payments p LEFT JOIN subscription_periods s ON s.ref=p.ref
        WHERE p.kid=? AND p.paid<=? AND COALESCE(s.starts,p.paid)<=? AND p.expires>? AND p.refund!='refunded'
        ORDER BY COALESCE(s.starts,p.paid) DESC,p.paid DESC,p.ref DESC LIMIT 1""",(kid,now,now,now)).fetchone()


def active_plan(c,kid,now=None):
    current=active_entitlement(c,kid,now)
    return current[1] if current else 'free'


def scheduled_plan(c,kid,now):
    return c.execute("""SELECT p.plan,s.starts FROM subscription_periods s JOIN subscription_payments p ON p.ref=s.ref
        WHERE p.kid=? AND s.starts>? AND p.refund!='refunded' ORDER BY s.starts LIMIT 1""",(kid,now)).fetchone()


def storage_attention(c,kid,now=None):
    tables(c)
    now=time.time() if now is None else now
    current=active_entitlement(c,kid,now)
    scheduled=scheduled_plan(c,kid,now)
    if current:
        plan=current[1]
        lower,at=scheduled or ('free',current[3])
    else:
        last=c.execute("SELECT plan,expires FROM subscription_payments WHERE kid=? AND expires<=? AND refund!='refunded' ORDER BY expires DESC LIMIT 1",(kid,now)).fetchone()
        if not last:return None
        plan,at=last;lower='free'
    if PLANS[lower][2]>=PLANS[plan][2]:return None
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='account_media'").fetchone():return None
    personal=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(kid,)).fetchone()[0]
    shared=pooled_usage(c,kid)[0] if c.execute("SELECT 1 FROM sqlite_master WHERE name='portfolio_owners'").fetchone() else 0
    catalog,_=plan_catalog(c)
    limits={key:catalog[lower][i]*1000000 for key,i in [('personal_limit',3),('team_limit',4)]}
    if lower in COMBINED_PLANS:
        pool=catalog[lower][3]*1_000_000
        limits={'personal_limit':max(0,pool-shared),'team_limit':max(0,pool-personal)}
    if lower=='free' and not basic_available(c,kid):
        limits={'personal_limit':max(0,VERIFIED_CREATOR_POOL_BYTES-shared),'team_limit':max(0,VERIFIED_CREATOR_POOL_BYTES-personal)}
    if personal<=limits['personal_limit'] and shared<=limits['team_limit']:return None
    return dict(plan=lower,personal=personal,team=shared,effective=at,review_at=at+30*86400,**limits)


def includes_unlimited_workspaces(c,kid,plan=None):
    if plan is None:
        plan=active_plan(c,kid)
    return plan!='free' or not basic_available(c,kid)


def at_creation_limit(c,kid,portfolio,draft):
    plan=active_plan(c,kid)
    unlimited=includes_unlimited_workspaces(c,kid,plan)
    owned={r[0] for r in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,))}
    team=portfolio.get('kind')=='group'
    count=sum(p['id'] in owned and (p.get('kind')=='group')==team for p in draft.get('portfolios',[]))
    if c.execute("SELECT 1 FROM account_presets WHERE kid=? AND preset=?",(kid,first_roles.MEMBER)).fetchone():
        return count>=3 if not team else True
    if unlimited:return count>=workspace_ceiling(plan)
    return count>=(8 if team else 16)


def workspace_ceiling(plan):
    return 1_000_000 if plan=='business' else 10_000


def pooled_usage(c,kid):
    return c.execute("SELECT COALESCE(SUM(size),0),COUNT(DISTINCT team) FROM account_media WHERE team IN (SELECT pid FROM portfolio_owners WHERE kid=?)",(kid,)).fetchone()


def normalized_name(value):
    return unicodedata.normalize('NFKC',value).strip().casefold()


def name_taken(c,name,kid):
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reader_profiles'").fetchone():
        if any(normalized_name(n)==normalized_name(name) for n, in c.execute("SELECT name FROM reader_profiles WHERE kid!=? AND name!=''",(kid,))):
            return True
    return any(normalized_name(row[0])==normalized_name(name) for row in c.execute("SELECT display FROM access_keys WHERE id!=? AND display IS NOT NULL AND display!=''",(kid,)))



def change_display_name(c,kid,current,name,now):
    if (not 1<=len(name)<=32 or normalized_name(name) in
        ('owner','admin','administrator','system','creator','website manager','moderator','staff','collaborator','visitor','team admin')
        or name_taken(c,name,kid)):
        return 'This display name is unavailable.'
    if name==current:
        return None
    if c.execute('SELECT COUNT(*) FROM display_changes WHERE kid=? AND at>?',(kid,now-NAME_WINDOW)).fetchone()[0]>=2:
        return 'Your name-change cooldown is active.'
    c.execute('UPDATE access_keys SET display=? WHERE id=?',(name,kid))
    c.execute('INSERT INTO display_changes VALUES (?,?)',(kid,now))
    return None


def storage_label(mb):
    for unit,scale in [('TB',1000000),('GB',1000)]:
        if mb>=scale:return f'{mb/scale:g} {unit}'
    return f'{mb} MB'


def register_memberships(app,db,profile_actor,csrf,mail_send,account_status,access_event,account_upload_allowance):
    @app.get('/support/plans')
    def support_plans():
        with closing(db()) as c:
            actor,_=profile_actor(c)
            if actor:return redirect('/membership')
            plans,growth=plan_catalog(c)
        return render_template('support_plans.html',title='Storage plans',plans=plans,combined_plans=COMBINED_PLANS,label=storage_label,growth=growth,basic_upload=BASIC_UPLOAD_MB,free_upload=FREE_UPLOAD_MB,media_max=MEDIA_FILE_MAX_MB)

    @app.route('/membership',methods=['GET','POST'])
    @app.route('/account-settings',methods=['GET','POST'])
    def membership():
        private_preview=current_app.config['PRIVATE_PREVIEW']
        settings_path='/account-settings' if private_preview else '/membership'
        now=time.time()
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            actor,identity=profile_actor(c)
            if not actor:abort(403)
            tables(c)
            email_path='/account-settings?section=email'
            action=request.form.get('action') if request.method=='POST' else None
            if request.args.get('section')=='email' or action in ('email','confirm'):
                if not identity:abort(403)
                error=''
                status=200
                if request.method=='POST':
                    if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                    if action=='email':
                        address=request.form.get('email','').strip()
                        last=c.execute('SELECT sent FROM account_email WHERE kid=?',(actor,)).fetchone()
                        if len(address)>254 or not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[A-Za-z]{2,63}',address):
                            error,status='Enter a valid email address.',400
                        elif last and last[0] is not None and now-last[0]<300:
                            error,status='Wait five minutes before requesting another code.',429
                        else:
                            code=secrets.token_urlsafe(12)
                            digest=hmac.new(current_app.secret_key.encode(),code.encode(),hashlib.sha256).hexdigest()
                            try:
                                mail_send(address,'Verify your Nexovia Hub email',
                                          'Enter this code in your account settings within 10 minutes: '+code)
                            except Exception:
                                error,status='We could not send the verification email. Try again later.',503
                            else:
                                c.execute("INSERT INTO account_email(kid,proposed,digest,sent,attempts) VALUES (?,?,?,?,0) ON CONFLICT(kid) DO UPDATE SET proposed=excluded.proposed,digest=excluded.digest,sent=excluded.sent,attempts=0",(actor,address,digest,now))
                                return redirect(email_path,303)
                    elif action=='confirm':
                        row=c.execute('SELECT digest,sent,attempts FROM account_email WHERE kid=?',(actor,)).fetchone()
                        code=request.form.get('code','').strip()
                        if not row or not row[0] or row[1] is None or now-row[1]>600 or row[2]>=5:
                            error,status='Request a new verification code.',400
                        elif not 1<=len(code)<=128 or not hmac.compare_digest(row[0],hmac.new(current_app.secret_key.encode(),code.encode(),hashlib.sha256).hexdigest()):
                            c.execute('UPDATE account_email SET attempts=attempts+1 WHERE kid=?',(actor,))
                            error,status='Incorrect verification code.',400
                        else:
                            c.execute('UPDATE account_email SET address=proposed,proposed=NULL,digest=NULL WHERE kid=?',(actor,))
                            session['account_email_verified']=True
                            return redirect(email_path,303)
                    else:abort(400)
                email=c.execute('SELECT address,proposed,sent,attempts FROM account_email WHERE kid=?',(actor,)).fetchone()
                pending=bool(email and email[1] and email[2] is not None and now-email[2]<=600 and (email[3] or 0)<5)
                has_email=bool(email and email[0])
                show_email=(has_email and request.method=='GET' and request.args.get('reveal')=='1'
                            and email_reveal.consume(c,actor))
                return render_template('accounts/email_settings.html',title='Account email',csrf=csrf(),
                                       has_email=has_email,current_email=email[0] if show_email else None,
                                       pending=pending,error=error,verified=session.pop('account_email_verified',False)),status,{'Cache-Control':'private, no-store'}
            selected=request.args.get('plan','')
            current=active_plan(c,actor)
            can_choose_basic=basic_available(c,actor)
            if selected not in PLANS or (selected=='basic' and not can_choose_basic):
                selected='free' if current=='basic' and not can_choose_basic else current
            actions=request.form
            error=''
            if request.method=='POST':
                if not secrets.compare_digest(actions.get('csrf','').encode(),csrf().encode()):abort(403)
                action=actions.get('action')
                if current_app.config['PRIVATE_PREVIEW'] and action in ('record','student-rate'):abort(404)
                if action=='student-rate':
                    if actor!='owner' or not 0<=now-session.get('mfa_at',0)<300:abort(403)
                    target=actions.get('target','').strip()
                    if target=='owner' or account_status(c,target)!='Active':abort(400)
                    student_rate(c,target)
                    if actions.get('eligible')=='1':
                        c.execute('INSERT OR REPLACE INTO verified_students VALUES (?,?)',(target,now))
                    else:c.execute('DELETE FROM verified_students WHERE kid=?',(target,))
                    access_event(c,target,'Student Pro eligibility updated by owner')
                    return redirect('/membership',303)
                if action in ('record','resolve'):
                    if actor!='owner' or now-session.get('mfa_at',0)>300:abort(403,'A fresh owner two-factor sign-in is required.')
                    ref=actions.get('ref','').strip()
                    if action=='record':
                        c.execute('BEGIN IMMEDIATE')
                        from . import storage_capacity
                        before=storage_capacity.summary(c)
                        target=actions.get('target','').strip()
                        plan=actions.get('plan','')
                        try:
                            paid=datetime.fromisoformat(actions['paid']).replace(tzinfo=timezone.utc).timestamp()
                            expires=datetime.fromisoformat(actions['expires']).replace(tzinfo=timezone.utc).timestamp()
                        except (ValueError,KeyError,OverflowError):abort(400)
                        if target=='owner' or plan not in PLANS or plan=='free' or not re.fullmatch(r'[A-Za-z0-9._-]{3,160}',ref) or account_status(c,target)!='Active' or not 0<paid<=now or not paid<expires<=paid+32*86400:abort(400)
                        current_before=active_entitlement(c,target,now)
                        if current_before and current_before[1]==plan:abort(409,'This plan is already active. Verify the existing payment instead of taking another.')
                        if scheduled_plan(c,target,now):abort(409,'A plan is already scheduled for this account.')
                        if not c.execute("INSERT INTO subscription_payments(ref,kid,plan,paid,expires) VALUES (?,?,?,?,?) ON CONFLICT(ref) DO NOTHING",(ref,target,plan,paid,expires)).rowcount:abort(409,'Payment already recorded.')
                        if plan=='world':
                            storage_capacity.pause_writes(c)
                            unlock_plan_growth(c,paid)
                        if current_before and PLANS[plan][2]<PLANS[current_before[1]][2]:
                            start=current_before[3];c.execute('UPDATE subscription_payments SET expires=? WHERE ref=?',(next_billing_month(start),ref));c.execute('INSERT INTO subscription_periods VALUES (?,?)',(ref,start))
                        storage_capacity.check(c,before,world=plan=='world')
                    else:
                        decision=actions.get('decision')
                        if decision not in ('refunded','declined'):abort(400)
                        c.execute('BEGIN IMMEDIATE')
                        payment=c.execute("SELECT plan FROM subscription_payments WHERE ref=? AND refund='requested'",(ref,)).fetchone()
                        if not payment:abort(409)
                        c.execute("UPDATE subscription_payments SET refund=? WHERE ref=?",(decision,ref))
                        if decision=='refunded':
                            c.execute('INSERT OR IGNORE INTO state VALUES (?,?)',('finance-refund:'+ref,json.dumps(now)))
                            if payment[0]=='world':
                                revoke_refunded_world_growth(c)
                    access_event(c,actor,'subscription '+action)
                elif action in ('refund','withdraw'):
                    if action=='withdraw':
                        payment=c.execute('SELECT 1 FROM subscription_payments WHERE ref=? AND kid=? AND paid BETWEEN ? AND ? AND refund!=?',(actions.get('ref'),actor,now-14*86400,now,'refunded')).fetchone()
                        if not payment:abort(409,'This purchase is unavailable for withdrawal here. Contact support if you need to exercise your rights.')
                        c.execute("UPDATE subscription_payments SET refund='requested' WHERE ref=? AND kid=?",(actions.get('ref'),actor));access_event(c,actor,'withdrawal requested')
                        address=c.execute('SELECT address FROM account_email WHERE kid=?',(actor,)).fetchone()
                        if address and address[0]:
                            try:mail_send(address,'Nexovia Hub withdrawal request received','We received your request to withdraw from purchase '+actions.get('ref','')+'. We will review the request and contact you.')
                            except Exception:current_app.logger.warning('Withdrawal acknowledgement email failed')
                        return redirect(settings_path+'?withdrawal=received',303)
                    if not c.execute("UPDATE subscription_payments SET refund='requested' WHERE ref=? AND kid=? AND refund='' AND paid BETWEEN ? AND ?",(actions.get('ref'),actor,now-REFUND_WINDOW,now)).rowcount:abort(409,'This payment is outside the 48-hour refund window or already has a request.')
                elif action=='rename' and identity:
                    name=actions.get('name','').strip()
                    error=change_display_name(c,actor,identity[1],name,now) or ''
                else:abort(400)
                if not error:return redirect(request.path,303)
            changes=[r[0] for r in c.execute('SELECT at FROM display_changes WHERE kid=? AND at>? ORDER BY at',(actor,now-NAME_WINDOW))]
            email=c.execute('SELECT address,proposed FROM account_email WHERE kid=?',(actor,)).fetchone()
            rows=c.execute("SELECT ref,plan,paid,refund FROM subscription_payments WHERE kid=? ORDER BY paid DESC LIMIT 100",(actor,)).fetchall()
            review=c.execute("SELECT ref,kid,plan FROM subscription_payments WHERE refund='requested' ORDER BY paid").fetchall() if actor=='owner' else []
            payment_tables(c)
            checkout_ready=bool(identity and email and email[0]) and payments_published(c,now) and os.getenv('STRIPE_CHECKOUT_API_KEY','').startswith(('sk_live_','rk_live_'))
            from .plan_checkout import order_tables
            from .monthly_billing import active_monthly,monthly_price,portal_config
            order_tables(c)
            monthly=bool(identity and active_monthly(c,actor))
            current_period=active_entitlement(c,actor,now)
            billed=c.execute('SELECT cents FROM invoiced_rates WHERE ref=?',(current_period[0],)).fetchone() if current_period else None
            scheduled=scheduled_plan(c,actor,now)
            student=student_rate(c,actor)
            checkout_plans=[key for key in PLANS if (key!='basic' or can_choose_basic) and identity and actor!='owner' and not monthly and not current_period and not scheduled and checkout_ready and portal_config() and monthly_price('student_pro' if student and key=='pro' else key) and plan_checkout_enabled(c,key)]
            attention=storage_attention(c,actor,now) if identity else None
            plans,growth=plan_catalog(c)
            def day(stamp):return datetime.fromtimestamp(stamp,timezone.utc).strftime('%d %b %Y')
            return render_template('membership.html',title='Account settings' if current_app.config['PRIVATE_PREVIEW'] else 'Account & plans',student=student,billed_cents=billed[0] if billed else None,student_cents=subscription_cents('pro',True),uploads=account_upload_allowance(c,actor),basic_upload=BASIC_UPLOAD_MB,free_upload=FREE_UPLOAD_MB,media_max=MEDIA_FILE_MAX_MB,name=identity[1] if identity else 'Owner',current=current,selected=selected,plans=plans,combined_plans=COMBINED_PLANS,growth=growth,monthly=monthly,storage_label=storage_label,scheduled=scheduled,attention=attention,can_choose_basic=can_choose_basic,verified_storage_gb=VERIFIED_CREATOR_POOL_MB//1000,current_period=current_period,day=day,csrf=csrf(),owner=actor=='owner',actor=actor,rows=rows,review=review,email=email,now=now,window=REFUND_WINDOW,error=error,checkout_plans=checkout_plans,withdrawal=request.args.get('withdrawal')=='received',cooldown=datetime.fromtimestamp(changes[0]+NAME_WINDOW,timezone.utc).strftime('%d %b %Y %H:%M UTC') if len(changes)>=2 else '',remaining=max(0,2-len(changes)))
