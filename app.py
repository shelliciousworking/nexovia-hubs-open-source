from portfolio_hub.features import email_reveal
from portfolio_hub.features.support_recognition import public_recognition
from portfolio_hub.features.browser_preferences import browser_choice, sign_in_hint, save_hint, set_browser_choice
from portfolio_hub.features import ftc_pilot, outreach, first_roles, ftc_challenges, media_downloads, project_locks, team_drafts, team_capacity
from portfolio_hub.features.activation import activation_window, consume_activation, invitation_by_key, issue_invitation
import os, json, sqlite3, secrets, re, time, tempfile, zipfile, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from functools import wraps
from contextlib import closing
from copy import deepcopy
from flask import g, has_request_context, Flask, Response, request, session, jsonify, send_from_directory, send_file, abort, redirect, render_template
from werkzeug.security import check_password_hash, generate_password_hash
from urllib.parse import parse_qs, urlsplit
from portfolio_hub.features.youtube_integration import (
    STREAM_REFRESH_FASTEST, STREAM_REFRESH_SLOWEST, create_youtube_blueprint,
    forget_youtube_analytics, stream_video_id,
)
from portfolio_hub.features import birthday_rotation, owner_guard, readers
from portfolio_hub.features.reader_authenticator import register_reader_authenticator
from portfolio_hub.database import SQLiteStore
from portfolio_hub import erasure_register
from portfolio_hub.features.commissions import (
    commission_allowed, commission_rows, commission_scope as scoped_commissions, register_commission_routes, valid_commission_sets,
)
from portfolio_hub.features import client_briefs, creative_library, moderation_queue, website_reviews
from portfolio_hub.features.helpdesk import application_counts, bug_tables, new_bug_count, purge_reviewed_reports, register_helpdesk_routes, support_tables
from portfolio_hub.features.jobs import action_available, job_tables, register_job_routes, sanitize_job_settings, valid_job_settings
from portfolio_hub.features import storage_capacity
from portfolio_hub.features.storage_plans import register_storage_plan_routes, storage_plan_bonus, storage_plan_tables
from portfolio_hub.features import browsing_profiles, professions, seller_checkout, deletion_notices
from portfolio_hub.features.verification import VERIFIED_CREATOR, register_verification_routes
from portfolio_hub.features import external_sales, verification
from portfolio_hub.features.preferences import SIDEBAR_ACTIONS, normalize_sidebar_order
from portfolio_hub.features.youtube_connections import remove_connection
from portfolio_hub.features.policies import POLICY_VERSION, create_policy_blueprint, policy_accepted, policy_record
from portfolio_hub.features.spreadsheets import register_spreadsheet_routes, valid_spreadsheet, valid_revision_module
from portfolio_hub.features.testing_centre import register_testing_centre
from portfolio_hub.features.monthly_billing import register_monthly_portal
from portfolio_hub.features.upload_allowances import MEDIA_FILE_MAX_MB, UPLOAD_DEFAULTS, file_allowance
from portfolio_hub.features import dropped_portfolios, upload_processing
from portfolio_hub.features.membership import workspace_ceiling, COMBINED_PLANS, VERIFIED_CREATOR_POOL_BYTES, VERIFIED_CREATOR_POOL_MB, active_plan, at_creation_limit, includes_unlimited_workspaces, name_taken, plan_catalog, pooled_usage, register_memberships, storage_label
from portfolio_hub.features import reader_portfolios
from portfolio_hub.features.publication_review import REPORT_CATEGORIES, active_showcase_ids, credential_location, review_tables, register_reviews, screen_publication
from portfolio_hub.features.image_ocr import OCRUnavailable, image_text
from portfolio_hub.features.content_focus import (FOCUS, INTEREST_GROUPS, INTEREST_TEMPLATES, TEMPLATE_FOCUS,
    focus_status, normalize_preferences, portfolio_focus, portfolio_interests, read_preferences, write_preferences)
from portfolio_hub.web.tour import register_tour
from portfolio_hub.schools.portal import register_schools
from portfolio_hub.features.marketplace import CATALOGUE_TEMPLATES, business_summary, delete_sales_data, register_marketplace
from portfolio_hub.features.sponsors import public_sponsors, register_sponsors, sponsor_accounts
from portfolio_hub.features.staff_contact import register_staff_contact
from portfolio_hub.features.publishing_network import register_publishing_network
from portfolio_hub.features.polls import editable_after, mark_public_polls, publication_time
from portfolio_hub.features.courses import sanitize_courses, valid_courses
from portfolio_hub.features.section_layout import valid_section_layout, sanitize_section_layout
from portfolio_hub.features.photo_gallery import valid_photo_gallery, valid_text_shape
from portfolio_hub.features.classroom import register_classrooms
from portfolio_hub.web.origin import move_legacy_domain, public_origin, trusted_write_source
from portfolio_hub.web.traffic import ApiBudget, DEFAULT_API_LIMITS
from portfolio_hub.features.identity_connections import DISCORD_COMMUNITY_SETTING, discord_invite
from portfolio_hub.web.pages import AUTH_PAGE_ASSETS, INDEXABLE_PUBLIC_PAGES, public_home, register_public_routes
from portfolio_hub.features import chat_language, content_language, google_signin, offer_review, profile_review, public_language
import logging
import hmac
import math
import subprocess, shutil
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import HTTPException
from threading import RLock, Thread, Lock, Event
MOV_LOCK=Lock()
from functools import lru_cache

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('DATA_DIR',ROOT/'data')).resolve(); DATA.mkdir(parents=True,exist_ok=True)
MEDIA=DATA/'media'; MEDIA.mkdir(exist_ok=True)
app=Flask(__name__,static_folder=None)
from portfolio_hub import passkeys
from portfolio_hub.vault_crypto import Host
from portfolio_hub import upload_scan
upload_scan.register_errors(app)
from portfolio_hub.vault import Principal, Vault, usage as vault_usage
from portfolio_hub.features import data_export
from portfolio_hub.web.content_checks import safe_field, safe_text, unsafe_content
vault_host=Host(os.environ)
app.secret_key=os.environ['SECRET_KEY']
PASSWORD=os.environ['OWNER_PASSWORD_HASH']
app.config.update(MAX_CONTENT_LENGTH=100*1024*1024,SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Strict',SESSION_COOKIE_SECURE=os.environ.get('LOCAL_DEV')!='1')

app.config.update(PERMANENT_SESSION_LIFETIME=timedelta(hours=8), SESSION_REFRESH_EACH_REQUEST=False)
LOCAL = os.environ.get('LOCAL_DEV') == '1'

DATABASE_LIMIT_BYTES=4_000_000_000 if not LOCAL and DATA.as_posix()=='/data' else None
if os.environ.get('NEXOVIA_DB_BACKEND','sqlite') == 'postgres':
    from portfolio_hub.postgres_store import PostgresStore
    store=PostgresStore(os.environ['DATABASE_URL'])
    DATABASE_LIMIT_BYTES=None
elif os.environ.get('NEXOVIA_DB_BACKEND','sqlite') == 'sqlite':
    store=SQLiteStore(DATA/'portfolio.sqlite3',max_bytes=DATABASE_LIMIT_BYTES)
else:
    raise RuntimeError('Unknown Nexovia database backend')
db=store.connect
from portfolio_hub.web.security_signals import SecuritySignals
security_signals=SecuritySignals(db)
get=store.read_state
put=store.write_state
with closing(db()) as connection,connection:
    connection.execute('BEGIN IMMEDIATE')
    vault_host.pin(connection)
    owner_guard.tables(connection)


def commission_scope(c,actor):
    return scoped_commissions(c,actor,workspace_tables=workspace_tables,profile_owned=profile_owned)


def visibility_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_visibility (pid TEXT PRIMARY KEY, mode TEXT NOT NULL, token TEXT NOT NULL)')

def report_protection_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_protection (pid TEXT PRIMARY KEY, actor TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS moderation_portfolio_pending ON moderation_cases(portfolio,resolved,reporter)')
    c.execute('CREATE INDEX IF NOT EXISTS moderation_reporter_time ON moderation_cases(reporter,at)')

def fresh_review_on_protected_edit(c,previous,updated):
    current={p['id']:p for p in (updated or {}).get('portfolios',[])}
    for old in (previous or {}).get('portfolios',[]):
        pid=old['id']
        new=current.get(pid)
        if new is not None and content_digest(old)==content_digest(new):
            continue
        if not c.execute('DELETE FROM portfolio_protection WHERE pid=?',(pid,)).rowcount or new is None:
            continue
        review_tables(c)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('safety_report_epoch:'+pid,json.dumps(time.time())))
        if not c.execute('SELECT 1 FROM public_review_holds WHERE pid=?',(pid,)).fetchone():
            case=c.execute('INSERT INTO moderation_cases(at,reporter,portfolio,reason) VALUES (?,?,?,?)',
                           (time.time(),'Publication protection',pid,'Report-abuse protection expired after an edit. Review the changed draft.')).lastrowid
            c.execute('INSERT INTO case_categories VALUES (?,?,?)',(case,'other',1))
            c.execute('INSERT INTO public_review_holds VALUES (?,?,?)',(pid,case,time.time()))
        if has_request_context():
            g.protection_expired=True
        SYNC_CACHE.clear()


def consider_safety_hold(c,case,portfolio,creator,now):
    pid=portfolio['id']
    if not creator or creator=='owner' or staff_access(c,creator):
        return False
    if report_summary(c,pid)['protected'] or c.execute('SELECT 1 FROM public_review_holds WHERE pid=?',(pid,)).fetchone():
        return False
    epoch=c.execute("SELECT value FROM state WHERE name=?",("safety_report_epoch:"+pid,)).fetchone()
    cutoff=max(now-86400,json.loads(epoch[0]) if epoch else 0)
    count=c.execute("""SELECT COUNT(DISTINCT lower(e.address)) FROM moderation_cases m
        JOIN case_categories t ON t.id=m.id JOIN access_keys k ON k.id=m.reporter
        JOIN account_email e ON e.kid=k.id
        WHERE m.portfolio=? AND m.resolved=0 AND t.category='immediate'
        AND m.at>? AND k.created<? AND k.status='active' AND e.address<>''""",(pid,cutoff,now-86400)).fetchone()[0]
    if count<2:
        return False
    if portfolio.get('kind')!='group' and c.execute('SELECT 1 FROM moderation_holds WHERE kid=?',(creator,)).fetchone():
        return False
    c.execute('INSERT INTO public_review_holds VALUES (?,?,?)',(pid,case,now))
    if portfolio.get('kind')!='group' and not profile_review.protects_account(c,creator,now):
        c.execute('INSERT INTO moderation_holds VALUES (?,?)',(creator,now))
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('safety_case:'+str(case),json.dumps([creator,now])))
        c.execute('DELETE FROM access_sessions WHERE kid=?',(creator,))
    c.execute('UPDATE case_categories SET priority=3 WHERE id=?',(case,))
    access_event(c,creator,'Temporary automatic safety hold, case '+str(case))
    SYNC_CACHE.clear()
    return True


def review_urgent_notice(c,location):
    from portfolio_hub.features.membership import tables as membership_tables
    actor,identity=profile_actor(c)
    if not identity:
        return
    url=urlsplit(location)
    ids=parse_qs(url.query).get('portfolio',[])
    if url.path!='/' or len(ids)!=1 or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',ids[0]):
        return
    pid=ids[0]
    portfolio=next((p for p in visible_snapshot(c)['portfolios'] if p['id']==pid),None)
    owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
    if not portfolio or not owner or owner[0]==actor:
        return
    if c.execute('SELECT 1 FROM moderation_cases WHERE portfolio=? AND reporter=? AND resolved=0',(pid,actor)).fetchone():
        return
    now=time.time()
    if c.execute('SELECT COUNT(*) FROM moderation_cases WHERE reporter=? AND at>?',(actor,now-3600)).fetchone()[0]>=10:
        return
    case=c.execute('INSERT INTO moderation_cases(at,reporter,portfolio,reason) VALUES (?,?,?,?)',
                   (now,actor,pid,'Urgent notice received. Review the private Illegal content reports queue for details.')).lastrowid
    c.execute('INSERT INTO case_categories VALUES (?,?,?)',(case,'immediate',2))
    membership_tables(c)
    consider_safety_hold(c,case,portfolio,owner[0],now)


def release_safety_hold(c,case):
    key='safety_case:'+str(case)
    record=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
    if record:
        kid,at=json.loads(record[0])
        c.execute('DELETE FROM moderation_holds WHERE kid=? AND at=?',(kid,at))
        c.execute('DELETE FROM state WHERE name=?',(key,))


def report_summary(c,pid):
    count=c.execute('SELECT COUNT(DISTINCT reporter) FROM moderation_cases WHERE portfolio=? AND resolved=0',(pid,)).fetchone()[0]
    protected=bool(c.execute('SELECT 1 FROM portfolio_protection WHERE pid=?',(pid,)).fetchone())
    return dict(report_count=count,flagged=count>=25,protected=protected)

def visible_snapshot(c=None, discovery=False, *, library_index=None, metadata=None,ftc_network_view=False):
    if c is None:
        with closing(db()) as conn,conn:return visible_snapshot(conn,discovery,library_index=library_index,metadata=metadata,ftc_network_view=ftc_network_view)
    visibility_tables(c)
    row=c.execute("SELECT value FROM state WHERE name='public'").fetchone();data=json.loads(row[0]) if row else {'portfolios':[]}
    rules={pid:(mode,token) for pid,mode,token in c.execute('SELECT pid,mode,token FROM portfolio_visibility')}
    grants=session.get('portfolio_grants',{}) if not discovery else {}
    def allowed(p):
        pid=p['id'];mode,token=rules.get(pid,('private',''))
        if mode=='public':return True
        if p.get('kind')=='group' or discovery:return False
        return mode in ('unlisted','public') and bool(token) and grants.get(pid)==token
    now=time.time()
    data['portfolios']=[p for p in data.get('portfolios',[]) if dropped_portfolios.is_live(p,now) and allowed(p)]
    platform_tables(c);report_protection_tables(c)
    protected={pid for pid, in c.execute('SELECT pid FROM portfolio_protection')}
    access_tables(c)
    verified={kid for kid, in c.execute("SELECT k.id FROM access_keys k JOIN account_presets a ON a.kid=k.id WHERE a.preset=? AND k.status='active' AND (k.expires IS NULL OR k.expires>?) AND NOT EXISTS (SELECT 1 FROM moderation_holds h WHERE h.kid=k.id)",(VERIFIED_CREATOR,time.time()))}
    owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
    if ftc_pilot.enabled():
        data['portfolios']=[safe for p in data['portfolios'] if (safe:=ftc_pilot.public_view(c,p,owners.get(p['id']),network=ftc_network_view))]
    professions.tables(c)
    verified_professions={kid for kid, in c.execute(
        "SELECT DISTINCT p.kid FROM professional_profiles p JOIN profession_consent v USING(kid,profession) WHERE p.status='verified'")}
    for kid,portfolio in reader_portfolios.published(c):
        if ftc_pilot.enabled() and portfolio.get('template') in ('ftc-team','ftc-archive'):continue
        owners[portfolio['id']]=kid
        data['portfolios'].append(portfolio)
    public_language.tables(c)
    words=public_language.rules(c)
    data['portfolios']=[p for p in data['portfolios'] if not public_language.check(c,p,words)]
    profile_tables(c)
    profile_review.tables(c)
    sensitive={pid for pid, in c.execute('SELECT pid FROM sensitive_portfolios')}
    if sensitive:
        safety_tables(c)
        viewer,_=profile_actor(c)
        reader=readers.actor(c) if not viewer else None
        identity=viewer or reader
        if viewer!='owner' and not (identity and age_access(c,identity)):
            data['portfolios']=[p for p in data['portfolios'] if p['id'] not in sensitive]
    trusted={kid for kid, in c.execute('SELECT kid FROM trusted_creators')}
    public_avatars={}
    public_names={}
    recognition_accounts=set()
    for kid,display,raw in c.execute("SELECT p.kid,k.display,p.data FROM personal_profiles p JOIN access_keys k ON k.id=p.kid WHERE k.status='active' AND (k.expires IS NULL OR k.expires>?) AND NOT EXISTS (SELECT 1 FROM moderation_holds h WHERE h.kid=k.id) AND NOT EXISTS (SELECT 1 FROM auth_incidents i WHERE i.kid=k.id AND i.restriction!='none')",(time.time(),)):
        profile=json.loads(raw)
        if profile.get('visibility')=='public' and not ftc_pilot.participant(c,kid):
            if display:public_names[kid]=display
            if profile.get('avatar'):public_avatars[kid]=profile['avatar']
            if profile.get('show_support') is True:recognition_accounts.add(kid)
    supporter_plans,donors,first_world=public_recognition(c,recognition_accounts,time.time())
    review_tables(c)
    featured=active_showcase_ids(c,time.time())
    flagged={r[0] for r in c.execute("SELECT pid FROM publication_flags UNION SELECT pid FROM public_review_holds")}
    commission_review=offer_review.settings(c)['commission']
    commission_decisions=offer_review.decisions(c,'commission') if commission_review else {}
    sponsors=sponsor_accounts(c)
    if metadata is None:metadata=discovery_portfolio_metadata(c)
    example_staff={'owner':True}
    data['portfolios']=[p for p in data['portfolios'] if p['id'] not in flagged]
    has_books=any(section.get('creativeWork',{}).get('kind')=='book'
                  for p in data['portfolios'] for section in p.get('customSections',[]))
    book_audience='guest'
    if has_books and not discovery:
        if profile_actor(c)[0] or readers.actor(c):
            book_audience='account'
    team_badges=first_roles.badges(c,{p['id'] for p in data['portfolios'] if rules.get(p['id'],('private',))[0]=='public'})
    for p in data['portfolios']:
        creative_library.filter_books(p,book_audience)
        offer_review.restrict_public_commission(p,commission_review,commission_decisions)
        seller_checkout.protect_public_links(p)
        for course in p.get('courses',[]):course['checkout']=''
        for project in p.get('projects',[]):
            project['showcased']=p['id']+':'+project['id'] in featured
        p['showcased']=p['id'] in featured
        p['contentFocus']=portfolio_focus(p)
        sections=p.get('discoverySections',[])
        p['discoveryInterests']=list(dict.fromkeys(key for entry in sections for key in (entry.split('/')[0],entry))) if sections else portfolio_interests(p,p['contentFocus'])
        kid=owners.get(p['id'],'owner')
        # Ignore labels in submitted/imported portfolio content.
        p.pop('siteExample',None)
        if metadata.get(p['id'],{}).get('staff_example') is True and p['id'] in owners:
            if kid not in example_staff:example_staff[kid]=website_manager(c,kid)
            if example_staff[kid]:p['siteExample']=True
        p['sponsored']=kid in sponsors
        p['supporter']=kid in supporter_plans
        p['donor']=kid in donors
        p['firstWorldSupporter']=kid==first_world
        p['showcasedProjects']=any(project['showcased'] for project in p.get('projects',[]))
        p['moderationProtected']=p['id'] in protected
        p['verifiedCreator']=kid in verified
        p['firstBadges']=team_badges.get(kid,[])
        p['verifiedProfession']=kid in verified_professions and kid in public_names
        p['specialTrustedUser']=kid in trusted and kid in public_names
        p['adultOnly']=p['id'] in sensitive
        p['creatorAvatar']=public_avatars.get(kid,'')
        p['creatorDisplayName']=public_names.get(kid,'')
        p['creatorProfileToken']=public_person_token(kid) if kid in public_names else ''
    ids={p['id'] for p in data['portfolios']}
    for p in data['portfolios']:p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i in ids]
    ftc_challenges.public_awards(c,data['portfolios'])
    ftc_challenges.public_connections(c,data['portfolios'])
    if ftc_pilot.enabled():
        for p in data['portfolios']:
            if p.get('template')=='ftc-team':
                safe=ftc_pilot.summary(p)
                adult_only=p.get('adultOnly',False)
                p.clear()
                p.update(safe,adultOnly=adult_only)
                p['hiddenSections']=['community']
    if library_index is not None:
        # Only index explicitly attributed work after all visibility checks.
        for portfolio in data['portfolios']:
            kid=owners.get(portfolio['id'])
            if kid:
                library_index.setdefault(kid,[]).append(portfolio)
    return data

def discovery_portfolio_metadata(c):
    row=c.execute('SELECT value FROM state WHERE name=?',('portfolio_meta',)).fetchone()
    return json.loads(row[0]) if row else {}


def remember_discovery_dates(c, *, existing=(), newly_public=()):
    if not existing and not newly_public:return
    meta=discovery_portfolio_metadata(c)
    changed=False
    now=datetime.now(timezone.utc).isoformat()
    for ids,fresh in ((existing,False),(newly_public,True)):
        for pid in ids:
            entry=meta.setdefault(pid,{})
            if 'first_discovered_at' in entry:continue
            entry['first_discovered_at']=now if fresh else None
            changed=True
    if changed:
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('portfolio_meta',json.dumps(meta)))


def first_discovery_publication(pid, dates):
    first=dates.get('first_discovered_at')
    # Older releases could record a creation date for a legacy public item.
    return first if first and first!=(dates.get('created_at') or portfolio_created(pid)) else None


def set_recent_discovery(c, pid, enabled):
    meta=discovery_portfolio_metadata(c)
    dates=meta.setdefault(pid,{})
    dates['recent_opt_in']=enabled
    if enabled and not first_discovery_publication(pid,dates):
        dates.setdefault('recent_legacy_at',datetime.now(timezone.utc).isoformat())
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('portfolio_meta',json.dumps(meta)))


def creation_date_map(ids,meta):
    return {pid:meta.get(pid,{}).get('created_at') or portfolio_created(pid) for pid in ids}


@app.get('/api/workspace-discovery')
def workspace_discovery():
    return discovery(workspace=True)


@app.get('/api/discovery')
def discovery(workspace=False):
    with closing(db()) as c,c:
        if workspace:
            access_tables(c);platform_tables(c)
            actor,identity=profile_actor(c)
            if not actor:abort(403)
        meta=discovery_portfolio_metadata(c)
        data=visible_snapshot(c,True,metadata=meta,ftc_network_view=workspace);engagement_tables(c);views=dict(c.execute('SELECT portfolio,COUNT(*) FROM engagement_views GROUP BY portfolio'))
        for portfolio in data['portfolios']:
            pid=portfolio['id']
            dates=meta.get(pid,{})
            if pid.startswith('reader_portfolio_'):
                continue
            first_publication=first_discovery_publication(pid,dates)
            portfolio['discoverAddedAt']=first_publication
            portfolio['discoverRecentAt']=(first_publication or dates.get('recent_legacy_at')
                                            if dates.get('recent_opt_in') is True else None)
        data['portfolios'].sort(key=lambda p:(-views.get(p['id'],0),p['id']))
        if not workspace:
            actor,_=profile_actor(c)
        reader=readers.actor(c) if not actor else None
        if reader:
            mfa_tables(c)
            readers.record_activity(c,readers.signed_in(c))
        public_ids={p['id'] for p in data['portfolios']}
        extra={'sponsorTeams':[pid for pid in outreach.enabled(c,app.secret_key) if pid in public_ids]}
        if ftc_pilot.enabled():
            extra['sponsorTeams']=[]
            extra['pilot']=True
            extra['pilotMember']=ftc_pilot.participant(c,actor)
        if workspace:
            c.execute('CREATE TABLE IF NOT EXISTS favourites (kid TEXT,pid TEXT,PRIMARY KEY(kid,pid))')
            workspace_roles=portfolio_roles(c,identity) if identity else {}
            tags,contacts=ftc_network(c,actor,identity,data['portfolios'],workspace_roles)
            extra['ftcTeams']=tags
            extra['firstPrograms']=first_roles.programs(c,actor,workspace_roles)
            extra['firstBadges']=first_roles.badges(c).get(actor,[])
            extra['firstMember']=account_preset(c,actor)==first_roles.MEMBER
            extra['ftcTargets']=[] if ftc_pilot.enabled() else list(contacts)
            extra['favourites']=[pid for pid, in c.execute('SELECT pid FROM favourites WHERE kid=?',(actor,)) if pid in public_ids]
            if actor=='owner':
                draft=storage_capacity.state_value(c,'draft',{}) or {}
                public_ids.update(p['id'] for p in draft.get('portfolios',[]))
            else:
                public_ids.update(workspace_roles)
        # A link grant may include unlisted work. Keep its dates on the original route.
        extra['dates']=None if session.get('portfolio_grants') else creation_date_map(public_ids,meta)
        return jsonify(**extra,language_terms=public_language.rules(c),report_categories=REPORT_CATEGORIES,portfolios=data['portfolios'],preferences=read_preferences(c,actor or reader),focus=FOCUS,templates=TEMPLATE_FOCUS,interest_templates=INTEREST_TEMPLATES,sponsors=public_sponsors(c))

def ftc_network(c,actor,identity,public,roles=None):
    if roles is None:roles=portfolio_roles(c,identity) if identity else {}
    return ftc_challenges.network(c,actor,roles,public,
        lambda: actor!='owner' and (guardian_restriction(c,actor,'contact') or account_preset(c,actor)=='readonly'
                                     or account_status(c,actor)!='Active'))


@app.post('/api/ftc-contact')
def ftc_contact():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token','').encode(),csrf().encode()):abort(403)
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        actor,identity=profile_actor(c)
        if not actor:abort(403)
        target=request.get_json(silent=True)
        if not isinstance(target,dict) or not isinstance(target.get('portfolio'),str):abort(400)
        _,contacts=ftc_network(c,actor,identity,visible_snapshot(c,True)['portfolios'])
        link=contacts.get(target['portfolio'])
        if not link:return jsonify(error='Team contact is unavailable. Refresh your workspace.'),403
        return jsonify(url=link),200,{'Cache-Control':'private, no-store'}


@app.route('/api/favourites',methods=['GET','POST'])
def favourites():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if not actor:abort(403)
        c.execute('CREATE TABLE IF NOT EXISTS favourites (kid TEXT,pid TEXT,PRIMARY KEY(kid,pid))')
        allowed={p['id'] for p in visible_snapshot(c,True)['portfolios']}
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};pid=q.get('pid');marked=q.get('marked')
            if not isinstance(pid,str) or type(marked) is not bool:abort(400)
            if marked:
                if pid not in allowed:abort(404)
                if c.execute('SELECT COUNT(*) FROM favourites WHERE kid=?',(actor,)).fetchone()[0]>=1000:abort(409)
                change=c.execute('INSERT OR IGNORE INTO favourites VALUES (?,?)',(actor,pid)).rowcount
            else:change=-c.execute('DELETE FROM favourites WHERE kid=? AND pid=?',(actor,pid)).rowcount
            engagement_tables(c)
            record_change(c,pid,'favourites',change)
        return jsonify(ids=[pid for pid, in c.execute('SELECT pid FROM favourites WHERE kid=?',(actor,)) if pid in allowed])

@app.route('/api/visibility',methods=['GET','POST'])
def visibility():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);visibility_tables(c);actor,r=profile_actor(c)
        if not actor:abort(403)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        d=get('draft') or {};owned={p['id'] for p in profile_owned(c,actor,d)}
        allowed={p['id'] for p in d.get('portfolios',[])} if actor=='owner' else owned
        kinds={p['id']:p.get('kind') for p in d.get('portfolios',[])}
        for pid in allowed:
            default='members' if kinds[pid]=='group' else 'unlisted'
            c.execute('INSERT OR IGNORE INTO portfolio_visibility VALUES (?,?,?)',(pid,default,secrets.token_urlsafe(32)))

        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};pid=q.get('pid');mode=q.get('mode')
            if not isinstance(pid,str) or pid not in allowed:abort(403)
            if mode not in (('public','members','private') if kinds[pid]=='group' else ('public','unlisted','private')):abort(400)
            if mode in ('public','unlisted'):
                if guardian_restriction(c,actor,'publish'):abort(403,'Parental publishing protections are active.')
                stored_owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
                portfolio=next(p for p in d['portfolios'] if p['id']==pid)
                if portfolio.get('template')=='resume' and portfolio.get('resumeAudience')!=mode:
                    return jsonify(error='Change the résumé audience in Publishing settings.'),409
                status=focus_status(portfolio,read_preferences(c,stored_owner[0] if stored_owner else 'owner'))
                if not status['eligible']:return jsonify(error=' '.join(status['issues']),focus=status),409
            if ftc_pilot.enabled() and pid in ftc_pilot.scope(c)[0]:
                if mode=='public':return jsonify(error='Submit the team summary through Publishing settings for coach review.'),403
                ftc_pilot.clear_approval(c,pid)
            previous=c.execute('SELECT mode FROM portfolio_visibility WHERE pid=?',(pid,)).fetchone()
            live=next((p for p in (get('public') or {}).get('portfolios',[]) if p['id']==pid),None)
            if mode in ('public','unlisted'):
                candidate=live
                if candidate is None:
                    candidate=deepcopy(portfolio)
                    sanitize_public([candidate],allowed)
                violation=screen_publication(c,candidate,actor,True)
                if violation:return publication_error(pid,violation)
            c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,mode,secrets.token_urlsafe(32)))
            if live:
                if previous and previous[0]=='public':remember_discovery_dates(c,existing=(pid,))
                elif mode=='public':remember_discovery_dates(c,newly_public=(pid,))
                if mode in ('public','unlisted'):mark_public_polls(c,pid,live)
        return jsonify(owned=list(owned),modes={pid:mode for pid,mode in c.execute('SELECT pid,mode FROM portfolio_visibility') if pid in allowed})

@app.get('/api/shared-portfolio')
def shared_portfolio():
    pid=request.args.get('portfolio','');token=request.args.get('key','')
    with closing(db()) as c,c:
        visibility_tables(c);row=c.execute('SELECT mode,token FROM portfolio_visibility WHERE pid=?',(pid,)).fetchone()
        if row and row[0] in ('unlisted','public') and token and secrets.compare_digest(token,row[1]):
            grants=session.get('portfolio_grants',{});grants[pid]=token;session['portfolio_grants']=dict(list(grants.items())[-12:])
        p=next((p for p in visible_snapshot(c,ftc_network_view=True)['portfolios'] if p['id']==pid),None)
        if not p:abort(404)
        return jsonify(portfolio=p),200,{'Cache-Control':'private, no-store'}

def csrf():
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(32)
    return session['csrf']

IDLE_CONFIRMED_MINUTES=12
IDLE_CONFIRMED_MAX_MINUTES=30
SECURITY_DEFAULTS={'idle_minutes':5,'grace_minutes':2,'admin_seconds':15,'member_seconds':60,'upload_minutes':30}

def security_policy(c):
    row=c.execute('SELECT value FROM state WHERE name=?',('security_policy',)).fetchone()
    values=json.loads(row[0]) if row else {}
    explicit=values.pop('idle_defaults_version',0)
    if not explicit and values.get('idle_minutes')==15 and values.get('grace_minutes')==5:
        values.update(idle_minutes=5,grace_minutes=2)
    return {**SECURITY_DEFAULTS,**values}

@app.route('/api/security-policy',methods=['GET','POST'])
def security_policy_api():
    with closing(db()) as c,c:
        access_tables(c)
        if not (is_owner() or access_identity(c)): abort(403)
        if request.method=='GET': return jsonify(security_policy(c))
        if not is_owner() or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True);bounds={'idle_minutes':(0,120),'grace_minutes':(1,30),'admin_seconds':(0,3600),'member_seconds':(0,3600),'upload_minutes':(5,60)}
        if not isinstance(q,dict) or set(q)!=set(bounds) or any(type(q[k]) is not int or not lo<=q[k]<=hi for k,(lo,hi) in bounds.items()): abort(400)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('security_policy',json.dumps({**q,'idle_defaults_version':1})));return jsonify(q)

def idle_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS session_activity (sid TEXT PRIMARY KEY, touched REAL NOT NULL, upload_until REAL NOT NULL DEFAULT 0)')

def idle_schedule(c,sid):
    idle_tables(c)
    row=c.execute('''SELECT a.touched,a.upload_until,s.value,confirmed.value FROM session_activity a
        LEFT JOIN state s ON s.name=? LEFT JOIN state confirmed ON confirmed.name=? WHERE a.sid=?''',
                  ('idle_confirmed:'+sid,'idle_confirmed_at:'+sid,sid)).fetchone()
    if not row:return None
    policy=security_policy(c)
    if not policy['idle_minutes']:return (None,None)
    touched,upload_until,confirmation,confirmed_at=row
    warning=touched+60*policy['idle_minutes']
    if confirmation:
        until=json.loads(confirmation)
        warning=until if confirmed_at and touched<=json.loads(confirmed_at) else max(warning,until)
    return max(warning,upload_until),max(warning+60*policy['grace_minutes'],upload_until)


def idle_valid(c,sid):
    schedule=idle_schedule(c,sid)
    return schedule is not None and (schedule[1] is None or schedule[1]>time.time())


def prune_idle_activity(c,now):
    c.execute('DELETE FROM session_activity WHERE touched<? AND upload_until<?',(now-86400,now))
    c.execute('''DELETE FROM state
        WHERE (name LIKE 'idle_confirmed:%' OR name LIKE 'idle_confirmed_at:%')
        AND NOT EXISTS (SELECT 1 FROM session_activity a WHERE name IN ('idle_confirmed:'||a.sid,'idle_confirmed_at:'||a.sid))''')


def idle_start(sid):
    with closing(db()) as c,c:
        idle_tables(c)
        now=time.time()
        prune_idle_activity(c,now)
        c.execute('INSERT OR REPLACE INTO session_activity VALUES (?,?,0)',(sid,now))


def idle_schedule_response(c,sid,now):
    schedule=idle_schedule(c,sid)
    if schedule is None:abort(403)
    warning,expires=schedule
    return jsonify(ok=True,server_time=now,warning_at=warning,expires_at=expires,
                   default_minutes=IDLE_CONFIRMED_MINUTES,max_minutes=IDLE_CONFIRMED_MAX_MINUTES),200,{'Cache-Control':'private, no-store'}


@app.route('/api/session-activity',methods=['GET','POST'])
def session_activity():
    if request.method=='POST' and not secrets.compare_digest(request.headers.get('X-CSRF-Token','').encode(),csrf().encode()):abort(403)
    with closing(db()) as c,c:
        access_tables(c);idle_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        sid=session.get('sid') if session.get('owner') else session.get('access_sid')
        if not sid or not (is_owner() or access_identity(c)):abort(403)
        now=time.time()
        if request.method=='GET':return idle_schedule_response(c,sid,now)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action not in ('touch','upload','finish','confirm'):abort(400)
        if action=='confirm':
            minutes=q.get('next_check_minutes',IDLE_CONFIRMED_MINUTES)
            if type(minutes) is not int or not 1<=minutes<=IDLE_CONFIRMED_MAX_MINUTES:
                return jsonify(error=f'Choose a whole number between 1 and {IDLE_CONFIRMED_MAX_MINUTES} minutes.'),400
            warning,expires=idle_schedule(c,sid)
            if expires is not None and now>=expires:abort(403)
            if warning is not None and now>=warning:
                c.executemany('INSERT OR REPLACE INTO state VALUES (?,?)',
                              [('idle_confirmed:'+sid,json.dumps(now+60*minutes)),('idle_confirmed_at:'+sid,json.dumps(now))])
                c.execute('UPDATE session_activity SET touched=? WHERE sid=?',(now,sid))
        elif action=='upload':
            c.execute('UPDATE session_activity SET touched=?,upload_until=CASE WHEN upload_until>? THEN upload_until ELSE ? END WHERE sid=?',(now,now,now+60*security_policy(c)['upload_minutes'],sid))
        elif action=='finish':
            c.execute('UPDATE session_activity SET touched=?,upload_until=0 WHERE sid=?',(now,sid))
        else:
            c.execute('UPDATE session_activity SET touched=? WHERE sid=?',(now,sid))
        return idle_schedule_response(c,sid,now)

def owner_password_session(c):
    # Password-stage identity is only sufficient for MFA enrolment/verification.
    sid=session.get('sid')
    if session.get('reader_session') or session.get('access_sid') or session.get('owner') is not True or not isinstance(sid,str) or not sid: return False
    row=c.execute("SELECT value FROM state WHERE name='owner_session'").fetchone()
    active=json.loads(row[0]) if row else {}
    return bool(active.get('expires',0)>time.time() and secrets.compare_digest(active.get('sid',''),sid) and idle_valid(c,sid))

def is_owner():
    with closing(db()) as c,c:
        if not owner_password_session(c) or owner_guard.held(c): return False
        mfa_tables(c)
        row=c.execute("SELECT generation FROM mfa_accounts WHERE kid='owner'").fetchone()
        return bool(row and session.get('mfa_verified')==[session.get('sid'),row[0]])

def owner_recent():
    stamp=session.get('mfa_at',0)
    return is_owner() and type(stamp) in (int,float) and 0<=time.time()-stamp<300


def protected(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if not is_owner(): return jsonify(error='Owner login required'),403
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): return jsonify(error='Invalid security token'),403
        return fn(*a,**kw)
    return wrapped

app.config['PRIVATE_PREVIEW']=os.environ.get('NEXOVIA_PRIVATE_PREVIEW','1')!='0'
app.config['FTC_PILOT']=os.environ.get('NEXOVIA_FTC_PILOT','1')=='1'

@app.context_processor
def preview_context():
    return {'private_preview':app.config['PRIVATE_PREVIEW'],'google_signin_available':bool(google_signin.config()),'blocked_search_words':content_language.BLOCKED_TERMS}

@app.after_request
def headers(r):
    record_owner_activity(r)
    r.headers['TDM-Reservation']='1'
    if r.status_code<400 and getattr(g,'protection_expired',False):
        r.headers['X-Portfolio-Protection-Expired']='1'
    if getattr(g,'owner_source_cookie',False):
        r.set_cookie('nx_owner_source',secrets.token_urlsafe(32),max_age=86400,secure=app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Strict')
    if getattr(g,'login_device',None):
        r.set_cookie('nx_login_device',g.login_device,max_age=30*86400,secure=app.config['SESSION_COOKIE_SECURE'],httponly=True,samesite='Strict')
    if getattr(g,'owner_decoy_alert',False):email_alert('decoy_recovery')
    if getattr(g,'owner_login_alert',False) and r.status_code<400:
        with closing(db()) as c,c:
            known=owner_guard.recognize_device(c,r,app.config['SESSION_COOKIE_SECURE'])
        if not known:email_alert('owner_new_device')
    if getattr(g,'compromise_notice',None) and r.status_code<400 and MAIL_SLOTS.acquire(False):
        address=g.compromise_notice
        def notice():
            try:
                mail_send(address,'Nexovia Hub security notice','We paused your account after confirming a security incident. To recover it, open https://nexovia.example/account-recovery. If you did not expect this message, contact Nexovia Hub support.')
            except Exception:
                app.logger.warning('Compromise notice delivery failed')
            finally:
                MAIL_SLOTS.release()
        Thread(target=notice,daemon=True).start()
    if getattr(g,'notify_manager_change',False) and r.status_code<400:
        email_alert('manager_change')
    if getattr(g,'owner_unlock_mail',None):
        address,proof=g.owner_unlock_mail
        try:mail_send(address,'Nexovia Hub owner sign-in hold','Open your saved owner bookmark and select Restore sign-in. Your single-use code is '+proof+'. Your password and authenticator are still required.')
        except Exception:app.logger.warning('Owner unlock email delivery failed')
    if getattr(g,'owner_recovery_alert',False) and r.status_code<400:email_alert('recovery')
    r.headers['X-Content-Type-Options']='nosniff'; r.headers['X-Frame-Options']='DENY'; r.headers['Referrer-Policy']='no-referrer'
    if request.path.startswith('/api/'):
        r.headers['Cross-Origin-Resource-Policy']='same-origin'
    discovery_document=request.path in ('/robots.txt', '/llms.txt', '/sitemap.xml')
    public_page=request.path in ('/about', '/security', '/intro', '/policies', '/content-terms')
    if not (request.path=='/' or request.path in INDEXABLE_PUBLIC_PAGES or discovery_document or (public_page and not app.config['PRIVATE_PREVIEW'])):
        r.headers['X-Robots-Tag']='noindex, nofollow'
    r.headers['Cache-Control']='private, no-cache' if request.endpoint=='frontend_asset' and r.status_code in (200,304) else 'no-store'
    if request.endpoint!='frontend_asset':
        r.headers['Pragma']='no-cache'
        r.headers['Expires']='0'
        r.headers['CDN-Cache-Control']='no-store'
        r.vary.add('Cookie')
        if request.endpoint in ('logout','access_logout','schools.logout') and r.status_code<400:
            r.headers['Clear-Site-Data']='"cache"'
    r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; media-src 'self' blob: data:; connect-src 'self'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    if BUCKET_ENABLED:
        endpoint=urlsplit(os.environ.get('ENDPOINT',''))
        if endpoint.scheme=='https' and re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]+)?',endpoint.netloc):
            origin='https://'+endpoint.netloc
            r.headers['Content-Security-Policy']=r.headers['Content-Security-Policy'].replace("media-src 'self' blob: data:;", "media-src 'self' blob: data: "+origin+";").replace("frame-src 'self' blob:;", "frame-src 'self' blob: "+origin+";")
    if request.endpoint=='index':
        r.headers['Content-Security-Policy']=r.headers['Content-Security-Policy'].replace(
            "frame-src 'self' blob:", "frame-src 'self' blob: https://www.youtube-nocookie.com")
    external_forms={'start_plan_checkout':'https://checkout.stripe.com','membership':'https://checkout.stripe.com','donate':'https://buy.stripe.com','github_repository':'https://api.github.com https://codeload.github.com'}
    if request.endpoint in external_forms:
        r.headers['Content-Security-Policy']=r.headers['Content-Security-Policy'].replace("form-action 'self';","form-action 'self' "+external_forms[request.endpoint]+";")
    r.headers['Cross-Origin-Opener-Policy']='same-origin-allow-popups'
    r.headers['X-Permitted-Cross-Domain-Policies']='none'
    r.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    if not LOCAL: r.headers['Strict-Transport-Security']='max-age=31536000'
    return r


OWNER_ACTIVITY_IGNORED={'session_activity','notification_counts','engagement'}


def owner_activity_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS owner_activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, operation TEXT NOT NULL,
        method TEXT NOT NULL, status INTEGER NOT NULL, detail TEXT NOT NULL
    )""")


def record_owner_activity(response):
    if (request.method not in ('POST','PUT','PATCH','DELETE')
            or not request.path.startswith('/api/')
            or not request.endpoint or request.endpoint in OWNER_ACTIVITY_IGNORED
            or not session.get('owner')):
        return
    try:
        if not is_owner():
            return
        operation=getattr(g,'owner_activity_operation',request.endpoint.replace('_',' '))
        detail=''
        if request.endpoint in ('owner_email','owner_email_test') and response.is_json:
            data=response.get_json(silent=True)
            if isinstance(data,dict) and isinstance(data.get('error'),str):
                detail=data['error'][:300]
        with closing(db()) as c,c:
            owner_activity_tables(c)
            c.execute('INSERT INTO owner_activity (at,operation,method,status,detail) VALUES (?,?,?,?,?)',
                      (time.time(),operation,request.method,response.status_code,detail))
            c.execute('DELETE FROM owner_activity WHERE id <= (SELECT MAX(id)-5000 FROM owner_activity)')
    except sqlite3.Error:
        app.logger.warning('Could not save owner activity')


@app.get('/api/owner-activity')
def owner_activity():
    if not is_owner():
        abort(403)
    before=request.args.get('before',9223372036854775807,type=int)
    before=max(0,min(before,9223372036854775807))
    failures=request.args.get('failures')=='1'
    with closing(db()) as c,c:
        owner_activity_tables(c)
        query='SELECT id,at,operation,method,status,detail FROM owner_activity WHERE id<?'
        if failures:
            query+=' AND status>=400'
        rows=c.execute(query+' ORDER BY id DESC LIMIT 51',(before,)).fetchall()
    return jsonify(items=[dict(id=i,at=at,operation=op,method=method,status=status,detail=detail)
                          for i,at,op,method,status,detail in rows[:50]],more=len(rows)>50)


import smtplib, ssl
from email.message import EmailMessage
from urllib.error import HTTPError, URLError
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen
MAIL_SLOTS=__import__('threading').BoundedSemaphore(2)
SIGNIN_SLOTS=__import__('threading').BoundedSemaphore(2)
MAIL_EVENTS={'recovery','backup_completed','backup_failed'}
MAIL_EVENT_MESSAGES={
    'security_overview_downloaded':'A Nexovia Hub security overview download was authorized. If this was unexpected, review Owner activity from your saved owner bookmark.',
    'security_overview_denied':'A security overview download verification failed. The submitting owner session was revoked. Review Owner activity from your saved owner bookmark.',
    'manager_change':'A website manager changed account access. Review Accounts and the security review page. You can suspend the manager or restore an affected account from Accounts.',
    'owner_new_device':'A Nexovia Hub Owner sign-in completed two-factor verification in a browser without a recognized device cookie. Review Authentication security incidents if this was unexpected.',
    'decoy_recovery':'An Owner decoy recovery code was submitted. The submitting owner session was revoked and its sign-in source was temporarily blocked. Review Authentication activity from your saved Owner portal.',
    'recovery':'An Owner recovery code was used. If unexpected, sign in through your saved private portal and review authentication activity.',
    'backup_completed':'An encrypted database backup was generated.',
    'backup_failed':'Database backup generation failed.',
}
class MailDeliveryError(RuntimeError):
    pass


def mail_configured():
    if os.environ.get('RESEND_API_KEY'):
        return bool(os.environ.get('RESEND_FROM'))
    return bool(os.environ.get('SMTP_HOST') and os.environ.get('SMTP_FROM')
                and (not os.environ.get('SMTP_USER') or os.environ.get('SMTP_PASSWORD')))

def valid_mail_address(address):
    return isinstance(address,str) and len(address)<=254 and bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}",address))


def mail_send(address,subject,body,*,idempotency_key=None):
    if not mail_configured():
        raise RuntimeError('Mail provider not configured')
    reply_to=os.environ.get('MAIL_REPLY_TO','').strip()
    if reply_to and not valid_mail_address(reply_to):
        app.logger.warning('Ignoring invalid mail reply address configuration')
        reply_to=''
    api_key=os.environ.get('RESEND_API_KEY')
    if api_key:
        message={'from':os.environ['RESEND_FROM'],'to':[address],'subject':subject,'text':body}
        if reply_to:
            message['reply_to']=reply_to
        payload=json.dumps(message)
        outbound=Request('https://api.resend.com/emails',data=payload.encode('utf-8'),headers={
            'Authorization':'Bearer '+api_key,
            **({'Idempotency-Key':idempotency_key} if idempotency_key else {}),
            'Content-Type':'application/json',
            'User-Agent':'Nexovia-Hub/1.0',
        },method='POST')
        try:
            with urlopen(outbound,timeout=10):
                pass
        except HTTPError as error:
            status=error.code
            error.close()
            app.logger.warning('Resend rejected delivery with HTTP %s',status)
            detail={
                400:'Check the sender and recipient email addresses.',
                401:'Check the Resend API key in Railway.',
                403:'Check the API key permissions and verify the sender domain in Resend.',
                422:'Check the sender and recipient settings in Resend.',
                429:'Resend is limiting requests. Wait before trying again.',
            }.get(status,'Check the email request in Resend Logs.')
            raise MailDeliveryError(f'Resend returned HTTP {status}. {detail}') from None
        except (URLError,TimeoutError):
            app.logger.warning('Resend connection failed')
            raise MailDeliveryError('Could not connect to Resend. Try again later.') from None
        return
    host=os.environ.get('SMTP_HOST'); sender=os.environ.get('SMTP_FROM')
    msg=EmailMessage();msg['From']=sender;msg['To']=address;msg['Subject']=subject;msg.set_content(body)
    if reply_to:msg['Reply-To']=reply_to
    if idempotency_key:msg['Message-ID']='<'+idempotency_key+'@nexovia.example>'
    with smtplib.SMTP_SSL(host,int(os.environ.get('SMTP_PORT','465')),timeout=10,context=ssl.create_default_context()) as client:
        if os.environ.get('SMTP_USER'):client.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
        client.send_message(msg)
def notification_address(settings,event):
    if event=='security_overview_downloaded':
        address=os.environ.get('SECURITY_OVERVIEW_ALERT_EMAIL','').strip()
        return address if valid_mail_address(address) else settings.get('security')
    if event in ('decoy_recovery','owner_new_device','manager_change','security_overview_denied'):
        return settings.get('security')
    if event not in MAIL_EVENT_MESSAGES or event not in settings.get('events',[]):
        return None
    return settings.get('security' if event=='recovery' else 'backup')


def deliver_notification(event,address,send):
    if not address:
        return 'skipped'
    try:
        send(address,'Nexovia Hub security notification',MAIL_EVENT_MESSAGES[event])
    except Exception:
        return 'failed'
    return 'sent'


def email_alert(event):
    try:
        address=notification_address(get('owner_email') or {},event)
        emergency=event in ('decoy_recovery','owner_new_device','security_overview_denied','security_overview_downloaded')
        if not address or not (emergency or MAIL_SLOTS.acquire(False)):return
        def deliver():
            try:
                if deliver_notification(event,address,mail_send)=='failed':
                    app.logger.warning('Owner notification delivery failed')
            finally:
                if not emergency:MAIL_SLOTS.release()
        try:
            Thread(target=deliver,daemon=True).start()
        except Exception:
            if not emergency:MAIL_SLOTS.release()
            raise
    except Exception:app.logger.warning('Owner notification unavailable')

# Bump this release identifier for each new application release, not redeployments.
EMAIL_TEST_RELEASE='0.19.68.11'
def email_test_state(c):
    c.execute('CREATE TABLE IF NOT EXISTS owner_email_tests (release TEXT PRIMARY KEY, status TEXT NOT NULL, expires REAL NOT NULL, digest TEXT NOT NULL, address TEXT NOT NULL)')
    c.execute("UPDATE owner_email_tests SET status='expired',digest='' WHERE status IN ('sending','pending') AND expires<=?",(time.time(),))
    return c.execute('SELECT status,expires,digest,address FROM owner_email_tests WHERE release=?',(EMAIL_TEST_RELEASE,)).fetchone()

@app.route('/api/owner-email-test',methods=['GET','POST'])
def owner_email_test():
    if not is_owner():abort(403)
    if request.method=='GET':
        with closing(db()) as c,c:
            row=email_test_state(c)
        return jsonify(status=row[0] if row else 'available',expires=row[1] if row else None,release=EMAIL_TEST_RELEASE,server_time=time.time())
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()) or not owner_recent():return jsonify(error='Recent two-factor verification required'),403
    b=request.get_json(silent=True)
    if not isinstance(b,dict):return jsonify(error='Invalid request'),400
    action=b.get('action')
    g.owner_activity_operation={'send':'Send email connection test',
                                'confirm':'Confirm email connection test'}.get(action,'Email connection test') if isinstance(action,str) else 'Email connection test'
    if action=='send':
        if not mail_configured():return jsonify(error='Mail provider not configured'),400
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if email_test_state(c):return jsonify(error='Test already used for this release'),409
            row=c.execute("SELECT value FROM state WHERE name='owner_email'").fetchone()
            address=(json.loads(row[0]) if row else {}).get('security')
            if not address:return jsonify(error='Configure and verify your security email first'),400
            token=secrets.token_urlsafe(24)
            c.execute('INSERT INTO owner_email_tests VALUES (?,?,?,?,?)',(EMAIL_TEST_RELEASE,'sending',time.time()+300,hashlib.sha256(token.encode()).hexdigest(),address))
        try:
            mail_send(address,'Nexovia Hub email connection test','Enter this one-time test token in your Owner dashboard within five minutes: '+token+'\nThis is not a login or recovery code.')
        except Exception as error:
            with closing(db()) as c,c:c.execute("UPDATE owner_email_tests SET status='failed',digest='' WHERE release=? AND status='sending'",(EMAIL_TEST_RELEASE,))
            if isinstance(error,MailDeliveryError):
                return jsonify(error=str(error)+' Test allowance consumed.'),503
            return jsonify(error='Mail delivery failed. Test allowance consumed.'),503
        with closing(db()) as c,c:
            email_test_state(c)
            c.execute("UPDATE owner_email_tests SET status='pending' WHERE release=? AND status='sending'",(EMAIL_TEST_RELEASE,))
        return jsonify(ok=True)
    if action=='confirm':
        token=b.get('token')
        if not isinstance(token,str) or len(token)>100:return jsonify(error='Invalid token'),400
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE');row=email_test_state(c)
            cfg=c.execute("SELECT value FROM state WHERE name='owner_email'").fetchone()
            address=(json.loads(cfg[0]) if cfg else {}).get('security')
            if not row or row[0]!='pending' or row[1]<=time.time() or row[3]!=address or not hmac.compare_digest(row[2],hashlib.sha256(token.encode()).hexdigest()):return jsonify(error='Invalid or expired test token'),400
            c.execute("UPDATE owner_email_tests SET status='verified',digest='' WHERE release=?",(EMAIL_TEST_RELEASE,))
        return jsonify(ok=True)
    return jsonify(error='Invalid action'),400

@app.route('/api/owner-email',methods=['GET','POST'])
def owner_email():
    if not is_owner():abort(403)
    if request.method=='POST' and not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
        return jsonify(error='Invalid security token. Reload the page and try again.'),403
    cfg=get('owner_email') or {'events':sorted(MAIL_EVENTS)}
    if request.method=='GET':
        shown=False
        if request.args.get('reveal')=='1':
            with closing(db()) as c,c:
                shown=email_reveal.consume(c,'owner')
        config={'events':cfg.get('events',[]),'has_security':bool(cfg.get('security')),'has_backup':bool(cfg.get('backup'))}
        if shown:config.update({key:cfg[key] for key in ('security','backup') if cfg.get(key)})
        return jsonify(config=config,configured=mail_configured()),200,{'Cache-Control':'private, no-store'}
    if not 0<=time.time()-session.get('mfa_at',0)<300:return jsonify(error='Verify two-factor authentication again first.'),403
    b=request.get_json(silent=True)
    if not isinstance(b,dict):return jsonify(error='Invalid request'),400
    action=b.get('action');kind=b.get('kind')
    if isinstance(action,str):
        g.owner_activity_operation={'request':'Request email verification',
                                    'confirm':'Confirm email verification',
                                    'preferences':'Save email notification preferences'}.get(action,'Email settings')
    if action=='preferences':
        events=b.get('events');
        if not isinstance(events,list) or any(not isinstance(x,str) or x not in MAIL_EVENTS for x in events):return jsonify(error='Invalid preferences'),400
        cfg['events']=sorted(set(events));put('owner_email',cfg);return jsonify(ok=True)
    if kind not in ('security','backup','both'):return jsonify(error='Invalid email type'),400
    kinds=('security','backup') if kind=='both' else (kind,)
    if action=='request':
        if not mail_configured():return jsonify(error='Mail provider not configured'),400
        address=b.get('address','')
        if not valid_mail_address(address):return jsonify(error='Invalid email address'),400
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE');r=c.execute("SELECT value FROM state WHERE name='owner_email_pending'").fetchone();old=json.loads(r[0]) if r else {}
            if time.time()-old.get('at',0)<60:return jsonify(error='Wait one minute before requesting another code'),429
            token=secrets.token_urlsafe(24);pending={'kind':kind,'address':address,'digest':hashlib.sha256(token.encode()).hexdigest(),'at':time.time(),'sid':session['sid']}
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('owner_email_pending',json.dumps(pending)))
        try:mail_send(address,'Verify Nexovia Hub email','Enter this verification token in your Owner dashboard: '+token)
        except MailDeliveryError as error:return jsonify(error=str(error)),503
        except Exception:return jsonify(error='Email delivery failed; check mail provider configuration'),503
        return jsonify(ok=True)
    if action=='confirm':
        token=b.get('token','')
        if not isinstance(token,str) or len(token)>100:return jsonify(error='Invalid token'),400
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE');r=c.execute("SELECT value FROM state WHERE name='owner_email_pending'").fetchone();pending=json.loads(r[0]) if r else {}
            if pending.get('kind')!=kind or pending.get('sid')!=session.get('sid') or time.time()-pending.get('at',0)>600 or not hmac.compare_digest(pending.get('digest',''),hashlib.sha256(token.encode()).hexdigest()):return jsonify(error='Invalid or expired verification token'),400
            r=c.execute("SELECT value FROM state WHERE name='owner_email'").fetchone()
            cfg=json.loads(r[0]) if r else {'events':sorted(MAIL_EVENTS)}
            changed_addresses={cfg.get(key) for key in kinds if cfg.get(key) and cfg[key]!=pending['address']}
            cfg.update({key:pending['address'] for key in kinds})
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('owner_email',json.dumps(cfg)))
            c.execute("DELETE FROM state WHERE name='owner_email_pending'")
            mfa_event_tables(c)
            c.execute('INSERT INTO mfa_events(at,kid,name,context,result,method) VALUES (?,?,?,?,?,?)',
                      (time.time(),'owner','Owner','email change','success','verified email'))
        for previous in changed_addresses:
            try:mail_send(previous,'Nexovia Hub email changed','An Owner notification address for your account was changed.')
            except Exception:app.logger.warning('Previous email notification failed')
        return jsonify(ok=True)
    return jsonify(error='Invalid action'),400


def themed_login(owner_mode,error,*,provider=False):
    key_mode=not owner_mode and (request.endpoint in ('create_account','creator_invitation') or request.args.get('mode')=='key')
    provider=provider or request.endpoint=='creator_providers'
    account_choice='create' if key_mode else 'sso' if provider else 'creator'
    title='Owner login' if owner_mode else ('Create a creator account' if key_mode else 'Single sign-on' if provider else 'User login')
    if provider and request.args.get('reason')=='google':
        error=error or 'Google sign-in did not finish. You can try again or use User login.'
    session['signin_form_at']=time.time()
    remembered=''
    if not owner_mode and not key_mode and request.method=='GET':
        with closing(db()) as c,c:
            remembered=sign_in_hint(c,'creator')
    return render_template('accounts/sign_in.html',google_signin_enabled=not owner_mode and bool(google_signin.config()),remembered=remembered,account_choice=account_choice,remember_allowed=browser_choice()=='allow',title=title,owner_mode=owner_mode,invitation_page=request.endpoint=='creator_invitation',key_mode=key_mode,focus_options=FOCUS,selected_focus=request.form.getlist('focus'),error=error,token=csrf(),policy_version=POLICY_VERSION,inactive=request.method=='GET' and request.args.get('reason')=='inactivity')

def entry_address():
    return ((get('owner_email') or {}).get('security') or '').strip()


def entry_mail(address,code):
    def deliver():
        try:
            mail_send(address,'Nexovia Hub sign-in code',
                      'Your code is '+code+'. Enter it in the browser that requested it within 10 minutes. '
                      'Never share this code. It does not replace your password or second factor. '
                      'If you did not request it, ignore this message.')
        except Exception:
            app.logger.warning('Sign-in email delivery failed')
    Thread(target=deliver,daemon=True).start()


@app.route('/sign-in/email',methods=['GET','POST'])
def email_entry():
    def page(error=''):
        return render_template('accounts/email_entry.html',token=csrf(),error=error,
                               pending=session.get('entry_requested',0)>time.time()-600)
    if request.method=='GET':
        return page()
    if not session.get('csrf') or not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
        abort(403)
    now=time.time()
    address=entry_address()
    target=owner_guard.digest('entry-target',address.lower())
    if request.form.get('action')=='send':
        candidate=request.form.get('username','').strip()
        if not valid_mail_address(candidate):
            return page('Enter your complete email address.')
        session['entry_requested']=now
        nonce=session.setdefault('entry_nonce',secrets.token_urlsafe(32))
        if valid_mail_address(address) and hmac.compare_digest(target,owner_guard.digest('entry-target',candidate.lower())):
            with closing(db()) as c,c:
                c.execute('BEGIN IMMEDIATE')
                state=passkeys.read(c,'entry_mail_window')
                sent=[t for t in state.get('sent',[]) if t>now-86400]
                if not sent or (now-max(sent)>=90 and len(sent)<12 and sum(t>now-3600 for t in sent)<5):
                    code=f'{secrets.randbelow(100000000):08d}'
                    active=[item for item in state.get('active',[]) if item['expires']>now]
                    active.append(dict(browser=owner_guard.digest('entry-browser',nonce),expires=now+600,
                                       address=target,attempts=0,proof=owner_guard.digest('entry-code',nonce+code)))
                    passkeys.save(c,'entry_mail_window',dict(sent=sent+[now],active=active))
                else:code=None
            if code:entry_mail(address,code)
        return redirect('/sign-in/email',303)
    nonce=session.get('entry_nonce','')
    code=request.form.get('code','').strip()
    if nonce and valid_mail_address(address) and re.fullmatch('[0-9]{8}',code):
        browser=owner_guard.digest('entry-browser',nonce)
        proof=owner_guard.digest('entry-code',nonce+code)
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            state=passkeys.read(c,'entry_mail_window')
            items=[item for item in state.get('active',[]) if item['expires']>now]
            own=[item for item in items if item['browser']==browser and item['address']==target]
            if own:
                accepted=any(hmac.compare_digest(item['proof'],proof) for item in own)
                for item in own:item['attempts']+=1
                state['active']=[item for item in items if item['attempts']<5 and not (accepted and item in own)]
                passkeys.save(c,'entry_mail_window',state)
                if accepted:
                    session.clear()
                    session['mail_entry_until']=now+600
                    session['mail_entry_target']=target
                    session['csrf']=secrets.token_urlsafe(32)
                    return redirect('/owner-login',303)
    return page('Code unavailable or expired. Use the same browser and check your email.')


def valid_mail_entry():
    return (session.get('mail_entry_until',0)>time.time() and
            session.get('mail_entry_target')==owner_guard.digest('entry-target',entry_address().lower()))


OWNER_LOGIN_FALLBACK=os.environ.get('OWNER_LOGIN_FALLBACK','')=='1' and not os.getenv('RAILWAY_ENVIRONMENT_ID')
OWNER_PORTAL_PATH=os.environ.get('OWNER_EMERGENCY_PORTAL_PATH','')
if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',OWNER_PORTAL_PATH):
    OWNER_PORTAL_PATH=''

@app.route('/owner-login',methods=['GET','POST'],defaults={'portal':'bookmark'})
@app.route('/login',methods=['GET','POST'],defaults={'portal':None})
@app.route('/owner-portal/<portal>',methods=['GET','POST'])
def login(portal):
    if portal=='bookmark':
        by_mail=valid_mail_entry()
        if not OWNER_PORTAL_PATH and not by_mail:
            if session.pop('mail_entry_until',None):
                session.pop('mail_entry_target',None)
                return redirect('/sign-in/email',303)
            abort(404)
        if request.method=='POST':
            valid_entry=bool(OWNER_PORTAL_PATH) and secrets.compare_digest(request.form.get('entry','').encode(),OWNER_PORTAL_PATH.encode())
            if not by_mail and not valid_entry and session.get('owner_entry_until',0)<=time.time():abort(404)
    elif portal is None:
        if not OWNER_LOGIN_FALLBACK: abort(404)
    elif not OWNER_PORTAL_PATH or not secrets.compare_digest(portal.encode('utf-8'),OWNER_PORTAL_PATH.encode('utf-8')): abort(404)
    if request.method=='GET':
        if is_owner():return redirect(mfa_return_path('owner'))
        if session.get('owner') or session.get('access_sid') or session.get('reader_session') or session.get('sid'):
            with closing(db()) as c,c:
                if not mfa_actor(c)[0]:
                    # Issue the new form token after clearing the expired identity.
                    session.clear()
        if portal=='bookmark' and not by_mail and session.get('owner_entry_until',0)<=time.time():
            session['signin_form_at']=time.time()
            return render_template('accounts/bookmark.html',token=csrf())
    error=''
    if request.method=='POST':
        if time.time()-session.get('signin_form_at',time.time())>900:
            session.pop('csrf',None)
            return themed_login(True,'This sign-in form expired. Enter your details again.'),403
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            return themed_login(True,'This sign-in form expired or the session cookie is missing. Open your saved owner bookmark again, allow necessary cookies for this site, and re-enter your password.'),403
        if portal=='bookmark' and valid_entry:
            session['owner_entry_until']=time.time()+300
            if request.form.get('action')=='open-bookmark':
                return redirect(request.path,303)
        if request.form.get('action')=='unlock':
            with closing(db()) as c,c:
                incident_tables(c)
                restored=owner_guard.unlock(c,request.form.get('unlock',''))
            return themed_login(True,'Sign-in restored. Enter your password to continue.' if restored else 'Restoration code unavailable.')
        # Persist password failures across workers and restarts.
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if owner_guard.held(c):return themed_login(True,'Sign-in is temporarily held. Use the restoration code sent to your configured security email, or retry after the hold expires.'),429
            row=c.execute("SELECT value FROM state WHERE name='login_attempts'").fetchone()
            attempts=[x for x in (json.loads(row[0]) if row else []) if time.time()-x<300]
            candidate=request.form.get('password','')
            valid=len(candidate)<=1024 and check_password_hash(PASSWORD,candidate)
            if valid:attempts=[]
            else:
                attempts.append(time.time())
                security_signals.record('owner_password')
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('login_attempts',json.dumps(attempts)))
            if len(attempts)>=10:
                owner_guard.hold(c,'password',(get('owner_email') or {}).get('security'),900)
                return themed_login(True,'Sign-in held for 15 minutes. Check your security email for a restoration code.'),429
        if valid:
            g.owner_source_cookie=len(request.cookies.get('nx_owner_source',''))!=43
            remember=request.form.get('remember')=='1'
            session.clear(); session['owner']=True; session['remember_owner_device']=remember; session.permanent=True; session['sid']=secrets.token_urlsafe(32); session['sales_login_at']=time.time(); put('owner_session',{'sid':session['sid'],'expires':time.time()+28800}); idle_start(session['sid']); csrf()
            response=redirect('/two-factor')
            if remember or not browser_choice():set_browser_choice(response,remember)
            if not remember:
                with closing(db()) as c,c:owner_guard.forget_device(c,response)
            app.logger.warning('Owner password verified')
            return response
        app.logger.warning('Owner login rejected'); error='Incorrect password'
    return themed_login(True,error)

# Collaborator credentials are separate from owner sessions.
def access_tables(c):
    incident_tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS access_keys (id TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, label TEXT NOT NULL, display TEXT, allowance INTEGER, used INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, last_login REAL, expires REAL, hours INTEGER NOT NULL, portfolios TEXT NOT NULL, status TEXT NOT NULL DEFAULT "active")')
    if 'edit_projects' not in {r[1] for r in c.execute('PRAGMA table_info(access_keys)')}:
        try: c.execute('ALTER TABLE access_keys ADD COLUMN edit_projects INTEGER NOT NULL DEFAULT 0')
        except sqlite3.OperationalError as e:
            if 'duplicate column name' not in str(e): raise
    c.execute('CREATE TABLE IF NOT EXISTS activation_keys (kid TEXT PRIMARY KEY, expires REAL NOT NULL, consumed REAL)')
    c.execute("CREATE TABLE IF NOT EXISTS account_presets (kid TEXT PRIMARY KEY,preset TEXT NOT NULL)")
    c.execute('CREATE TABLE IF NOT EXISTS access_sessions (sid TEXT PRIMARY KEY, kid TEXT NOT NULL, expires REAL NOT NULL)')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS access_one_session ON access_sessions(kid)')
    c.execute('CREATE TABLE IF NOT EXISTS account_reports (target TEXT, reporter TEXT, reason TEXT, at REAL, PRIMARY KEY(target,reporter))')
    c.execute('CREATE TABLE IF NOT EXISTS moderation_holds (kid TEXT PRIMARY KEY,at REAL)')
    c.execute('CREATE TABLE IF NOT EXISTS access_audit (at REAL, kid TEXT, event TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS account_credentials (kid TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL)')

def login_conflict_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS login_conflicts (kid TEXT PRIMARY KEY, sid TEXT NOT NULL, attempts INTEGER NOT NULL, total INTEGER NOT NULL, flags INTEGER NOT NULL, first REAL NOT NULL, last REAL NOT NULL, pending INTEGER NOT NULL)')

def record_login_conflict(c,kid,sid,now):
    login_conflict_tables(c)
    row=c.execute('SELECT sid,attempts,total,flags,first,pending FROM login_conflicts WHERE kid=?',(kid,)).fetchone()
    count=(row[1] if row and row[0]==sid else 0)+1
    flagged=count==5
    c.execute('INSERT OR REPLACE INTO login_conflicts VALUES (?,?,?,?,?,?,?,?)',(kid,sid,count,(row[2] if row else 0)+1,(row[3] if row else 0)+int(flagged),row[4] if row else now,now,int(flagged or (row and row[5]) or False)))
    if flagged: access_event(c,kid,'concurrent session flagged')

def platform_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_owners (pid TEXT PRIMARY KEY, kid TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_members (pid TEXT, kid TEXT, role TEXT, projects TEXT, PRIMARY KEY(pid,kid))')
    c.execute('CREATE TABLE IF NOT EXISTS project_events (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, actor TEXT, display TEXT, portfolio TEXT, project TEXT, before_json TEXT, after_json TEXT)')
    c.execute('CREATE INDEX IF NOT EXISTS project_events_scope ON project_events(portfolio,project,id)')
    c.execute('CREATE TABLE IF NOT EXISTS project_holds (portfolio TEXT, project TEXT, reason TEXT, PRIMARY KEY(portfolio,project))')
    c.execute('CREATE TABLE IF NOT EXISTS managers (kid TEXT PRIMARY KEY, permissions TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS moderation_cases (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, reporter TEXT, portfolio TEXT, reason TEXT, handler TEXT, until REAL, resolved INTEGER DEFAULT 0)')

def portfolio_roles(c,r):
    platform_tables(c)
    roles={pid:'Collaborator' for pid in json.loads(r[2])}
    for pid,role in c.execute('SELECT pid,role FROM portfolio_members WHERE kid=?',(r[0],)):
        if role=='Mentor':
            safety_tables(c)
            if not age_access(c,r[0]):
                roles.pop(pid,None)
                continue
        if role=='Removed': roles.pop(pid,None)
        else: roles[pid]=role
    for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(r[0],)): roles[pid]='Admin'
    deletion_tables(c)
    for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid IN (SELECT kid FROM planned_deletions)'):roles.pop(pid,None)
    if roles and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sensitive_portfolios'").fetchone():
        sensitive={pid for pid, in c.execute('SELECT pid FROM sensitive_portfolios')} & roles.keys()
        if sensitive:
            safety_tables(c)
            if not age_access(c,r[0]):
                for pid in sensitive:roles.pop(pid,None)
    return roles

def workspace_tables(c):
    platform_tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS account_media (name TEXT PRIMARY KEY,kid TEXT NOT NULL,size INTEGER NOT NULL,created REAL NOT NULL)')
    if 'team' not in {r[1] for r in c.execute('PRAGMA table_info(account_media)')}:
        try: c.execute("ALTER TABLE account_media ADD COLUMN team TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError as e:
            if 'duplicate column name' not in str(e): raise
    c.execute('CREATE TABLE IF NOT EXISTS account_quotas (kid TEXT PRIMARY KEY,bytes INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS streaming_workspaces (kid TEXT PRIMARY KEY, video TEXT NOT NULL, refresh INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS team_announcements (id INTEGER PRIMARY KEY AUTOINCREMENT,pid TEXT,kid TEXT,author TEXT,body TEXT,created REAL)')
    c.execute('CREATE TABLE IF NOT EXISTS team_reads (pid TEXT,kid TEXT,last_id INTEGER,PRIMARY KEY(pid,kid))')

def website_manager(c,kid):
    platform_tables(c)
    return bool(c.execute('SELECT 1 FROM managers WHERE kid=?',(kid,)).fetchone()) and account_overrides(c,kid).get('staff')!='mod'

@app.get('/api/storage-indicators')
def storage_indicators():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        manager=actor!='owner' and website_manager(c,actor)
        out={'owner':actor=='owner','manager':manager}
        if r: out['personal']={'used':c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(actor,)).fetchone()[0],'limit':account_quota(c,actor)}
        if r:
            out['plan_attention']=storage_attention(c,actor)
            out['upload_limits']=account_upload_allowance(c,actor)
        pid=request.args.get('portfolio');roles=portfolio_roles(c,r) if pid and r else {};d=(get('draft') or {}) if pid else {}
        pf=next((p for p in d.get('portfolios',[]) if p['id']==pid),None)
        if pf and (actor=='owner' or roles.get(pid)=='Admin'):
            if pf.get('kind')=='group': out['editing']={'label':'Team storage','used':c.execute('SELECT COALESCE(SUM(size),0) FROM account_media WHERE team=?',(pid,)).fetchone()[0],'limit':team_quota_mb(c,pid)*1000000}
            else:
                refs=set();media_refs(pf,refs);sizes={n:b for n,b in c.execute('SELECT name,size FROM account_media')};out['editing']={'label':'Portfolio media','used':sum(sizes.get(n,0) for n in refs),'limit':None}
    if actor=='owner' or manager:
        try:
            with STORAGE_LOCK:
                local,remote=storage_inventory();out['global']={'used':sum(max(local.get(n,0),remote.get(n,0)) for n in set(local)|set(remote)),'limit':storage_limit()}
        except Exception: out['global_error']=True
    return jsonify(out)

def team_limits(c,kid=None):
    row=c.execute("SELECT value FROM state WHERE name='team_limits'").fetchone()
    out={**{'mb':500,'memberships':3,'created':2},**(json.loads(row[0]) if row else {})}
    if kid:
        plan=active_plan(c,kid)
        limit=workspace_ceiling(plan) if includes_unlimited_workspaces(c,kid,plan) else 8
        out.update(created=limit,memberships=limit)
        custom=account_overrides(c,kid)
        out.update({k:custom[k] for k in ('memberships','created') if custom.get(k) is not None})
    return out

def team_quota_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS team_quota_overrides (pid TEXT PRIMARY KEY, mb INTEGER NOT NULL)')


def verified_pool(c,kid):
    return account_preset(c,kid)==VERIFIED_CREATOR or first_roles.has_pool(c,kid)


def combined_storage(c,kid,plan):
    total=VERIFIED_CREATOR_POOL_BYTES if plan=='free' else plan_catalog(c)[0][plan][3]*storage_capacity.MB
    personal=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(kid,)).fetchone()[0]
    usage=dict(c.execute("""SELECT o.pid,COALESCE(SUM(m.size),0) FROM portfolio_owners o
        LEFT JOIN account_media m ON m.team=o.pid WHERE o.kid=? GROUP BY o.pid""",(kid,)))
    saved=storage_capacity.state_value(c,'team-reservations:'+kid,{})
    reservations={pid:size for pid,size in saved.items() if pid in usage}
    return dict(total=total,personal=personal,protected=saved.get('',0),usage=usage,reservations=reservations)


def flexible_bytes(pool):
    committed=sum(max(size,pool['reservations'].get(pid,0)) for pid,size in pool['usage'].items())
    return pool['total']-max(pool['personal'],pool['protected'])-committed


def team_pool_limit(pool,pid):
    used=pool['usage'][pid]
    free=max(0,flexible_bytes(pool))
    return min(pool['reservations'].get(pid,used+free),used+max(0,pool['total']-max(pool['personal'],pool['protected'])-sum(pool['usage'].values())))


@app.post('/api/team-reservation')
def reserve_team_storage():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or not isinstance(data.get('team'),str) or 'mb' not in data:abort(400)
    pid,mb=data['team'],data['mb']
    if mb is not None and (type(mb) is not int or not 0<=mb<=storage_capacity.MAX_BYTES//storage_capacity.MB):abort(400)
    with STORAGE_LOCK,closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        access_tables(c)
        workspace_tables(c)
        actor,_=profile_actor(c)
        if not actor or actor=='owner':abort(403)
        plan=active_plan(c,actor)
        draft=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
        personal=pid=='' and data.get('personal') is True
        if plan not in COMBINED_PLANS and not (plan=='free' and verified_pool(c,actor)):abort(403)
        if not personal and (not draft or pid not in team_ids(json.loads(draft[0]))):abort(403)
        pool=combined_storage(c,actor,plan)
        if not personal and pid not in pool['usage']:abort(403)
        previous=flexible_bytes(pool)
        if personal:
            if mb is not None and mb*storage_capacity.MB<pool['personal']:
                return jsonify(error='Free personal space first or clear the reservation to use flexible storage.'),409
            pool['protected']=(mb or 0)*storage_capacity.MB
        elif mb is None:
            pool['reservations'].pop(pid,None)
        else:
            amount=mb*storage_capacity.MB
            if amount<pool['usage'][pid]:
                return jsonify(error='The reservation must cover the files already in this team.'),409
            pool['reservations'][pid]=amount
        if flexible_bytes(pool)<min(0,previous):
            return jsonify(error='Free storage or reduce another reservation first.'),409
        pool['reservations']['']=pool['protected']
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('team-reservations:'+actor,json.dumps(pool['reservations'])))
        return jsonify(ok=True)


def team_quota_mb(c,pid,pools=None):
    team_quota_tables(c)
    row=c.execute('SELECT mb FROM team_quota_overrides WHERE pid=?',(pid,)).fetchone()
    owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
    bonus=storage_plan_bonus(c,'team',pid)
    if not owner:return (row[0] if row else team_limits(c)['mb'])+bonus
    kid=owner[0]
    if account_preset(c,kid)==first_roles.MEMBER:return 0
    plan=active_plan(c,kid)
    if plan in COMBINED_PLANS or (plan=='free' and verified_pool(c,kid)):
        if pools is None:pools={}
        if kid not in pools:pools[kid]=combined_storage(c,kid,plan)
        limit=team_pool_limit(pools[kid],pid)/storage_capacity.MB
        return min(limit,row[0]+bonus) if row else limit
    if row or bonus:return (row[0] if row else team_limits(c)['mb'])+bonus
    return plan_catalog(c)[0][plan][4]


@app.route('/api/team-storage-requests',methods=['GET','POST'])
def team_storage_requests():
    return jsonify(error='Team storage upgrades are available through paid storage plans.'),410


def storage_plan_teams(c,actor,identity):
    roles=portfolio_roles(c,identity) if identity else {}
    row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
    draft=json.loads(row[0]) if row else {}
    return {p['id']:p.get('banner',{}).get('title','Team') for p in draft.get('portfolios',[])
            if p.get('kind')=='group' and (actor=='owner' or roles.get(p['id'])=='Admin')}


def team_ids(d): return {p['id'] for p in (d or {}).get('portfolios',[]) if p.get('kind')=='group'}

def team_invite_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS team_invites (id TEXT PRIMARY KEY,pid TEXT,sender TEXT,target TEXT,role TEXT,projects TEXT,created REAL,expires REAL,status TEXT)')


def team_label(c,pid,kid,role):
    if role!='Admin' or pid not in team_ids(get('draft')): return role
    return 'Creator Admin' if c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,kid)).fetchone() else 'Team Admin'

@app.route('/api/team-limits',methods=['GET','POST'])
def team_limits_api():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        if request.method=='POST':
            if actor!='owner' or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
            q=request.get_json(silent=True);bounds={'mb':(0,500),'memberships':(0,100),'created':(0,100)}
            if not isinstance(q,dict) or set(q)!=set(bounds) or any(type(q[k]) is not int or not lo<=q[k]<=hi for k,(lo,hi) in bounds.items()): abort(400)
            c.execute('BEGIN IMMEDIATE')
            before=storage_capacity.summary(c)
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('team_limits',json.dumps(q)))
            storage_capacity.check(c,before)
        limits=team_limits(c,actor);roles=portfolio_roles(c,r) if r else {};d=get('draft') or {};teams=[dict(id=p['id'],title=p.get('banner',{}).get('title','Team'),used=c.execute('SELECT COALESCE(SUM(size),0) FROM account_media WHERE team=?',(p['id'],)).fetchone()[0]) for p in d.get('portfolios',[]) if p.get('kind')=='group' and (actor=='owner' or roles.get(p['id']) in ('Admin','Member','Collaborator'))]
        pools={}
        for t in teams:t['limit']=team_quota_mb(c,t['id'],pools)
        combined=None
        plan=active_plan(c,actor) if actor!='owner' else None
        if plan in COMBINED_PLANS or (plan=='free' and verified_pool(c,actor)):
            pool=pools.get(actor) or combined_storage(c,actor,plan)
            combined=dict(limit=pool['total'],used=pool['personal']+sum(pool['usage'].values()),
                          personal=pool['personal'],protected=pool['protected'],free=max(0,flexible_bytes(pool)),
                          personal_max=max(0,max(pool['personal'],pool['protected'])+flexible_bytes(pool)))
            for team in teams:
                if team['id'] in pool['usage']:
                    team['reserved']=pool['reservations'].get(team['id'])
                    team['reserve_max']=max(0,max(team['used'],team['reserved'] or 0)+flexible_bytes(pool))
        return jsonify(limits=limits,teams=teams,owner=actor=='owner',combined=combined)

ACCOUNT_STORAGE_OVERRIDE_MAX_MB=100_000


def set_account_storage_override(c,kid,mb):
    if mb is None:
        c.execute('DELETE FROM account_quotas WHERE kid=?',(kid,))
    else:
        c.execute('INSERT OR REPLACE INTO account_quotas VALUES (?,?)',(kid,mb*1_000_000))


def account_quota(c,kid):
    if account_preset(c,kid)==first_roles.MEMBER:return 0
    row=c.execute('SELECT bytes FROM account_quotas WHERE kid=?',(kid,)).fetchone()
    bonus=account_overrides(c,kid).get('support_storage_mb') or 0
    plan=active_plan(c,kid)
    base=plan_catalog(c)[0][plan][3]*1_000_000
    if plan in COMBINED_PLANS or (plan=='free' and verified_pool(c,kid)):
        pool=combined_storage(c,kid,plan)
        remaining=max(0,max(pool['personal'],pool['protected'])+flexible_bytes(pool))
        return min(row[0],remaining) if row else remaining
    if row:
        base=row[0]
    return base+(bonus+storage_plan_bonus(c,'personal',kid))*1_000_000

def capacity_snapshot(c):
    from portfolio_hub.features.finance import active_plan_counts
    from portfolio_hub.features.membership import PLANS, tables as membership_tables
    from portfolio_hub.features.railway_costs import billing_snapshot, storage_funding
    from datetime import datetime, timezone
    membership_tables(c)
    now=time.time()
    media=storage_capacity.summary(c,now)
    projected=storage_capacity.summary(c,now,extra_world=True)
    paused=storage_capacity.state_value(c,'storage_allocation_paused',False)
    gross=sum(cents*count for (_,cents),count in active_plan_counts(c,now).items())
    world_price=PLANS['world'][2]
    snapshot=billing_snapshot(c)
    as_of=datetime.fromtimestamp(now,timezone.utc)
    funding=storage_funding(snapshot,gross,media['reserved'],as_of)
    world=dict(projected=projected['reserved'], gap=projected['over'],
               ready=media['host_capacity'] is not None and not projected['over'] and not paused,
               funding=storage_funding(snapshot,gross+world_price,projected['reserved'],as_of))
    return dict(media=media,world=world,paused=paused,funding=funding)


@app.route('/api/storage-capacity',methods=['GET','POST'])
def storage_capacity_api():
    if not is_owner():abort(403)
    if request.method=='GET':
        with closing(db()) as c,c:return jsonify(capacity_snapshot(c))
    if not owner_recent() or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
        return jsonify(error='Verify your owner 2FA again before changing capacity.'),403
    q=request.get_json(silent=True)
    if not isinstance(q,dict):abort(400)
    if q.get('action')=='request':
        return request_capacity_change(q)
    if q.get('action')=='confirm':
        return confirm_capacity_change(q)
    abort(400)


def request_capacity_change(q):
    try:
        media=storage_capacity.parse_size(q.get('media_amount'),q.get('media_unit'))
        host_raw=q.get('host_amount')
        host=storage_capacity.parse_size(host_raw,q.get('host_unit')) if host_raw not in (None,'') else None
    except ValueError as exc:
        return jsonify(error=str(exc)),400
    percent=q.get('percent')
    if type(percent) is not int or not 1<=percent<=100:
        return jsonify(error='Enter a whole budget percentage from 1 to 100.'),400
    password=q.get('password')
    if not isinstance(password,str) or not 1<=len(password)<=1024:abort(400)
    emergency=q.get('emergency') is True
    resume=q.get('resume') is True
    reason=q.get('reason','')
    if not isinstance(reason,str) or len(reason)>300 or (emergency and (len(reason.strip())<10 or resume)):
        return jsonify(error='Describe the emergency in 10 to 300 characters.'),400
    now=time.time()
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        address=storage_capacity.state_value(c,'owner_email',{}).get('security')
        if not address or not mail_configured():
            return jsonify(error='Set up a verified owner security email first.'),409
        if 'host_amount' not in q:
            host=storage_capacity.state_value(c,'storage_host_capacity')
        latest=storage_capacity.state_value(c,'storage_capacity_verification',{})
        if now-latest.get('at',0)<60:
            return jsonify(error='Wait one minute before trying again.'),429
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('storage_capacity_verification',json.dumps({'at':now})))
        if not check_password_hash(PASSWORD,password):
            access_event(c,'owner','Storage capacity password check rejected')
            return jsonify(error='Owner password could not be verified.'),403
        code=f'{secrets.randbelow(100_000_000):08d}'
        ref=secrets.token_hex(8)
        entry=dict(ref=ref,at=now,sid=owner_guard.digest('storage-capacity-session',session['sid']),
                   address=owner_guard.digest('storage-capacity-address',address),mfa=session['mfa_at'],
                   digest=owner_guard.digest('storage-capacity-code',ref+code),media=media,
                   host_capacity=host,percent=percent,emergency=emergency,resume=resume,reason=reason.strip(),sent=False)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('storage_capacity_verification',json.dumps(entry)))
    try:
        mail_send(address,'Nexovia Hub storage capacity change',
                  f'Confirmation code: {code}. Request reference: {ref}. '
                  f'Media: {storage_capacity.format_bytes(media)}. Allocation cap: {percent}%. '
                  f'Host ceiling: {storage_capacity.format_bytes(host) if host is not None else "unset"}. '
                  +('Emergency pause requested. ' if emergency else 'Resume requested. ' if resume else '')
                  +'Enter the code in the owner dashboard only if you requested this change.')
    except Exception:
        return jsonify(error='The confirmation email could not be sent. Try again in one minute.'),503
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        pending=storage_capacity.state_value(c,'storage_capacity_verification',{})
        if pending.get('ref')!=ref:abort(409)
        pending['sent']=True
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('storage_capacity_verification',json.dumps(pending)))
    return jsonify(reference=ref)


def confirm_capacity_change(q):
    key='storage_capacity_verification'
    with STORAGE_LOCK,closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        change=storage_capacity.state_value(c,key,{})
        address=storage_capacity.state_value(c,'owner_email',{}).get('security','')
        code=q.get('code','')
        ref=q.get('reference','')
        if (not change.get('sent') or not isinstance(ref,str) or ref!=change.get('ref')
                or change.get('sid')!=owner_guard.digest('storage-capacity-session',session['sid'])
                or change.get('address')!=owner_guard.digest('storage-capacity-address',address)
                or change.get('mfa')!=session['mfa_at'] or not 0<=time.time()-change['at']<300):
            return jsonify(error='This confirmation expired. Request a new code.'),403
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps({'at':change['at']})))
        if not isinstance(code,str) or not re.fullmatch(r'[0-9]{8}',code) or not secrets.compare_digest(
                change['digest'],owner_guard.digest('storage-capacity-code',ref+code)):
            access_event(c,'owner','Storage capacity email check rejected')
            return jsonify(error='Invalid confirmation code. Request a new code.'),403
        before=storage_capacity.summary(c)
        was_paused=storage_capacity.state_value(c,'storage_allocation_paused',False)
        media,percent=change['media'],change['percent']
        host=change.get('host_capacity',before['host_capacity'])
        try:
            local,remote=storage_inventory()
        except Exception:
            return jsonify(error='Current media usage could not be verified. No limits changed.'),503
        media_used=sum(max(local.get(name,0),remote.get(name,0)) for name in set(local)|set(remote))
        physical_limit=storage_capacity.policy_limit(media,100,host)
        previous_physical=storage_capacity.policy_limit(before['capacity'],100,before['host_capacity'])
        actual_conflict=physical_limit<media_used and physical_limit<previous_physical
        media_over=max(0,before['reserved']-storage_capacity.policy_limit(media,percent,host))
        promises_conflict=media_over>before['over']
        if (actual_conflict or promises_conflict) and not change['emergency']:
            return jsonify(error='The decrease would put current usage or existing allocations above the new limit. No limits changed.'),409
        if change['resume'] and (physical_limit<media_used or media_over):
            return jsonify(error='Restore enough capacity for current usage and allocations before resuming uploads and messages.'),409
        paused=(was_paused or change['emergency']) and not change['resume']
        settings={'storage_settings':{'limit_bytes':media},
                  'storage_host_capacity':host,'storage_allocation_percent':percent,'storage_allocation_paused':paused}
        c.executemany('INSERT OR REPLACE INTO state VALUES (?,?)',[(k,json.dumps(v)) for k,v in settings.items()])
        access_event(c,'owner','Storage emergency pause: '+change['reason'] if change['emergency'] else 'Storage capacity settings verified')
        return jsonify(capacity_snapshot(c))


@app.errorhandler(storage_capacity.StorageAllocationConflict)
def storage_allocation_conflict(error):
    return (jsonify(error=error.description),409) if request.path.startswith('/api/') else error


@app.route('/api/account-quota',methods=['GET','POST'])
def account_quota_api():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        if request.method=='POST':
            if actor!='owner' or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
            q=request.get_json(silent=True)
            if not isinstance(q,dict) or 'mb' not in q:abort(400)
            kid,mb=q.get('account'),q['mb']
            if (not isinstance(kid,str) or (mb is not None and
                    (type(mb) is not int or not 0<=mb<=ACCOUNT_STORAGE_OVERRIDE_MAX_MB))
                    or not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone()):
                abort(400)
            c.execute('BEGIN IMMEDIATE')
            before=storage_capacity.summary(c)
            set_account_storage_override(c,kid,mb)
            storage_capacity.check(c,before)
            return jsonify(ok=True,override_mb=mb,limit=account_quota(c,kid))
        rows=c.execute(
            'SELECT a.id,a.label,a.display,q.bytes FROM access_keys a LEFT JOIN account_quotas q ON q.kid=a.id'
        ).fetchall() if actor=='owner' else [(actor,r[1],r[1],None)]
        return jsonify(upload_limits=account_upload_allowance(c,actor),owner=actor=='owner',
                       capacity=storage_capacity.summary(c) if actor=='owner' else None,
                       override_max_mb=ACCOUNT_STORAGE_OVERRIDE_MAX_MB,
                       accounts=[dict(id=k,name=n or l,limit=account_quota(c,k),
                                      override_mb=custom//1_000_000 if custom is not None else None,
                                      used=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",
                                                     (k,)).fetchone()[0]) for k,l,n,custom in rows])


@app.route('/api/team-notifications',methods=['GET','POST'])
def team_notifications():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor: abort(403)
        roles=portfolio_roles(c,r) if r else {};d=get('draft') or {};teams={p['id']:p for p in d.get('portfolios',[]) if p.get('kind')=='group' and (actor=='owner' or roles.get(p['id']) in ('Admin','Member','Collaborator'))}
        pid=request.args.get('portfolio')
        if request.method=='GET' and not pid:
            special=outreach_rooms(c,actor,roles)
            return jsonify(special=[dict(id=room,title=info[0],case=list(info[2:]) if len(info)>2 and actor!=info[1] else None) for room,info in special.items()],teams=[dict(id=k,title=p.get('banner',{}).get('title','Team'),unread=c.execute('SELECT COUNT(*) FROM team_announcements WHERE pid=? AND id>COALESCE((SELECT last_id FROM team_reads WHERE pid=? AND kid=?),0)',(k,k,actor)).fetchone()[0]) for k,p in teams.items()])
        if pid not in teams: abort(403)
        manage=actor=='owner' or roles.get(pid)=='Admin'
        if request.method=='GET':
            return jsonify(manage=manage,items=[dict(id=i,author=n,body=b,created=t) for i,n,b,t in c.execute('SELECT id,author,body,created FROM team_announcements WHERE pid=? ORDER BY id DESC LIMIT 100',(pid,))])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action=='read':
            last=q.get('last');maximum=c.execute('SELECT COALESCE(MAX(id),0) FROM team_announcements WHERE pid=?',(pid,)).fetchone()[0]
            if type(last) is not int or not 0<=last<=maximum: abort(400)
            c.execute('INSERT INTO team_reads VALUES (?,?,?) ON CONFLICT(pid,kid) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)',(pid,actor,last));return jsonify(ok=True)
        if not manage: abort(403)
        if action=='delete':
            if type(q.get('id')) is not int: abort(400)
            c.execute('DELETE FROM team_announcements WHERE pid=? AND id=?',(pid,q['id']));return jsonify(ok=True)
        body=q.get('body')
        if action!='post' or not isinstance(body,str) or not 1<=len(body.strip())<=1000: abort(400)
        if c.execute('SELECT COUNT(*) FROM team_announcements WHERE kid=? AND created>?',(actor,time.time()-3600)).fetchone()[0]>=10: return jsonify(error='Announcement rate limit reached'),429
        c.execute('INSERT INTO team_announcements(pid,kid,author,body,created) VALUES (?,?,?,?,?)',(pid,actor,'Owner' if actor=='owner' else r[1],body.strip(),time.time()))
        c.execute('DELETE FROM team_announcements WHERE pid=? AND id NOT IN (SELECT id FROM team_announcements WHERE pid=? ORDER BY id DESC LIMIT 100)',(pid,pid));return jsonify(ok=True)

def notification_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS team_chat_reads (pid TEXT,kid TEXT,last_id INTEGER,PRIMARY KEY(pid,kid))')
    c.execute('CREATE TABLE IF NOT EXISTS team_chat (id INTEGER PRIMARY KEY AUTOINCREMENT,pid TEXT,kid TEXT,author TEXT,body TEXT,created REAL)')
    c.execute('CREATE INDEX IF NOT EXISTS team_chat_pid_id ON team_chat(pid,id)')

@app.get('/api/notification-counts')
def notification_counts():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);platform_tables(c);profile_tables(c);social_tables(c);lifecycle_tables(c);notification_tables(c)
        actor,r=profile_actor(c)
        if not actor:abort(403)
        roles=portfolio_roles(c,r) if r else {};d=get('draft') or {};ps={p['id']:p for p in d.get('portfolios',[])}
        teams=[pid for pid,p in ps.items() if p.get('kind')=='group' and (actor=='owner' or roles.get(pid) in ('Admin','Member','Collaborator'))]
        chats={};ann={}
        special=outreach_rooms(c,actor,roles)
        if special:
            counts=c.execute('''SELECT s.pid,COUNT(*) FROM staff_chat s LEFT JOIN staff_chat_reads r ON r.pid=s.pid AND r.kid=?
                WHERE (s.pid LIKE 'review:%' OR s.pid LIKE 'offer:%') AND s.kid!=? AND s.id>COALESCE(r.last_id,0)
                GROUP BY s.pid''',(actor,actor))
            chats.update({room:n for room,n in counts if room in special})
        for pid in teams:
            chats[pid]=c.execute('SELECT COUNT(*) FROM team_chat WHERE pid=? AND kid!=? AND id>COALESCE((SELECT last_id FROM team_chat_reads WHERE pid=? AND kid=?),0)',(pid,actor,pid,actor)).fetchone()[0]
            ann[pid]=c.execute('SELECT COUNT(*) FROM team_announcements WHERE pid=? AND id>COALESCE((SELECT last_id FROM team_reads WHERE pid=? AND kid=?),0)',(pid,pid,actor)).fetchone()[0]
        if actor=='owner' or staff_access(c,actor):
            moderation_chat_tables(c)
            chats['staff:moderation']=c.execute('SELECT COUNT(*) FROM staff_chat WHERE pid=? AND kid!=? AND id>COALESCE((SELECT last_id FROM staff_chat_reads WHERE pid=? AND kid=?),0)',('staff:moderation',actor,'staff:moderation',actor)).fetchone()[0]
        dm={};friends=0
        if actor!='owner':
            for k,requester,accepted in c.execute('SELECT CASE WHEN a=? THEN b ELSE a END,requester,accepted FROM friends WHERE a=? OR b=?',(actor,actor,actor)):
                if not profile_name(c,k) or c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,k,k,actor)).fetchone():continue
                if accepted:dm['dm:'+k]=c.execute('SELECT COUNT(*) FROM direct_messages WHERE sender=? AND recipient=? AND seen=0',(k,actor)).fetchone()[0]
                elif requester!=actor:friends+=1
        team_invite_tables(c)
        now=time.time()
        invites=sum(pid in ps and ps[pid].get('kind')=='group' for pid, in c.execute("SELECT pid FROM team_invites WHERE target=? AND status='pending' AND expires>?",(actor,now)))
        lifecycle=sum(pid in ps for pid, in c.execute("SELECT pid FROM ownership_requests WHERE target=? AND status='pending' AND expires>?",(actor,now)))+c.execute('SELECT COUNT(*) FROM lifecycle_notices WHERE kid=?',(actor,)).fetchone()[0]
        own_moderation='inbox' in actor_info(c)[2]
        moderation=moderation_queue.counts(c,actor=='owner',website_manager(c,actor)) if own_moderation else {}
        if actor=='owner':lifecycle+=c.execute("SELECT COUNT(*) FROM ban_appeals WHERE status='pending'").fetchone()[0]
        commission_ids=commission_scope(c,actor)
        job_tables(c)
        new_work=c.execute("SELECT portfolio,position FROM job_applications WHERE status='new'").fetchall()
        jobs=sum(pid in commission_ids and not position.startswith(client_briefs.POSITION_PREFIX) for pid,position in new_work)
        briefs=sum(pid in commission_ids and position.startswith(client_briefs.POSITION_PREFIX) for pid,position in new_work)
        support_tables(c)
        bug_tables(c)
        return jsonify(moderation=moderation,applications=application_counts(c) if actor=='owner' else {},jobs=jobs,briefs=briefs,bugs=new_bug_count(c) if actor=='owner' or staff_access(c,actor) else 0,support=c.execute("SELECT COUNT(*) FROM support_requests WHERE seen=0 AND status='open'").fetchone()[0] if actor=='owner' else 0,commissions=sum(r.get('status')=='new' and commission_allowed(r,actor,commission_ids) for r in commission_rows(c)),rooms={**chats,**dm},announcements=ann,friends=friends,invites=invites,lifecycle=lifecycle,incidents=c.execute('SELECT COUNT(*) FROM auth_incidents WHERE resolved=0').fetchone()[0] if actor=='owner' else 0)

def moderation_chat_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS staff_chat (id INTEGER PRIMARY KEY AUTOINCREMENT,pid TEXT,kid TEXT,author TEXT,body TEXT,created REAL)')
    c.execute('CREATE TABLE IF NOT EXISTS staff_chat_reads (pid TEXT,kid TEXT,last_id INTEGER,PRIMARY KEY(pid,kid))')

def chat_short_id(kid):
    return hmac.new(app.secret_key.encode(),('chat-id:'+kid).encode(),hashlib.sha256).hexdigest()[:8]


def chat_edit_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS chat_edits (channel TEXT, message INTEGER, PRIMARY KEY(channel,message))')

def edit_chat_message(c, channel, scope, actor, payload):
    mid,body=payload.get('id'),payload.get('body')
    if type(mid) is not int or not isinstance(body,str) or not 1<=len(body.strip())<=1000:abort(400)
    if channel=='dm' and content_language.emoji_limit_exceeded(body):
        abort(400,'Use fewer emoji in this message.')
    table,room,sender={'team':('team_chat','pid','kid'),'staff':('staff_chat','pid','kid'),'dm':('direct_messages','recipient','sender')}[channel]
    if not c.execute(f'SELECT 1 FROM {table} WHERE id=? AND {room}=? AND {sender}=? AND NOT EXISTS (SELECT 1 FROM chat_edits WHERE channel=? AND message=?)',
                     (mid,scope,actor,channel,mid)).fetchone():
        abort(409,'This message cannot be edited.')
    if channel!='staff':
        remaining,suspended=chat_language.delay_remaining(c,actor,0)
        if suspended:return chat_language.delay_response(remaining,suspended)
        blocked=chat_language.check(c,actor,body,channel=='dm' and chat_language.adults_only(c,actor,scope),access_event,channel,scope,mid)
        if blocked:return blocked
    changed=c.execute(f'UPDATE {table} SET body=? WHERE id=? AND {room}=? AND {sender}=? AND NOT EXISTS (SELECT 1 FROM chat_edits WHERE channel=? AND message=?)',
                      (body.strip(),mid,scope,actor,channel,mid)).rowcount
    if not changed:abort(409,'This message cannot be edited.')
    c.execute('INSERT INTO chat_edits VALUES (?,?)',(channel,mid))

def chat_identities(c,senders,actor,identity):
    profile_tables(c)
    return {kid:dict(short_id=chat_short_id(kid),avatar=mini_profile(c,kid,actor,identity).get('avatar',''))
            for kid in senders}


def custom_chat_filter(c,allow_profanity=False):
    chat_language.tables(c)
    terms=chat_language.custom_terms(c)
    if not allow_profanity:terms+=chat_language.custom_terms(c,'adults-only')
    return chat_language.pattern(terms) if terms else None


@app.route('/api/chat-word-filter',methods=['GET','POST'])
def chat_word_filter():
    if not is_owner():abort(403)
    with closing(db()) as c,c:
        if request.method=='POST':
            if not owner_recent() or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
                return jsonify(error='Verify two-factor authentication again to change the chat filter.'),403
            c.execute('BEGIN IMMEDIATE')
        chat_language.tables(c)
        if request.method=='POST':
            q=request.get_json(silent=True)
            if not isinstance(q,dict):abort(400)
            if q.get('action')=='settings':
                chat_language.change_settings(c,q.get('repeat_limit'))
            else:
                chat_language.change_term(c,q.get('term'),q.get('action'),q.get('context','always'))
            access_event(c,'owner','Updated custom chat filter')
        rules=chat_language.configured_terms(c)
        return jsonify(custom=list(rules),contexts=rules,repeat_limit=chat_language.settings(c)['repeat_limit'],
                       repeat_words=chat_language.REPEAT_WORDS,repeat_window=chat_language.REPEAT_WINDOW,abuse=(*content_language.BLOCKED_TERMS,*chat_language.ABUSE),
                       adults_only=chat_language.ADULT_ONLY,support=chat_language.SUPPORT)


def outreach_rooms(c,actor,roles):
    social_tables(c);moderation_chat_tables(c)
    rooms=outreach.rooms(c,app.secret_key,actor,'inbox' in actor_info(c)[2],roles,
                          lambda:actor!='owner' and guardian_restriction(c,actor,'contact'))
    return {k:v for k,v in rooms.items() if not k.startswith('offer:')} if ftc_pilot.enabled() else rooms


@app.route('/api/private-room',methods=['GET','POST'])
def private_room():
    with closing(db()) as c,c:
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        access_tables(c);platform_tables(c)
        actor,identity=profile_actor(c)
        if not actor:abort(403)
        roles=portfolio_roles(c,identity) if identity else {}
        room=request.args.get('room','')
        info=outreach_rooms(c,actor,roles).get(room)
        if not info:abort(403)
        notice=room.startswith('offer:')
        if request.method=='GET':
            messages=[]
            for mid,kid,author,body,created in c.execute('SELECT id,kid,author,body,created FROM staff_chat WHERE pid=? ORDER BY id DESC LIMIT 100',(room,)):
                if notice:
                    try:body=outreach.cipher(app.secret_key).decrypt(body.encode(),ttl=30*86400).decode()
                    except outreach.InvalidToken:continue
                messages.append(dict(id=mid,account='owner',author=author,body=body,created=created,own=kid==actor,remove=False))
            return jsonify(items=messages,disabled=notice,remaining=0,manage=False,private_room=True),200,{'Cache-Control':'private, no-store'}
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token','').encode(),csrf().encode()):abort(403)
        q=request.get_json(silent=True)
        if not isinstance(q,dict):abort(400)
        if q.get('action')=='read':
            last=q.get('last')
            if type(last)!=int or not c.execute('SELECT 1 FROM staff_chat WHERE pid=? AND id=?',(room,last)).fetchone():abort(400)
            c.execute('INSERT INTO staff_chat_reads VALUES (?,?,?) ON CONFLICT(pid,kid) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)',(room,actor,last))
        elif q.get('action')=='post' and not notice:
            body=q.get('body')
            if not isinstance(body,str) or not 1<=len(body.strip())<=1000:abort(400)
            if c.execute('SELECT 1 FROM staff_chat WHERE pid=? AND kid=? AND created>?',(room,actor,time.time()-2)).fetchone():abort(429)
            if public_language.blocked_text(c,body):return jsonify(error='Describe the issue without repeating restricted words.'),422
            storage_capacity.pause_writes(c)
            label='Member' if actor==info[1] else 'Nexovia Hub moderation'
            c.execute('INSERT INTO staff_chat(pid,kid,author,body,created) VALUES (?,?,?,?,?)',(room,actor,label,body.strip(),time.time()))
            c.execute('DELETE FROM staff_chat WHERE pid=? AND id NOT IN (SELECT id FROM staff_chat WHERE pid=? ORDER BY id DESC LIMIT 100)',(room,room))
        else:abort(403)
        return jsonify(ok=True)


@app.route('/api/moderation-chat',methods=['GET','POST'])
def moderation_chat():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);moderation_chat_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor or (actor!='owner' and not staff_access(c,actor)):abort(403)
        pid='staff:moderation'
        chat_edit_tables(c)
        if request.method=='GET':
            rows=c.execute('SELECT id,kid,author,body,created,EXISTS(SELECT 1 FROM chat_edits WHERE channel="staff" AND message=staff_chat.id) FROM staff_chat WHERE pid=? ORDER BY id DESC LIMIT 100',(pid,)).fetchall()
            senders=chat_identities(c,{k for _,k,_,_,_,_ in rows},actor,r)
            return jsonify(manage=False,disabled=False,remaining=0,items=[
                dict(id=i,account='owner',own=k==actor,author=n,body=b,created=t,edited=bool(edited),remove=actor=='owner' or k==actor,**senders[k])
                for i,k,n,b,t,edited in rows])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action=='edit':edit_chat_message(c,'staff',pid,actor,q)
        elif action=='post':
            body=q.get('body')
            if not isinstance(body,str) or not 1<=len(body.strip())<=1000:abort(400)
            storage_capacity.pause_writes(c)
            c.execute('INSERT INTO staff_chat(pid,kid,author,body,created) VALUES (?,?,?,?,?)',(pid,actor,'Owner' if actor=='owner' else r[1],body.strip(),time.time()))
            c.execute('DELETE FROM staff_chat WHERE pid=? AND id NOT IN (SELECT id FROM staff_chat WHERE pid=? ORDER BY id DESC LIMIT 100)',(pid,pid))
        elif action=='read':
            last=q.get('last');maximum=c.execute('SELECT COALESCE(MAX(id),0) FROM staff_chat WHERE pid=?',(pid,)).fetchone()[0]
            if type(last) is not int or not 0<=last<=maximum:abort(400)
            c.execute('INSERT INTO staff_chat_reads VALUES (?,?,?) ON CONFLICT(pid,kid) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)',(pid,actor,last))
        elif action=='delete':
            if type(q.get('id')) is not int:abort(400)
            c.execute('DELETE FROM staff_chat WHERE pid=? AND id=? AND (kid=? OR ?)',(pid,q['id'],actor,actor=='owner'));access_event(c,actor,'moderation chat deletion')
        else:abort(400)
        return jsonify(ok=True)

@app.route('/api/team-chat',methods=['GET','POST'])
def team_chat():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c)
        c.execute('CREATE TABLE IF NOT EXISTS team_chat (id INTEGER PRIMARY KEY AUTOINCREMENT,pid TEXT,kid TEXT,author TEXT,body TEXT,created REAL)')
        c.execute('CREATE TABLE IF NOT EXISTS chat_cooldowns (pid TEXT,kid TEXT,last REAL,PRIMARY KEY(pid,kid))')
        c.execute('CREATE TABLE IF NOT EXISTS chat_disabled (pid TEXT PRIMARY KEY)')
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c);pid=request.args.get('portfolio');role=portfolio_roles(c,r).get(pid) if r else None
        if not actor or (actor!='owner' and role not in ('Admin','Member','Collaborator')): abort(403)
        if not any(p['id']==pid and p.get('kind')=='group' for p in (get('draft') or {}).get('portfolios',[])): abort(404)
        supervised=ftc_pilot.enabled() and (pid in ftc_pilot.scope(c)[0] or ftc_pilot.participant(c,actor))
        manage=actor=='owner' or role=='Admin';policy=security_policy(c);delay=0 if actor=='owner' or staff_access(c,actor) else min(1,policy['admin_seconds'] if manage else policy['member_seconds'])
        disabled=bool(c.execute('SELECT 1 FROM chat_disabled WHERE pid=?',(pid,)).fetchone());row=c.execute('SELECT last FROM chat_cooldowns WHERE pid=? AND kid=?',(pid,actor)).fetchone();last=row[0] if row else 0
        remaining,suspended=chat_language.delay_remaining(c,actor,delay,last)
        chat_edit_tables(c)
        if request.method=='GET':
            rows=c.execute('SELECT id,kid,author,body,created,EXISTS(SELECT 1 FROM chat_edits WHERE channel="team" AND message=team_chat.id) FROM team_chat WHERE pid=? ORDER BY id DESC LIMIT 100',(pid,)).fetchall()
            senders=chat_identities(c,{k for _,k,_,_,_,_ in rows},actor,r)
            custom=custom_chat_filter(c)
            return jsonify(manage=manage,disabled=disabled,remaining=remaining,chat_suspended=suspended,items=[
                dict(id=i,account=k,own=k==actor,author=n,body=chat_language.mask_existing(b,False,custom),created=t,edited=bool(edited),remove=manage or k==actor,**senders[k])
                for i,k,n,b,t,edited in rows])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action=='read':
            notification_tables(c)
            last=q.get('last');maximum=c.execute('SELECT COALESCE(MAX(id),0) FROM team_chat WHERE pid=?',(pid,)).fetchone()[0]
            if type(last) is not int or not 0<=last<=maximum:abort(400)
            c.execute('INSERT INTO team_chat_reads VALUES (?,?,?) ON CONFLICT(pid,kid) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)',(pid,actor,last))
        elif action=='edit':
            if supervised:abort(403)
            if disabled:abort(403)
            blocked=edit_chat_message(c,'team',pid,actor,q)
            if blocked:return blocked
        elif action=='toggle' and manage:
            if disabled: c.execute('DELETE FROM chat_disabled WHERE pid=?',(pid,))
            else: c.execute('INSERT INTO chat_disabled VALUES (?)',(pid,))
        elif action=='delete':
            if type(q.get('id')) is not int: abort(400)
            c.execute('DELETE FROM team_chat WHERE pid=? AND id=? AND (kid=? OR ?)',(pid,q['id'],actor,manage));access_event(c,actor,'chat deletion '+pid)
        elif action=='post':
            if supervised and (not ftc_pilot.supervision(c,pid) or guardian_restriction(c,actor,'contact')):
                return jsonify(error='Group chat needs an active adult supervisor and contact permission.'),403
            body=q.get('body')
            if disabled: abort(403)
            if not isinstance(body,str) or not 1<=len(body.strip())<=1000: abort(400)
            remaining,suspended=chat_language.delay_remaining(c,actor,delay,last,attempt=True)
            if remaining:return chat_language.delay_response(remaining,suspended)
            blocked=chat_language.check(c,actor,body,False,access_event,'team',pid)
            if blocked:return blocked
            storage_capacity.pause_writes(c)
            c.execute('INSERT INTO team_chat(pid,kid,author,body,created) VALUES (?,?,?,?,?)',(pid,actor,'Owner' if actor=='owner' else r[1],body.strip(),time.time()));c.execute('INSERT OR REPLACE INTO chat_cooldowns VALUES (?,?,?)',(pid,actor,time.time()));c.execute('DELETE FROM team_chat WHERE pid=? AND id NOT IN (SELECT id FROM team_chat WHERE pid=? ORDER BY id DESC LIMIT 100)',(pid,pid))
        else: abort(403)
        return jsonify(ok=True)

def social_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS friends (a TEXT,b TEXT,requester TEXT,accepted INTEGER,PRIMARY KEY(a,b))')
    c.execute('CREATE TABLE IF NOT EXISTS social_blocks (kid TEXT,target TEXT,PRIMARY KEY(kid,target))')
    c.execute('CREATE TABLE IF NOT EXISTS direct_messages (id INTEGER PRIMARY KEY AUTOINCREMENT,sender TEXT,recipient TEXT,body TEXT,created REAL,seen INTEGER DEFAULT 0)')
    c.execute('CREATE INDEX IF NOT EXISTS direct_pair ON direct_messages(sender,recipient,id)')
    c.execute('CREATE TABLE IF NOT EXISTS message_reports (id INTEGER PRIMARY KEY AUTOINCREMENT,reporter TEXT,message INTEGER,sender TEXT,body TEXT,reason TEXT,created REAL,resolved INTEGER DEFAULT 0,UNIQUE(reporter,message))')

SAFETY_VERSION=1

def safety_settings(c,kid):
    c.execute('CREATE TABLE IF NOT EXISTS social_safety (kid TEXT PRIMARY KEY,policy TEXT,version INTEGER,accepted REAL)')
    row=c.execute('SELECT policy,version,accepted FROM social_safety WHERE kid=?',(kid,)).fetchone()
    return dict(policy=row[0],version=row[1],accepted=row[2]) if row else dict(policy='none',version=0,accepted=None)


@app.route('/api/sidebar-preferences',methods=['GET','POST'])
def sidebar_preferences():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,_=profile_actor(c)
        if not actor:abort(403)
        c.execute('CREATE TABLE IF NOT EXISTS sidebar_preferences (kid TEXT PRIMARY KEY, ordering TEXT NOT NULL)')
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True)
            if not isinstance(q,dict):abort(400)
            order=q.get('order')
            accepted_actions=SIDEBAR_ACTIONS+('account-quotas',)
            if not isinstance(order,list) or len(order)>len(accepted_actions) or any(not isinstance(x,str) or x not in accepted_actions for x in order) or len(set(order))!=len(order):abort(400)
            order=normalize_sidebar_order(order)
            c.execute('INSERT OR REPLACE INTO sidebar_preferences VALUES (?,?)',(actor,json.dumps(order)))
        row=c.execute('SELECT ordering FROM sidebar_preferences WHERE kid=?',(actor,)).fetchone()
        return jsonify(order=normalize_sidebar_order(json.loads(row[0])) if row else [])

@app.route('/api/social-safety',methods=['GET','POST'])
def social_safety():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if not actor:abort(403)
        old=safety_settings(c,actor)
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};policy=q.get('policy')
            if policy not in ('none','team','code','both','everyone') or q.get('accept') is not True:abort(400)
            c.execute('INSERT OR REPLACE INTO social_safety VALUES (?,?,?,?)',(actor,policy,SAFETY_VERSION,time.time()))
            access_event(c,actor,'safety policy accepted v1; requests '+policy)
        return jsonify(**safety_settings(c,actor),required_version=SAFETY_VERSION,contact_restricted=guardian_restriction(c,actor,'contact'))

def contact_code_block(c,actor,private_link=False):
    if guardian_restriction(c,actor,'contact'):
        return jsonify(error='Parental contact protections are active.'),403
    settings=safety_settings(c,actor)
    if settings['version']!=SAFETY_VERSION or not private_link and settings['policy'] not in ('code','both','everyone'):
        return jsonify(error='Enable friend requests from known contacts with a code to continue.',
                       reason='contact_preferences_required'),409
    return None


@app.route('/api/contact-code',methods=['GET','POST'])
def contact_code():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if not actor or actor=='owner':abort(403)
        c.execute('CREATE TABLE IF NOT EXISTS contact_codes (kid TEXT PRIMARY KEY,digest TEXT UNIQUE,expires REAL)')
        if request.method=='GET':
            row=c.execute('SELECT expires FROM contact_codes WHERE kid=?',(actor,)).fetchone()
            return jsonify(active=bool(row and row[0]>time.time()))
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action=='revoke':
            c.execute('DELETE FROM contact_codes WHERE kid=?',(actor,));access_event(c,actor,'contact code revoked');return jsonify(ok=True)
        if action not in ('create','quick'):abort(400)
        reason=contact_code_block(c,actor,private_link=action=='quick')
        if reason:return reason
        code=secrets.token_urlsafe(24)
        digest=hashlib.sha256(code.encode()).hexdigest()
        quick=action=='quick'
        c.execute('INSERT OR REPLACE INTO contact_codes VALUES (?,?,?)',(actor,('quick:'+digest) if quick else digest,time.time()+(3600 if quick else 86400)))
        access_event(c,actor,'contact code generated');return jsonify(code=code)

@app.get('/api/creation-dates')
def creation_dates():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        visible=visible_snapshot(c);draft=get('draft') or {};meta=get('portfolio_meta') or {}
        ids={p['id'] for p in visible.get('portfolios',[])}
        if actor=='owner':ids.update(p['id'] for p in draft.get('portfolios',[]))
        elif r:ids.update(portfolio_roles(c,r))
        return jsonify(dates=creation_date_map(ids,meta))

@app.route('/api/social',methods=['GET','POST'])
def social():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);profile_tables(c);social_tables(c);chat_edit_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        q=request.args if request.method=='GET' else request.get_json(silent=True) or {};target=q.get('target','')
        def blocked(t):return bool(c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,t,t,actor)).fetchone())
        def pair(t):return tuple(sorted((actor,t)))
        c.execute('CREATE TABLE IF NOT EXISTS adult_friend_consent (a TEXT,b TEXT,minor TEXT,PRIMARY KEY(a,b))')
        def friend(t):
            row=c.execute('SELECT requester,accepted FROM friends WHERE a=? AND b=?',pair(t)).fetchone()
            if row and row[1]:
                minor=mixed_age_minor(c,actor,t)
                if minor and not c.execute('SELECT 1 FROM adult_friend_consent WHERE a=? AND b=? AND minor=?',(*pair(t),minor)).fetchone():
                    return (t if minor==actor else actor,0)
            return row
        def eligible(t):
            if t==actor or not profile_name(c,t):return False
            if safety_settings(c,actor)['version']!=SAFETY_VERSION:return False
            settings=safety_settings(c,t)
            if settings['version']!=SAFETY_VERSION:return False
            if settings['policy']=='everyone':return True
            if settings['policy'] not in ('team','both'):return False
            other=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(t,)).fetchone()
            return bool(r and other and set(portfolio_roles(c,r)) & set(portfolio_roles(c,other)) & team_ids(get('draft') or {}))
        def shared_age(t):
            return contact_age(c,t) if policy_accepted(c,t) else 'Age undisclosed'
        def can_request(t):
            if ftc_pilot.participant(c,actor) or ftc_pilot.participant(c,t):return False
            return bool(eligible(t) and not blocked(t) and not friend(t)
                and mixed_age_minor(c,actor,t)!=actor
                and not any(guardian_restriction(c,k,'contact') for k in (actor,t)))
        def permitted(t):
            if ftc_pilot.participant(c,actor) or ftc_pilot.participant(c,t):return False
            return bool(profile_name(c,t) and friend(t) and friend(t)[1] and not blocked(t) and private_chat_age_allowed(c,actor,t)
                and not any(guardian_restriction(c,k,'contact') for k in (actor,t)))
        delay=0 if actor=='owner' or staff_access(c,actor) else min(1,security_policy(c)['member_seconds']);last=c.execute('SELECT MAX(created) FROM direct_messages WHERE sender=?',(actor,)).fetchone()[0] or 0
        remaining,suspended=chat_language.delay_remaining(c,actor,delay,last)
        if request.method=='GET':
            if 'search' in q:
                term=q.get('search','').strip().casefold()[:100]
                if len(term)<2:return jsonify(people=[])
                c.create_function('contact_fold',1,str.casefold,deterministic=True)
                directory_sql="""SELECT id,display FROM access_keys k WHERE status='active'
                    AND display IS NOT NULL AND display!='' AND id!=? AND (expires IS NULL OR expires>?)
                    AND NOT EXISTS (SELECT 1 FROM moderation_holds WHERE kid=k.id)
                    AND NOT EXISTS (SELECT 1 FROM social_blocks WHERE (kid=? AND target=k.id) OR (kid=k.id AND target=?))"""
                params=(actor,time.time(),actor,actor)
                rows=c.execute(directory_sql+"""
                    AND (instr(contact_fold(display),?)>0 OR instr(contact_fold(id),?)>0)
                    ORDER BY id=? DESC,display COLLATE NOCASE,id LIMIT 25""",(*params,term,term,term)).fetchall()
                search=Search(term)
                if search.flexible and len(rows)<25 and not any(k==term for k,_ in rows):
                    candidates=c.execute(directory_sql+' ORDER BY display COLLATE NOCASE,id LIMIT 1000',params)
                    rows=search.supplement(rows,candidates,lambda row:(row[1],row[0]),25)
                return jsonify(people=[dict(id=k,name=name,profile=mini_profile(c,k,actor,r),age=shared_age(k),
                    can_request=can_request(k)) for k,name in rows])
            if target:
                if q.get('contact')=='1':
                    f=friend(target);name=profile_name(c,target)
                    if not ((name and target!='owner' and not blocked(target)) or f or c.execute('SELECT 1 FROM social_blocks WHERE kid=? AND target=?',(actor,target)).fetchone()):abort(403)
                    status=account_status(c,target)
                    if not name:name='Unavailable account'
                    ownblock=bool(c.execute('SELECT 1 FROM social_blocks WHERE kid=? AND target=?',(actor,target)).fetchone())
                    state='blocked' if ownblock else 'unavailable' if blocked(target) else 'friend' if f and f[1] else ('outgoing' if f[0]==actor else 'incoming') if f else 'available'
                    return jsonify(name=name,state=state,can_request=can_request(target),age=shared_age(target) if name and not blocked(target) else '',chat_allowed=permitted(target),account_status=status,profile=mini_profile(c,target,actor,r) if status=='Active' and not blocked(target) else {})
                if mixed_age_minor(c,actor,target):
                    return jsonify(error='Private chat is unavailable for this connection. Use a shared moderated workspace.'),403
                if not permitted(target):abort(403)
                rows=c.execute('SELECT id,sender,body,created,EXISTS(SELECT 1 FROM chat_edits WHERE channel="dm" AND message=direct_messages.id) FROM direct_messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=?) ORDER BY id DESC LIMIT 100',(actor,target,target,actor)).fetchall()
                senders=chat_identities(c,{actor,target},actor,r)
                allow_profanity=chat_language.adults_only(c,actor,target)
                custom=custom_chat_filter(c,allow_profanity)
                return jsonify(profile=mini_profile(c,target,actor,r),remaining=remaining,chat_suspended=suspended,items=[
                    dict(id=i,own=k==actor,body=chat_language.mask_existing(b,allow_profanity,custom),created=t,edited=bool(edited),**senders[k])
                    for i,k,b,t,edited in reversed(rows)])
            people=[]
            candidates="SELECT id FROM access_keys WHERE status='active' AND display!='' UNION SELECT CASE WHEN a=? THEN b ELSE a END FROM friends WHERE a=? OR b=?"
            if q.get('friends_only')=='1':candidates='SELECT CASE WHEN a=? THEN b ELSE a END FROM friends WHERE accepted=1 AND (a=? OR b=?)'
            for k, in c.execute(candidates,(actor,actor,actor)):
                if k==actor:continue
                f=friend(k);name=profile_name(c,k)
                if blocked(k) or not f:continue
                chat_allowed=bool(f and f[1] and permitted(k))
                if q.get('friends_only')=='1' and not chat_allowed:continue
                status=account_status(c,k)
                if not name:
                    row=c.execute('SELECT display FROM access_keys WHERE id=?',(k,)).fetchone();name=(row[0] if row else None) or 'Unavailable account'
                people.append(dict(id=k,name=name,age=shared_age(k),chat_allowed=chat_allowed,short_id=chat_short_id(k),account_status=status,profile=mini_profile(c,k,actor,r) if status=='Active' else {},state='friend' if f and f[1] else ('outgoing' if f[0]==actor else 'incoming') if f else 'available',unread=c.execute('SELECT COUNT(*) FROM direct_messages WHERE sender=? AND recipient=? AND seen=0',(k,actor)).fetchone()[0] if f and f[1] else 0))
            return jsonify(people=people,blocked=[dict(id=k,name=profile_name(c,k) or 'Unavailable account') for k, in c.execute('SELECT target FROM social_blocks WHERE kid=?',(actor,))])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        quick=q.get('action') in ('quick_friend','preview_quick_friend')
        code_request=quick or q.get('action')=='request_code'
        if code_request:
            if actor=='owner':abort(403)
            reason=contact_code_block(c,actor,private_link=quick)
            if reason:return reason
            code=q.get('code')
            if actor=='owner' or not isinstance(code,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',code):abort(400)
            c.execute('CREATE TABLE IF NOT EXISTS contact_codes (kid TEXT PRIMARY KEY,digest TEXT UNIQUE,expires REAL)')
            digest=('quick:' if quick else '')+hashlib.sha256(code.encode()).hexdigest()
            row=c.execute('SELECT kid FROM contact_codes WHERE digest=? AND expires>?',(digest,time.time())).fetchone()
            if not row:return jsonify(error='This invite is expired or has already been used. Ask for a new invite.'),404
            target=row[0]
            settings=safety_settings(c,target)
            if (not quick and settings['policy'] not in ('code','both','everyone')) or settings['version']!=SAFETY_VERSION or not profile_name(c,target) or incident_restricted(c,target):
                return jsonify(error='This invite is unavailable. Ask your contact to check their friend request settings and send a new invite.'),403
        if not isinstance(target,str) or not target or target==actor:abort(400)
        action='request_code' if quick else q.get('action');f=friend(target)
        if action in ('request','request_code','accept','post','edit'):
            if ftc_pilot.participant(c,actor) or ftc_pilot.participant(c,target):
                return jsonify(error='Private contact is paused. Use the supervised team chat.'),403
            if guardian_restriction(c,actor,'contact'):return jsonify(error='Parental contact protections are active.'),403
            if guardian_restriction(c,target,'contact'):return jsonify(error='This contact action is unavailable.'),403
        minor=mixed_age_minor(c,actor,target)
        if action in ('request','request_code'):
            if q.get('action')=='preview_quick_friend':
                if blocked(target) or f or minor:abort(403,'This quick link is unavailable. Use regular friend requests for age checks.')
                return jsonify(name=profile_name(c,target))
            if quick and minor:return jsonify(error='For this connection, use a regular friend request so the younger member can review it.'),403
            if minor==actor:return jsonify(error='An adult must send the request. You can decide whether to accept it.'),403
            if (not code_request and not eligible(target)) or blocked(target) or f:abort(403)
            if c.execute('SELECT COUNT(*) FROM friends WHERE requester=? AND accepted=0',(actor,)).fetchone()[0]>=20:abort(429)
            if c.execute("SELECT COUNT(*) FROM access_audit WHERE kid=? AND event='friend request' AND at>?",(actor,time.time()-86400)).fetchone()[0]>=20:abort(429)
            if code_request and not c.execute('DELETE FROM contact_codes WHERE kid=? AND digest=? AND expires>?',(target,digest,time.time())).rowcount:
                abort(409,'This link has expired or was already used.')
            c.execute('INSERT INTO friends VALUES (?,?,?,?)',(*pair(target),actor,int(quick)));access_event(c,actor,'friend request')
        elif action=='accept':
            if not f or f[0]==actor or f[1] or blocked(target) or not profile_name(c,target) or safety_settings(c,actor)['version']!=SAFETY_VERSION or safety_settings(c,target)['version']!=SAFETY_VERSION:abort(403)
            if minor and minor!=actor:
                return jsonify(error='You cannot accept this request. Nexovia Hub protects minors and requires their permission.'),403
            if minor==actor and q.get('adult_contact_confirmed') is not True:
                return jsonify(error='This is an adult account. Do you want to add them as a friend? Private chat stays disabled.',reason='adult_consent_required'),409
            if minor:
                c.execute('INSERT OR REPLACE INTO adult_friend_consent VALUES (?,?,?)',(*pair(target),minor))
                access_event(c,actor,'Confirmed adult friend request')
            c.execute('UPDATE friends SET accepted=1 WHERE a=? AND b=?',pair(target))
        elif action=='remove':
            c.execute('DELETE FROM adult_friend_consent WHERE a=? AND b=?',pair(target))
            c.execute('DELETE FROM friends WHERE a=? AND b=?',pair(target));access_event(c,actor,'friend removed')
        elif action=='block':
            if not profile_name(c,target):abort(404)
            c.execute('DELETE FROM adult_friend_consent WHERE a=? AND b=?',pair(target))
            c.execute('INSERT OR IGNORE INTO social_blocks VALUES (?,?)',(actor,target));c.execute('DELETE FROM friends WHERE a=? AND b=?',pair(target))
        elif action=='unblock':c.execute('DELETE FROM social_blocks WHERE kid=? AND target=?',(actor,target))
        elif action=='read':
            if not permitted(target):abort(403)
            c.execute('UPDATE direct_messages SET seen=1 WHERE sender=? AND recipient=?',(target,actor))
        elif action=='edit':
            if not permitted(target) or any(safety_settings(c,k)['version']!=SAFETY_VERSION for k in (actor,target)):abort(403)
            blocked=edit_chat_message(c,'dm',target,actor,q)
            if blocked:return blocked
        elif action=='post':
            if minor:return jsonify(error='Private chat is unavailable for this connection. Use a shared moderated workspace.'),403
            if safety_settings(c,actor)['version']!=SAFETY_VERSION or safety_settings(c,target)['version']!=SAFETY_VERSION:abort(403)
            if not permitted(target):abort(403)
            body=q.get('body')
            if not isinstance(body,str) or not 1<=len(body.strip())<=1000:abort(400)
            if content_language.emoji_limit_exceeded(body):
                return jsonify(error='Use fewer emoji in this message.'),400
            remaining,suspended=chat_language.delay_remaining(c,actor,delay,last,attempt=True)
            if remaining:return chat_language.delay_response(remaining,suspended)
            blocked=chat_language.check(c,actor,body,chat_language.adults_only(c,actor,target),access_event,'dm',target)
            if blocked:return blocked
            storage_capacity.pause_writes(c)
            c.execute('INSERT INTO direct_messages(sender,recipient,body,created) VALUES (?,?,?,?)',(actor,target,body.strip(),time.time()))
            c.execute('DELETE FROM direct_messages WHERE ((sender=? AND recipient=?) OR (sender=? AND recipient=?)) AND id NOT IN (SELECT id FROM direct_messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=?) ORDER BY id DESC LIMIT 100)',(actor,target,target,actor,actor,target,target,actor))
        elif action=='report':
            reason=q.get('reason');mid=q.get('id')
            if type(mid) is not int or not isinstance(reason,str) or not 1<=len(reason.strip())<=1000:abort(400)
            row=c.execute('SELECT sender,body FROM direct_messages WHERE id=? AND recipient=? AND sender=?',(mid,actor,target)).fetchone()
            if not row:abort(404)
            if c.execute('SELECT COUNT(*) FROM message_reports WHERE reporter=? AND created>?',(actor,time.time()-86400)).fetchone()[0]>=10:abort(429)
            c.execute('INSERT OR IGNORE INTO message_reports(reporter,message,sender,body,reason,created) VALUES (?,?,?,?,?,?)',(actor,mid,row[0],content_language.mask_message(row[1]),reason.strip(),time.time()))
        else:abort(400)
        return jsonify(ok=True)

@app.route('/api/message-reports',methods=['GET','POST'])
def message_reports():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);social_tables(c);actor,name,perms=actor_info(c)
        if 'inbox' not in perms:abort(403)
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};c.execute("UPDATE message_reports SET resolved=1,body='',reason='' WHERE id=?",(q.get('id'),));access_event(c,actor,'message report resolved '+str(q.get('id')));return jsonify(ok=True)
        rows=c.execute('SELECT id,reporter,sender,body,reason,created FROM message_reports WHERE resolved=0 ORDER BY id DESC LIMIT 100').fetchall()
        for row in rows:access_event(c,actor,'message report viewed '+str(row[0]))
        return jsonify(items=[dict(id=i,reporter=profile_name(c,r) or 'Unavailable',sender=profile_name(c,k) or 'Unavailable',body=content_language.mask_message(b),reason=reason,created=t) for i,r,k,b,reason,t in rows])

def profile_tables(c):
    platform_tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS personal_profiles (kid TEXT PRIMARY KEY, data TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS team_presentation (pid TEXT,kid TEXT,data TEXT NOT NULL,PRIMARY KEY(pid,kid))')

def profile_actor(c):
    if is_owner(): return 'owner',None
    r=access_identity(c)
    return (r[0],r) if r else (None,None)

def profile_data(c,kid):
    row=c.execute('SELECT data FROM personal_profiles WHERE kid=?',(kid,)).fetchone()
    return json.loads(row[0]) if row else {'bio':'','headline':'','skills':'','visibility':'private','featured':[]}

def account_status(c,kid):
    if kid=='owner':return 'Active'
    row=c.execute('SELECT status,expires FROM access_keys WHERE id=?',(kid,)).fetchone()
    if not row:return 'Account no longer exists'
    if row[0]=='banned':return 'Banned'
    if row[0]=='revoked':return 'Revoked'
    if row[0]=='chat-suspended':return 'Suspended for chat language'
    if row[0]=='suspended' or c.execute('SELECT 1 FROM moderation_holds WHERE kid=?',(kid,)).fetchone() or incident_restricted(c,kid):return 'Frozen'
    if row[1] is not None and row[1]<=time.time():return 'Expired'
    return 'Active'

@app.route('/api/audit-log',methods=['GET','POST'])
def audit_log():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if not actor or (actor!='owner' and 'inbox' not in actor_info(c)[2]):abort(403)
        if request.method=='POST':
            if actor!='owner' or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};days=q.get('days')
            if q.get('confirm')!='CLEAN LOG' or type(days) is not int or days not in (30,90,365):abort(400)
            c.execute('DELETE FROM access_audit WHERE at<?',(time.time()-days*86400,));access_event(c,actor,'audit cleanup older than '+str(days)+' days');return jsonify(ok=True)
        before=request.args.get('before',type=int)
        rows=c.execute('SELECT rowid,at,kid,event FROM access_audit WHERE rowid<? ORDER BY rowid DESC LIMIT 51',(before if before is not None else 9223372036854775807,)).fetchall()
        # No credentials, private messages, or profile contents are returned.
        access_event(c,actor,'audit log viewed')
        return jsonify(items=[dict(id=i,at=t,account=k,event=e) for i,t,k,e in rows[:50]],more=len(rows)>50)

def account_presence(c,kid):
    if kid=='owner':return 'active' if is_owner() else 'offline'
    if account_status(c,kid)!='Active':return 'offline'
    idle_tables(c)
    for sid,touched in c.execute('SELECT s.sid,a.touched FROM access_sessions s JOIN session_activity a ON a.sid=s.sid WHERE s.kid=? AND s.expires>?',(kid,time.time())).fetchall():
        if idle_valid(c,sid):return 'active' if time.time()-touched<120 else 'inactive'
    return 'offline'

def profile_name(c,kid):
    if kid=='owner': return 'Owner'
    if account_status(c,kid)!='Active':return None
    row=c.execute('SELECT display FROM access_keys WHERE id=? AND status=? AND (expires IS NULL OR expires>?)',(kid,'active',time.time())).fetchone()
    return row[0] if row and row[0] else None

def profile_owned(c,kid,d):
    owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
    return [p for p in d.get('portfolios',[]) if owners.get(p['id'],'owner')==kid]

def profile_library(c,kid,source):
    ids={row[0] for row in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,))}
    if kid.startswith('reader_'):
        row=c.execute('SELECT value FROM state WHERE name=?',('reader_portfolio:'+kid,)).fetchone()
        if row:ids.add(json.loads(row[0])['pid'])
    return [p for p in source.get('portfolios',[]) if p['id'] in ids]


def profile_visible(c,kid,actor,r):
    if actor in (kid,'owner'): return True
    if ftc_pilot.participant(c,kid):return False
    v=profile_data(c,kid).get('visibility','private')
    if v=='public': return True
    if v!='team' or not r: return False
    target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone()
    return bool(target and set(portfolio_roles(c,r)) & set(portfolio_roles(c,target)))

def library_banner(p):
    b=p.get('banner') or {};settings=p.get('settings') or {}
    return {**{k:b.get(k,'') for k in ('type','preset','image','subtitle','imagePos')},'color1':settings.get('color1'),'color2':settings.get('color2')}

@app.post('/api/profile/import-discord')
def import_discord_profile():
    from portfolio_hub.features.identity_connections import discord_profile_snapshot, link_tables
    from portfolio_hub.features.membership import change_display_name, tables as membership_tables

    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    q=request.get_json(silent=True)
    if (not isinstance(q,dict) or set(q)!={'name','avatar'}
            or any(type(value) is not bool for value in q.values()) or not any(q.values())):abort(400)
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        profile_tables(c)
        link_tables(c)
        actor,identity=profile_actor(c)
        if not actor:abort(403)
        snapshot=discord_profile_snapshot(c,actor)
        if not snapshot:return jsonify(error='Reconnect Discord to load your current profile.'),409
        if q['avatar'] and not snapshot['avatar']:return jsonify(error='Discord has no custom avatar to import.'),409
        if q['name']:
            if not identity:abort(403)
            membership_tables(c)
            error=change_display_name(c,actor,identity[1],snapshot['display'],time.time())
            if error:return jsonify(error=error),409
        if q['avatar']:
            data=profile_data(c,actor)
            data['avatar']=snapshot['avatar']
            c.execute('INSERT OR REPLACE INTO personal_profiles VALUES (?,?)',(actor,json.dumps(data)))
        return jsonify(ok=True)


@app.post('/api/profile-banner')
@app.post('/api/profile-avatar')
def profile_avatar():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    with STORAGE_LOCK, closing(db()) as c,c:
        access_tables(c);profile_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor:abort(403)
        field='banner' if request.path.endswith('/profile-banner') else 'avatar'
        q=request.get_json(silent=True) or {};url=q.get(field)
        if not isinstance(url,str):abort(400)
        if url:
            m=re.fullmatch(r'/media/image/([a-f0-9]{40}\.(?:jpg|jpeg|png|webp|gif))',url)
            if not m or not c.execute("SELECT 1 FROM account_media WHERE name=? AND kid=? AND team='' AND size<=10000000",(m.group(1),actor)).fetchone():abort(400)
        data=profile_data(c,actor);data[field]=url
        c.execute('INSERT OR REPLACE INTO personal_profiles VALUES (?,?)',(actor,json.dumps(data)))
        return jsonify(ok=True)

def is_friend(c,actor,kid):
    if not actor or actor in ('owner',kid) or kid=='owner':return False
    social_tables(c);a,b=sorted((actor,kid))
    minor=mixed_age_minor(c,actor,kid)
    if minor:
        c.execute('CREATE TABLE IF NOT EXISTS adult_friend_consent (a TEXT,b TEXT,minor TEXT,PRIMARY KEY(a,b))')
        if not c.execute('SELECT 1 FROM adult_friend_consent WHERE a=? AND b=? AND minor=?',(a,b,minor)).fetchone():return False
    return bool(c.execute('SELECT 1 FROM friends WHERE a=? AND b=? AND accepted=1',(a,b)).fetchone() and not c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,kid,kid,actor)).fetchone())

def mini_profile(c,kid,actor,r):
    if not profile_visible(c,kid,actor,r):return {}
    d=profile_data(c,kid)
    return dict(avatar=d.get('avatar',''),headline=d.get('headline',''))

@app.route('/api/content-preferences',methods=['GET','POST'])
def content_preferences():
    with closing(db()) as c,c:
        actor,_=profile_actor(c)
        if not actor:abort(403)
        if request.method=='POST':
            try:choices=normalize_preferences((request.get_json(silent=True) or {}).get('preferences'))
            except ValueError as exc:return jsonify(error=str(exc)),400
            write_preferences(c,actor,choices)
        return jsonify(preferences=read_preferences(c,actor),focus=FOCUS,interest_groups=INTEREST_GROUPS)


@app.route('/api/personal-profile',methods=['GET','PUT'])
def personal_profile():
    with closing(db()) as c,c:
        access_tables(c);profile_tables(c)
        if request.method=='PUT': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c);kid=request.args.get('account') or actor
        if not kid or not profile_name(c,kid) or not profile_visible(c,kid,actor,r): return jsonify(error='Profile unavailable'),404
        if request.method=='GET' and request.args.get('summary')=='1':
            if actor!=kid:abort(403)
            return jsonify(profile={'visibility':profile_data(c,kid)['visibility']})
        draft=get('draft') or {};public=visible_snapshot(c,True);mine=profile_library(c,kid,draft);owned={p['id'] for p in mine}
        if request.method=='PUT':
            if actor!=kid or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
            q=request.get_json(silent=True)
            if isinstance(q,dict) and any(isinstance(v,str) and not safe_text(v) for v in q.values()):
                return jsonify(error='Use plain text without active markup.'),400
            if not isinstance(q,dict) or set(q)-{'bio','headline','skills','visibility','featured','theme','show_support','business','pronouns'} or ('business' in q and type(q['business']) is not bool) or ('show_support' in q and type(q['show_support']) is not bool) or not {'bio','headline','skills','visibility','featured'}<=set(q) or ('theme' in q and (not isinstance(q['theme'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',q['theme']))) or any(not isinstance(q[k],str) or len(q[k])>n for k,n in [('bio',2000),('headline',120),('skills',500)]) or q['visibility'] not in ('private','team','public') or not isinstance(q['featured'],list) or len(q['featured'])>10 or any(not isinstance(x,str) or x not in owned for x in q['featured']): return jsonify(error='Invalid profile settings'),400
            if q['visibility']=='public' and any(public_language.blocked_text(c,q[field]) for field in ('bio','headline','skills')):
                return jsonify(error='Remove restricted wording before making this profile public.'),422
            old=profile_data(c,kid)
            q.setdefault('pronouns',old.get('pronouns',''))
            if q['pronouns'] not in ('','she/her','he/him','they/them','other'):
                return jsonify(error='Choose pronouns from the available options.'),400
            q.setdefault('business',old.get('business',False));q['avatar']=old.get('avatar','');q['banner']=old.get('banner','');q.setdefault('theme',old.get('theme','#3A6B7C'));q.setdefault('show_support',old.get('show_support',False));c.execute('INSERT OR REPLACE INTO personal_profiles VALUES (?,?)',(kid,json.dumps(q)));return jsonify(ok=True)
        data=profile_data(c,kid);visible=mine if actor in (kid,'owner') else profile_library(c,kid,public)
        library=[{'id':p['id'],'title':p.get('banner',{}).get('title','Portfolio'),'kind':p.get('kind','individual'),'featured':p['id'] in data['featured'],'banner':library_banner(p),'published':any(x['id']==p['id'] for x in public.get('portfolios',[]))} for p in visible]
        data={**data,'featured':[x for x in data['featured'] if x in {p['id'] for p in visible}]}
        if actor!=kid:data.pop('show_support',None)
        teams=[]
        if actor in (kid,'owner'):
            target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone()
            roles=portfolio_roles(c,target) if target else {pid:'Owner' for pid in owned}
            teams=[{'id':p['id'],'title':p.get('banner',{}).get('title','Team'),'role':roles[p['id']],'banner':library_banner(p)} for p in draft.get('portfolios',[]) if p.get('kind')=='group' and p['id'] in roles]
        protection=profile_review.protection_expiry(c,kid)
        return jsonify(report_protected=bool(protection),report_protection_expires=protection if actor in (kid,'owner') else None,scout_token=public_person_token(kid) if actor==kid and kid!='owner' and data.get('visibility')=='public' else None,special_trusted=profile_review.trusted(c,kid),professions=professions.badges(c,kid),business=business_summary(c,kid,data,public),age=contact_age(c,kid) if actor and (actor==kid or policy_accepted(c,kid)) else None,sponsored=kid in sponsor_accounts(c),plan=active_plan(c,kid) if actor==kid else None,friend=is_friend(c,actor,kid),can_report=bool(actor and actor!=kid and kid!='owner'),account=kid,presence=account_presence(c,kid) if actor in (kid,'owner') else None,name=profile_name(c,kid),profile=data,library=library,teams=teams,editable=actor==kid)

def valid_position(c,name):
    return (isinstance(name,str) and len(name)<=120 and safe_text(name) and not public_language.blocked_text(c,name)
            and not re.search(r'(?i)\b(verified|certified|moderator|admin|owner|mentor)\b',name))


@app.route('/api/team-presentation',methods=['GET','PUT'])
def team_presentation():
    with closing(db()) as c,c:
        access_tables(c);profile_tables(c)
        if request.method=='PUT': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c);pid=request.args.get('portfolio');role='Owner' if actor=='owner' else portfolio_roles(c,r).get(pid) if r else None
        if role in ('Outside Collaborator','Mentor'):abort(403)
        draft=get('draft') or {};public=visible_snapshot(c,True);source=draft if role else public
        team=next((p for p in source.get('portfolios',[]) if p['id']==pid and p.get('kind')=='group'),None)
        if not team or (not role and ftc_pilot.enabled() and team.get('template')=='ftc-team'): abort(404)
        members=[]
        for k,n,ids,edit in c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE status=? AND (expires IS NULL OR expires>?)',('active',time.time())):
            mr=portfolio_roles(c,(k,n,ids,edit)).get(pid)
            if not mr or not n or (not role and profile_data(c,k).get('visibility')!='public'): continue
            row=c.execute('SELECT data FROM team_presentation WHERE pid=? AND kid=?',(pid,k)).fetchone();v=json.loads(row[0]) if row else {}
            relevant=next((p for p in profile_owned(c,k,public) if p['id']==v.get('portfolio')),None) if role or action_available(team,'references') else None
            members.append(dict(id=k,name=n,role=team_label(c,pid,k,mr),responsibility=v.get('responsibility',''),reason=v.get('reason','') if role else '',portfolio={'id':relevant['id'],'title':relevant.get('banner',{}).get('title','Portfolio')} if relevant else None,profile=profile_visible(c,k,actor,r)))
        if request.method=='GET': return jsonify(members=members,manage=role in ('Owner','Admin'))
        if role not in ('Owner','Admin') or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True) or {};kid=q.get('account');v=q.get('data')
        if kid not in {m['id'] for m in members} or not isinstance(v,dict) or set(v)!={'responsibility','reason','portfolio'} or any(not isinstance(v[k],str) or len(v[k])>n for k,n in [('responsibility',120),('reason',500),('portfolio',100)]) or (v['portfolio'] and v['portfolio'] not in {p['id'] for p in profile_owned(c,kid,public)}): return jsonify(error='Invalid member presentation'),400
        if not valid_position(c,v['responsibility']):return jsonify(error='Use a team function without restricted words or account badges.'),400
        c.execute('INSERT OR REPLACE INTO team_presentation VALUES (?,?,?)',(pid,kid,json.dumps(v)));return jsonify(ok=True)

CREATOR_PRESETS=('creator',VERIFIED_CREATOR)
ACCOUNT_PRESETS=(*CREATOR_PRESETS,'collaborator','readonly')


def account_preset(c,kid):
    row=c.execute('SELECT preset FROM account_presets WHERE kid=?',(kid,)).fetchone();return row[0] if row else 'creator'

def project_allowed(c,r,pid,jid):
    if account_preset(c,r[0])=='readonly':return False
    role=portfolio_roles(c,r).get(pid)
    if role=='Admin': return True
    row=c.execute('SELECT projects FROM portfolio_members WHERE pid=? AND kid=?',(pid,r[0])).fetchone()
    return role in ('Collaborator','Member','Outside Collaborator','Mentor') and (jid in json.loads(row[0]) if row else pid not in team_ids(get('draft')) and bool(r[3]) and pid in json.loads(r[2]))

@app.route('/api/portfolio-access',methods=['GET','POST'])
def portfolio_access():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        owner=is_owner();r=access_identity(c) if not owner else None
        if not owner and not r: return jsonify(error='Login required'),403
        q=request.args if request.method=='GET' else request.get_json(silent=True) or {};pid=q.get('portfolio')
        d=get('draft') or {};p=next((p for p in d.get('portfolios',[]) if p['id']==pid),None)
        if not p: return jsonify(error='Portfolio unavailable'),404
        role='Owner' if owner else portfolio_roles(c,r).get(pid)
        if not role or role in ('Outside Collaborator','Mentor'): return jsonify(error='Access denied'),403
        creator=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
        creator=creator[0] if creator else None
        is_team=p.get('kind')=='group'
        program=first_roles.PROGRAMS.get(p.get('template'))
        profile_tables(c)
        can_appoint=is_team and (owner or
                                (role=='Admin' and r[0]==creator and account_preset(c,r[0])!='readonly'))
        promotable_roles=('Member','Collaborator','Outside Collaborator')
        if request.method=='GET':
            positions={k:json.loads(data).get('responsibility','') for k,data in c.execute('SELECT kid,data FROM team_presentation WHERE pid=?',(pid,))}
            members=[]
            for kid,label,display,ids in c.execute('SELECT id,label,display,portfolios FROM access_keys WHERE status=?',('active',)):
                own=kid==creator
                m=c.execute('SELECT role,projects FROM portfolio_members WHERE pid=? AND kid=?',(pid,kid)).fetchone()
                if not own and (m[0]=='Removed' if m else pid not in json.loads(ids)):
                    continue
                membership='Admin' if own else m[0] if m else 'Collaborator'
                can_promote=bool(can_appoint and membership in promotable_roles and profile_name(c,kid)
                                 and account_preset(c,kid)!='readonly')
                members.append(dict(id=kid,position=positions.get(kid,''),presence=account_presence(c,kid),name=display or label,
                                    role=team_label(c,pid,kid,membership),projects=json.loads(m[1]) if m else [],
                                    creator=own,can_promote=can_promote))
            return jsonify(program=program,role=team_label(c,pid,r[0],role) if r else role,members=members,accounts=[dict(id=k,name=n or l) for k,l,n in c.execute('SELECT id,label,display FROM access_keys WHERE status=?',('active',))] if owner else [],projects=[dict(id=j['id'],title=j.get('title','Project')) for j in p.get('projects',[])],manage=owner or role=='Admin')
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()) or not (owner or role=='Admin'): return jsonify(error='Access denied'),403
        kid=q.get('kid');newrole=q.get('role');projects=q.get('projects')
        if q.get('action')=='position':
            if not owner and account_preset(c,r[0])=='readonly':abort(403)
            name=q.get('position')
            if not is_team or not isinstance(kid,str) or kid not in team_capacity.member_ids(c,pid):abort(403)
            if not valid_position(c,name):return jsonify(error='Use a short team function such as Driver or Programmer, without account badges or restricted language.'),400
            old=c.execute('SELECT data FROM team_presentation WHERE pid=? AND kid=?',(pid,kid)).fetchone()
            data=json.loads(old[0]) if old else {}
            data['responsibility']=name.strip()
            c.execute('INSERT OR REPLACE INTO team_presentation VALUES (?,?,?)',(pid,kid,json.dumps(data)))
            return jsonify(ok=True)
        if q.get('action')=='promote-admin':
            if not can_appoint:
                return jsonify(error='Only the Creator Admin or site owner can appoint a Team Admin'),403
            if not isinstance(kid,str) or not kid or kid==creator:
                return jsonify(error='Select an existing team member'),400
            target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone()
            if not target or not profile_name(c,kid) or account_preset(c,kid)=='readonly':
                return jsonify(error='Account unavailable or read-only'),403
            membership=portfolio_roles(c,target).get(pid)
            if membership=='Admin':
                return jsonify(ok=True,role='Team Admin')
            if membership not in promotable_roles:
                return jsonify(error='Only an existing team member can be promoted'),403
            c.execute("INSERT INTO portfolio_members(pid,kid,role,projects) VALUES (?,?,'Admin','[]') "
                      "ON CONFLICT(pid,kid) DO UPDATE SET role=excluded.role",(pid,kid))
            team_invite_tables(c)
            c.execute("UPDATE team_invites SET status='cancelled' WHERE pid=? AND target=? AND status='pending'",(pid,kid))
            access_event(c,'owner' if owner else r[0],'team administrator appointed '+pid+' '+kid)
            return jsonify(ok=True,role='Team Admin')
        if q.get('action')=='remove':
            if not isinstance(kid,str) or not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone(): abort(404)
            if c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,kid)).fetchone(): return jsonify(error='Cannot remove portfolio creator'),400
            target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone();tr=portfolio_roles(c,target).get(pid)
            if not tr and c.execute("SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role='Mentor'",(pid,kid)).fetchone():
                tr='Mentor'
            if not tr or (not owner and tr not in ('Collaborator','Member','Outside Collaborator','Mentor')): abort(403)
            c.execute('INSERT OR REPLACE INTO portfolio_members VALUES (?,?,?,?)',(pid,kid,'Removed','[]'));access_event(c,'owner' if owner else r[0],'membership removed '+pid+' '+kid);return jsonify(ok=True)

        if p.get('kind')=='group' and q.get('action')=='assign-projects':
            if not isinstance(kid,str) or not isinstance(projects,list) or len(projects)>500 or any(not isinstance(x,str) or x not in {j['id'] for j in p.get('projects',[])} for x in projects):return jsonify(error='Invalid assignment'),400
            target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=? AND status=?',(kid,'active')).fetchone()
            if not target or account_preset(c,kid)=='readonly':return jsonify(error='Account unavailable or read-only'),403
            tr=portfolio_roles(c,target).get(pid)
            if tr not in ('Member','Collaborator','Outside Collaborator','Mentor'):return jsonify(error='Only existing non-admin team members can be assigned'),403
            c.execute('INSERT OR REPLACE INTO portfolio_members VALUES (?,?,?,?)',(pid,kid,tr,json.dumps(list(dict.fromkeys(projects)))))
            access_event(c,'owner' if owner else r[0],'team project assignment '+pid+' '+kid)
            return jsonify(ok=True)
        if p.get('kind')=='group':return jsonify(error='Use team invitations to change team access'),403
        if not isinstance(kid,str) or not c.execute('SELECT 1 FROM access_keys WHERE id=? AND status=?',(kid,'active')).fetchone() or newrole not in ('Admin','Collaborator') or not isinstance(projects,list) or any(not isinstance(x,str) or x not in {j['id'] for j in p.get('projects',[])} for x in projects): return jsonify(error='Invalid assignment'),400
        if not owner and not c.execute('SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role!=?',(pid,kid,'Removed')).fetchone() and not any(pid in json.loads(x[0]) for x in c.execute('SELECT portfolios FROM access_keys WHERE id=?',(kid,))): return jsonify(error='Owner must authorize new members first'),403
        if c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,kid)).fetchone(): return jsonify(error='Portfolio creator role cannot be changed here'),400
        if not owner and c.execute('SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role=?',(pid,kid,'Removed')).fetchone(): abort(403)
        if not owner and (newrole=='Admin' or c.execute('SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role=?',(pid,kid,'Admin')).fetchone()): return jsonify(error='Owner must manage administrator appointments'),403
        target=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone();teams=team_ids(d);existing=set(portfolio_roles(c,target)) & teams
        if pid in teams and pid not in existing and not website_manager(c,kid) and len(existing)>=team_limits(c,kid)['memberships']: return jsonify(error='Team membership limit reached'),409
        c.execute('INSERT OR REPLACE INTO portfolio_members VALUES (?,?,?,?)',(pid,kid,newrole,json.dumps(projects)));access_event(c,'owner' if owner else r[0],'assignment '+pid+' '+kid);return jsonify(ok=True)

def team_capacity_error(capacity, *, can_request=True):
    return jsonify(error='This team has reached its limit of '+str(capacity['limit'])+' members.',
                   reason='team_capacity',capacity=capacity,can_request=can_request),409


@app.route('/api/team-member-limit',methods=['GET','POST'])
def team_member_limit():
    q=request.args.to_dict() if request.method=='GET' else request.get_json(silent=True)
    if not isinstance(q,dict) or not isinstance(q.get('portfolio'),str):abort(400)
    if request.method=='POST' and not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    pid=q['portfolio']
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);team_invite_tables(c);support_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        if pid not in team_ids(get('draft')):abort(404)
        role=portfolio_roles(c,r).get(pid) if r else None
        moderator=actor=='owner' or 'inbox' in actor_info(c)[2]
        can_request=actor=='owner' or (role=='Admin' and account_preset(c,actor)!='readonly')
        if request.method=='GET' and not (role or moderator):abort(403)
        if request.method=='POST' and not (moderator or (q.get('action')=='request' and can_request)):abort(403)
        now=time.time()
        current=team_capacity.capacity(c,pid,now)
        pending=team_capacity.pending_request(c,pid)
        if request.method=='GET':
            return jsonify(**current,can_request=can_request,can_manage=moderator,
                           request_pending=bool(pending),request=pending if moderator else None)
        action=q.get('action')
        if action=='request':
            if not can_request:abort(403)
            wanted=q.get('limit');reason=q.get('reason')
            if type(wanted) is not int or not current['limit']<wanted<=team_capacity.MAX_LIMIT:
                return jsonify(error='Enter a higher member limit, up to 10,000.'),400
            if not isinstance(reason,str) or not 1<=len(reason.strip())<=500:
                return jsonify(error='Explain briefly why the team needs more space.'),400
            if pending:return jsonify(error='This team already has a request awaiting review.'),409
            if c.execute("SELECT COUNT(*) FROM support_requests WHERE actor=? AND status='open'",(actor,)).fetchone()[0]>=10:
                return jsonify(error='You already have 10 open support requests.'),409
            if c.execute('SELECT COUNT(*) FROM support_requests WHERE created>?',(now-86400,)).fetchone()[0]>=200:
                return jsonify(error='Support is temporarily at capacity.'),429
            if c.execute('SELECT 1 FROM support_requests WHERE actor=? AND subject=? AND created>?',
                         (actor,team_capacity.SUBJECT,now-300)).fetchone():
                return jsonify(error='Please wait five minutes before sending another team request.'),429
            reference=secrets.token_urlsafe(18)
            body=team_capacity.prefix(pid)+str(wanted)+'\n'+reason.strip()
            c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',
                      (reference,actor,team_capacity.SUBJECT,body,now,now,'open',1))
            access_event(c,actor,'requested team member limit '+pid)
            return jsonify(ok=True,reference=reference)
        if action not in ('set','decline') or not moderator:abort(403)
        if q.get('expected_limit')!=current['limit'] or q.get('request_id')!=(pending['id'] if pending else None):
            return jsonify(error='This team limit or request changed. Reopen the settings and try again.'),409
        if action=='set':
            value=q.get('limit')
            if 'limit' not in q or (value is not None and (type(value) is not int or not 1<=value<=team_capacity.MAX_LIMIT)):
                return jsonify(error='Enter 1 to 10,000 members or leave the field blank for the default.'),400
            key='team_member_limit:'+pid
            if value is None:
                c.execute('DELETE FROM state WHERE name=?',(key,))
            else:
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(value)))
            access_event(c,actor,'changed team member limit '+pid+' to '+str(value or team_capacity.DEFAULT_LIMIT))
            if pending and (value or team_capacity.DEFAULT_LIMIT)<pending['requested']:
                return jsonify(ok=True,**team_capacity.capacity(c,pid,now),request_pending=True)
        elif not pending:
            return jsonify(error='No request is pending.'),409
        else:
            access_event(c,actor,'declined team member limit '+pid)
        if pending:
            c.execute("UPDATE support_requests SET status='closed',seen=1,updated=?,revision=revision+1 WHERE id=?",
                      (now,pending['id']))
        return jsonify(ok=True,**team_capacity.capacity(c,pid,now),request_pending=False)


@app.route('/api/team-invitations',methods=['GET','POST'])
def team_invitations():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);social_tables(c)
        team_invite_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        now=time.time();d=get('draft') or {};teams={p['id']:p for p in d.get('portfolios',[]) if p.get('kind')=='group'}
        roles=portfolio_roles(c,r) if r else {}
        def manages(pid):return pid in teams and (actor=='owner' or roles.get(pid)=='Admin')
        def known(target):
            if actor=='owner':return True
            aa,bb=sorted((actor,target))
            return bool(c.execute('SELECT 1 FROM friends WHERE a=? AND b=? AND accepted=1',(aa,bb)).fetchone()) and not c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,target,target,actor)).fetchone()
        if request.method=='GET':
            pid=request.args.get('portfolio');contacts=[]
            if pid:
                if not manages(pid):abort(403)
                contacts=[{'id':k,'name':n} for k, in c.execute('SELECT id FROM access_keys WHERE status=?',('active',)) if k!=actor and known(k) and (n:=profile_name(c,k))]
            items=[dict(id=i,portfolio=p,title=teams[p].get('banner',{}).get('title','Team'),sender=profile_name(c,f) or 'Unavailable account',role=role,projects=json.loads(pr),incoming=t==actor) for i,p,f,t,role,pr in c.execute('SELECT id,pid,sender,target,role,projects FROM team_invites WHERE status=? AND expires>? AND (target=? OR sender=?)',('pending',now,actor,actor)) if p in teams]
            return jsonify(items=items,contacts=contacts,capacity=team_capacity.capacity(c,pid,now) if pid else None)
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True)
        if not isinstance(q,dict):abort(400)
        action=q.get('action')
        if action=='send':
            pid=q.get('portfolio');target=q.get('target');role=q.get('role');projects=q.get('projects')
            if not isinstance(pid,str) or not manages(pid) or not isinstance(target,str) or target==actor or not known(target) or not profile_name(c,target):abort(403)
            if ftc_pilot.enabled() and pid in ftc_pilot.scope(c)[0]:
                if role!='Member' or not ftc_pilot.supervision(c,pid):
                    return jsonify(error='Only member invitations with coach supervision are available in this pilot.'),403
            if role=='Admin' and account_preset(c,target)=='readonly':abort(403)
            if role=='Mentor':
                if teams[pid].get('template') not in first_roles.PROGRAMS or q.get('confirmed') is not True:abort(403)
                if account_preset(c,target)=='readonly' or target in team_capacity.member_ids(c,pid):
                    return jsonify(error='Choose a new mentor with an active account.'),409
            if role not in ('Admin','Member','Outside Collaborator','Mentor') or not isinstance(projects,list) or len(projects)>500 or any(not isinstance(x,str) or x not in {j['id'] for j in teams[pid].get('projects',[])} for x in projects):abort(400)
            if role=='Admin' and actor!='owner' and not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,actor)).fetchone():abort(403)
            if c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,target)).fetchone():abort(403)
            if c.execute('SELECT COUNT(*) FROM team_invites WHERE sender=? AND created>?',(actor,now-86400)).fetchone()[0]>=20:abort(429)
            if c.execute('SELECT 1 FROM team_invites WHERE pid=? AND target=? AND status=? AND expires>?',(pid,target,'pending',now)).fetchone():return jsonify(error='Invitation already pending'),409
            seats=team_capacity.capacity(c,pid,now)
            if target not in team_capacity.member_ids(c,pid) and seats['members']+seats['pending']>=seats['limit']:
                return team_capacity_error(seats)
            invite=secrets.token_urlsafe(24)
            c.execute('INSERT INTO team_invites VALUES (?,?,?,?,?,?,?,?,?)',(invite,pid,actor,target,role,json.dumps(list(set(projects))),now,now+(3600 if role=='Mentor' else 604800),'pending'))
            access_event(c,actor,'team invitation sent '+pid)
            return jsonify(ok=True,mentor_link='https://nexovia.example/#mentor='+invite if role=='Mentor' else '')
        i=q.get('id')
        if not isinstance(i,str):abort(400)
        row=c.execute('SELECT pid,sender,target,role,projects FROM team_invites WHERE id=? AND status=? AND expires>?',(i,'pending',now)).fetchone()
        if not row:abort(404)
        pid,sender,target,role,projects=row
        if action=='cancel' and actor==sender:status='cancelled'
        elif action=='decline' and actor==target:status='declined'
        elif action=='accept' and actor==target:
            if ftc_pilot.enabled() and pid in ftc_pilot.scope(c)[0]:
                if role!='Member' or i not in ftc_pilot.supervision(c,pid).get('joins',[]):
                    return jsonify(error='This invitation needs coach approval before you join.'),403
            if pid not in teams:abort(404)
            if role=='Mentor':
                safety_tables(c)
                if (q.get('confirmed') is not True or not age_access(c,actor) or account_status(c,actor)!='Active'
                        or account_preset(c,actor)=='readonly' or actor in team_capacity.member_ids(c,pid)
                        or teams[pid].get('template') not in first_roles.PROGRAMS):
                    return jsonify(error='Only the invited, verified adult mentor can accept this invitation.'),403
            if role=='Admin' and account_preset(c,actor)=='readonly':abort(403)
            sr=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(sender,)).fetchone()
            if sender!='owner' and (not sr or account_preset(c,sender)=='readonly' or account_status(c,sender)!='Active' or not profile_name(c,sender) or portfolio_roles(c,sr).get(pid)!='Admin'):abort(403)
            if sender!='owner' and role=='Admin' and not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,sender)).fetchone():abort(403)
            if c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,actor)).fetchone():abort(403)
            if roles.get(pid)=='Admin' and sender!='owner' and not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,sender)).fetchone():abort(403)
            if pid not in roles and not website_manager(c,actor) and len(set(roles)&set(teams))>=team_limits(c,actor)['memberships']:return jsonify(error='Team membership limit reached'),409
            seats=team_capacity.capacity(c,pid,now)
            if pid not in roles and seats['members']>=seats['limit']:
                return team_capacity_error(seats,can_request=False)
            if sender!='owner' and c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,sender,sender,actor)).fetchone():abort(403)
            valid={j['id'] for j in teams[pid].get('projects',[])};projects=[x for x in json.loads(projects) if x in valid]
            c.execute('INSERT OR REPLACE INTO portfolio_members VALUES (?,?,?,?)',(pid,actor,role,json.dumps(projects)));status='accepted'
        else:abort(403)
        c.execute('UPDATE team_invites SET status=? WHERE id=?',(status,i));access_event(c,actor,'team invitation '+status+' '+pid);return jsonify(ok=True)

@app.put('/api/own-portfolio')
def own_portfolio():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): return jsonify(error='Invalid security token'),403
    q=request.get_json(silent=True) or {}
    if not isinstance(q,dict): return jsonify(error='Invalid portfolio'),400
    if 'project_edit' in q: return save_team_project(q)
    changes=q.get('changes')
    delta='changes' in q
    p=q.get('portfolio')
    if delta:
        if not isinstance(p,str) or not team_drafts.valid_changes(changes,validate_tree):
            return jsonify(error='Invalid draft changes'),400
    elif not isinstance(p,dict) or not valid_draft({'portfolios':[p]}): return jsonify(error='Invalid portfolio'),400
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);c.execute('BEGIN IMMEDIATE');r=access_identity(c)
        site_owner=delta and is_owner()
        if not r and not site_owner: return jsonify(error='Login required'),403
        actor='owner' if site_owner else r[0]
        row=c.execute('SELECT value FROM state WHERE name=?',('draft',)).fetchone()
        d=json.loads(row[0]) if row else {'portfolios':[]}
        old=deepcopy(d);pid=p if delta else p['id']
        prev=next((x for x in d['portfolios'] if x['id']==pid),None)
        example_id=request.headers.get('X-Example-Portfolio')
        if example_id is not None and (prev is not None or example_id!=pid or not website_manager(c,actor)):
            abort(403)
        if r and account_preset(c,actor)=='readonly':abort(403)
        if delta:
            if not prev or prev.get('kind')!='group' or (not site_owner and portfolio_roles(c,r).get(pid)!='Admin'):
                return jsonify(error='Editing not authorized'),403
            try:
                p=team_drafts.apply(prev,changes)
            except team_drafts.DraftConflict as error:
                return jsonify(error=str(error)),409
            except ValueError:
                return jsonify(error='Invalid draft item'),400
            if not valid_draft({'portfolios':[p]}):return jsonify(error='Invalid draft changes'),400
            project_ids=[project['id'] for project in p.get('projects',[])]
            if len(project_ids)!=len(set(project_ids)):return jsonify(error='Duplicate project ID'),400
        if prev is None:
            if ftc_pilot.enabled() and (p.get('template')=='ftc-team' or (p.get('kind')=='group' and ftc_pilot.participant(c,actor))):
                return jsonify(error='FTC testing is limited to the existing team. No new teams are being added.'),403
            preset=account_preset(c,r[0])
            if preset==first_roles.MEMBER:
                if p.get('kind')=='group':return jsonify(error='FIRST members can create personal portfolios only.'),403
                owned={x[0] for x in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(r[0],))}
                if sum(x['id'] in owned for x in d['portfolios'])>=3:
                    return jsonify(error='FIRST members can share up to three personal portfolios.'),409
            elif preset not in CREATOR_PRESETS:abort(403)
            if q.get('revision')!='new' or c.execute('SELECT 1 FROM portfolio_owners WHERE pid=?',(pid,)).fetchone() or c.execute('SELECT 1 FROM state WHERE name=?',('quarantine_'+pid,)).fetchone() or c.execute('SELECT 1 FROM state WHERE name=?',('recycle_'+pid,)).fetchone(): return jsonify(error='Portfolio ID unavailable'),409
            conflict=ftc_challenges.team_error(c,r[0],p,d)
            if conflict:return conflict
            if p.get('kind')=='group' and not website_manager(c,r[0]):
                teams=team_ids(d);limits=team_limits(c,r[0]);owned={x[0] for x in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(r[0],))}
                if len(set(portfolio_roles(c,r)) & teams)>=limits['memberships'] or len(owned & teams)>=limits['created']: return jsonify(error='Team creation or membership limit reached'),409
            if not website_manager(c,r[0]) and at_creation_limit(c,r[0],p,d): return jsonify(error='Portfolio creation limit reached'),409
        elif not site_owner and portfolio_roles(c,r).get(pid)!='Admin': return jsonify(error='Editing not authorized'),403
        elif not delta and q.get('revision')!=project_revision(prev): return jsonify(error='Draft changed elsewhere; retain your local edits'),409
        if prev and p.get('kind')!=prev.get('kind'): return jsonify(error='Portfolio type cannot be changed'),400
        if prev and not ftc_challenges.same_team(prev,p):
            return jsonify(error='The registered FIRST program and team number cannot be changed here.'),409

        if not site_owner:
            refs=set();prior=set();media_refs(p,refs);media_refs(prev,prior)
            workspace_tables(c)
            owned_media={x[0] for x in c.execute("SELECT name FROM account_media WHERE (kid=? AND team='') OR team=?",(actor,pid if p.get('kind')=='group' else 'never'))}
            if refs-prior-owned_media: return jsonify(error='Media ownership required'),403
            if (prev or {}).get('memberPortfolioIds',[])!=p.get('memberPortfolioIds',[]) or not prev:
                allowed=set(portfolio_roles(c,r));links=p.get('memberPortfolioIds',[])
                if not isinstance(links,list) or any(not isinstance(x,str) or x not in allowed for x in links):
                    return jsonify(error='Invalid team links'),403
        if not delta or 'onlinePublic' in prev:
            p['onlinePublic']=bool((prev or {}).get('onlinePublic',False))
        prior_projects={j['id']:j for j in (prev or {}).get('projects',[])}
        for project in p.get('projects',[]):
            previous=prior_projects.get(project['id'],{})
            if not delta or 'onlinePublic' in previous:
                project['onlinePublic']=previous.get('onlinePublic',False)
            else:
                project.pop('onlinePublic',None)
        if error := changed_project_lock(c,prev,p,actor): return jsonify(error=error),423
        d['portfolios']=[p if x['id']==pid else x for x in d['portfolios']] if prev else d['portfolios']+[p]
        if not site_owner and len(json.dumps([x for x in d['portfolios'] if x['id']==pid or x['id'] in {v[0] for v in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(actor,))}]).encode())>1_000_000: return jsonify(error='Account draft quota exceeded (1 MB)'),413
        if not ftc_challenges.unique_claims(d['portfolios']+(get('public') or {}).get('portfolios',[])):
            return jsonify(reason='team_number_taken',error='That team number is already in use in this FIRST program.'),409
        if not valid_draft(d) or len(json.dumps(d))>5_000_000: return jsonify(error='Invalid or oversized draft'),400
        if prev is None:
            c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,r[0]))
            meta=discovery_portfolio_metadata(c)
            now=datetime.now(timezone.utc).isoformat()
            meta[pid]={'created_at':now,'updated_at':now}
            if example_id is not None:meta[pid]['staff_example']=True
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('portfolio_meta',json.dumps(meta)))
        if not delta or d!=old:
            record_projects(c,old,d,actor,'Owner' if site_owner else r[1])
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('draft',json.dumps(d)))
            SYNC_CACHE.clear()
        if delta:
            return jsonify(ok=True,portfolio=p,revision=project_revision(p),
                           previous_draft_revision=draft_digest(old),draft_revision=draft_digest(d))
        return jsonify(ok=True,revision=project_revision(p))

def record_projects(c,old,new,actor,display):
    platform_tables(c);report_protection_tables(c)
    fresh_review_on_protected_edit(c,old,new)
    def flatten(d): return {(p['id'],j['id']):j for p in (d or {}).get('portfolios',[]) for j in p.get('projects',[])}
    x,y=flatten(old),flatten(new)
    if removed := x.keys()-y.keys(): project_locks.forget(c,(project_locks.scope(*key) for key in removed))
    retained={p['id'] for p in (new or {}).get('portfolios',[])}
    for pid,jid in sorted(x.keys()|y.keys()):
        b,n=x.get((pid,jid)),y.get((pid,jid))
        if n is None and pid in retained:
            owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            queue_removed_media(c,pid,owner[0] if owner else actor,b,jid)
            continue
        if b!=n: c.execute('INSERT INTO project_events(at,actor,display,portfolio,project,before_json,after_json) VALUES (?,?,?,?,?,?,?)',(time.time(),actor,display,pid,jid,json.dumps(b),json.dumps(n)))

def held(c,pid,jid):
    return c.execute('SELECT 1 FROM project_holds WHERE portfolio=? AND project=?',(pid,jid)).fetchone() is not None

def actor_info(c):
    if is_owner(): return 'owner','Owner',{'inbox','remove'}
    r=access_identity(c)
    if not r: return None,None,set()
    m=c.execute('SELECT permissions FROM managers WHERE kid=?',(r[0],)).fetchone()
    return r[0],r[1],set(json.loads(m[0])) if m else set()

@app.route('/api/account-reports',methods=['GET','POST'])
def account_reports():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);profile_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,name,perms=actor_info(c)
        if not actor: abort(403)
        if request.method=='GET':
            if 'inbox' not in perms: abort(403)
            preview=request.args.get('preview')
            if preview is not None and actor!='owner':abort(403)
            login_conflict_tables(c)
            flags=[]
            for k,n,u,sid,a,total,f,first,last,pending in c.execute('SELECT l.kid,COALESCE(k.display,k.label),COALESCE(a.username,""),l.sid,l.attempts,l.total,l.flags,l.first,l.last,l.pending FROM login_conflicts l JOIN access_keys k ON k.id=l.kid LEFT JOIN account_credentials a ON a.kid=l.kid WHERE l.flags>0 ORDER BY l.pending DESC,l.last DESC'):
                if preview is not None and k!=preview:continue
                active=c.execute('SELECT 1 FROM access_sessions WHERE sid=? AND kid=? AND expires>?',(sid,k,time.time())).fetchone() and idle_valid(c,sid)
                flags.append(dict(target=k,name=n,username=u,attempts=a if active else 0,total=total,flags=f,first=first,last=last,pending=bool(pending)))
            readers.tables(c)
            reports=c.execute("""SELECT r.target,COALESCE(k.display,k.label,p.name,'Browsing account'),r.reason,r.at,
                EXISTS(SELECT 1 FROM moderation_holds h WHERE h.kid=r.target)
                FROM account_reports r LEFT JOIN access_keys k ON k.id=r.target LEFT JOIN reader_profiles p ON p.kid=r.target
                WHERE ? IS NULL OR r.target=? ORDER BY r.at DESC""",(preview,preview))
            return jsonify(flagged=flags,items=[dict(target=t,name=n,reason=b,case_ref=outreach.digest(app.secret_key,str(stamp))[:6],frozen=bool(f)) for t,n,b,stamp,f in reports])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True) or {};target=q.get('target');action=q.get('action')
        if action=='report' and isinstance(q.get('public_token'),str) and re.fullmatch('[a-f0-9]{64}',q['public_token']):
            target=next((k for k,_,_ in discoverable_people(c) if secrets.compare_digest(public_person_token(k),q['public_token'])),None)
        if not isinstance(target,str) or target==actor: abort(400)
        other=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(target,)).fetchone()
        reader_target=target.startswith('reader_') and any(k==target for k,_,_ in browsing_profiles.searchable(c))
        if not other and not reader_target and not (target.startswith('reader_') and action=='release' and 'inbox' in perms):abort(404)
        if action=='report':
            reason=q.get('reason');r=access_identity(c)
            if not isinstance(reason,str) or not 1<=len(reason.strip())<=2000: abort(400)
            social_tables(c)
            prior_contact=c.execute('SELECT 1 FROM friends WHERE a=? AND b=?',tuple(sorted((actor,target)))).fetchone()
            if actor!='owner' and not (reader_target or prior_contact or profile_visible(c,target,actor,r) or set(portfolio_roles(c,r)) & set(portfolio_roles(c,other))): abort(403)
            if c.execute('SELECT 1 FROM account_reports WHERE target=? AND reporter=?',(target,actor)).fetchone(): return jsonify(error='Already reported'),409
            if c.execute('SELECT COUNT(*) FROM account_reports WHERE reporter=? AND at>?',(actor,time.time()-86400)).fetchone()[0]>=10: abort(429)
            category=q.get('category','profile')
            if category not in ('profile','profession'):
                abort(400)
            description=('Profession or service concern: ' if category=='profession' else '')+reason.strip()
            c.execute('INSERT INTO account_reports VALUES (?,?,?,?)',(target,actor,description,time.time()))
            # Reports are review-only; never change account status or sessions.
        elif action=='resolve_flag' and 'inbox' in perms:
            if staff_access(c,target) and actor!='owner': abort(403)
            login_conflict_tables(c);c.execute('UPDATE login_conflicts SET pending=0 WHERE kid=?',(target,));access_event(c,target,'concurrent session flag reviewed by '+actor)
        elif action=='release' and 'inbox' in perms:
            if staff_access(c,target) and actor!='owner': abort(403)
            c.execute('DELETE FROM account_reports WHERE target=?',(target,));
            if not any(json.loads(raw)[0]==target for raw, in c.execute("SELECT value FROM state WHERE name LIKE 'safety_case:%'")):
                c.execute('DELETE FROM moderation_holds WHERE kid=?',(target,));access_event(c,target,'moderation review released by '+actor)
        else: abort(403)
        return jsonify(ok=True)

@app.route('/api/platform',methods=['GET','POST'])
def platform():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,name,perms=actor_info(c)
        if not actor: abort(403)
        if request.method=='GET':
            if 'inbox' not in perms: abort(403)
            review_tables(c)
            cases=[dict(zip(('id','at','reporter','portfolio','reason','handler','until','resolved','category','priority','held','owns_hold'),r))
                   for r in c.execute("""SELECT m.id,m.at,m.reporter,m.portfolio,m.reason,m.handler,m.until,m.resolved,
                         COALESCE(t.category,'other'),COALESCE(t.priority,CASE WHEN m.reporter='Publication protection' THEN 2 ELSE 0 END) AS priority,
                         EXISTS(SELECT 1 FROM public_review_holds h WHERE h.pid=m.portfolio),
                         EXISTS(SELECT 1 FROM public_review_holds h WHERE h.case_id=m.id)
                       FROM moderation_cases m LEFT JOIN case_categories t ON t.id=m.id
                       ORDER BY m.resolved,priority DESC,m.id DESC LIMIT 200""")]
            names=dict(c.execute('SELECT id,COALESCE(display,label) FROM access_keys'));names['owner']='Owner'
            report_protection_tables(c)
            summaries={pid:report_summary(c,pid) for pid in {case['portfolio'] for case in cases}}
            for case in cases:
                case['handler_name']=names.get(case['handler'],'Former account') if case['handler'] else None
                case['category_label']=REPORT_CATEGORIES.get(case['category'],REPORT_CATEGORIES['other'])
                case.update(summaries[case['portfolio']])
            cases.sort(key=lambda case:(case['resolved'],-case['priority'],not case['flagged'],-case['id']))
            return jsonify(actor=actor,owner=actor=='owner',can_protect=actor=='owner' or website_manager(c,actor),permissions=sorted(perms),cases=cases,report_categories=REPORT_CATEGORIES,managers=[{'id':r[0],'permissions':json.loads(r[1])} for r in c.execute('SELECT kid,permissions FROM managers')] if actor=='owner' else [])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True) or {};action=q.get('action')
        if action=='manager' and actor=='owner':
            kid=q.get('kid');ps=q.get('permissions')
            if not isinstance(ps,list) or any(x not in ('inbox','remove') for x in ps) or not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone(): abort(400)
            c.execute('INSERT OR REPLACE INTO managers VALUES (?,?)',(kid,json.dumps(ps)));access_event(c,actor,'manager permissions '+kid);return jsonify(ok=True)
        if action=='report':
            pid=q.get('portfolio');reason=q.get('reason');category=q.get('category','other')
            if not isinstance(category,str) or category not in REPORT_CATEGORIES:abort(400)
            if not isinstance(reason,str) or not 1<=len(reason.strip())<=2000: abort(400)
            if not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid):abort(400)
            draft=get('draft') or {}; identity=access_identity(c) if actor!='owner' else None
            scoped=draft.get('portfolios',[]) if actor=='owner' else scoped_portfolios(c,identity,draft) if identity else []
            public_item=next((p for p in visible_snapshot(c)['portfolios'] if p['id']==pid),None)
            if not public_item and not any(p['id']==pid for p in scoped):abort(404)
            creator=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            if actor==(creator[0] if creator else 'owner'):abort(400)
            report_protection_tables(c)
            if c.execute('SELECT 1 FROM moderation_cases WHERE portfolio=? AND reporter=? AND resolved=0',(pid,actor)).fetchone():return jsonify(error='Already reported; pending review'),409
            if c.execute('SELECT COUNT(*) FROM moderation_cases WHERE reporter=? AND at>?',(actor,time.time()-3600)).fetchone()[0]>=10: abort(429)
            if credential_location(reason,{r[0] for r in c.execute('SELECT digest FROM access_keys')}):
                return jsonify(error='Remove the credential from the report. Describe where the issue appears.'),400
            review_tables(c)
            case=c.execute('INSERT INTO moderation_cases(at,reporter,portfolio,reason) VALUES (?,?,?,?)',(time.time(),actor,pid,reason.strip())).lastrowid
            c.execute('INSERT INTO case_categories VALUES (?,?,?)',(case,category,2 if category=='immediate' else int(category in ('privacy','unlabelled'))))
            if category=='immediate' and public_item and creator:
                from portfolio_hub.features.membership import tables as membership_tables
                membership_tables(c)
                consider_safety_hold(c,case,public_item,creator[0],time.time())
            return jsonify(ok=True)
        if 'inbox' not in perms: abort(403)
        if action=='protection':
            if actor!='owner' and not website_manager(c,actor):abort(403)
            pid=q.get('portfolio');enabled=q.get('enabled');reason=q.get('reason')
            if not isinstance(pid,str) or type(enabled) is not bool or not isinstance(reason,str) or not 1<=len(reason.strip())<=1000:abort(400)
            if not any(p['id']==pid for p in (get('draft') or {}).get('portfolios',[])):abort(404)
            report_protection_tables(c)
            if enabled:c.execute('INSERT OR REPLACE INTO portfolio_protection VALUES (?,?,?,?)',(pid,actor,reason.strip(),time.time()))
            else:c.execute('DELETE FROM portfolio_protection WHERE pid=?',(pid,))
            access_event(c,actor,'portfolio protection '+pid+' '+str(enabled)+': '+reason.strip());SYNC_CACHE.clear()
            return jsonify(ok=True)
        if action=='clean_solved':
            if actor!='owner' or q.get('confirm')!='CLEAN CASES':abort(403)
            review_tables(c)
            c.execute('DELETE FROM case_categories WHERE id IN (SELECT id FROM moderation_cases WHERE resolved=1)')
            c.execute('DELETE FROM moderation_cases WHERE resolved=1');access_event(c,actor,'resolved portfolio cases cleaned');return jsonify(ok=True)
        row=c.execute('SELECT handler,until,resolved,portfolio FROM moderation_cases WHERE id=?',(q.get('id'),)).fetchone()
        if not row or row[2]: abort(404)
        handler,until,_,pid=row;now=time.time()
        if handler and until>now and handler!=actor and actor!='owner': return jsonify(error='Case is claimed by another manager'),409
        if action=='claim': c.execute('UPDATE moderation_cases SET handler=?,until=? WHERE id=?',(actor,now+300,q['id']))
        elif action=='mark_sensitive':
            if actor!='owner' and not website_manager(c,actor) and (handler!=actor or until<=now):
                abort(403)
            profile_review.tables(c)
            c.execute('INSERT OR REPLACE INTO sensitive_portfolios VALUES (?,?,?)',(pid,actor,now))
            SYNC_CACHE.clear()
        elif action in ('release','resolve','remove','hold_public','restore_public','restore_protected'):
            if actor!='owner' and (handler!=actor or until<=now): abort(403)
            if action=='release': c.execute('UPDATE moderation_cases SET handler=NULL,until=NULL WHERE id=?',(q['id'],))
            elif action=='resolve':
                review_tables(c)
                if c.execute('SELECT 1 FROM public_review_holds WHERE case_id=?',(q['id'],)).fetchone():
                    return jsonify(error='Restore access or remove the portfolio before resolving this hold.'),409
                c.execute('UPDATE moderation_cases SET resolved=1 WHERE id=?',(q['id'],))
            elif action in ('hold_public','restore_public','restore_protected'):
                if 'remove' not in perms or q.get('confirm') is not True:abort(403)
                creator=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
                if actor!='owner' and (not creator or staff_access(c,creator[0])):abort(403)
                review_tables(c)
                if action=='hold_public':
                    c.execute('INSERT OR IGNORE INTO public_review_holds VALUES (?,?,?)',(pid,q['id'],now))
                else:
                    if action=='restore_protected':
                        if actor!='owner' and not website_manager(c,actor):abort(403)
                        reason=q.get('reason')
                        if not isinstance(reason,str) or not 1<=len(reason.strip())<=1000:abort(400)
                        report_protection_tables(c)
                        c.execute('INSERT OR REPLACE INTO portfolio_protection VALUES (?,?,?,?)',(pid,actor,reason.strip(),now))
                        c.execute('UPDATE moderation_cases SET resolved=1 WHERE id=?',(q['id'],))
                    if not c.execute('DELETE FROM public_review_holds WHERE pid=? AND case_id=?',(pid,q['id'])).rowcount:abort(409)
                    release_safety_hold(c,q['id'])
                SYNC_CACHE.clear()
            else:
                if 'remove' not in perms or q.get('confirm') is not True: abort(403)
                creator=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
                if actor!='owner' and (not creator or staff_access(c,creator[0])):abort(403)
                for key in ('draft','public'):
                    r=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
                    if not r: continue
                    d=json.loads(r[0]);old=deepcopy(d);removed=[p for p in d.get('portfolios',[]) if p['id']==pid];d['portfolios']=[p for p in d.get('portfolios',[]) if p['id']!=pid]
                    if key=='draft' and removed:
                        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('quarantine_'+pid,json.dumps(removed[0])));record_projects(c,old,d,actor,name)
                    c.execute('UPDATE state SET value=? WHERE name=?',(json.dumps(d),key))
                review_tables(c)
                for case_id, in c.execute('SELECT case_id FROM public_review_holds WHERE pid=?',(pid,)).fetchall():
                    release_safety_hold(c,case_id)
                c.execute('DELETE FROM public_review_holds WHERE pid=?',(pid,))
                c.execute('UPDATE moderation_cases SET resolved=1 WHERE id=?',(q['id'],));SYNC_CACHE.clear()
        else: abort(400)
        access_event(c,actor,'case '+str(q['id'])+' '+action);return jsonify(ok=True)

@app.route('/api/project-history',methods=['GET','POST'])
def project_history():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,name,_=actor_info(c)
        if not actor: abort(403)
        q=request.args if request.method=='GET' else request.get_json(silent=True) or {};pid=q.get('portfolio');jid=q.get('project')
        row=c.execute('SELECT value FROM state WHERE name=?',('draft',)).fetchone();d=json.loads(row[0]) if row else {'portfolios':[]}
        p=next((p for p in d['portfolios'] if p['id']==pid),None);j=next((j for j in p.get('projects',[]) if j['id']==jid),None) if p else None
        if not j: abort(404)
        r=access_identity(c) if actor!='owner' else None
        if actor!='owner' and (not r or pid not in portfolio_roles(c,r) or (portfolio_roles(c,r).get(pid) in ('Outside Collaborator','Mentor') and not project_allowed(c,r,pid,jid))): abort(403)
        if request.method=='GET':
            before=request.args.get('before',type=int) or 9223372036854775807
            events=[]
            for eid,at,author,display,b,n in c.execute('SELECT id,at,actor,display,before_json,after_json FROM project_events WHERE portfolio=? AND project=? AND id<? ORDER BY id DESC LIMIT 26',(pid,jid,before)):
                b,n=json.loads(b),json.loads(n);keys=sorted(set(b or {})|set(n or {}));changes=[{'field':k,'before':(b or {}).get(k),'after':(n or {}).get(k)} for k in keys if (b or {}).get(k)!=(n or {}).get(k) or (k in (b or {}))!=(k in (n or {}))]
                events.append(dict(id=eid,at=at,display=display,changes=changes,revertible=actor=='owner' and n==j and isinstance(b,dict)))
            return jsonify(events=events[:25],more=len(events)>25,revision=project_revision(j),held=held(c,pid,jid),owner=actor=='owner')
        if actor!='owner' or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        action=q.get('action')
        if action=='hold': c.execute('INSERT OR REPLACE INTO project_holds VALUES (?,?,?)',(pid,jid,str(q.get('reason',''))[:1000]))
        elif action=='release': c.execute('DELETE FROM project_holds WHERE portfolio=? AND project=?',(pid,jid))
        elif action in ('revert','restore'):
            if p.get('kind')=='group' and (error := project_locks.ProjectLocks(c,actor,True).error(project_locks.scope(pid,jid))):
                return jsonify(error=error),423
            e=c.execute('SELECT before_json,after_json FROM project_events WHERE id=? AND portfolio=? AND project=?',(q.get('id'),pid,jid)).fetchone()
            if not e or (action=='revert' and json.loads(e[1])!=j) or (action=='restore' and q.get('revision')!=project_revision(j)) or not isinstance(json.loads(e[0] if action=='revert' else e[1]),dict): return jsonify(error='Later edits exist or revision cannot be reverted'),409
            old=deepcopy(d);p['projects'][p['projects'].index(j)]=json.loads(e[0] if action=='revert' else e[1]);record_projects(c,old,d,actor,name);c.execute('UPDATE state SET value=? WHERE name=?',(json.dumps(d),'draft'));SYNC_CACHE.clear()
        else: abort(400)
        access_event(c,actor,'project '+jid+' '+action);return jsonify(ok=True)

def active_account_capacity(c,now):
    row=c.execute("SELECT value FROM state WHERE name='max_active_accounts'").fetchone()
    maximum=json.loads(row[0]) if row else None
    active=c.execute("""SELECT COUNT(*) FROM access_keys k
        WHERE k.status='active' AND (k.expires IS NULL OR k.expires>?)
          AND (k.used>0 OR EXISTS (SELECT 1 FROM account_credentials a WHERE a.kid=k.id))""",(now,)).fetchone()[0]
    return active,maximum


def account_slot_available(c,now):
    active,maximum=active_account_capacity(c,now)
    return maximum is None or active<maximum


def account_reactivation_blocked(c,kid,now):
    needs_slot=c.execute("""SELECT 1 FROM access_keys k
        WHERE k.id=? AND k.status!='active' AND (k.expires IS NULL OR k.expires>?)
          AND (k.used>0 OR EXISTS (SELECT 1 FROM account_credentials a WHERE a.kid=k.id))""",(kid,now)).fetchone()
    return bool(needs_slot) and not account_slot_available(c,now)

def deletion_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS planned_deletions (kid TEXT PRIMARY KEY,label TEXT,due REAL)')
    c.execute('CREATE TABLE IF NOT EXISTS creator_deletion_requests (kid TEXT PRIMARY KEY,due REAL NOT NULL,credential TEXT NOT NULL,transfers TEXT NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS creator_deletion_due ON creator_deletion_requests(due)')

def deletion_days(c):
    row=c.execute("SELECT value FROM state WHERE name='deletion_days'").fetchone()
    return json.loads(row[0]) if row else 30

def lifecycle_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS ownership_requests (id TEXT PRIMARY KEY,pid TEXT,sender TEXT,target TEXT,expires REAL,status TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS lifecycle_notices (kid TEXT,pid TEXT,title TEXT,due REAL,PRIMARY KEY(kid,pid))')
    c.execute('CREATE TABLE IF NOT EXISTS ban_appeals (kid TEXT PRIMARY KEY,body TEXT,status TEXT,due REAL)')

@app.route('/api/lifecycle',methods=['GET','POST'])
def lifecycle():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);workspace_tables(c);deletion_tables(c);lifecycle_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        now=time.time();d=get('draft') or {};ps={p['id']:p for p in d.get('portfolios',[])};owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
        if request.method=='GET':
            return jsonify(owned=[dict(id=i,title=p.get('banner',{}).get('title','Portfolio')) for i,p in ps.items() if owners.get(i,'owner')==actor],requests=[dict(id=i,title=ps[pid].get('banner',{}).get('title','Portfolio'),incoming=t==actor) for i,pid,f,t in c.execute("SELECT id,pid,sender,target FROM ownership_requests WHERE status='pending' AND expires>? AND (sender=? OR target=?)",(now,actor,actor)) if pid in ps],notices=[dict(title=t,due=due) for t,due in c.execute('SELECT title,due FROM lifecycle_notices WHERE kid=? ORDER BY due',(actor,))],appeals=[dict(kid=k,body=b,status=st) for k,b,st in c.execute('SELECT kid,body,status FROM ban_appeals')] if actor=='owner' else [])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True)
        if not isinstance(q,dict):abort(400)
        action=q.get('action')
        if action=='send':
            pid=q.get('portfolio');target=q.get('target')
            if not isinstance(pid,str) or not isinstance(target,str) or pid not in ps or owners.get(pid,'owner')!=actor or target==actor or not profile_name(c,target):abort(403)
            if actor!='owner' and target!='owner' and not c.execute('SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role=?',(pid,target,'Admin')).fetchone():abort(403)
            if c.execute("SELECT 1 FROM ownership_requests WHERE pid=? AND status='pending' AND expires>?",(pid,now)).fetchone():abort(409)
            c.execute('INSERT INTO ownership_requests VALUES (?,?,?,?,?,?)',(secrets.token_urlsafe(24),pid,actor,target,now+604800,'pending'))
        elif action in ('accept','decline','cancel'):
            row=c.execute("SELECT pid,sender,target FROM ownership_requests WHERE id=? AND status='pending' AND expires>?",(q.get('id'),now)).fetchone()
            if not row:abort(404)
            pid,f,t=row
            if actor!=(f if action=='cancel' else t):abort(403)
            if action=='accept':
                if pid not in ps or owners.get(pid,'owner')!=f or not profile_name(c,f):abort(409)
                if actor!='owner' and not website_manager(c,actor) and at_creation_limit(c,actor,ps[pid],d):abort(409)
                before=storage_capacity.summary(c)
                if ps[pid].get('kind')=='group':
                    conflict=ftc_challenges.team_error(c,actor,ps[pid],d)
                    if conflict:return conflict
                    first_roles.transfer(c,pid)
                c.execute('INSERT OR REPLACE INTO portfolio_owners VALUES (?,?)',(pid,actor))
                storage_capacity.check(c,before)
                if f!='owner':c.execute('INSERT OR REPLACE INTO portfolio_members VALUES (?,?,?,?)',(pid,f,'Removed','[]'))
                c.execute('DELETE FROM lifecycle_notices WHERE pid=?',(pid,));SYNC_CACHE.clear()
            c.execute('UPDATE ownership_requests SET status=? WHERE id=?',(action,q.get('id')))
        elif action in ('approve','reject') and actor=='owner':
            kid=q.get('kid')
            if not c.execute("SELECT 1 FROM ban_appeals WHERE kid=? AND status='pending'",(kid,)).fetchone() or account_status(c,kid)!='Banned':abort(409)
            chat_language.tables(c)
            chat_ban=bool(c.execute('SELECT 1 FROM chat_language_state WHERE kid=? AND violations>=?',(kid,chat_language.BAN_THRESHOLD)).fetchone())
            if action=='approve':
                if account_reactivation_blocked(c,kid,now):
                    return jsonify(error='No enabled account slots are available. Free a slot or raise the account cap.'),409
                review_tables(c);c.execute('DELETE FROM publication_strikes WHERE kid=?',(kid,));c.execute("UPDATE access_keys SET status='active' WHERE id=?",(kid,));c.execute('DELETE FROM moderation_holds WHERE kid=?',(kid,));due=0
                if chat_ban:c.execute('DELETE FROM chat_language_state WHERE kid=?',(kid,))
            elif chat_ban:
                action,due='upheld',0
            else:
                from zoneinfo import ZoneInfo
                local=datetime.now(ZoneInfo('Europe/Amsterdam'));due=(local+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
            c.execute('UPDATE ban_appeals SET status=?,due=? WHERE kid=?',(action,due,kid))
        else:abort(403)
        access_event(c,actor,'lifecycle '+action);return jsonify(ok=True)

@app.route('/ban-appeal',methods=['GET','POST'])
def ban_appeal():
    msg=''
    if request.method=='POST':
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        with closing(db()) as c,c:
            access_tables(c);lifecycle_tables(c);c.execute('BEGIN IMMEDIATE')
            now=time.time();row=c.execute("SELECT value FROM state WHERE name='appeal_attempts'").fetchone();attempts=[x for x in (json.loads(row[0]) if row else []) if now-x<300]
            if len(attempts)>=10:abort(429)
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('appeal_attempts',json.dumps(attempts+[now])))
            u=request.form.get('username','').lower();pw=request.form.get('password','');body=request.form.get('body','').strip()
            row=c.execute('SELECT kid,password_hash FROM account_credentials WHERE username=?',(u,)).fetchone() if len(u)<=40 else None
            if row and len(pw)<=128 and check_password_hash(row[1],pw) and 1<=len(body)<=2000:
                kid=row[0]
                if account_status(c,kid)=='Banned':
                    c.execute("""INSERT INTO ban_appeals VALUES (?,?,'pending',0)
                        ON CONFLICT(kid) DO UPDATE SET body=excluded.body,status='pending',due=0
                        WHERE ban_appeals.status='approve'""",(kid,body))
                elif account_status(c,kid) in ('Frozen','Suspended for chat language'):
                    support_tables(c)
                    if not c.execute("SELECT 1 FROM support_requests WHERE actor=? AND status='open' AND subject='Account safety hold appeal'",(kid,)).fetchone():
                        c.execute('INSERT INTO support_requests VALUES (?,?,?,?,?,?,?,?,0)',
                                  (secrets.token_urlsafe(18),kid,'Account safety hold appeal',body,now,now,'open',1))
            msg='If eligible, your appeal has been recorded. Contact administration for the decision.'
    return render_template('accounts/ban_appeal.html',msg=msg,token=csrf())

def schedule_account_deletion(c,kid,reason='administrative'):
    if incident_restricted(c,kid):abort(409)
    deletion_tables(c)
    data_export.forget(c,kid)
    recycle_tables(c)
    for pid, in c.execute('SELECT pid FROM portfolio_recycle WHERE kid=? OR original_owner=?',(kid,kid)).fetchall():
        purge_recycled(c,pid)
    c.execute('DELETE FROM creator_deletion_requests WHERE kid=?',(kid,))
    c.execute('DELETE FROM state WHERE name=?',('github_sso:'+kid,))
    c.execute('DELETE FROM state WHERE name=?',('compromise_recovery:'+kid,))
    guardian_portal.forget(c,kid)
    deletion_tables(c);platform_tables(c)
    row=c.execute('SELECT COALESCE(display,label) FROM access_keys WHERE id=?',(kid,)).fetchone()
    if not row: abort(404)
    erasure_register.record(c,kid,'creator')
    deletion_notices.enqueue_creator(c,kid,reason,access_event)
    c.execute('INSERT OR IGNORE INTO planned_deletions VALUES (?,?,?)',(kid,row[0],time.time()+86400*30))
    c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
    c.execute('DELETE FROM managers WHERE kid=?',(kid,))
    c.execute('DELETE FROM account_credentials WHERE kid=?',(kid,))
    professions.tables(c)
    c.execute('DELETE FROM profession_consent WHERE kid=?',(kid,))
    c.execute('DELETE FROM professional_profiles WHERE kid=?',(kid,))
    remove_connection(c,kid)
    storage_plan_tables(c)
    c.execute('DELETE FROM state WHERE name=?',('team-reservations:'+kid,))
    c.execute("DELETE FROM storage_plan_assignments WHERE kind='personal' AND target=?",(kid,))
    job_tables(c)
    c.execute('DELETE FROM job_applications WHERE applicant=?',(kid,))
    c.execute('DELETE FROM job_applications WHERE portfolio IN (SELECT pid FROM portfolio_owners WHERE kid=?)',(kid,))
    c.execute('DELETE FROM access_keys WHERE id=?',(kid,))
    chat_language.tables(c)
    c.execute('DELETE FROM chat_language_state WHERE kid=?',(kid,))
    c.execute('DELETE FROM state WHERE name=?',('chat_send_throttle:'+kid,))
    public_language.tables(c)
    for relation in ('language_attempts','language_requests'):
        c.execute(f'DELETE FROM {relation} WHERE actor=?',(kid,))
    c.execute('DELETE FROM portfolio_members WHERE kid=?',(kid,))
    project_locks.forget(c,actor=kid)
    ids={pid for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,))}
    def snap(k):
        row=c.execute('SELECT value FROM state WHERE name=?',(k,)).fetchone();return json.loads(row[0]) if row else {'portfolios':[]}
    d=snap('draft');public=snap('public');teams=ids & team_ids(d);personal=ids-teams
    for state,removed in ((d,personal),(public,ids)):
        state['portfolios']=[p for p in state.get('portfolios',[]) if p['id'] not in removed]
        for p in state['portfolios']:p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i not in removed]
    for pid in personal:
        c.execute('DELETE FROM project_events WHERE portfolio=?',(pid,));c.execute('DELETE FROM portfolio_owners WHERE pid=?',(pid,));c.execute('DELETE FROM portfolio_members WHERE pid=?',(pid,))
    lifecycle_tables(c)
    for pid in teams:
        title=next((p.get('banner',{}).get('title','Team') for p in d['portfolios'] if p['id']==pid),'Team')
        for k,raw in c.execute('SELECT id,portfolios FROM access_keys').fetchall():
            if pid in json.loads(raw) or c.execute("SELECT 1 FROM portfolio_members WHERE pid=? AND kid=? AND role!='Removed'",(pid,k)).fetchone():c.execute('INSERT OR REPLACE INTO lifecycle_notices VALUES (?,?,?,?)',(k,pid,title,time.time()+2592000))
    c.execute("UPDATE ownership_requests SET status='cancel' WHERE sender=? OR target=?",(kid,kid))
    visibility_tables(c)
    for pid in teams:c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,'private',secrets.token_urlsafe(32)))
    for k,v in [('draft',d),('public',public)]:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))
    profile_tables(c);c.execute('DELETE FROM personal_profiles WHERE kid=?',(kid,))
    for table in ('external_identities','discord_link_profiles','linkedin_link_pictures','github_links','google_creator_signin'):
        if c.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?',('table',table)).fetchone():
            c.execute(f'DELETE FROM {table} WHERE kid=?',(kid,))
    workspace_tables(c);c.execute('DELETE FROM streaming_workspaces WHERE kid=?',(kid,))
    c.execute('CREATE TABLE IF NOT EXISTS deleted_storage_queue (name TEXT PRIMARY KEY)')
    c.execute("INSERT OR IGNORE INTO deleted_storage_queue SELECT name FROM account_media WHERE kid=? AND team=''",(kid,))
    SYNC_CACHE.clear()

def finish_deletions(c):
    incident_tables(c)
    deletion_tables(c)
    for kid, fingerprint, transfers in c.execute('SELECT kid,credential,transfers FROM creator_deletion_requests WHERE due<=? ORDER BY due LIMIT 20',(time.time(),)).fetchall():
        credential=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
        if not credential or incident_restricted(c,kid) or deletion_credential(credential[0])!=fingerprint:
            c.execute('DELETE FROM creator_deletion_requests WHERE kid=?',(kid,))
            continue
        erase_creator_account(c,kid,json.loads(transfers))
    for kid, in c.execute("SELECT kid FROM auth_incidents WHERE restriction='corrupted' AND due<=? AND kid!='owner'",(time.time(),)).fetchall():
        c.execute("UPDATE auth_incidents SET restriction='none',due=NULL WHERE kid=?",(kid,))
        if c.execute("SELECT 1 FROM access_keys WHERE id=?",(kid,)).fetchone():schedule_account_deletion(c,kid,'recovery')
        access_event(c,kid,"Confirmed corruption recovery period expired")
    lifecycle_tables(c)
    for kid, in c.execute("SELECT kid FROM ban_appeals WHERE status='reject' AND due<=?",(time.time(),)).fetchall():
        if c.execute("SELECT 1 FROM access_keys WHERE id=? AND status='banned'",(kid,)).fetchone():schedule_account_deletion(c,kid,'appeal')
        c.execute("UPDATE ban_appeals SET status='completed' WHERE kid=?",(kid,))
    due=[k for k, in c.execute('SELECT kid FROM planned_deletions WHERE due<=?',(time.time(),))]
    purge_planned_accounts(c,due)

def purge_planned_accounts(c,due):
    if not due:return
    def snapshot(k):
        row=c.execute('SELECT value FROM state WHERE name=?',(k,)).fetchone();return json.loads(row[0]) if row else {'portfolios':[]}
    d=snapshot('draft');public=snapshot('public')
    tables={n for n, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for kid in due:
        # Legacy scheduled deletions still have their account email until final cleanup.
        if 'account_email' in tables and c.execute('SELECT 1 FROM account_email WHERE kid=?',(kid,)).fetchone():
            deletion_notices.enqueue_creator(c,kid,'administrative',access_event)
        ids={pid for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,))}
        project_locks.forget(c,(project_locks.scope(p['id'],j['id']) for p in d.get('portfolios',[])
                                if p['id'] in ids for j in p.get('projects',[])),actor=kid)
        for state in (d,public):
            state['portfolios']=[p for p in state.get('portfolios',[]) if p['id'] not in ids]
            for p in state['portfolios']:p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i not in ids]
        for pid in ids:
            c.execute('DELETE FROM state WHERE name=?',('team_member_limit:'+pid,))
            for table,col in [('portfolio_members','pid'),('portfolio_owners','pid'),('project_events','portfolio'),('project_holds','portfolio'),('team_presentation','pid'),('sensitive_portfolios','pid'),('language_reviews','pid'),('ftc_captains','pid'),('ftc_awards','pid'),('team_chat','pid'),('team_announcements','pid'),('team_reads','pid')]:
                if table in tables:c.execute(f'DELETE FROM {table} WHERE {col}=?',(pid,))
        for table in ('personal_profiles','team_presentation','team_chat','team_announcements','team_reads','account_quotas','favourites','trusted_creators','profile_report_protection'):
            if table in tables:c.execute(f'DELETE FROM {table} WHERE kid=?',(kid,))
        for table,where in [('friends','a=? OR b=?'),('social_blocks','kid=? OR target=?'),('direct_messages','sender=? OR recipient=?')]:
            if table in tables:c.execute('DELETE FROM '+table+' WHERE '+where,(kid,kid))
        if 'website_reviews' in tables:c.execute('DELETE FROM website_reviews WHERE kid=?',(kid,))
        delete_age_data(c,kid)
        if 'sale_listings' in tables:delete_sales_data(c,kid)
        if 'content_preferences' in tables:c.execute('DELETE FROM content_preferences WHERE kid=?',(kid,))
        if 'sponsors' in tables:c.execute("UPDATE sponsors SET account='' WHERE account=?",(kid,))
        c.execute('DELETE FROM planned_deletions WHERE kid=?',(kid,))
    for k,v in [('draft',d),('public',public)]:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))

def apply_account_erasures(c,records):
    access_tables(c);deletion_tables(c);readers.tables(c);deletion_notices.tables(c)
    chat_language.tables(c)
    for kid,(kind,at) in records.items():
        if kind=='creator':
            c.execute('DELETE FROM chat_language_state WHERE kid=?',(kid,))
            c.execute('DELETE FROM state WHERE name=?',('chat_send_throttle:'+kid,))
            project_locks.forget(c,actor=kid)
            website_reviews.tables(c)
            c.execute('DELETE FROM website_reviews WHERE kid=?',(kid,))
            c.execute('DELETE FROM state WHERE name=?',('github_sso:'+kid,))
            c.execute('DELETE FROM access_audit WHERE event LIKE ? AND (kid=? OR instr(event,?)=1)',('Manager action %',kid,'Manager action '+kid+' '))
            if c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone():
                erase_creator_account(c,kid)
            elif c.execute('SELECT 1 FROM planned_deletions WHERE kid=?',(kid,)).fetchone():
                purge_planned_accounts(c,[kid])
        else:
            row=c.execute('SELECT email FROM reader_accounts WHERE id=?',(kid,)).fetchone()
            if row:
                browsing_profiles.delete_reader(c,kid,row[0])
        c.execute('DELETE FROM deletion_email_queue WHERE account=?',(kid,))
        c.execute('DELETE FROM state WHERE name=?',('account_deletion_code:'+kid,))
        c.execute('DELETE FROM state WHERE name=?',('compromise_recovery:'+kid,))
        guardian_portal.forget(c,kid)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(erasure_register.PREFIX+kid,json.dumps([kind,at])))


def deletion_credential(password_hash):
    return hashlib.sha256(password_hash.encode()).hexdigest()


def deletion_team_options(c,kid):
    record=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
    draft=json.loads(record[0]) if record else {}
    names={entry['id']:entry.get('banner',{}).get('title') or 'Team' for entry in draft.get('portfolios',[])
           if entry.get('kind')=='group'}
    owned=[pid for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=? ORDER BY pid',(kid,)) if pid in names]
    if not owned:
        return []
    profiles=c.execute("""SELECT id,COALESCE(display,label),portfolios FROM access_keys
        WHERE id!=? AND status='active' AND (expires IS NULL OR expires>?)
        AND NOT EXISTS (SELECT 1 FROM creator_deletion_requests d WHERE d.kid=access_keys.id)
        ORDER BY id""",(kid,time.time())).fetchall()
    result=[]
    for pid in owned:
        roles=dict(c.execute('SELECT kid,role FROM portfolio_members WHERE pid=?',(pid,)))
        members=[]
        for member,label,legacy in profiles:
            role=roles.get(member)
            if role is None and pid in json.loads(legacy):
                role='Collaborator'
            if role and role not in ('Removed','Mentor') and account_status(c,member)=='Active':
                members.append({'id':member,'name':label or 'Team member','role':role})
        members.sort(key=lambda member:member['role']!='Admin')
        result.append({'id':pid,'name':names[pid],'members':members})
    return result


def erase_creator_account(c,kid,transfers=None,reason='requested'):
    moderation_chat_tables(c)
    c.execute("DELETE FROM staff_chat_reads WHERE kid=?",(kid,))
    c.execute("DELETE FROM staff_chat WHERE kid=? AND pid LIKE 'review:%'",(kid,))
    passkeys.forget(c,'user:'+kid)
    c.execute('DELETE FROM state WHERE name=?',('security-intro:'+kid,))
    c.execute("DELETE FROM state WHERE name IN (?,?)",("github_sso:"+kid,dormancy.PREFIX+kid))
    c.execute("DELETE FROM access_audit WHERE kid=? OR instr(event,?)=1",(kid,'Manager action '+kid+' '))
    access_sessions=[row[0] for row in c.execute('SELECT sid FROM access_sessions WHERE kid=?',(kid,))]
    deletion_tables(c)
    visibility_tables(c)
    ftc_pilot.forget(c,kid=kid)
    transfers=transfers or {}
    for team in deletion_team_options(c,kid):
        pid=team['id']
        candidates=[member['id'] for member in team['members']]
        selected=transfers.get(pid)
        successor=selected if selected in candidates else (candidates[0] if candidates else None)
        first_roles.transfer(c,pid)
        c.execute('UPDATE portfolio_owners SET kid=? WHERE pid=?',(successor or 'owner',pid))
        if not successor:
            c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,'private',secrets.token_urlsafe(32)))

    workspace_tables(c)
    c.execute("UPDATE account_media SET kid='owner' WHERE kid=? AND team!=''",(kid,))
    schedule_account_deletion(c,kid,reason)
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='creator_application_contacts'").fetchone():
        refs=[ref for ref, in c.execute('SELECT id FROM creator_application_contacts WHERE invitation=?',(kid,))]
        for ref in refs:
            c.execute('DELETE FROM support_requests WHERE id=?',(ref,))
        c.execute('DELETE FROM creator_application_contacts WHERE invitation=?',(kid,))

    purge_planned_accounts(c,[kid])
    tables={row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('mfa_accounts','mfa_attempts','mfa_events','auth_failure_state','auth_incidents','trusted_creators','profile_report_protection',
                  'login_devices','account_overrides','account_presets','display_changes','verified_students','creator_qualification',
                  'sidebar_preferences','social_safety','contact_codes','professional_profiles','profession_history',
                  'platform_policy_acceptance','portfolio_recycle','lifecycle_notices','login_conflicts'):
        if table in tables:
            c.execute(f'DELETE FROM {table} WHERE kid=?',(kid,))
    for sid in access_sessions:
        c.execute('DELETE FROM state WHERE name IN (?,?)',('idle_confirmed:'+sid,'idle_confirmed_at:'+sid))
        for table in ('session_activity','mfa_pending'):
            if table in tables:
                c.execute(f'DELETE FROM {table} WHERE sid=?',(sid,))
    if 'browser_signin_hints' in tables:
        c.execute('DELETE FROM browser_signin_hints WHERE account=?',(kid,))
    if 'support_requests' in tables:
        c.execute("DELETE FROM support_requests WHERE actor=? AND status='closed'",(kid,))
    if 'account_reports' in tables:
        c.execute('DELETE FROM account_reports WHERE reporter=? OR target=?',(kid,kid))


@app.route('/account-deletion',methods=['GET','POST'])
def account_deletion():
    from datetime import datetime, timezone
    from portfolio_hub.features.membership import tables as membership_tables
    def utc_timestamp(value):
        return datetime.fromtimestamp(value,timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    def page(status=200,**details):
        return render_template('accounts/delete_account.html',title='Issue an account deletion',
                               token=csrf(),**details),status,{'Cache-Control':'no-store'}

    if request.method=='POST':
        request.max_content_length=8192
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)
    sid=session.get('access_sid','')
    if not sid:
        abort(403)
    now=time.time()
    with closing(db()) as c,c:
        membership_tables(c)
        deletion_tables(c)
        if request.method=='POST':
            c.execute('BEGIN IMMEDIATE')
        kid,identity=profile_actor(c)
        if not identity:
            abort(403)
        email=c.execute('SELECT address FROM account_email WHERE kid=?',(kid,)).fetchone()
        address=email[0] if email else None
        challenge_key='account_deletion_code:'+kid
        stored=c.execute('SELECT value FROM state WHERE name=?',(challenge_key,)).fetchone()
        challenge=json.loads(stored[0]) if stored else None
        credentials=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
        credential=deletion_credential(credentials[0]) if credentials else ''
        code_pending=bool(challenge and len(challenge)==4 and challenge[3]==credential
                          and now-challenge[1]<900 and challenge[2]<5)
        pending=c.execute('SELECT due FROM creator_deletion_requests WHERE kid=?',(kid,)).fetchone()
        action=request.form.get('action')
        if pending:
            if request.method=='POST' and action=='cancel' and credentials:
                password=request.form.get('password','')
                if not 1<=len(password)<=128 or not check_password_hash(credentials[0],password):
                    return page(403,scheduled=utc_timestamp(pending[0]),error='Enter your current password.')
                c.execute('DELETE FROM creator_deletion_requests WHERE kid=?',(kid,))
                return redirect('/account-deletion',303)
            return page(scheduled=utc_timestamp(pending[0]))
        teams=[team for team in deletion_team_options(c,kid) if team['members']]
        if request.method=='GET' or not address or not credentials:
            return page(verified_email=bool(address),has_password=bool(credentials),code_pending=code_pending,teams=teams)
        if action=='send':
            if challenge and now-challenge[1]<900:
                return page(429,verified_email=True,has_password=True,code_pending=code_pending,teams=teams,error='Wait 15 minutes after the last code before requesting another.')
            password=request.form.get('password','')
            if not 1<=len(password)<=128 or not check_password_hash(credentials[0],password):
                return page(403,verified_email=True,has_password=True,error='Enter your current password.')
            code=f'{secrets.randbelow(100_000_000):08d}'
            digest=owner_guard.digest('self-deletion',f'{kid}:{sid}:{address}:{code}')
            challenge_value=json.dumps([digest,now,0,credential])
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(challenge_key,challenge_value))
        elif action=='confirm':
            code=request.form.get('code','')
            if not code_pending or request.form.get('understand')!='1':
                return page(400,verified_email=True,has_password=True,code_pending=code_pending,teams=teams,error='Confirm deletion using a valid email code.')
            digest=owner_guard.digest('self-deletion',f'{kid}:{sid}:{address}:{code}' if re.fullmatch(r'[0-9]{8}',code) else '')
            if not secrets.compare_digest(challenge[0],digest):
                challenge[2]+=1
                c.execute('UPDATE state SET value=? WHERE name=?',(json.dumps(challenge),challenge_key))
                return page(400,verified_email=True,has_password=True,code_pending=challenge[2]<5,teams=teams,error='The code is incorrect or was requested in another session.')
            transfers={}
            for team in teams:
                target=request.form.get('transfer_'+team['id'],'')
                if target and target not in {member['id'] for member in team['members']}:
                    return page(400,verified_email=True,has_password=True,code_pending=True,teams=teams,
                                error='Choose a current team member or automatic transfer for each team.')
                transfers[team['id']]=target
            data_export.forget(c,kid)
            c.execute('INSERT INTO creator_deletion_requests VALUES (?,?,?,?)',
                      (kid,now+86400,credential,json.dumps(transfers)))
            c.execute('DELETE FROM state WHERE name=?',(challenge_key,))
            access_event(c,kid,'Confirmed deletion scheduled with a 24-hour recovery window')
        else:
            abort(400)

    if action=='send':
        try:
            mail_send(address,'Confirm your Nexovia Hub account deletion',
                      f'Your confirmation code is {code}. It expires in 15 minutes. Enter it only in the same signed-in browser that requested it. Your account is scheduled for deletion only after you confirm. You then have 24 hours to cancel. If you did not ask for deletion, ignore this email and review your account security.')
        except Exception:
            with closing(db()) as c,c:
                c.execute('DELETE FROM state WHERE name=? AND value=?',(challenge_key,challenge_value))
            return page(503,verified_email=True,has_password=True,error='We could not send the code. Your account is still active.')
        return page(verified_email=True,has_password=True,code_pending=True,sent=True,teams=teams)

    return redirect('/account-deletion',303)


@app.route('/api/planned-deletions',methods=['GET','POST'])
def planned_deletions():
    if not is_owner():abort(403)
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);deletion_tables(c)
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            c.execute('BEGIN IMMEDIATE');q=request.get_json(silent=True) or {};action=q.get('action')
            if action=='force':
                if q.get('confirm')!='DELETE' or not c.execute('SELECT 1 FROM planned_deletions WHERE kid=?',(q.get('kid'),)).fetchone():abort(400)
                c.execute('UPDATE planned_deletions SET due=0 WHERE kid=?',(q.get('kid'),));finish_deletions(c)
            elif action=='settings':
                days=q.get('days')
                if type(days) is not int or not 1<=days<=365:abort(400)
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('deletion_days',json.dumps(days)))
            elif action=='extend':
                days=q.get('days')
                if type(days) is not int or not 1<=days<=365:abort(400)
                c.execute('UPDATE planned_deletions SET due=? WHERE kid=?',(time.time()+days*86400,q.get('kid')))
            elif action=='transfer':
                pid=q.get('portfolio');kid=q.get('kid');target=q.get('target')
                if not c.execute('SELECT 1 FROM planned_deletions WHERE kid=?',(kid,)).fetchone() or not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,kid)).fetchone():abort(404)
                if pid not in team_ids(get('draft')):abort(400)
                if target!='owner' and not c.execute("SELECT 1 FROM access_keys WHERE id=? AND status='active'",(target,)).fetchone():abort(400)
                first_roles.transfer(c,pid)
                c.execute('UPDATE portfolio_owners SET kid=? WHERE pid=?',(target,pid))
                lifecycle_tables(c);c.execute('DELETE FROM lifecycle_notices WHERE pid=?',(pid,));access_event(c,kid,'team ownership transferred '+pid)
            else:abort(400)
        d=get('draft') or {};owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
        return jsonify(days=deletion_days(c),accounts=[dict(kid=k,label=l,due=t,portfolios=[dict(id=p['id'],title=p.get('banner',{}).get('title','Portfolio'),team=p.get('kind')=='group') for p in d.get('portfolios',[]) if owners.get(p['id'])==k]) for k,l,t in c.execute('SELECT kid,label,due FROM planned_deletions ORDER BY due')],targets=[dict(id=k,name=n) for k,n in c.execute("SELECT id,COALESCE(display,label) FROM access_keys WHERE status='active'")])

_deletion_check=0
api_limiter=ApiBudget()

@app.before_request
def reject_invalid_json():
    if request.endpoint=='account_data':request.max_content_length=8192
    if request.endpoint in ('confidential_vault','schools.confidential_vault'):
        request.max_content_length=280*1024
        request.max_form_parts=8
    if request.endpoint in ('reader_account','login','two_factor','access_login','create_account','creator_invitation','sso_gate','sso_settings','sso_finish','google_signin_start','google_signin_settings','google_signin_callback','google_signin_finish','management_security','security_overview','compromise_recovery','guardian_signin','guardian_portal','guardian_settings'):
        request.max_content_length=16384
    if request.method not in ('POST','PUT','PATCH','DELETE'): return
    # These server-to-server handlers verify signed payloads independently of browser sessions.
    if request.endpoint in ('stripe_webhook', 'signed_provider_incident'):
        return
    expected_origin = request.host_url.rstrip('/') if LOCAL else public_origin()
    if not trusted_write_source(request.headers, expected_origin):
        security_signals.record('cross_site')
        g.security_denial_counted = True
        result = jsonify(error='This action must be submitted from Nexovia Hub.')
        result.headers['Cache-Control'] = 'no-store'
        return result, 403
    if not request.path.startswith('/api/'):
        # OAuth returns have their own pending, single-use state bound to the session.
        if (request.mimetype=='application/x-www-form-urlencoded' and request.endpoint
                and request.endpoint not in ('github_connection','external_identity_finish','sso_finish','google_signin_finish','two_factor','login')):
            token=session.get('csrf')
            if not isinstance(token,str) or not secrets.compare_digest(request.form.get('csrf','').encode(),token.encode()):
                abort(403,'This form has expired. Reload the page and try again.')
            if any(unsafe_content(k,v) for k,v in request.form.items(multi=True)):
                abort(400,'Use plain text and a valid web link.')
        return
    token=session.get('csrf')
    if not isinstance(token,str) or not secrets.compare_digest(request.headers.get('X-CSRF-Token','').encode('utf-8'),token.encode('utf-8')):
        return jsonify(error='Invalid security token'),403
    if request.is_json:
        if request.content_length is not None and request.content_length>8*1024*1024:
            return jsonify(error='JSON request too large'),413
        try:
            raw=request.stream.read(8*1024*1024+1)
            if len(raw)>8*1024*1024:return jsonify(error='JSON request too large'),413
            # Cache the bounded body for existing Flask JSON handlers.
            request._cached_data=raw
            def reject_constant(value): raise ValueError('Nonfinite JSON')
            def unique_object(pairs):
                out={}
                for key,value in pairs:
                    if '\x00' in key:raise ValueError('Invalid field name')
                    key.encode('utf-8')
                    if key in out: raise ValueError('Duplicate JSON key')
                    if unsafe_content(key,value):raise ValueError('Invalid content')
                    out[key]=value
                return out
            data=json.loads(raw,parse_constant=reject_constant,object_pairs_hook=unique_object)
            if not isinstance(data,dict):raise ValueError('Expected object')
            stack=[(data,0)];count=0
            while stack:
                value,depth=stack.pop();count+=1
                if depth>64 or count>500000:raise ValueError('JSON complexity limit')
                if isinstance(value,str):
                    if '\x00' in value:raise ValueError('Invalid text')
                    value.encode('utf-8')
                if isinstance(value,float) and not math.isfinite(value):raise ValueError('Nonfinite JSON')
                if isinstance(value,dict):stack.extend((v,depth+1) for v in value.values())
                elif isinstance(value,list):stack.extend((v,depth+1) for v in value)
        except (ValueError,RecursionError,UnicodeError):return jsonify(error='Invalid JSON request'),400

@app.before_request
def api_budget():
    rejected=api_limiter.check(SERVER_RATE_LIMITS)
    if rejected is not None:
        security_signals.record('rate_limit')
        return rejected
    if request.method=='POST' and request.endpoint in ('access_login','create_account','creator_invitation','sso_gate','sso_settings','sso_finish','google_signin_start','google_signin_settings','google_signin_finish','compromise_recovery'):
        if not SIGNIN_SLOTS.acquire(blocking=False):
            return jsonify(error='Sign-in is busy. Please try again in a few seconds.',reason='traffic'),429,{'Retry-After':'3'}
        g.holds_signin_slot=True


@app.teardown_request
def release_signin_slot(error):
    if g.pop('holds_signin_slot',False):SIGNIN_SLOTS.release()

@app.before_request
def check_planned_deletions():
    with RESET_LOCK:
        if reset_state()['phase']=='locked':return
        return check_planned_deletions_unlocked()
def check_planned_deletions_unlocked():
    global _deletion_check
    if time.monotonic()-_deletion_check<60:return
    _deletion_check=time.monotonic()
    try:
        with closing(db()) as c,c:
            deletion_tables(c);platform_tables(c);access_tables(c);c.execute('BEGIN IMMEDIATE');finish_deletions(c)
            purge_reviewed_reports(c)
            external_sales.cleanup(c,time.time())
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='message_reports'").fetchone():
                c.execute("UPDATE message_reports SET body='',reason='' WHERE resolved=1 AND (body!='' OR reason!='')")
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='sale_review_reports'").fetchone():
                c.execute("UPDATE sale_review_reports SET body='' WHERE resolution!='' AND body!=''")

    except Exception:app.logger.exception('Planned deletion check failed')

def management_actor(c):
    if is_owner():return 'owner'
    account=access_identity(c)
    if not account or not website_manager(c,account[0]) or account_overrides(c,account[0]).get('staff')!='manager':abort(403)
    kid=account[0]
    mfa_tables(c)
    generation=c.execute('SELECT generation FROM mfa_accounts WHERE kid=?',(kid,)).fetchone()
    if not generation or session.get('mfa_verified')!=[session.get('access_sid'),generation[0]]:abort(403)
    return kid


def guard_delegated(c,kid,body):
    manager=management_actor(c)
    if not 0<=time.time()-session.get('mfa_at',0)<300:abort(403,'Verify two-factor authentication again.')
    action=body.get('action')
    if action not in ('create','settings','suspend','ban','revoke','activate','terminate','rotate','reactivate-key','reset-name','allow-edit','read-only','age','team','save'):abort(403)
    if action!='create' and (not isinstance(kid,str) or kid=='owner' or kid==manager or staff_access(c,kid) or finance_role(c,kid)):abort(403)
    if action=='save' and (body.get('staff') or body.get('permissions')):abort(403)
    g.manager_change=(manager,kid,action)


def record_manager_change(c):
    change=getattr(g,'manager_change',None)
    if change:
        manager,target,action=change
        access_event(c,target,'Manager action '+manager+' '+action)
        g.notify_manager_change=True


def access_event(c,kid,event):
    c.execute('INSERT INTO access_audit VALUES (?,?,?)',(time.time(),kid,event))

def access_identity(c):
    if session.get('reader_session') or session.get('owner'):return None
    sid=session.get('access_sid')
    if not isinstance(sid,str) or not sid or not idle_valid(c,sid): return None
    return c.execute("SELECT k.id,k.display,k.portfolios,k.edit_projects FROM access_sessions s JOIN access_keys k ON k.id=s.kid WHERE length(trim(k.id))>0 AND k.id!='owner' AND s.sid=? AND s.expires>? AND k.status=? AND NOT EXISTS (SELECT 1 FROM moderation_holds h WHERE h.kid=k.id) AND NOT EXISTS (SELECT 1 FROM auth_incidents i WHERE i.kid=k.id AND i.restriction!=?) AND (k.expires IS NULL OR k.expires>?)",(sid,time.time(),'active','none',time.time())).fetchone()

@app.get('/api/access-keys')
def access_list():
    with closing(db()) as c,c:
        access_tables(c);admin=management_actor(c);c.row_factory=sqlite3.Row
        rows=[dict(r) for r in c.execute('SELECT id,label,display,allowance,used,created,last_login,expires,hours,portfolios,status,edit_projects FROM access_keys ORDER BY created DESC')]
        events=[dict(r) for r in c.execute('SELECT at,kid,event FROM access_audit ORDER BY rowid DESC LIMIT 100')]
        activations={kid:(expires,used) for kid,expires,used in c.execute('SELECT kid,expires,consumed FROM activation_keys')}
        credentials={kid for kid, in c.execute('SELECT kid FROM account_credentials')}
        for r in rows:
            deadline,consumed=activations.get(r['id'],(r['created']+86400,None))
            r.update(activation_expires=deadline,activation_used=bool(consumed or r['id'] in credentials),account_created=bool(r['used'] or r['id'] in credentials))
            r['activation_expired']=not r['activation_used'] and deadline<=time.time()
            r['presence']=account_presence(c,r['id']);r['account_status']=account_status(c,r['id']);r['portfolios']=json.loads(r['portfolios']);r['sessions']=sum(idle_valid(c,sid) for sid, in c.execute('SELECT sid FROM access_sessions WHERE kid=? AND expires>?',(r['id'],time.time())).fetchall()) if r['status']=='active' and (r['expires'] is None or r['expires']>time.time()) and not c.execute('SELECT 1 FROM moderation_holds WHERE kid=?',(r['id'],)).fetchone() else 0
        active,maximum=active_account_capacity(c,time.time())
        readers.tables(c)
        public_keys=[dict(id=k,email=e,status='Activated') for k,e in c.execute('SELECT id,email FROM reader_accounts ORDER BY created DESC')]
        public_keys.extend(dict(id=i[:8],email=e,status='Pending') for i,e in c.execute('SELECT id,email FROM reader_invites WHERE expires>? ORDER BY expires DESC LIMIT 50',(time.time(),)))
        capacity=storage_capacity.summary(c) if admin=='owner' else None
        if admin!='owner':
            rows=[row for row in rows if not staff_access(c,row['id']) and not finance_role(c,row['id'])]
            public_keys=[];events=[]
    return jsonify(keys=rows,public_keys=public_keys,public_cap=readers.PUBLIC_ACCOUNT_LIMIT,events=events,
                   active_accounts=active,max_active_accounts=maximum,capacity=capacity)

def join_first_team(c,kid,now):
    team_invite_tables(c)
    platform_tables(c)
    row=c.execute("SELECT id,pid,sender FROM team_invites WHERE target=? AND status='pending' AND expires>? AND role='Member'",(kid,now)).fetchone()
    if not row:abort(409,'This team invitation expired or was cancelled.')
    invitation,pid,sender=row
    if ftc_pilot.enabled() and pid in ftc_pilot.scope(c)[0]:abort(403,'New FTC member accounts are paused for the pilot.')
    team=next((p for p in storage_capacity.state_value(c,'draft',{}).get('portfolios',[]) if p['id']==pid),None)
    if not team or team.get('template') not in first_roles.PROGRAMS:abort(409)
    if sender!='owner':
        issuer=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(sender,)).fetchone()
        if not issuer or account_status(c,sender)!='Active' or account_preset(c,sender)=='readonly' or portfolio_roles(c,issuer).get(pid)!='Admin':abort(403)
    seats=team_capacity.capacity(c,pid,now)
    if seats['members']>=seats['limit']:abort(409,'This team has no open places.')
    c.execute("INSERT INTO portfolio_members VALUES (?,?,'Member','[]')",(pid,kid))
    c.execute("UPDATE team_invites SET status='accepted' WHERE id=?",(invitation,))


@app.post('/api/team-activation-key')
def team_activation_key():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    q=request.get_json(silent=True)
    if not isinstance(q,dict):abort(400)
    pid=q.get('portfolio');label=q.get('label');preset=q.get('preset')
    if not isinstance(pid,str) or not isinstance(label,str) or not 1<=len(label.strip())<=100 or preset not in ('collaborator','readonly'):abort(400)
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);c.execute('BEGIN IMMEDIATE');actor,r=profile_actor(c)
        if not actor or pid not in team_ids(get('draft')) or (actor!='owner' and portfolio_roles(c,r).get(pid)!='Admin'):abort(403)
        if actor!='owner' and account_preset(c,actor)=='readonly':abort(403)
        team_invite_tables(c)
        seats=team_capacity.capacity(c,pid,time.time())
        if seats['members']+seats['pending']>=seats['limit']:return team_capacity_error(seats)
        if ftc_pilot.enabled() and (pid in ftc_pilot.scope(c)[0] or ftc_pilot.participant(c,actor)):
            return jsonify(error='New team accounts are paused. Ask your coach about the pilot.'),403
        if c.execute("SELECT COUNT(*) FROM access_audit WHERE kid=? AND event='team key issued' AND at>?",(actor,time.time()-86400)).fetchone()[0]>=5:abort(429)
        before=storage_capacity.summary(c)
        kid=secrets.token_hex(16);key=secrets.token_urlsafe(32)
        c.execute('INSERT INTO access_keys(id,digest,label,created,hours,portfolios) VALUES (?,?,?,?,?,?)',(kid,hashlib.sha256(key.encode()).hexdigest(),label.strip(),time.time(),8,'[]'))
        c.execute('INSERT INTO activation_keys VALUES (?,?,NULL)',(kid,time.time()+86400))
        team=next(p for p in get('draft')['portfolios'] if p['id']==pid)
        if preset=='collaborator' and team.get('template') in first_roles.PROGRAMS:
            preset=first_roles.MEMBER
            now=time.time()
            c.execute('INSERT INTO team_invites VALUES (?,?,?,?,?,?,?,?,?)',
                      (secrets.token_urlsafe(24),pid,actor,kid,'Member','[]',now,now+86400,'pending'))
        c.execute('INSERT INTO account_presets VALUES (?,?)',(kid,preset))
        storage_capacity.check(c,before)
        access_event(c,actor,'team key issued')
        return jsonify(key=key,id=kid)

@app.post('/api/access-keys')
def access_manage():
    q=request.get_json(silent=True)
    if not isinstance(q,dict):
        return jsonify(error='Invalid account settings'),400
    action=q.get('action'); kid=q.get('id');now=time.time()
    if is_owner() and (action in ('rotate','reactivate-key','activate') or action=='create' and q.get('adult') is True) and not owner_recent():
        return jsonify(error='Verify 2FA again before reactivating an account or reissuing a key.'),403
    with closing(db()) as c,c:
        access_tables(c);c.execute('BEGIN IMMEDIATE')
        admin=management_actor(c)
        if admin!='owner':guard_delegated(c,kid,q)
        if action=='account-capacity':
            n=q.get('max_active_accounts')
            if 'max_active_accounts' not in q or (n is not None and (type(n) is not int or not 0<=n<=100000)):
                return jsonify(error='Enter a maximum of 0–100,000 enabled accounts, or leave it blank.'),400
            c.execute("INSERT OR REPLACE INTO state VALUES ('max_active_accounts',?)",(json.dumps(n),))
            access_event(c,'owner','enabled account capacity changed')
            return jsonify(ok=True)
        if action=='create':
            activation_hours=q.get('activation_hours',24)
            if type(activation_hours) is not int or not 1<=activation_hours<=720:return jsonify(error='Activation must last 1–720 hours.'),400
            label=q.get('label');limit=q.get('allowance');hours=q.get('hours');ids=[];expiry=q.get('expires');preset=q.get('preset','creator')
            if preset not in ACCOUNT_PRESETS:abort(400)
            if preset==VERIFIED_CREATOR and (admin!='owner' or not owner_recent()):
                return jsonify(error='Verify owner 2FA before issuing a Verified Creator invitation.'),403
            allowed={p['id'] for p in (get('draft') or {}).get('portfolios',[])}
            if not isinstance(label,str) or not 1<=len(label.strip())<=100 or (limit is not None and (type(limit) is not int or not 1<=limit<=100000)) or type(hours) is not int or not 1<=hours<=24 or not isinstance(ids,list) or any(not isinstance(x,str) or x not in allowed for x in ids) or (expiry is not None and (type(expiry) not in (int,float) or not now<expiry<now+366*86400)): return jsonify(error='Invalid key settings'),400
            if len(set(ids)&team_ids(get('draft'))) > team_limits(c)['memberships']: return jsonify(error='Team membership limit reached'),409
            before=storage_capacity.summary(c)
            kid,key,activation_expires=issue_invitation(c,label.strip(),now,activation_hours,allowance=limit,expiry=expiry,
                                                       hours=hours,portfolios=ids,preset=preset,edit_projects=q.get('edit_projects') is True)
            storage_capacity.check(c,before)
            if getattr(g,'manager_change',None):g.manager_change=(g.manager_change[0],kid,action)
            if q.get('adult') is True:
                safety_tables(c)
                c.execute('INSERT INTO adult_key_labels VALUES (?)',(kid,))
            access_event(c,kid,'created');record_manager_change(c)
            return jsonify(key=key,id=kid,activation_expires=activation_expires)
        if not isinstance(kid,str) or not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone(): abort(404)
        if action in ('rotate','reactivate-key'):
            window=q.get('activation_hours',24)
            if type(window) is not int or not 1<=window<=720:abort(400)
            row=c.execute('SELECT status,used FROM access_keys WHERE id=?',(kid,)).fetchone()
            if action=='reactivate-key' and row[1]:return jsonify(error='This account already exists. Use credential recovery.'),409
            if row[0]!='active': return jsonify(error='Only active accounts can rotate credentials'),400
            before=storage_capacity.summary(c)
            key=secrets.token_urlsafe(32)
            c.execute('UPDATE access_keys SET digest=? WHERE id=?',(hashlib.sha256(key.encode()).hexdigest(),kid))
            c.execute('INSERT OR REPLACE INTO activation_keys VALUES (?,?,NULL)',(kid,now+window*3600))
            c.execute('DELETE FROM account_credentials WHERE kid=?',(kid,))
            storage_capacity.check(c,before)
            c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,));access_event(c,kid,'credential rotated');record_manager_change(c);return jsonify(key=key,id=kid)
        if action=='settings':
            label=q.get('label');allowance=q.get('allowance');hours=q.get('hours')
            if not isinstance(label,str) or not 1<=len(label.strip())<=100 or (allowance is not None and (type(allowance) is not int or not 1<=allowance<=100000)) or type(hours) is not int or not 1<=hours<=24: return jsonify(error='Invalid account settings'),400
            c.execute('UPDATE access_keys SET label=?,allowance=?,hours=? WHERE id=?',(label.strip(),allowance,hours,kid));access_event(c,kid,'settings changed');record_manager_change(c);return jsonify(ok=True)
        if action=='delete':
            if incident_restricted(c,kid):return jsonify(error='Resolve security restriction first'),409
            schedule_account_deletion(c,kid,deletion_notices.manual_reason(q.get('reason','administrative')))
        elif action in ('suspend','revoke','activate','ban'):
            old=c.execute('SELECT status FROM access_keys WHERE id=?',(kid,)).fetchone()[0]
            if old=='revoked' and action!='activate': return jsonify(error='Reactivate this account first'),400
            if action=='activate' and account_reactivation_blocked(c,kid,now):
                return jsonify(error='No enabled account slots are available. Free a slot or raise the account cap.'),409
            before=storage_capacity.summary(c) if action=='activate' else None
            c.execute('UPDATE access_keys SET status=? WHERE id=?',({'suspend':'suspended','revoke':'revoked','activate':'active','ban':'banned'}[action],kid))
            if before is not None:storage_capacity.check(c,before)
        elif action in ('allow-edit','read-only'): c.execute('UPDATE access_keys SET edit_projects=? WHERE id=?',(int(action=='allow-edit'),kid))
        elif action=='reset-name': c.execute('UPDATE access_keys SET display=NULL WHERE id=?',(kid,))
        elif action!='terminate': return jsonify(error='Unknown action'),400
        c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,));access_event(c,kid,action)
        record_manager_change(c)
    return jsonify(ok=True)

@app.post('/create-account/invite/check')
def creator_invite_check():
    request.max_content_length=2048
    if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
        abort(403)
    key=request.form.get('key','')
    expires=None
    if re.fullmatch(r'[A-Za-z0-9_-]{43}',key):
        with closing(db()) as c,c:
            access_tables(c)
            expires=invitation_by_key(c,key,time.time())
    return jsonify(expires=expires),200,{'Cache-Control':'no-store'}


@app.get('/sign-in/providers')
def creator_providers():
    return themed_login(False,'')


@app.route('/create-account/invite',methods=['GET','POST'],endpoint='creator_invitation')
@app.route('/create-account',methods=['GET','POST'],endpoint='create_account')
@app.route('/access-login',methods=['GET','POST'])
@app.route('/sign-in',methods=['GET','POST'])
def access_login():
    return creator_signin()

def creator_signin(sso=None, *, google_sso=None, replace_session=False):
    activating=google_sso is None and (request.endpoint in ('create_account','creator_invitation') or request.args.get('mode')=='key')
    if request.method=='GET' and google_sso is None and not activating and session.get('access_sid'):
        with closing(db()) as c,c:
            if access_identity(c):
                pid=request.args.get('portfolio','')
                return redirect('/?portfolio='+pid if re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid) else '/collaborator')
    device=request.cookies.get('nx_login_device','')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',device):
        device=secrets.token_urlsafe(32)
        g.login_device=device
    device_digest=owner_guard.digest('sign-in-browser',device)
    error=''
    if request.method=='POST' or google_sso is not None:
        if sso is None and google_sso is None and time.time()-session.get('signin_form_at',time.time())>900:
            session.pop('csrf',None)
            return themed_login(False,'Your sign-in form expired. Enter your details again to continue.'),403
        if sso is None and google_sso is None and not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()): abort(403)
        key=request.form.get('key',''); name=request.form.get('display','').strip();now=time.time()
        if activating and request.form.get('policy_version')!=POLICY_VERSION:return themed_login(False,'Please read and accept the current platform terms before activating your account.')
        try:choices=normalize_preferences(request.form.getlist('focus')) if activating and request.form.get('focus_mode')!='all' else []
        except ValueError as exc:return themed_login(False,str(exc))
        username=request.form.get('username','').strip().lower();new_password=request.form.get('new_password','')
        with closing(db()) as c,c:
            access_tables(c);idle_tables(c);c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS login_devices (kid TEXT PRIMARY KEY, sid TEXT NOT NULL, device TEXT NOT NULL)')
            c.execute('DELETE FROM access_sessions WHERE expires<=?',(now,))
            prune_idle_activity(c,now)
            # Separate invalid credential throttling from authenticated session conflicts.
            failure_key='access_failures_'+hashlib.sha256((request.remote_addr or 'unknown').encode()).hexdigest()
            row=c.execute('SELECT value FROM state WHERE name=?',(failure_key,)).fetchone(); attempts=[x for x in (json.loads(row[0]) if row else []) if now-x<300]
            if len(attempts)>=30: return 'Try again in five minutes',429,{'Retry-After':'300'}
            r=c.execute('SELECT id,display,allowance,used,expires,hours,status FROM access_keys WHERE digest=?',(hashlib.sha256(key.encode()).hexdigest(),)).fetchone() if len(key)==43 else None
            if sso is not None:
                kid,fingerprint,provider_id,until=sso
                if now>=until or not sso_binding(c,kid,fingerprint,provider_id):
                    return themed_login(False,'Your sign-in expired or your access changed. Start again.'),403
                r=c.execute('SELECT id,display,allowance,used,expires,hours,status FROM access_keys WHERE id=?',(kid,)).fetchone()
            elif google_sso is not None:
                kid=google_signin.linked_account(c,google_sso)
                r=c.execute('SELECT id,display,allowance,used,expires,hours,status FROM access_keys WHERE id=?',(kid,)).fetchone() if kid else None
            elif not activating:
                username=request.form.get('username','').strip().lower();password=request.form.get('password','')
                cred=c.execute('SELECT kid,password_hash FROM account_credentials WHERE username=?',(username,)).fetchone() if len(username)<=40 else None
                method=request.form.get('action')
                if method in ('passkey-start','passkey-login'):
                    if not username or len(username)>40:abort(400)
                    browser='login:'+csrf()
                    if method=='passkey-start':
                        return passkeys.begin_primary(c,username,browser)
                    mfa_tables(c)
                    eligible=bool(cred and cred[1] and ordinary_passkey_allowed(c,cred[0]))
                    authenticated=eligible and passkeys.complete(c,'user:'+cred[0],'password:'+cred[1],
                                                                  browser,False,username=username)
                    if not eligible:
                        c.execute('DELETE FROM state WHERE name=?',(passkeys.challenge(browser),))
                else:
                    authenticated=cred and len(password)<=128 and check_password_hash(cred[1],password)
                r=c.execute('SELECT id,display,allowance,used,expires,hours,status FROM access_keys WHERE id=?',(cred[0],)).fetchone() if authenticated else None
            elif r:
                window=activation_window(c,r[0],now)
                if window is None:r=None
            if not r:
                attempts.append(now);c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(failure_key,json.dumps(attempts)))
            if r and r[6]=='chat-suspended':
                chat_language.tables(c)
                chat_language.restore_expired(c,now,r[0])
                current=c.execute('SELECT status FROM access_keys WHERE id=?',(r[0],)).fetchone()[0]
                r=(*r[:6],current)
                if current=='chat-suspended':
                    return themed_login(False,'Your account is serving a 48-hour chat suspension. You can appeal an account restriction.'),403
            if r and (c.execute('SELECT 1 FROM moderation_holds WHERE kid=?',(r[0],)).fetchone() or incident_restricted(c,r[0])): error='Your account is temporarily frozen pending moderation review. Use Appeal an account restriction below if you believe this is a mistake.'
            elif r and r[6]=='active' and (r[4] is None or r[4]>now) and (r[2] is None or r[3]<r[2]):
                kid,display,_,_,expiry,hours,_=r;c.execute('DELETE FROM access_sessions WHERE expires<=?',(now,))
                active=c.execute('SELECT sid FROM access_sessions WHERE kid=?',(kid,)).fetchone()
                if active and not idle_valid(c,active[0]):
                    c.execute('DELETE FROM access_sessions WHERE sid=?',(active[0],));active=None
                seen=c.execute('SELECT d.device,a.touched FROM login_devices d JOIN session_activity a ON a.sid=d.sid WHERE d.kid=? AND d.sid=?',(kid,active[0])).fetchone() if active else None
                if active and not activating and (active[0]==session.get('access_sid') or (seen and seen[0]==device_digest) or replace_session or request.form.get('replace_session')=='1'):
                    c.execute('DELETE FROM access_sessions WHERE sid=?',(active[0],));c.execute('DELETE FROM session_activity WHERE sid=?',(active[0],));access_event(c,kid,'authenticated session replacement');active=None
                if active:
                    error='An active session already exists. Sign in again with Replace previous session checked to end it securely.'
                    if seen and seen[0]!=device_digest and now-300<=seen[1]<=now and not getattr(g,'login_device',None):
                        record_login_conflict(c,kid,active[0],now)
                    access_event(c,kid,'duplicate blocked')
                elif not display and (not 1<=len(name)<=32 or name.casefold() in ('owner','admin','administrator','system','creator','website manager','collaborator','visitor','team admin')): error='Choose a display name of 1–32 characters. Reserved role names are unavailable.'
                elif not display and name_taken(c,name,kid): error='Display name already in use'
                elif activating and (not re.fullmatch(r'[a-z0-9_.-]{3,40}',username) or username in ('owner','admin','administrator','system') or not 12<=len(new_password)<=128 or new_password!=request.form.get('confirm_password')): error='Choose a valid username and matching passwords of at least 12 characters.'
                elif activating and c.execute('SELECT 1 FROM account_credentials WHERE username=?',(username,)).fetchone(): error='Username unavailable'
                elif activating and r[3]==0 and not account_slot_available(c,now):
                    error='This invitation is valid, but no account slots are available. Contact the website owner.'
                    access_event(c,kid,'account activation blocked by capacity')
                else:
                    if activating:
                        if request.form.get('birthday'):
                            save_age_declaration(c,kid,request.form['birthday'],request.form.get('age_choice','birthday'))
                        guardian_address=request.form.get('guardian_email','').strip().lower()
                        if guardian_address and managed_age_status(c,kid)=='minor':
                            guardian_portal.signup_guardian(c,kid,guardian_address)
                        if account_preset(c,kid)==first_roles.MEMBER:
                            join_first_team(c,kid,now)
                        consume_activation(c,kid,username,generate_password_hash(new_password),window[0],now)
                        creator_applications.tables(c)
                        contact=c.execute('SELECT email FROM creator_application_contacts WHERE invitation=?',(kid,)).fetchone()
                        if contact:
                            from portfolio_hub.features.membership import tables as membership_tables
                            membership_tables(c)
                            c.execute('INSERT INTO account_email(kid,address) VALUES (?,?) ON CONFLICT(kid) DO NOTHING',(kid,contact[0]))


                        write_preferences(c,kid,choices)
                        access_event(c,kid,'account activated with key'); policy_record(c,kid)
                    login_conflict_tables(c);c.execute('UPDATE login_conflicts SET attempts=0,sid=? WHERE kid=?',('',kid));sid=secrets.token_urlsafe(32);c.execute('INSERT INTO access_sessions VALUES (?,?,?)',(sid,kid,min(now+hours*3600,expiry or float('inf'))));c.execute('UPDATE access_keys SET display=?,used=used+1,last_login=? WHERE id=?',(display or name,now,kid));access_event(c,kid,'login');c.execute('DELETE FROM state WHERE name=?',(dormancy.PREFIX+kid,));session.clear();session['access_sid']=sid;session['sales_login_at']=now
                    if activating and r[3]==0:session['creator_welcome']=True
                    c.execute('INSERT OR REPLACE INTO login_devices VALUES (?,?,?)',(kid,sid,device_digest));c.execute('INSERT INTO session_activity VALUES (?,?,0)',(sid,now));csrf()
                    response=redirect('/?portfolio='+request.args['portfolio']) if re.fullmatch(r'[A-Za-z0-9_-]{1,100}',request.args.get('portfolio','')) else redirect('/collaborator')
                    if activating and request.form.get('setup_google')=='1' and google_signin.config():
                        response=redirect('/account/google-sign-in')
                    if not activating and first_birthday_prompt(c,kid):
                        session['age_return_path']=response.location
                        response=redirect('/age-safety')
                    if (not activating and sso is None and google_sso is None
                            and request.form.get('action')!='passkey-login'
                            and not passkeys.introduced(c,kid)):
                        session['security_intro']=[sid,response.location]
                        response=redirect('/sign-in/security')
                    session.permanent=request.form.get('remember_signin')=='1'
                    return save_hint(c,response,'creator',kid)
            elif r and r[4] is not None and r[4]<=now: error='Your account access has expired. Ask the person who invited you to renew it.'
            elif not activating and not sso and google_sso is None and request.form.get('action')=='passkey-login':
                error='Passkey sign-in failed. Check your username or use your password. If you have two-factor authentication, use your passkey after your password.'
            else: error='Credentials unavailable or invalid'
    return themed_login(False,error,provider=sso is not None or google_sso is not None)


@app.route('/api/account-credentials',methods=['GET','POST'])
def account_credentials():
    with closing(db()) as c,c:
        access_tables(c)
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        r=access_identity(c)
        if not r:abort(403)
        kid=r[0];row=c.execute('SELECT username,password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
        if request.method=='GET':return jsonify(username=row[0] if row else '',configured=bool(row))
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True);
        if not isinstance(q,dict):abort(400)
        username=q.get('username');password=q.get('password');current=q.get('current','')
        if not isinstance(username,str) or not re.fullmatch(r'[a-zA-Z0-9_.-]{3,40}',username) or not isinstance(password,str) or not 12<=len(password)<=128 or not isinstance(current,str) or len(current)>128:return jsonify(error='Use a username of 3–40 characters and a password of 12–128 characters'),400
        username=username.lower()
        if username in ('owner','admin','administrator','system'):return jsonify(error='Username unavailable'),409
        if c.execute("SELECT COUNT(*) FROM access_audit WHERE kid=? AND event='credential change attempt' AND at>?",(kid,time.time()-300)).fetchone()[0]>=5:return jsonify(error='Try again in five minutes'),429
        access_event(c,kid,'credential change attempt')
        if row and not check_password_hash(row[1],current):return jsonify(error='Current password incorrect'),403
        if c.execute('SELECT 1 FROM account_credentials WHERE username=? AND kid!=?',(username,kid)).fetchone():return jsonify(error='Username unavailable'),409
        c.execute('INSERT OR REPLACE INTO account_credentials VALUES (?,?,?)',(kid,username,generate_password_hash(password)))
        c.execute('DELETE FROM access_sessions WHERE kid=? AND sid!=?',(kid,session.get('access_sid','')))
        access_event(c,kid,'password changed' if row else 'password login activated')
        return jsonify(ok=True)

@app.get('/api/access-check')
def access_check():
    with closing(db()) as c,c:
        access_tables(c);r=access_identity(c)
        if not r: return jsonify(error='Session unavailable'),403
        return jsonify(display=r[1])

@app.post('/access-logout')
def access_logout():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',request.form.get('csrf','')).encode(),csrf().encode()): abort(403)
    sid=session.get('access_sid','')
    with closing(db()) as c,c:
        access_tables(c);login_conflict_tables(c);idle_tables(c);c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE login_conflicts SET attempts=0 WHERE sid=?',(sid,))
        c.execute('DELETE FROM access_sessions WHERE sid=?',(sid,))
        c.execute('DELETE FROM session_activity WHERE sid=?',(sid,))
        c.execute('DELETE FROM state WHERE name IN (?,?)',('idle_confirmed:'+sid,'idle_confirmed_at:'+sid))
    forget_youtube_analytics(sid)
    session.clear();return jsonify(ok=True) if request.is_json or request.headers.get('X-CSRF-Token') else redirect('/')

def project_revision(j):
    return hashlib.sha256(json.dumps(j,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def changed_project_lock(c, previous, incoming, actor):
    if not previous: return None
    current={j['id']:j for j in (incoming or {}).get('projects',[])}
    changed=[j['id'] for j in previous.get('projects',[]) if current.get(j['id'])!=j]
    locks=None
    if previous.get('kind')=='group':
        reordering=incoming is not None and any(previous.get(field)!=incoming.get(field)
                                                for field in team_drafts.LAYOUT_FIELDS)
        if changed or reordering:
            locks=project_locks.ProjectLocks(c,actor,True)
        if reordering and locks.for_team(previous['id']):
            return 'The team layout is locked while a project is being edited.'
    if not changed: return None
    for jid in changed:
        if held(c,previous['id'],jid): return 'Project is on hold'
        if locks and (error := locks.error(project_locks.scope(previous['id'],jid))): return error
    return None


def load_team_project(c,pid,jid):
    row=c.execute('SELECT value FROM state WHERE name=?',('draft',)).fetchone()
    data=json.loads(row[0]) if row else {'portfolios':[]}
    team=next((p for p in data['portfolios'] if p['id']==pid and p.get('kind')=='group'),None)
    project=next((j for j in team.get('projects',[]) if j['id']==jid),None) if team else None
    return data,team,project


def persist_project_edit(c,old,data,pid,jid,actor,display):
    record_projects(c,old,data,actor,display)
    c.execute('UPDATE state SET value=? WHERE name=?',(json.dumps(data),'draft'))
    row=c.execute('SELECT value FROM state WHERE name=?',('portfolio_meta',)).fetchone()
    meta=json.loads(row[0]) if row else {}
    meta.setdefault(pid,{})['updated_at']=datetime.now(timezone.utc).isoformat()
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('portfolio_meta',json.dumps(meta)))
    SYNC_CACHE.clear()
    access_event(c,actor,'edited project '+jid)


@app.get('/api/team-draft')
def team_draft():
    pid=request.args.get('portfolio','')
    with closing(db()) as c,c:
        actor,r=profile_actor(c)
        if not actor or (r and not portfolio_roles(c,r).get(pid)):abort(403)
        data,team,_=load_team_project(c,pid,None)
        if team is None:abort(404)
        locks=project_locks.ProjectLocks(c,actor)
        result=dict(layout_locked=locks.for_team(pid))
        if request.args.get('status')!='1':
            role=portfolio_roles(c,r).get(pid) if r else 'Admin'
            if role in ('Outside Collaborator','Mentor'):
                team=scoped_portfolios(c,r,{'portfolios':[team]})[0]
            result['revision']=project_revision(team)
            if request.args.get('revision')!=result['revision']:
                result['portfolio']=team
        return jsonify(result)


@app.route('/api/project-edit-lock',methods=['GET','POST'])
def team_project_lock():
    q=request.args.to_dict() if request.method=='GET' else request.get_json(silent=True)
    if not isinstance(q,dict) or not all(isinstance(q.get(field),str) and 1<=len(q[field])<=100
                                         for field in ('portfolio','project')):
        return jsonify(error='Invalid project'),400
    if request.method=='POST' and not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
        return jsonify(error='Invalid security token'),403
    pid,jid=q['portfolio'],q['project']
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor or (r and not project_allowed(c,r,pid,jid)):
            return jsonify(error='Editing not authorized'),403
        _,_,project=load_team_project(c,pid,jid)
        if not project: return jsonify(error='Project unavailable'),404
        admin=actor=='owner' or portfolio_roles(c,r).get(pid)=='Admin'
        key=project_locks.scope(pid,jid)
        locks=project_locks.ProjectLocks(c,actor,admin)
        on_hold=held(c,pid,jid)
        if request.method=='GET': return jsonify(**locks.state(key),admin=admin,on_hold=on_hold)
        action=q.get('action')
        token=q.get('lease')
        if action=='release':
            if locks.owns_lease(key,token,csrf()): locks.release(key)
        elif action=='clear':
            if not admin: return jsonify(error='Only a team admin can end another edit.'),403
            locks.release(key)
            access_event(c,actor,'ended team edit '+jid)
        elif action=='unprotect':
            if not locks.state(key)['can_unlock']: return jsonify(error='Unlocking not authorized'),403
            locks.protect(key,False)
        elif action in ('acquire','refresh','protect'):
            if on_hold: return jsonify(error='Project is on hold'),423
            presented_token=token if action!='acquire' else None
            if error := locks.error(key,presented_token,csrf(),require_lease=action=='refresh'):
                return jsonify(error=error),423
            if action=='acquire':
                editable=project if admin else {field:project.get(field,'') for field in ('id','title','description')}
                return jsonify(lease=locks.acquire(key,csrf()),revision=project_revision(project),project=editable)
            if action=='refresh': locks.refresh(key)
            if action=='protect':
                if locks.state(key)['protected'] and not locks.state(key)['mine']:
                    return jsonify(error='Remove the existing away lock first.'),423
                locks.protect(key,True)
        else:
            return jsonify(error='Invalid lock action'),400
        return jsonify(**locks.state(key),admin=admin,on_hold=on_hold)


def save_team_project(q):
    pid,jid=q.get('portfolio'),q.get('project')
    replacement=q['project_edit']
    if not isinstance(pid,str) or not isinstance(jid,str) or (replacement is not None and
            (not isinstance(replacement,dict) or replacement.get('id')!=jid)):
        return jsonify(error='Invalid project'),400
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if actor!='owner' and (not r or account_preset(c,actor)=='readonly' or portfolio_roles(c,r).get(pid)!='Admin'):
            return jsonify(error='Editing not authorized'),403
        data,team,project=load_team_project(c,pid,jid)
        if project is None: return jsonify(error='Project unavailable'),404
        if held(c,pid,jid): return jsonify(error='Project is on hold'),423
        key=project_locks.scope(pid,jid)
        locks=project_locks.ProjectLocks(c,actor,True)
        if error := locks.error(key,q.get('lease'),csrf(),require_lease=True):
            return jsonify(error=error),423
        if q.get('revision')!=project_revision(project):
            return jsonify(error='Project changed. Copy your changes before reopening it.'),409
        old=deepcopy(data)
        previous_digest=draft_digest(data)
        if replacement is None:
            team['projects'].remove(project)
        else:
            replacement['onlinePublic']=project.get('onlinePublic',False)
            if actor!='owner':
                refs=set();prior=set();media_refs(replacement,refs);media_refs(project,prior)
                workspace_tables(c)
                owned={name for name, in c.execute("SELECT name FROM account_media WHERE (kid=? AND team='') OR team=?",(actor,pid))}
                if refs-prior-owned: return jsonify(error='Media ownership required'),403
            team['projects'][team['projects'].index(project)]=replacement
        if not valid_draft(data) or len(json.dumps(data))>5_000_000:
            return jsonify(error='Invalid or oversized draft'),400
        if actor!='owner':
            owned_ids={row[0] for row in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(actor,))}|{pid}
            if len(json.dumps([p for p in data['portfolios'] if p['id'] in owned_ids]).encode())>1_000_000:
                return jsonify(error='Account draft quota exceeded (1 MB)'),413
        if old!=data: persist_project_edit(c,old,data,pid,jid,actor,'Owner' if actor=='owner' else r[1])
        locks.release(key)
        return jsonify(portfolio=team,revision=project_revision(team),previous_draft_revision=previous_digest,
                       draft_revision=draft_digest(data))


@app.route('/api/collaboration',methods=['GET','PUT'])
def collaboration():
    with closing(db()) as c,c:
        access_tables(c)
        if request.method=='PUT': c.execute('BEGIN IMMEDIATE')
        r=access_identity(c)
        if not r: return jsonify(error='Session unavailable'),403
        ids=portfolio_roles(c,r); row=c.execute('SELECT value FROM state WHERE name=?',('draft',)).fetchone();data=json.loads(row[0]) if row else {'portfolios':[]}
        portfolios=[p for p in data.get('portfolios',[]) if p['id'] in ids]
        if request.method=='GET':
            return jsonify(edit=bool(r[3]),portfolios=[{'id':p['id'],'title':p.get('banner',{}).get('title','Portfolio'),'projects':[{'id':j['id'],'title':j.get('title',''),'description':j.get('description',''),'revision':project_revision(j)} for j in p.get('projects',[]) if ids[p['id']] not in ('Outside Collaborator','Mentor') or project_allowed(c,r,p['id'],j['id'])]} for p in portfolios])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): return jsonify(error='Editing not authorized'),403
        q=request.get_json(silent=True)
        fields={'portfolio','project','revision','title','description'}
        if not isinstance(q,dict) or not fields<=set(q)<=fields|{'lease'} or not isinstance(q['title'],str) or not 1<=len(q['title'].strip())<=120 or not isinstance(q['description'],str) or len(q['description'])>20000: return jsonify(error='Invalid edit'),400
        p=next((p for p in portfolios if p['id']==q['portfolio']),None);j=next((j for j in p.get('projects',[]) if j['id']==q['project']),None) if p else None
        if j is None: return jsonify(error='Project unavailable'),404
        if not project_allowed(c,r,p['id'],j['id']): return jsonify(error='Editing not authorized'),403
        if q['revision']!=project_revision(j): return jsonify(error='Conflict: project changed. Copy your unsaved text before reloading.'),409
        platform_tables(c)
        if held(c,p['id'],j['id']): return jsonify(error='Project is on hold'),423
        locks=None
        if p.get('kind')=='group':
            key=project_locks.scope(p['id'],j['id'])
            locks=project_locks.ProjectLocks(c,r[0],ids[p['id']]=='Admin')
            if error := locks.error(key,q.get('lease'),csrf(),require_lease=True):
                return jsonify(error=error),423
        old_data=deepcopy(data)
        j['title']=q['title'].strip();j['description']=q['description']
        if not valid_draft(data) or len(json.dumps(data))>5_000_000: return jsonify(error='Invalid draft'),400
        if old_data!=data: persist_project_edit(c,old_data,data,p['id'],j['id'],r[0],r[1])
        if locks: locks.release(key)
        return jsonify(ok=True,revision=project_revision(j))

@app.get('/collaborator')
def collaborator(): return redirect('/')

def portfolio_created(pid):
    # Existing IDs contain the original client-side creation timestamp.
    try:
        match=re.fullmatch(r'id_([0-9a-z]+)_[0-9a-z]+',pid)
        if not match: return None
        value=datetime.fromtimestamp(int(match.group(1),36)/1000,timezone.utc)
        if 2020 <= value.year and value <= datetime.now(timezone.utc): return value.isoformat()
    except (ValueError,TypeError,OverflowError,OSError): pass
    return None

def content_digest(p):
    clean=deepcopy(p); clean.pop('onlinePublic',None)
    for j in clean.get('projects',[]): j.pop('onlinePublic',None)
    return hashlib.sha256(json.dumps(clean,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def portfolio_metadata(draft,public,meta):
    live={p['id']:p for p in (public or {}).get('portfolios',[])}
    return {p['id']:{'example':meta.get(p['id'],{}).get('staff_example') is True,'published':p['id'] in live and dropped_portfolios.is_live(live[p['id']]),'offline_at':dropped_portfolios.deadline(live.get(p['id'],{})),'created_at':meta.get(p['id'],{}).get('created_at') or portfolio_created(p['id']),'updated_at':meta.get(p['id'],{}).get('updated_at')} for p in (draft or {}).get('portfolios',[])}

@app.get('/api/portfolio-metadata')
def metadata():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c)
        actor,_=profile_actor(c)
        if not actor:abort(403)
        draft=get('draft') or {}
        if actor!='owner':draft={'portfolios':profile_owned(c,actor,draft)}
        return jsonify(portfolio_metadata(draft,get('public'),get('portfolio_meta') or {}))

@app.get('/api/state')
def state():
    owner=is_owner()
    if not owner and session.get('access_sid'):
        with closing(db()) as c,c:
            access_tables(c);r=access_identity(c)
            if not r: return jsonify(error='Collaborator session expired'),403
            platform_tables(c);roles=portfolio_roles(c,r);row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone();raw=json.loads(row[0]) if row else {};data={k:raw[k] for k in ('title','subtitle','dark') if k in raw};data['portfolios']=scoped_portfolios(c,r,raw)
            revision=draft_digest(data)
            parental_restricted=guardian_restriction(c,r[0],'contact') or guardian_restriction(c,r[0],'publish')
            return jsonify(can_create_examples=website_manager(c,r[0]) and account_preset(c,r[0]) in CREATOR_PRESETS,parental_restricted=parental_restricted,roles=roles,editable={p['id']:[j['id'] for j in p.get('projects',[]) if project_allowed(c,r,p['id'],j['id'])] for p in data['portfolios']},portfolio_revisions={p['id']:project_revision(p) for p in data['portfolios']},manager=staff_access(c,r[0]),finance=finance_role(c,r[0]),staff_role=account_overrides(c,r[0]).get('staff','manager' if website_manager(c,r[0]) else ''),streaming=account_preset(c,r[0])==VERIFIED_CREATOR,verified_creator=account_preset(c,r[0])==VERIFIED_CREATOR,owner=False,collaborator=True,display=r[1],edit=bool(r[3]),csrf=csrf(),data=data if request.args.get('metadata')!='1' and request.args.get('revision')!=revision else None,revision=revision,projects={p['id']:{j['id']:project_revision(j) for j in p.get('projects',[])} for p in data['portfolios']})
    data=get('draft') if owner else visible_snapshot(discovery=True); return jsonify(owner=owner,csrf=csrf(),data=data,revision=draft_digest(data) or 'empty')

def scoped_portfolios(c,r,d):
    roles=portfolio_roles(c,r);out=[]
    for p in d.get('portfolios',[]):
        role=roles.get(p['id'])
        if not role:continue
        if role in ('Outside Collaborator','Mentor'):
            p={'id':p['id'],'kind':p.get('kind','group'),'banner':{'title':p.get('banner',{}).get('title','Team')},'projects':[deepcopy(j) for j in p.get('projects',[]) if project_allowed(c,r,p['id'],j['id'])]}
        out.append(p)
    return out

def scoped_draft(r):
    d=get('draft') or {}
    with closing(db()) as c,c: portfolios=scoped_portfolios(c,r,d)
    out={k:d[k] for k in ('title','subtitle','dark') if k in d};out['portfolios']=portfolios
    return out

def validate_tree(v, depth=0):
    if depth>24: return False
    if isinstance(v,dict): return len(v)<=5000 and all(isinstance(k,str) and len(k)<=200 and k not in ('__proto__','constructor','prototype') and safe_field(k,x) and validate_tree(x,depth+1) for k,x in v.items())
    if isinstance(v,list): return len(v)<=5000 and all(validate_tree(x,depth+1) for x in v)
    if isinstance(v,str): return len(v)<=200000 and safe_text(v)
    return v is None or isinstance(v,(bool,int)) or (isinstance(v,float) and math.isfinite(v))

def valid_draft(data):
    if not validate_tree(data) or not isinstance(data,dict) or not isinstance(data.get('portfolios'),list): return False
    ids=set()
    for p in data['portfolios']:
        if not isinstance(p,dict) or not isinstance(p.get('id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',p['id']) or p['id'] in ids or p['id'].startswith('reader_portfolio_'): return False
        ids.add(p['id'])
        if 'resumeAudience' in p and (p.get('template')!='resume' or p['resumeAudience'] not in ('public','unlisted')):
            return False
        if 'discoverySections' in p:
            try:normalize_preferences(p['discoverySections'])
            except ValueError:return False
        if 'contentFocus' in p and (not isinstance(p['contentFocus'],str) or p['contentFocus'] not in FOCUS):return False
        for k in ('banner','settings','modules','commissions','todoSettings'):
            if k in p and not isinstance(p[k],dict): return False
        for k in ('projects','profiles','artworks','musicTracks','certs','todos'):
            if k in p and (not isinstance(p[k],list) or any(not isinstance(x,dict) for x in p[k])): return False
        if any('allowDownload' in cert and type(cert['allowDownload']) is not bool for cert in p.get('certs',[])):
            return False
        font=p.get('settings',{}).get('fontPreset','default')
        if not isinstance(font,str) or font not in ('default','sans','serif','mono'):
            return False
        background=p.get('settings',{}).get('backgroundImage','')
        if not isinstance(background,str) or (background and not re.fullmatch(r'/media/image/[a-f0-9]{40}\.(?:jpg|jpeg|png|gif|webp)',background)):return False
        if not valid_section_layout(p) or not valid_job_settings(p) or not valid_courses(p): return False
        hidden=p.get('hiddenSections',[]); custom=p.get('customSections',[])
        if not isinstance(hidden,list) or len(hidden)>100 or any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',k) for k in hidden): return False
        if not isinstance(custom,list) or len(custom)>30 or any(not isinstance(sec,dict) for sec in custom): return False
        if not valid_commission_sets(p):return False
        seen=set()
        for sec in custom:
            if not isinstance(sec,dict) or not isinstance(sec.get('id'),str) or not re.fullmatch(r'custom_[A-Za-z0-9_-]{1,90}',sec['id']) or sec['id'] in seen: return False
            seen.add(sec['id'])
            if 'saleListingId' in sec:
                listing_id = sec['saleListingId']
                if (p.get('template') not in CATALOGUE_TEMPLATES or type(listing_id) is not int
                        or not 1 <= listing_id <= 2**53-1 or sec.get('items') != []
                        or any(key in sec for key in ('engineering', 'spreadsheet', 'format'))):
                    return False
            if not isinstance(sec.get('title'),str) or not 1<=len(sec['title'])<=100 or type(sec.get('private')) is not bool: return False
            if 'creativeWork' in sec and not creative_library.valid_module(sec): return False
            if 'photoGallery' in sec and not valid_photo_gallery(sec): return False
            if 'document' in sec and (not media_downloads.valid_document(sec['document']) or sec.get('items')!=[]):
                return False
            if 'allowDownload' in sec and type(sec['allowDownload']) is not bool:
                return False
            if 'ftcTeam' in sec:
                ftc=sec['ftcTeam']
                if not ftc_challenges.valid_profile(ftc,ftc_challenges.program(p)) or sec.get('items')!=[]:
                    return False
            if 'engineering' in sec:
                e=sec['engineering']
                if not isinstance(e,dict) or set(e)!={'kind','rows','downloads','hidePrices'} or e['kind'] not in ('gantt', 'bom', 'requirements', 'risk', 'validation', 'issues', 'calculations') or type(e['downloads']) is not bool or type(e['hidePrices']) is not bool or not isinstance(e['rows'],list) or len(e['rows'])>100: return False
                keys=set({'requirements': ['name', 'reference', 'criteria', 'priority', 'status', 'assignee'], 'risk': ['name', 'probability', 'impact', 'mitigation', 'assignee', 'status'], 'validation': ['name', 'reference', 'procedure', 'expected', 'actual', 'status'], 'issues': ['name', 'reference', 'priority', 'status', 'assignee', 'resolution'], 'calculations': ['name', 'equation', 'inputs', 'result', 'unit', 'notes'], 'gantt': ['name', 'start', 'end', 'progress', 'assignee', 'dependency', 'color'], 'bom': ['name', 'part', 'qty', 'unit', 'price', 'supplier', 'status', 'revision']}[e['kind']])
                for row in e['rows']:
                    if not isinstance(row,dict) or set(row)!=keys or any(not isinstance(v,str) or len(v)>200 for v in row.values()) or not row['name'].strip(): return False
                    try:
                        if e['kind']=='gantt':
                            from datetime import date
                            if date.fromisoformat(row['start'])>date.fromisoformat(row['end']) or not 0<=float(row['progress'])<=100 or not re.fullmatch(r'#[0-9a-fA-F]{6}',row['color']): return False
                        elif e['kind']=='bom' and not (0<=float(row['qty'])<=1e9 and 0<=float(row['price'])<=1e9): return False
                        elif e['kind']=='risk' and not all(float(row[k]).is_integer() and 1<=float(row[k])<=5 for k in ('probability','impact')): return False
                    except (ValueError,TypeError): return False
            if ('versions' in sec or 'revisionKind' in sec) and not valid_revision_module(sec,p.get('template')):return False
            if 'spreadsheet' in sec and ('engineering' in sec or not valid_spreadsheet(sec['spreadsheet'])): return False
            items=sec.get('items')
            if not isinstance(items,list) or len(items)>100: return False
            for it in items:
                if isinstance(it,dict) and not valid_text_shape(it): return False
                if not isinstance(it,dict) or not isinstance(it.get('title'),str) or not 1<=len(it['title'])<=120 or not isinstance(it.get('text'),str) or len(it['text'])>20000 or not isinstance(it.get('url'),str) or len(it['url'])>2048: return False
                if it['url']:
                    try:
                        u=urlsplit(it['url'])
                        if u.scheme!='https' or not u.hostname or u.username or u.password: return False
                    except ValueError: return False
        for key in ('finance','resources'):
            if key+'Private' in p and not isinstance(p[key+'Private'],bool): return False
            items=p.get(key,[])
            if not isinstance(items,list) or len(items)>100: return False
            for item in items:
                if not isinstance(item,dict) or not isinstance(item.get('title'),str) or not 1<=len(item['title'])<=120: return False
                if key=='finance':
                    if item.get('type') not in ('bar','line') or not isinstance(item.get('unit'),str) or len(item['unit'])>20 or not isinstance(item.get('color'),str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',item['color']): return False
                    rows=item.get('rows')
                    if not isinstance(rows,list) or not 1<=len(rows)<=50: return False
                    for row in rows:
                        if not isinstance(row,dict) or not isinstance(row.get('label'),str) or not 1<=len(row['label'])<=120 or type(row.get('value')) not in (int,float) or not -1e12<=row['value']<=1e12: return False
                        if 'color' in row and (not isinstance(row['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',row['color'])): return False
                else:
                    url=item.get('url')
                    if not isinstance(url,str) or len(url)>2048: return False
                    try:
                        parsed=urlsplit(url)
                        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password: return False
                    except ValueError: return False
        for j in p.get('projects',[]):
            blocks=j.get('blocks',[])
            if not isinstance(blocks,list) or len(blocks)>60: return False
            for b in blocks:
                if not isinstance(b,dict) or set(b)!={'id','type','title','text','private','color','media'}: return False
                if not isinstance(b['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',b['id']): return False
                if b['type'] not in ('text','table','chart','code','checklist','media','links','github') or type(b['private']) is not bool: return False
                if not isinstance(b['title'],str) or not 1<=len(b['title'])<=120 or not isinstance(b['text'],str) or len(b['text'])>20000: return False
                if b['type']=='github' and not valid_repo(b['text']):return False
                if not isinstance(b['color'],str) or not re.fullmatch(r'#[a-fA-F0-9]{6}',b['color']): return False
                if not isinstance(b['media'],list) or len(b['media'])>30 or any(not isinstance(u,str) or not re.fullmatch(r'/media/(image|video|audio|pdf)/[a-f0-9]{40}\.[a-z0-9]+',u) for u in b['media']): return False
            if not isinstance(j.get('id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',j['id']): return False
        if p.get('template')=='ftc-archive' and (p.get('kind')=='group' or not (ftc_challenges.profile(p) or {}).get('number')):
            return False
        if p.get('template') in ftc_challenges.PROGRAMS:
            team=ftc_challenges.profile(p)
            if (p.get('kind')!='group' or not team or not team['number']
                    or sum('ftcTeam' in section for section in custom)!=1
                    or not isinstance(p.get('banner',{}).get('title'),str) or not p['banner']['title'].strip()):
                return False
    return ftc_challenges.unique_claims(data['portfolios'])

def engagement_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS engagement_views (portfolio TEXT, visitor TEXT, day INTEGER, PRIMARY KEY(portfolio,visitor,day))')
    c.execute('CREATE TABLE IF NOT EXISTS engagement_likes (portfolio TEXT, visitor TEXT, PRIMARY KEY(portfolio,visitor))')

    c.execute('CREATE TABLE IF NOT EXISTS view_clock (portfolio TEXT,visitor TEXT,at REAL NOT NULL,PRIMARY KEY(portfolio,visitor))')
    c.execute('CREATE TABLE IF NOT EXISTS engagement_daily (portfolio TEXT,day INTEGER,metric TEXT,amount INTEGER,PRIMARY KEY(portfolio,day,metric))')

def record_change(c,pid,metric,amount):
    if amount:
        c.execute('INSERT INTO engagement_daily VALUES (?,?,?,?) ON CONFLICT(portfolio,day,metric) DO UPDATE SET amount=amount+excluded.amount',
                  (pid,int(time.time()//86400),metric,amount))

def engagement_visitor(c):
    actor,_=profile_actor(c)
    if actor:return 'account:'+actor
    if 'engagement_visitor' not in session: session['engagement_visitor']=secrets.token_hex(24)
    return session['engagement_visitor']

def engagement_stats(c,p,visitor,private=False):
    pid=p['id']; settings=p.get('settings',{})
    out={}
    if private or settings.get('showViews',True): out['views']=c.execute('SELECT COUNT(*) FROM engagement_views WHERE portfolio=?',(pid,)).fetchone()[0]
    if private or settings.get('showLikes',True): out['likes']=c.execute('SELECT COUNT(*) FROM engagement_likes WHERE portfolio=?',(pid,)).fetchone()[0]
    out['liked']=bool(c.execute('SELECT 1 FROM engagement_likes WHERE portfolio=? AND visitor=?',(pid,visitor)).fetchone())
    return out

SYNC_DEFAULT={'enabled':True,'active':5,'idle':30,'idle_after':120,'cache':10,'retry_max':300}
SYNC_LOCK=RLock()
SYNC_CACHE={}
def sync_settings():
    return {**SYNC_DEFAULT,**(get('sync_settings') or {})}

@app.get('/api/sync-settings')
def sync_settings_get():
    if not is_owner(): abort(403)
    return jsonify(sync_settings())

@app.post('/api/sync-settings')
@protected
def sync_settings_post():
    q=request.get_json(silent=True)
    bounds={'active':(2,300),'idle':(15,900),'idle_after':(30,1800),'cache':(5,120),'retry_max':(60,900)}
    if not isinstance(q,dict) or set(q)!=set(SYNC_DEFAULT) or type(q['enabled']) is not bool or any(type(q[k]) is not int or not lo<=q[k]<=hi for k,(lo,hi) in bounds.items()) or q['idle']<q['active'] or q['retry_max']<q['active']: return jsonify(error='Invalid synchronization settings'),400
    put('sync_settings',q)
    with SYNC_LOCK: SYNC_CACHE.clear()
    return jsonify(q)

@app.get('/api/sync')
def live_sync():
    private=is_owner(); now=time.monotonic()
    with SYNC_LOCK:
        settings=SYNC_CACHE.get('settings')
        if not settings or now-settings[0]>=5:
            settings=(now,sync_settings());SYNC_CACHE['settings']=settings
        cfg=settings[1]
        if not cfg['enabled']: return jsonify(settings=cfg)
        key='owner' if private else 'public'; cached=SYNC_CACHE.get(key)
        if private or not cached or now-cached[0]>=cfg['cache']:
            data=(get('draft') if private else visible_snapshot(discovery=True)) or {'portfolios':[]}
            revision=draft_digest(data)
            with closing(db()) as c,c:
                engagement_tables(c)
                views=dict(c.execute('SELECT portfolio,COUNT(*) FROM engagement_views GROUP BY portfolio'))
                likes=dict(c.execute('SELECT portfolio,COUNT(*) FROM engagement_likes GROUP BY portfolio'))
            counts={}
            for pf in data.get('portfolios',[]):
                pid=pf['id']; st=pf.get('settings',{}); counts[pid]={}
                if private or st.get('showViews',True): counts[pid]['views']=views.get(pid,0)
                if private or st.get('showLikes',True): counts[pid]['likes']=likes.get(pid,0)
            cached=(now,revision,counts,data);SYNC_CACHE[key]=cached
        _,revision,counts,data=cached
        if not private:
            data=visible_snapshot(discovery=True);revision=draft_digest(data);allowed={p['id'] for p in data.get('portfolios',[])};counts={k:v for k,v in counts.items() if k in allowed}
        result=dict(settings=cfg,revision=revision,counts=counts,owner=private)
        if not private and request.args.get('revision')!=revision: result['data']=data
        return jsonify(result)

@app.get('/api/analytics')
def analytics():
    if not is_owner(): abort(403)
    pid=request.args.get('portfolio',''); pf=next((p for p in (get('draft') or {}).get('portfolios',[]) if p['id']==pid),None)
    if not pf: return jsonify(error='Portfolio unavailable'),404
    today=int(time.time()//86400)
    with closing(db()) as c,c:
        engagement_tables(c)
        days=dict(c.execute('SELECT day,COUNT(*) FROM engagement_views WHERE portfolio=? AND day>=? GROUP BY day',(pid,today-29)))
        stats=engagement_stats(c,pf,'',True)
    return jsonify(views=stats['views'],likes=stats['likes'],daily=[{'date':datetime.fromtimestamp(d*86400,timezone.utc).strftime('%Y-%m-%d'),'views':days.get(d,0)} for d in range(today-29,today+1)])

@app.get('/creator-insights')
def creator_insights():
    with closing(db()) as c,c:
        actor,_=profile_actor(c)
        if not actor or account_preset(c,actor)!=VERIFIED_CREATOR:abort(403)
        portfolios=profile_owned(c,actor,get('draft') or {})
        selected=request.args.get('portfolio','')
        choices={p['id']:p.get('banner',{}).get('title') or 'Untitled portfolio' for p in portfolios}
        if selected and selected not in choices:abort(404)
        engagement_tables(c)
        c.execute('CREATE TABLE IF NOT EXISTS favourites (kid TEXT,pid TEXT,PRIMARY KEY(kid,pid))')
        c.execute('CREATE TEMP TABLE insight_scope(pid TEXT PRIMARY KEY)')
        c.executemany('INSERT INTO insight_scope VALUES (?)',[(pid,) for pid in choices if not selected or pid==selected])
        today=int(time.time()//86400)
        days=range(today-29,today+1)
        totals={}
        series={key:[0]*30 for key in ('views','likes','favourites')}
        for metric,table,key in [('views','engagement_views','portfolio'),('likes','engagement_likes','portfolio'),('favourites','favourites','pid')]:
            totals[metric]=c.execute(f'SELECT COUNT(*) FROM {table} WHERE {key} IN (SELECT pid FROM insight_scope)').fetchone()[0]
        scope='portfolio IN (SELECT pid FROM insight_scope) AND day BETWEEN ? AND ?'
        for day,n in c.execute('SELECT day,COUNT(*) FROM engagement_views WHERE '+scope+' GROUP BY day',(days.start,today)):
            series['views'][day-days.start]=n
        for day,key,n in c.execute('SELECT day,metric,SUM(amount) FROM engagement_daily WHERE '+scope+' GROUP BY day,metric',(days.start,today)):
            series[key][day-days.start]=n
    dates=[datetime.fromtimestamp(day*86400,timezone.utc).strftime('%d %b %Y') for day in days]
    return render_template('creator_insights.html',title='Creator analytics',choices=choices,selected=selected,series=series,totals=totals,dates=dates)

@app.get('/api/shareable')
def shareable():
    pid=request.args.get('portfolio',''); jid=request.args.get('project','')
    with closing(db()) as c,c:
        visibility_tables(c);row=c.execute('SELECT mode,token FROM portfolio_visibility WHERE pid=?',(pid,)).fetchone()
        public=get('public') or {};p=next((x for x in public.get('portfolios',[]) if x['id']==pid),None)
        if not p or not dropped_portfolios.is_live(p):return jsonify(available=False)
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if ftc_pilot.enabled():
            maker=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            if not jid and p.get('template')=='ftc-team':
                record=ftc_pilot.supervision(c,pid)
                if record and actor in (record['maker'],record['coach']) and record.get('read_version')==ftc_pilot.stamp(ftc_pilot.summary(p)):
                    return jsonify(available=True,readLink=ftc_pilot.reader_url(record))
            checked=ftc_pilot.public_view(c,p,maker[0] if maker else None)
            if not checked:return jsonify(available=False)
            if checked.get('template')=='ftc-team':
                return jsonify(available=not jid and any(x['id']==pid for x in visible_snapshot(c)['portfolios']),key='')
        public_language.tables(c)
        owns=actor and pid in {x['id'] for x in profile_owned(c,actor,get('draft') or {})}
        violation=public_language.check(c,p,public_language.rules(c),actor if owns else None)
        if violation:return publication_error(pid,violation) if owns else jsonify(available=False)
        if not action_available(p,'projectShare' if jid else 'share') and pid not in commission_scope(c,actor):return jsonify(available=False)
        if row and row[0]=='public':return jsonify(available=not jid or any(x['id']==jid for x in p.get('projects',[])),key='')
        if p.get('kind')=='group':
            return jsonify(available=bool((not row or row[0]!='private') and (actor=='owner' or (r and pid in portfolio_roles(c,r))) and (not jid or any(x['id']==jid for x in p.get('projects',[])))),key='')
        mode,token=row or ('unlisted','');key=''
        if mode=='private':return jsonify(available=False)
        if not token:
            if not (actor=='owner' or (actor and pid in {x['id'] for x in profile_owned(c,actor,get('draft') or {})})):return jsonify(available=False)
            token=secrets.token_urlsafe(32);c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,'unlisted',token))
        if mode in ('unlisted','public'):
            access_tables(c);platform_tables(c);actor,r=profile_actor(c)
            if actor=='owner' or (actor and pid in {p['id'] for p in profile_owned(c,actor,get('draft') or {})}) or session.get('portfolio_grants',{}).get(pid)==token:key=token
            else:return jsonify(available=False)
        public=get('public') or {}
        return jsonify(available=any(p['id']==pid and (not jid or any(j['id']==jid for j in p.get('projects',[]))) for p in public.get('portfolios',[])),key=key)

@app.get('/api/engagement')
def engagement_get():
    private=is_owner(); data=(get('draft') if private else visible_snapshot()) or {}
    with closing(db()) as c,c:
        engagement_tables(c)
        visitor=engagement_visitor(c)
        views=dict(c.execute('SELECT portfolio,count(*) FROM engagement_views GROUP BY portfolio'))
        likes=dict(c.execute('SELECT portfolio,count(*) FROM engagement_likes GROUP BY portfolio'))
        liked={pid for pid, in c.execute('SELECT portfolio FROM engagement_likes WHERE visitor=?',(visitor,))}
        result={}
        for p in data.get('portfolios',[]):
            if not private and not action_available(p,'reactions'):continue
            pid=p['id']
            result[pid]={'liked':pid in liked}
            for setting,key,counts in [('showLikes','likes',likes),('showViews','views',views)]:
                if private or p.get('settings',{}).get(setting,True):result[pid][key]=counts.get(pid,0)
        return jsonify(result)

@app.post('/api/engagement')
def engagement_post():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): return jsonify(error='Invalid security token'),403
    if is_owner(): return jsonify(error='Owner activity is excluded'),403
    q=request.get_json(silent=True)
    if not isinstance(q,dict) or not isinstance(q.get('portfolio'),str) or q.get('action') not in ('view','like','unlike'): return jsonify(error='Invalid request'),400
    p=next((p for p in visible_snapshot()['portfolios'] if p['id']==q['portfolio']),None)
    if not p: return jsonify(error='Portfolio unavailable'),404
    pid=p['id']; action=q['action']
    reactions=action_available(p,'reactions')
    if action!='view' and not reactions: return jsonify(error='Reactions are private'),404
    with closing(db()) as c,c:
        engagement_tables(c)
        c.execute('BEGIN IMMEDIATE')
        visitor=engagement_visitor(c)
        count_view=action=='view'
        if action=='like':
            if visitor.startswith('account:') and c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,visitor[8:])).fetchone():
                return jsonify(error='You own this portfolio'),403
            change=c.execute('INSERT OR IGNORE INTO engagement_likes VALUES (?,?)',(pid,visitor)).rowcount
            record_change(c,pid,'likes',change)
            # A new like confirms a visit even if the separate view request failed.
            count_view=bool(change)
        elif action=='unlike':
            change=c.execute('DELETE FROM engagement_likes WHERE portfolio=? AND visitor=?',(pid,visitor)).rowcount
            record_change(c,pid,'likes',-change)
        if count_view:
            now=time.time()
            day=int(now//86400)
            last=c.execute('SELECT at FROM view_clock WHERE portfolio=? AND visitor=?',(pid,visitor)).fetchone()
            if last is None:
                # Legacy rows have UTC-day precision. Keep their counts and start a precise clock on the next visit.
                legacy=c.execute('SELECT MAX(day) FROM engagement_views WHERE portfolio=? AND visitor=?',(pid,visitor)).fetchone()[0]
                if legacy == day:
                    c.execute('INSERT INTO view_clock VALUES (?,?,?)',(pid,visitor,now))
                    last=(now,)
            if not last or now-last[0]>=86400:
                c.execute('INSERT OR REPLACE INTO view_clock VALUES (?,?,?)',(pid,visitor,now))
                c.execute('INSERT OR IGNORE INTO engagement_views VALUES (?,?,?)',(pid,visitor,day))
        return jsonify(engagement_stats(c,p,visitor) if reactions else {})

@app.put('/api/draft')
@protected
def draft():
    data=request.get_json(silent=True);
    if isinstance(data,dict) and isinstance(data.get('portfolios'),list) and all(isinstance(p,dict) for p in data['portfolios']):
        try:
            if not ftc_challenges.unique_claims(data['portfolios']):
                return jsonify(reason='team_number_taken',error='That team number is already in use in this FIRST program.'),409
        except (AttributeError,KeyError,TypeError):
            return jsonify(error='Invalid portfolio structure'),400
    if not valid_draft(data): return jsonify(error='Invalid portfolio structure'),400
    if not isinstance(data,dict) or not isinstance(data.get('portfolios'),list): return jsonify(error='Invalid portfolio'),400
    if len(json.dumps(data))>5_000_000: return jsonify(error='Draft too large; upload media separately'),400
    with closing(db()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        def read(key):
            row=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
            return json.loads(row[0]) if row else None
        if not is_owner():abort(403)
        if request.headers.get('X-Draft-Revision') != (draft_digest(read('draft')) or 'empty'): return jsonify(error='Draft changed elsewhere. Your edits are retained locally; export them before reloading.'),409
        platform_tables(c)
        if not ftc_challenges.unique_claims(data['portfolios']+(read('public') or {}).get('portfolios',[])):
            return jsonify(reason='team_number_taken',error='That team number is already in use in this FIRST program.'),409
        old={p['id']:p for p in (read('draft') or {}).get('portfolios',[])}
        if any(p['id'] not in old and c.execute('SELECT 1 FROM state WHERE name=?',('quarantine_'+p['id'],)).fetchone() for p in data['portfolios']):return jsonify(error='Removed portfolio cannot be recreated from a stale draft'),409
        incoming={p['id']:p for p in data['portfolios']}
        new_ftc=[p for pid,p in incoming.items() if pid not in old and p.get('template')=='ftc-team']
        if new_ftc and ftc_pilot.enabled():return jsonify(error='New FTC teams are paused during the closed pilot.'),403
        if new_ftc:
            owner_map=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
            if sum(p.get('template')=='ftc-team' and owner_map.get(p['id'],'owner')=='owner' for p in incoming.values())>1:
                return jsonify(error='Use FTC season archive for past seasons.'),409
            conflict=ftc_challenges.team_error(c,'owner',new_ftc[0],{'portfolios':list(old.values())})
            if conflict:return conflict
        for pid,previous in old.items():
            if pid in incoming and not ftc_challenges.same_team(previous,incoming[pid]):
                return jsonify(error='The registered FIRST program and team number cannot be changed here.'),409
            if previous.get('kind')=='group' and (error := changed_project_lock(c,previous,incoming.get(pid),'owner')):
                return jsonify(error=error),423
        example_id=request.headers.get('X-Example-Portfolio')
        if example_id is not None and (example_id in old or example_id not in incoming):
            abort(400)
        meta=read('portfolio_meta') or {}; now=datetime.now(timezone.utc).isoformat()
        for p in data['portfolios']:
            pid=p['id']; previous=old.get(pid)
            if previous is None:c.execute('INSERT OR IGNORE INTO portfolio_owners VALUES (?,?)',(pid,'owner'))
            entry=meta.setdefault(pid,{'created_at':now if previous is None else portfolio_created(pid),'updated_at':None})
            if previous is None:
                entry.pop('staff_example',None)
                if pid==example_id:entry['staff_example']=True
            if previous is None or content_digest(previous)!=content_digest(p): entry['updated_at']=now
        record_projects(c,read('draft'),data,'owner','Owner')
        for key,value in [('draft',data),('portfolio_meta',meta)]:
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(value)))
        result=portfolio_metadata(data,read('public'),meta)
    return jsonify(ok=True,metadata=result,revision=draft_digest(data))

def publishable_link(value):
    """Match the editor's HTTPS checks even when handling older drafts."""
    if not isinstance(value,str) or len(value)>2048 or not value.lower().startswith('https://'):
        return False
    if re.search(r'[\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]',value):
        return False
    try:
        parts=urlsplit(value)
        return bool(parts.hostname and parts.username is None and parts.password is None
                    and not re.search(r'[%\s]',parts.netloc) and parts.port!=0)
    except ValueError:
        return False


def sanitize_public(pfs,ids):
    for p in pfs:
        p.pop('offlineAt',None)
        hidden=set(p.get('hiddenSections',[]))
        p['projects']=[j for j in p.get('projects',[]) if j.get('onlinePublic')
                       and ('archive' if j.get('status') in ('completed','archived') else 'projects') not in hidden]
        projects={j['id'] for j in p['projects']}
        for key in ('goals','upcoming','interests','todos','finance','resources','music'):
            if key in hidden:
                p.pop('musicTracks' if key=='music' else key,None)
        for j in p['projects']: j['blocks']=[b for b in j.get('blocks',[]) if b.get('private') is False]
        p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i in ids]
        sanitize_job_settings(p)
        sanitize_courses(p)
        p['customSections']=[sec for sec in p.get('customSections',[]) if not sec.get('private',True) and sec['id'] not in hidden]
        for sec in p['customSections']:
            for entry in sec.get('items',[]):
                if entry.get('url') and not publishable_link(entry['url']):
                    entry['url']=''
            e=sec.get('engineering')
            if e and e['kind']=='bom' and e['hidePrices']:
                for row in e['rows']: row.pop('price',None)
        creative_library.filter_books(p,'publish')
        allowed={sec['id'] for sec in p['customSections']}
        p['sectionOrder']=[k for k in p.get('sectionOrder',[]) if not k.startswith('custom_') or k in allowed]
        p['customTitles']={k:v for k,v in p.get('customTitles',{}).items() if not k.startswith('custom_') or k in allowed}
        mods=p.get('modules',{})
        for key in ('finance','resources'):
            if not mods.get(key) or p.get(key+'Private',True) is not False: p.pop(key,None)
        if 'resources' in p:
            p['resources']=[item for item in p['resources'] if publishable_link(item.get('url'))]
        for mod,key in [('art','artworks'),('music','musicTracks'),('certs','certs'),('commissions','commissions')]:
            if not mods.get(mod) or key in hidden: p.pop(key,None)
        if not mods.get('todos') or p.get('todoSettings',{}).get('private',True): p['todos']=[]
        else: p['todos']=[t for t in p.get('todos',[]) if not t.get('projectId') or t['projectId'] in projects]
        sanitize_section_layout(p)

@app.route('/api/moderation-portfolios',methods=['GET','POST'])
def moderation_portfolios():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);actor,r=profile_actor(c)
        if not actor or (actor!='owner' and 'inbox' not in actor_info(c)[2]): abort(403)
        _,name,perms=actor_info(c)
        owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
        def can_remove(pid):return actor=='owner' or ('remove' in perms and owners.get(pid,'owner')!='owner' and not staff_access(c,owners.get(pid,'owner')))
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True);pid=q.get('portfolio') if isinstance(q,dict) else None
            force=isinstance(q,dict) and q.get('force') is True
            if not isinstance(pid,str) or q.get('confirm')!=('FORCE DELETE' if force else 'DELETE') or not isinstance(q.get('reason'),str) or not 1<=len(q['reason'].strip())<=1000:abort(400)
            c.execute('BEGIN IMMEDIATE');actor,name,perms=actor_info(c)
            owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
            if not actor or not can_remove(pid) or (force and actor!='owner'):abort(403)
            def snapshot(key):
                row=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone();return json.loads(row[0]) if row else {'portfolios':[]}
            d=snapshot('draft');public=snapshot('public');p=next((x for x in d.get('portfolios',[])+public.get('portfolios',[]) if x['id']==pid),None)
            if not p:abort(404)
            if not force and q.get('revision')!=project_revision(p):return jsonify(error='Portfolio changed; reopen review'),409
            if actor!='owner' and c.execute('SELECT 1 FROM moderation_cases WHERE portfolio=? AND resolved=0 AND handler IS NOT NULL AND handler!=? AND until>?',(pid,actor,time.time())).fetchone():return jsonify(error='Another manager is reviewing this portfolio'),409
            old=deepcopy(d)
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('quarantine_'+pid,json.dumps(p)))
            for state in (d,public):
                state['portfolios']=[x for x in state.get('portfolios',[]) if x['id']!=pid]
                for x in state['portfolios']:x['memberPortfolioIds']=[i for i in x.get('memberPortfolioIds',[]) if i!=pid]
                if state.get('activeId')==pid:state['activeId']=state['portfolios'][0]['id'] if state['portfolios'] else ''
            record_projects(c,old,d,actor,name)
            for key,value in [('draft',d),('public',public)]:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(value)))
            review_tables(c)
            for case_id, in c.execute('SELECT case_id FROM public_review_holds WHERE pid=?',(pid,)).fetchall():
                release_safety_hold(c,case_id)
            c.execute('DELETE FROM public_review_holds WHERE pid=?',(pid,))
            c.execute('UPDATE moderation_cases SET resolved=1 WHERE portfolio=?',(pid,))
            access_event(c,actor,('owner force removed ' if force else 'moderation removed ')+pid+' — '+q['reason'].strip());SYNC_CACHE.clear()
            return jsonify(ok=True)
        d=get('draft') or {};pub=(get('public') or {}).get('portfolios',[]);live={p['id'] for p in pub};d['portfolios']=d.get('portfolios',[])+[p for p in pub if p['id'] not in {x['id'] for x in d.get('portfolios',[])}]
        pid=request.args.get('portfolio');owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
        names=dict(c.execute('SELECT id,COALESCE(display,label) FROM access_keys'))
        usernames=dict(c.execute('SELECT kid,username FROM account_credentials'))
        report_protection_tables(c)
        if pid:
            p=next((p for p in d.get('portfolios',[]) if p['id']==pid),None)
            if not p: abort(404)
            access_event(c,actor,'moderation portfolio review '+pid)
            return jsonify(team_capacity=p.get('kind')=='group',portfolio=p,published=pid in live,can_remove=can_remove(pid),can_force=actor=='owner',revision=project_revision(p),can_protect=actor=='owner' or website_manager(c,actor),**report_summary(c,pid))
        if request.args.get('team_limits')=='1':
            support_tables(c)
            pending=set()
            for body, in c.execute("SELECT body FROM support_requests WHERE subject=? AND status='open'",(team_capacity.SUBJECT,)):
                if body.startswith('Team ID: '):
                    pending.add(body.split('\n',1)[0].removeprefix('Team ID: '))
            d['portfolios']=[p for p in d.get('portfolios',[]) if p.get('kind')=='group' and p['id'] in pending]
        return jsonify(portfolios=[dict(id=p['id'],title=p.get('banner',{}).get('title','Portfolio'),kind=p.get('kind'),published=p['id'] in live,legacy=p['id'] in owners and owners[p['id']] not in names and owners[p['id']]!='owner',creator=names.get(owners.get(p['id']),'Owner' if p['id'] not in owners else 'Unknown account'),creator_id=owners.get(p['id'],'owner'),username=usernames.get(owners.get(p['id']),''), **report_summary(c,p['id'])) for p in d.get('portfolios',[])])

def publication_error(pid,reason):
    review='/publication-language/'+pid if reason.startswith('These words are restricted') else None
    return jsonify(error=reason,language_review=review),423


@app.route('/api/my-publication',methods=['GET','POST'])
def my_publication():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);visibility_tables(c)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor: abort(403)
        d=get('draft') or {'portfolios':[]};public=get('public') or {'portfolios':[]};mine=profile_owned(c,actor,d);live={p['id']:p for p in public.get('portfolios',[])}
        preferences=read_preferences(c,actor)
        modes=dict(c.execute('SELECT pid,mode FROM portfolio_visibility'))
        if request.method=='GET':
            recency=discovery_portfolio_metadata(c)
            report_protection_tables(c);review_tables(c)
            protected={pid for pid, in c.execute('SELECT pid FROM portfolio_protection')}
            held={pid for pid, in c.execute('SELECT pid FROM public_review_holds')}
            required=offer_review.settings(c)['commission']
            decisions=offer_review.decisions(c,'commission') if required else {}
            def commission_state(pid):
                stamp=offer_review.commission_version(live.get(pid,{})) if required else ''
                return offer_review.status(decisions,pid,stamp) if stamp else ''
            return jsonify(focus=FOCUS,interest_groups=INTEREST_GROUPS,portfolios=[dict(template=p.get('template'),resume_audience=p.get('resumeAudience',''),commission_review=commission_state(p['id']),recent_opt_in=recency.get(p['id'],{}).get('recent_opt_in') is True,sections=p.get('discoverySections',[]),protected=p['id'] in protected,safety_review=p['id'] in held,id=p['id'],title=p.get('banner',{}).get('title','Portfolio'),kind=p.get('kind'),visibility=modes.get(p['id']),published=p['id'] in live and dropped_portfolios.is_live(live[p['id']]),offline_at=dropped_portfolios.deadline(live.get(p['id'],{})),revision=project_revision(p),focus=focus_status(p,preferences),projects=[dict(id=j['id'],title=j.get('title','Project'),published=dropped_portfolios.is_live(live.get(p['id'],{})) and any(x['id']==j['id'] for x in live.get(p['id'],{}).get('projects',[]))) for j in p.get('projects',[])]) for p in mine])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
        q=request.get_json(silent=True)
        if not isinstance(q,dict): abort(400)
        if q.get('action')=='unpublish_all':
            ids={p['id'] for p in mine}
            if ftc_pilot.enabled():
                for team_id in ids & ftc_pilot.scope(c)[0].keys():ftc_pilot.clear_approval(c,team_id)
            remember_discovery_dates(c,existing=[pid for pid in ids if pid in live and modes.get(pid)=='public'])
            for p in mine:
                p['onlinePublic']=False
                for j in p.get('projects',[]): j['onlinePublic']=False
            public['portfolios']=[p for p in public.get('portfolios',[]) if p['id'] not in ids]
            remaining={p['id'] for p in public['portfolios']}
            for p in public['portfolios']: p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i in remaining]
            meta=get('publication_meta') or {};meta.update(updated_at=datetime.now(timezone.utc).isoformat(),baseline=None)
            for k,v in [('draft',d),('public',public),('publication_meta',meta)]: c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))
            access_event(c,actor,'unpublish all owned portfolios')
            return jsonify(ok=True,draft_revision=draft_digest(d),revisions={p['id']:project_revision(p) for p in mine})
        pid=q.get('portfolio');p=next((x for x in mine if x['id']==pid),None)
        if not p: abort(403)
        if q.get('revision')!=project_revision(p): return jsonify(error='Draft changed; reopen publication manager'),409
        action=q.get('action');selected=q.get('projects',[])
        requested_mode=q.get('visibility')
        sections=p.get('discoverySections',[])
        if 'sections' in q:
            if action!='publish':abort(400)
            try:sections=normalize_preferences(q['sections'])
            except ValueError as exc:return jsonify(error=str(exc)),400
        allowed_modes=('public','members','private') if p.get('kind')=='group' else ('public','unlisted','private')
        if 'visibility' in q and (action!='publish' or requested_mode not in allowed_modes):abort(400)
        mode=modes.get(pid)
        recent_requested=q.get('recent_opt_in')
        if 'recent_opt_in' in q and (action not in ('publish','recent-setting') or type(recent_requested) is not bool
                                     or (requested_mode if requested_mode is not None else mode)!='public'):
            return jsonify(error='Recently added is available for public publications.'),400
        was_discoverable=pid in live and mode=='public'
        if action=='recent-setting':
            if not was_discoverable or type(recent_requested) is not bool:
                return jsonify(error='Publish globally before changing this setting.'),409
            remember_discovery_dates(c,existing=(pid,))
            set_recent_discovery(c,pid,recent_requested)
            access_event(c,actor,'updated Recently added setting '+pid)
            return jsonify(ok=True,recent_opt_in=recent_requested)
        if action=='identity':
            focus=q.get('focus')
            if not isinstance(focus,str) or focus not in FOCUS:abort(400)
            previous=deepcopy(p)
            p['contentFocus']=focus
            report_protection_tables(c)
            fresh_review_on_protected_edit(c,{'portfolios':[previous]},{'portfolios':[p]})
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('draft',json.dumps(d)))
            return jsonify(ok=True,focus=focus_status(p,preferences),revision=project_revision(p),draft_revision=draft_digest(d))
        if action=='save':
            if pid not in live: return jsonify(error='Portfolio is not published; use Publish first'),409
            previously_public={j['id'] for j in live[pid].get('projects',[])}
            selected=[j['id'] for j in p.get('projects',[]) if j['id'] in previously_public]
            action='publish'
        if action not in ('publish','unpublish') or not isinstance(selected,list) or any(not isinstance(x,str) or x not in {j['id'] for j in p.get('projects',[])} for x in selected): abort(400)
        if action=='publish':
            if ftc_pilot.enabled():
                if p.get('template')=='ftc-team':
                    if not ftc_pilot.supervision(c,pid):return jsonify(error='A confirmed coach is required before submitting a team summary.'),403
                    if not ftc_pilot.summary(p):return jsonify(error='Make the team summary visible and remove contact details.'),400
                elif p.get('template')=='ftc-archive':
                    return jsonify(error='FTC archives stay private during the pilot.'),403
            if p.get('template')=='resume' and (requested_mode is None or requested_mode not in ('public','unlisted','private')):
                return jsonify(error='Choose Public or Invite only before sharing this résumé.'),400
            if p.get('template')=='resume' and requested_mode in ('public','unlisted'):
                p['resumeAudience']=requested_mode
            status=focus_status(p,preferences)
            if not status['eligible']:return jsonify(error=' '.join(status['issues']),focus=status),409
            if guardian_restriction(c,actor,'publish'):
                return jsonify(error='Parental publishing protections are active.'),403
            if c.execute('SELECT 1 FROM project_holds WHERE portfolio=?',(pid,)).fetchone(): return jsonify(error='Portfolio has a held project; owner review required'),423
            snapshot=deepcopy(p);snapshot['onlinePublic']=True
            prior_deadline=dropped_portfolios.deadline(live.get(pid,{}))
            if snapshot.get('status')=='dropped' and prior_deadline and prior_deadline<=time.time():
                return jsonify(error='Change the portfolio from Dropped before publishing it again.'),409
            if 'sections' in q:snapshot['discoverySections']=sections
            snapshot['projects']=[j for j in snapshot.get('projects',[]) if j['id'] in selected]
            for j in snapshot['projects']: j['onlinePublic']=True
            if ftc_pilot.enabled() and p.get('template')=='ftc-team':
                snapshot=ftc_pilot.summary(snapshot)
                snapshot['onlinePublic']=True
            sanitize_public([snapshot],set(live)|{pid})
            violation=screen_publication(c,snapshot,actor,True,check_language=(requested_mode or mode)!='private')
            if violation:
                SYNC_CACHE.clear()
                return publication_error(pid,violation)
            dropped_portfolios.stamp(snapshot,live.get(pid),time.time())
            live[pid]=snapshot
            if 'sections' in q:p['discoverySections']=sections
            if requested_mode is not None and requested_mode!=mode:
                c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',
                          (pid,requested_mode,secrets.token_urlsafe(32)))
                mode=requested_mode
            if mode in ('public','unlisted'):mark_public_polls(c,pid,snapshot)
        else: live.pop(pid,None)
        if ftc_pilot.enabled() and p.get('template')=='ftc-team':
            ftc_pilot.clear_approval(c,pid)
        if was_discoverable:remember_discovery_dates(c,existing=(pid,))
        elif action=='publish' and mode=='public':remember_discovery_dates(c,newly_public=(pid,))
        if 'recent_opt_in' in q:set_recent_discovery(c,pid,recent_requested)
        p['onlinePublic']=action=='publish'
        for j in p.get('projects',[]): j['onlinePublic']=action=='publish' and j['id'] in selected
        public['portfolios']=list(live.values());ids=set(live)
        for x in public['portfolios']: x['memberPortfolioIds']=[i for i in x.get('memberPortfolioIds',[]) if i in ids]
        for k in ('title','subtitle','dark'):
            if k not in public and k in d: public[k]=d[k]
        meta=get('publication_meta') or {};meta.update(updated_at=datetime.now(timezone.utc).isoformat(),baseline=None)
        if action=='publish': meta['published_at']=meta['updated_at']
        for k,v in [('draft',d),('public',public),('publication_meta',meta)]: c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))
        access_event(c,actor,'personal publication '+action+' '+pid)
        SYNC_CACHE.clear()
        stamp=offer_review.commission_version(live[pid]) if action=='publish' and offer_review.settings(c)['commission'] else ''
        commission_review=offer_review.status(offer_review.decisions(c,'commission'),pid,stamp) if stamp else ''
        return jsonify(ok=True,revision=project_revision(p),draft_revision=draft_digest(d),visibility=mode,
                       sections=p.get('discoverySections',[]),commission_review=commission_review)

def recycle_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS portfolio_recycle (pid TEXT PRIMARY KEY,kid TEXT,deleted REAL,data TEXT)')
    if 'original_owner' not in {r[1] for r in c.execute('PRAGMA table_info(portfolio_recycle)')}:
        c.execute('ALTER TABLE portfolio_recycle ADD COLUMN original_owner TEXT')

def queue_removed_media(c,pid,owner,content,jid=None):
    """Only queue files attributed to this portfolio. Recheck live references at disposal."""
    refs=set()
    media_refs(content,refs)
    where='portfolio=?' if jid is None else 'portfolio=? AND project=?'
    args=(pid,) if jid is None else (pid,jid)
    for pair in c.execute('SELECT before_json,after_json FROM project_events WHERE '+where,args):
        for raw in pair:
            if raw:media_refs(json.loads(raw),refs)
    c.execute('DELETE FROM project_events WHERE '+where,args)
    workspace_tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS deleted_storage_queue (name TEXT PRIMARY KEY)')
    if jid is None:
        c.execute('INSERT OR IGNORE INTO deleted_storage_queue SELECT name FROM account_media WHERE team=?',(pid,))
    for name in refs:
        if valid_media_name(name):
            c.execute("""INSERT OR IGNORE INTO deleted_storage_queue SELECT name FROM account_media
                         WHERE name=? AND (team=? OR (kid=? AND team=''))""",(name,pid,owner))

def purge_recycled(c,pid):
    row=c.execute('SELECT data,COALESCE(original_owner,kid) FROM portfolio_recycle WHERE pid=?',(pid,)).fetchone()
    if not row:return
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ftc_awards'").fetchone():
        c.execute('DELETE FROM ftc_awards WHERE pid=?',(pid,))
    c.execute('DELETE FROM state WHERE name=?',('first-transferred:'+pid,))
    queue_removed_media(c,pid,row[1],json.loads(row[0]))
    c.execute('DELETE FROM state WHERE name=?',('recycle_'+pid,))
    c.execute('DELETE FROM portfolio_recycle WHERE pid=?',(pid,))

def expire_recycled(c):
    for pid, in c.execute('SELECT pid FROM portfolio_recycle WHERE deleted<=?',(time.time()-7*86400,)).fetchall():
        purge_recycled(c,pid)

@app.route('/api/recycle-bin',methods=['GET','POST'])
def recycle_bin():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);recycle_tables(c);c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        expire_recycled(c)
        if request.method=='GET':return jsonify(can_empty=actor=='owner',items=[dict(id=pid,title=json.loads(raw).get('banner',{}).get('title','Portfolio'),deleted=t) for pid,t,raw in c.execute('SELECT pid,deleted,data FROM portfolio_recycle WHERE kid=? ORDER BY deleted DESC',(actor,))])
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
        q=request.get_json(silent=True) or {};pid=q.get('id');action=q.get('action','restore')
        if action in ('purge','empty'):
            if q.get('confirm')!='DELETE':abort(400)
            if action=='empty' and actor!='owner':abort(403)
            rows=c.execute('SELECT pid FROM portfolio_recycle WHERE kid=?'+(' AND pid=?' if action=='purge' else ''),(actor,pid) if action=='purge' else (actor,)).fetchall()
            for (target,) in rows:
                purge_recycled(c,target)
                access_event(c,actor,'recycle permanently removed '+target)
            return jsonify(ok=True,removed=len(rows))
        if action!='restore':abort(400)
        row=c.execute('SELECT data,original_owner FROM portfolio_recycle WHERE pid=? AND kid=?',(pid,actor)).fetchone()
        if not row:abort(404)
        d=get('draft') or {'portfolios':[]};p=json.loads(row[0]);old=deepcopy(d)
        if any(x['id']==pid for x in d['portfolios']):abort(409)
        if actor!='owner' and not website_manager(c,actor):
            if at_creation_limit(c,actor,p,d):abort(409)
            if p.get('kind')=='group':
                teams=team_ids(d);limits=team_limits(c,r[0]);owned={x[0] for x in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(actor,))}
                if len(set(portfolio_roles(c,r)) & teams)>=limits['memberships'] or len(owned & teams)>=limits['created']:abort(409)
        p['onlinePublic']=False;p['memberPortfolioIds']=[]
        for x in p.get('projects',[]):x['onlinePublic']=False
        d['portfolios'].append(p)
        if not ftc_challenges.unique_claims(d['portfolios']+(get('public') or {}).get('portfolios',[])):abort(409,'This number is already registered in that FIRST program.')
        if not valid_draft(d) or len(json.dumps(d))>5000000:abort(413)
        if actor!='owner':
            owned=profile_owned(c,actor,old)+[p]
            if len(json.dumps(owned).encode())>1000000:abort(413)
        if ftc_pilot.enabled() and p.get('template')=='ftc-team':abort(403,'Team restoration requires a pilot review.')
        original_owner=row[1] or (actor if actor!='owner' else None)
        conflict=ftc_challenges.team_error(c,original_owner or 'owner',p,old)
        if conflict:return conflict
        if original_owner:c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(pid,original_owner))
        record_projects(c,old,d,actor,'Owner' if actor=='owner' else r[1]);c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('draft',json.dumps(d)))
        c.execute('DELETE FROM portfolio_recycle WHERE pid=?',(pid,));c.execute('DELETE FROM state WHERE name=?',('recycle_'+pid,));access_event(c,actor,'portfolio restored '+pid)
        return jsonify(ok=True)

@app.post('/api/delete-portfolio')
def delete_portfolio():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    q=request.get_json(silent=True) or {};pid=q.get('portfolio')
    if not isinstance(pid,str) or q.get('confirm')!='DELETE':abort(400)
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        if not actor:abort(403)
        d=get('draft') or {'portfolios':[]};public=get('public') or {'portfolios':[]}
        p=next((x for x in (d.get('portfolios',[]) if actor=='owner' else profile_owned(c,actor,d)) if x['id']==pid),None)
        if not p:abort(403)
        if q.get('draft_only') is True and any(x['id']==pid for x in public.get('portfolios',[])):return jsonify(error='Unpublish this portfolio before deleting its draft'),409
        if q.get('revision')!=project_revision(p):return jsonify(error='Portfolio changed; reopen deletion dialog'),409
        if actor!='owner' and c.execute('SELECT 1 FROM project_holds WHERE portfolio=?',(pid,)).fetchone():abort(423)
        if p.get('kind')=='group' and (error := changed_project_lock(c,p,None,actor)):
            return jsonify(error=error),423
        old=deepcopy(d)
        recycle_tables(c)
        c.execute('INSERT OR REPLACE INTO portfolio_recycle(pid,kid,deleted,data,original_owner) VALUES (?,?,?,?,(SELECT kid FROM portfolio_owners WHERE pid=?))',(pid,actor,time.time(),json.dumps(p),pid))
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('recycle_'+pid,json.dumps(p)))
        for state in (d,public):
            state['portfolios']=[x for x in state.get('portfolios',[]) if x['id']!=pid]
            for x in state['portfolios']:x['memberPortfolioIds']=[i for i in x.get('memberPortfolioIds',[]) if i!=pid]
            if state.get('activeId')==pid:state['activeId']=state['portfolios'][0]['id'] if state['portfolios'] else ''
        record_projects(c,old,d,actor,'Owner' if actor=='owner' else r[1])
        tables={n for n, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        ftc_pilot.forget(c,pid=pid)
        if 'ftc_awards' in tables:
            c.execute("DELETE FROM ftc_awards WHERE pid=? AND status='pending' AND number LIKE 'maker:%'",(pid,))
        for table in ('team_invites','portfolio_owners','portfolio_members','team_presentation','team_chat','team_announcements','team_reads','chat_cooldowns','chat_disabled','portfolio_visibility','favourites'):
            if table in tables and 'pid' in {row[1] for row in c.execute('PRAGMA table_info('+table+')')}:c.execute('DELETE FROM '+table+' WHERE pid=?',(pid,))
        for kid,raw in c.execute('SELECT id,portfolios FROM access_keys').fetchall():
            ids=json.loads(raw)
            if pid in ids:c.execute('UPDATE access_keys SET portfolios=? WHERE id=?',(json.dumps([i for i in ids if i!=pid]),kid))
        meta=get('publication_meta') or {};meta.update(updated_at=datetime.now(timezone.utc).isoformat(),baseline=None)
        for k,v in [('draft',d),('public',public),('publication_meta',meta)]:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))
        SYNC_CACHE.clear();access_event(c,actor,'portfolio deleted '+pid)
        return jsonify(ok=True,draft_revision=draft_digest(d))

@app.post('/api/publish')
@protected
def publish():
    d=get('draft');
    if not d: return jsonify(error='Save a draft first'),400
    baseline=draft_digest(d)
    with closing(db()) as c,c:
        platform_tables(c); owned={p['id'] for p in profile_owned(c,'owner',d)}
    existing=get('public') or {}; pfs=[p for p in d['portfolios'] if p['id'] in owned and p.get('onlinePublic')]; retained=[p for p in existing.get('portfolios',[]) if p['id'] not in owned]; ids={p['id'] for p in pfs+retained}
    sanitize_public(pfs,ids)
    public={k:d[k] for k in ('title','subtitle','dark') if k in d}; public['portfolios']=pfs+retained
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT value FROM state WHERE name=?',('draft',)).fetchone()
        if not row or draft_digest(json.loads(row[0]))!=baseline: return jsonify(error='Draft changed; retry publication'),409
        access_tables(c)
        for portfolio in pfs:
            status=focus_status(portfolio,read_preferences(c,'owner'))
            if not status['eligible']:return jsonify(error=' '.join(status['issues']),focus=status),409
            visibility_tables(c)
            visibility_row=c.execute('SELECT mode FROM portfolio_visibility WHERE pid=?',(portfolio['id'],)).fetchone()
            violation=screen_publication(c,portfolio,'owner',True,check_language=visibility_row!=('private',))
            if violation:
                SYNC_CACHE.clear()
                return publication_error(portfolio['id'],violation)
        visibility_tables(c)
        modes=dict(c.execute('SELECT pid,mode FROM portfolio_visibility'))
        for pf in pfs:
            if pf.get('template')=='resume' and modes.get(pf['id']) in ('public','unlisted') and pf.get('resumeAudience')!=modes[pf['id']]:
                return jsonify(error='Choose Public or Invite only in the résumé publishing settings.'),400
            if modes.get(pf['id']) in ('public','unlisted'):mark_public_polls(c,pf['id'],pf)
        row=c.execute('SELECT value FROM state WHERE name=?',('public',)).fetchone()
        old_public=(json.loads(row[0]) if row else {}).get('portfolios',[])
        previous={p['id']:p for p in old_public}
        for portfolio in pfs:
            dropped_portfolios.stamp(portfolio,previous.get(portfolio['id']),time.time())
        before={p['id'] for p in old_public if p['id'] in owned and modes.get(p['id'])=='public'}
        now_public={p['id'] for p in pfs if modes.get(p['id'])=='public' and dropped_portfolios.is_live(p)}
        remember_discovery_dates(c,existing=before,newly_public=now_public-before)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', ('public',json.dumps(public)))
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', ('publication_meta',json.dumps({'published_at':datetime.now(timezone.utc).isoformat(),'updated_at':datetime.now(timezone.utc).isoformat(),'baseline':baseline})))
    SYNC_CACHE.clear()
    return jsonify(ok=True)


def draft_digest(d):
    if not isinstance(d,dict): return None
    return hashlib.sha256(json.dumps({k:v for k,v in d.items() if k!='activeId'},sort_keys=True,ensure_ascii=False).encode()).hexdigest()

@app.get('/api/publication')
def publication():
    if not is_owner(): return jsonify(error='Owner login required'),403
    public=get('public') or {}; meta=get('publication_meta') or {}
    return jsonify(portfolios=[{'id':p['id'],'title':p.get('banner',{}).get('title','Portfolio'),'projects':[{'id':j['id'],'title':j.get('title','Project')} for j in p.get('projects',[])]} for p in public.get('portfolios',[]) if dropped_portfolios.is_live(p)], published_at=meta.get('published_at'),updated_at=meta.get('updated_at'),pending=not meta.get('baseline') or meta.get('baseline')!=draft_digest(get('draft')))

@app.post('/api/unpublish')
@protected
def unpublish():
    q=request.get_json(silent=True) or {}
    if not isinstance(q,dict): return jsonify(error='Invalid request'),400
    scope=q.get('scope'); pid=q.get('portfolio'); jid=q.get('project')
    if scope not in ('all','portfolio','project') or (scope!='all' and not isinstance(pid,str)) or (scope=='project' and not isinstance(jid,str)): return jsonify(error='Invalid selection'),400
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        def read(key):
            row=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone(); return json.loads(row[0]) if row else None
        public=read('public') or {'portfolios':[]}; draft=read('draft'); meta=read('publication_meta') or {}
        if request.headers.get('X-Draft-Revision') != (draft_digest(draft) or 'empty'): return jsonify(error='Draft changed elsewhere; reload before unpublishing'),409
        if scope=='all': public['portfolios']=[]
        elif scope=='portfolio': public['portfolios']=[p for p in public.get('portfolios',[]) if p['id']!=pid]
        else:
            for p in public.get('portfolios',[]):
                if p['id']==pid:
                    p['projects']=[j for j in p.get('projects',[]) if j['id']!=jid]
                    p['todos']=[t for t in p.get('todos',[]) if t.get('projectId')!=jid]
        ids={p['id'] for p in public.get('portfolios',[])}
        for p in public.get('portfolios',[]): p['memberPortfolioIds']=[i for i in p.get('memberPortfolioIds',[]) if i in ids]
        if draft:
            for p in draft.get('portfolios',[]):
                if scope=='all' or (scope=='portfolio' and p['id']==pid): p['onlinePublic']=False
                if scope=='project' and p['id']==pid:
                    for j in p.get('projects',[]):
                        if j['id']==jid: j['onlinePublic']=False
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('draft',json.dumps(draft)))
        meta['updated_at']=datetime.now(timezone.utc).isoformat(); meta['baseline']=None
        for key,value in [('public',public),('publication_meta',meta)]: c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(value)))
    return jsonify(ok=True,revision=draft_digest(draft) or 'empty')


@app.post('/api/logout')
def logout():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        if not owner_password_session(c):abort(403)
        sid=session['sid']
        c.execute('DELETE FROM state WHERE name IN (?,?,?)',('owner_session','idle_confirmed:'+sid,'idle_confirmed_at:'+sid))
        c.execute('DELETE FROM session_activity WHERE sid=?',(sid,))
    forget_youtube_analytics(sid)
    session.clear();app.logger.warning('Owner logout');return jsonify(ok=True)


BUCKET_FIELDS=('RAILWAY_BUCKET_NAME','ENDPOINT','REGION','ACCESS_KEY_ID','SECRET_ACCESS_KEY')
BUCKET_ENABLED=not LOCAL and any(os.environ.get(k) for k in BUCKET_FIELDS)
BUCKET_PREFIX='portfolio-media/'

@lru_cache(maxsize=1)
def bucket_client():
    import boto3
    from botocore.config import Config
    if not all(os.environ.get(k) for k in BUCKET_FIELDS):
        raise RuntimeError('Incomplete bucket configuration')
    endpoint=urlsplit(os.environ['ENDPOINT'])
    if endpoint.scheme!='https' or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
        raise RuntimeError('Bucket endpoint must be HTTPS')
    return boto3.client('s3',endpoint_url=os.environ['ENDPOINT'],region_name=os.environ['REGION'],aws_access_key_id=os.environ['ACCESS_KEY_ID'],aws_secret_access_key=os.environ['SECRET_ACCESS_KEY'],config=Config(signature_version='s3v4',s3={'addressing_style':'path'},connect_timeout=5,read_timeout=30,retries={'max_attempts':2}))

def bucket_name(): return os.environ['RAILWAY_BUCKET_NAME']

def bucket_failure():
    app.logger.warning('Bucket operation failed; check configuration and service status')
    return jsonify(error='Storage bucket unavailable; check Railway configuration'),503

@app.get('/api/storage-status')
def storage_status():
    if not is_owner(): abort(403)
    if not BUCKET_ENABLED: return jsonify(mode='local',connected=False)
    try:
        bucket_client().list_objects_v2(Bucket=bucket_name(),Prefix=BUCKET_PREFIX,MaxKeys=1)
        return jsonify(mode='bucket',connected=True)
    except Exception as exc:
        missing=[k for k in BUCKET_FIELDS if not os.environ.get(k)]
        code=type(exc).__name__
        if missing: code='MissingVariables'
        elif isinstance(exc,RuntimeError) and str(exc)=='Bucket endpoint must be HTTPS': code='InvalidHttpsEndpoint'
        elif isinstance(getattr(exc,'response',None),dict):
            raw=exc.response.get('Error',{}).get('Code','')
            if raw in {'AccessDenied','InvalidAccessKeyId','SignatureDoesNotMatch','NoSuchBucket','AuthorizationHeaderMalformed','InvalidRegion','InvalidRequest','PermanentRedirect','403','404','400','RequestTimeout','ServiceUnavailable','InternalError','NotImplemented'}: code=raw
        app.logger.warning('Bucket status diagnostic: %s',code)
        return jsonify(mode='bucket',connected=False,error='Storage bucket unavailable',diagnostic=code,missing_variables=missing),503

TYPES={'.jpg':('image','image/jpeg'),'.jpeg':('image','image/jpeg'),'.png':('image','image/png'),'.webp':('image','image/webp'),'.gif':('image','image/gif'),'.mp4':('video','video/mp4'),'.mov':('video','video/quicktime'),'.webm':('video','video/webm'),'.mp3':('audio','audio/mpeg'),'.wav':('audio','audio/wav'),'.ogg':('audio','audio/ogg'),'.m4a':('audio','audio/mp4'),'.flac':('audio','audio/flac'),'.pdf':('pdf','application/pdf')}
STORAGE_LOCK=RLock()
UPLOAD_PROCESSING=upload_processing.UploadProcessing()
def valid_media_name(name):
    return isinstance(name,str) and bool(re.fullmatch(r'[a-f0-9]{40}\.[a-z0-9]+',name)) and Path(name).suffix in TYPES

def storage_inventory():
    local={f.name:f.stat().st_size for f in MEDIA.iterdir() if valid_media_name(f.name) and f.is_file() and not f.is_symlink()}
    remote={}
    if BUCKET_ENABLED:
        for page in bucket_client().get_paginator('list_objects_v2').paginate(Bucket=bucket_name(),Prefix=BUCKET_PREFIX):
            for obj in page.get('Contents',[]):
                name=obj['Key'][len(BUCKET_PREFIX):]
                if valid_media_name(name): remote[name]=obj['Size']
    return local,remote

def upload_limits(): return {**UPLOAD_DEFAULTS,**(get('upload_limits') or {})}

@app.route('/api/upload-limits',methods=['GET','POST'])
def upload_limit_settings():
    if not is_owner(): abort(403)
    if request.method=='GET': return jsonify(upload_limits())
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
    q=request.get_json(silent=True)
    if not isinstance(q,dict) or set(q)!=set(UPLOAD_DEFAULTS) or any(type(v) is not int or not 0<=v<=MEDIA_FILE_MAX_MB for v in q.values()): return jsonify(error=f'Limits must be whole MB values from 0 to {MEDIA_FILE_MAX_MB}'),400
    with STORAGE_LOCK: put('upload_limits',q)
    return jsonify(ok=True)

def storage_limit(): return (get('storage_settings') or {}).get('limit_bytes',10_000_000_000)

def media_refs(v,refs):
    if isinstance(v,str):
        m=re.fullmatch(r'/media/[^/]+/([^/]+)',v)
        if m: refs.add(m.group(1))
    elif isinstance(v,dict):
        for x in v.values(): media_refs(x,refs)
    elif isinstance(v,list):
        for x in v: media_refs(x,refs)

def protected_media_refs(c):
    refs=set()
    for (raw,) in c.execute("SELECT value FROM state WHERE name IN ('draft','public') OR name LIKE 'quarantine_%' OR name LIKE 'recycle_%'"):
        media_refs(json.loads(raw),refs)
    for before,after in c.execute('SELECT before_json,after_json FROM project_events'):
        for raw in (before,after):
            if raw: media_refs(json.loads(raw),refs)
    profile_tables(c)
    for (raw,) in c.execute('SELECT data FROM personal_profiles'):media_refs(json.loads(raw),refs)
    return refs

@app.route('/api/media-cleanup',methods=['GET','POST'])
def media_cleanup():
    if request.method=='POST' and not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
    with STORAGE_LOCK, closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        c.execute('CREATE TABLE IF NOT EXISTS media_cleanup_pending (name TEXT PRIMARY KEY, since REAL NOT NULL)')
        c.execute("CREATE TRIGGER IF NOT EXISTS cleanup_reset_refs AFTER INSERT ON state WHEN NEW.name IN ('draft','public') OR NEW.name LIKE 'quarantine_%' OR NEW.name LIKE 'recycle_%' BEGIN DELETE FROM media_cleanup_pending WHERE instr(NEW.value,'/'||name||'\"')>0; END")
        c.execute('BEGIN IMMEDIATE')
        refs=protected_media_refs(c);now=time.time()
        rows=c.execute('SELECT name,kid,size,created,team FROM account_media').fetchall()
        roles=portfolio_roles(c,r) if r else {}
        eligible={n:(size,created) for n,k,size,created,t in rows if valid_media_name(n) and (actor=='owner' or (not t and k==actor) or (t and roles.get(t)=='Admin'))}
        for n in refs: c.execute('DELETE FROM media_cleanup_pending WHERE name=?',(n,))
        if actor=='owner':
            try:
                local,remote=storage_inventory()
                for n in set(local)|set(remote): eligible.setdefault(n,(max(local.get(n,0),remote.get(n,0)),now))
            except Exception: return bucket_failure()
        candidates=[]
        for n,(size,created) in eligible.items():
            if n in refs: continue
            c.execute('INSERT OR IGNORE INTO media_cleanup_pending VALUES (?,?)',(n,now))
            since=c.execute('SELECT since FROM media_cleanup_pending WHERE name=?',(n,)).fetchone()[0]
            candidates.append(dict(name=n,size=size,ready=now-since>=600))
        if request.method=='GET': return jsonify(files=candidates)
        q=request.get_json(silent=True) or {};names=q.get('names')
        if not isinstance(names,list) or len(names)>20 or any(not isinstance(n,str) for n in names): abort(400)
        force=q.get('force') is True
        if force and (actor!='owner' or q.get('confirm')!='DELETE'):abort(403)
        ready={x['name'] for x in candidates if x['ready'] or force};deleted=[];failed=[]
        for n in dict.fromkeys(names):
            if n not in ready: failed.append(n);continue
            try:
                f=MEDIA/n
                if f.is_symlink(): raise RuntimeError('Unexpected symlink')
                if BUCKET_ENABLED: bucket_client().delete_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+n)
                if f.exists(): f.unlink()
                c.execute('DELETE FROM account_media WHERE name=?',(n,));c.execute('DELETE FROM media_cleanup_pending WHERE name=?',(n,));deleted.append(n)
            except Exception: failed.append(n)
        return jsonify(deleted=deleted,failed=failed)

def storage_summary():
    local,remote=storage_inventory(); refs=set()
    media_refs(get('draft'),refs); media_refs(get('public'),refs)
    names=set(local)|set(remote)
    return dict(bucket_enabled=BUCKET_ENABLED,local_bytes=sum(local.values()),bucket_bytes=sum(remote.values()),database_limit_bytes=DATABASE_LIMIT_BYTES,database_bytes=store.database_bytes(),limit_bytes=storage_limit(),unique_bytes=sum(max(local.get(n,0),remote.get(n,0)) for n in names),local_count=len(local),bucket_count=len(remote),unused_count=len(names-refs),unused_bytes=sum(max(local.get(n,0),remote.get(n,0)) for n in names-refs),files=[dict(name=n,size=local[n],copied=n in remote) for n in sorted(local)],unused_files=sorted(names-refs)[:100])

@app.get('/api/media-library')
def media_library():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        allowed={n for n,k,t in c.execute('SELECT name,kid,team FROM account_media') if (not t and k==actor) or (t and r and portfolio_roles(c,r).get(t) in ('Admin','Member','Collaborator'))}
    try:
        with STORAGE_LOCK:
            local,remote=storage_inventory(); refs=set(); media_refs(get('draft'),refs); media_refs(get('public'),refs)
            return jsonify(files=[dict(url='/media/'+TYPES[Path(n).suffix][0]+'/'+n,name=n,size=max(local.get(n,0),remote.get(n,0)),used=n in refs) for n in sorted(set(local)|set(remote)) if actor=='owner' or n in allowed])
    except Exception: return bucket_failure()

@app.get('/api/storage-manager')
def storage_manager():
    if not is_owner(): abort(403)
    try:
        with STORAGE_LOCK: return jsonify(storage_summary())
    except Exception: return bucket_failure()

@app.post('/api/storage-manager')
@protected
def storage_action():
    q=request.get_json(silent=True)
    if not isinstance(q,dict): return jsonify(error='Invalid request'),400
    action=q.get('action')
    with STORAGE_LOCK:
        if action=='limit':
            limit=q.get('limit_bytes')
            if type(limit) is not int or not 1_000_000<=limit<=1_000_000_000_000: return jsonify(error='Limit must be between 1 MB and 1 TB'),400
            return jsonify(error='Change total capacity in the verified Storage allocation panel.'),403
        name=q.get('name')
        if action not in ('copy','remove_local') or not valid_media_name(name) or not BUCKET_ENABLED: return jsonify(error='Invalid migration request'),400
        f=MEDIA/name
        if not f.is_file() or f.is_symlink(): return jsonify(error='Local file not found'),404
        try:
            client=bucket_client(); key=BUCKET_PREFIX+name
            local,remote=storage_inventory()
            if action=='copy' and name not in remote:
                if sum(remote.values())+f.stat().st_size>storage_limit(): return jsonify(error='Bucket storage limit reached'),409
                client.upload_file(str(f),bucket_name(),key,ExtraArgs={'ContentType':TYPES[f.suffix][1],'CacheControl':'private, no-store'})
            elif name not in remote: return jsonify(error='Copy to bucket first'),409
            with f.open('rb') as source:
                digest=hashlib.file_digest(source,'sha256').digest()
            body=client.get_object(Bucket=bucket_name(),Key=key)['Body']; check=hashlib.sha256()
            try:
                for chunk in iter(lambda:body.read(1024*1024),b''): check.update(chunk)
            finally: body.close()
            if not secrets.compare_digest(digest,check.digest()): return jsonify(error='Integrity mismatch; local copy retained'),409
            if action=='remove_local': f.unlink()
            return jsonify(ok=True,verified=True)
        except Exception: return bucket_failure()

@app.post('/api/media')
def upload():
    if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()): abort(403)
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);actor,r=profile_actor(c)
        if not actor: abort(403)
        storage_capacity.pause_writes(c)
        limits=account_upload_allowance(c,actor)['limits']
        budget=storage_capacity.state_value(c,'upload_processing_mb',upload_processing.DEFAULT_PROCESSING_MB)
    cap_bytes=max(limits.values())*1_000_000+256*1024
    request.max_content_length=cap_bytes
    length=request.content_length
    if length is not None and length>cap_bytes:abort(413)
    if not UPLOAD_PROCESSING.acquire(actor,length if length is not None else cap_bytes,budget):
        return jsonify(error='Upload processing is busy. Try again shortly.'),429,{'Retry-After':'10'}
    try:
        return process_upload(actor,limits)
    finally:
        UPLOAD_PROCESSING.release(actor)


def process_upload(actor,limits):
    request.max_form_parts=8
    if request.mimetype!='multipart/form-data':abort(415)
    if set(request.files)!={'file'} or len(request.files.getlist('file'))!=1 or set(request.form)-{'avatar','team'} or any(len(request.form.getlist(k))!=1 for k in request.form):abort(400)
    team=request.form.get('team','')
    if team:
        with closing(db()) as c,c:
            if team not in team_ids(get('draft')) or (actor!='owner' and portfolio_roles(c,access_identity(c)).get(team)!='Admin'):
                return jsonify(error='Team upload not authorized'),403
    f=request.files.get('file'); ext=Path(f.filename or '').suffix.lower() if f else ''
    if ext not in TYPES: return jsonify(error='Unsupported file format'),400
    f.stream.seek(0,2);size=f.stream.tell();f.stream.seek(0)
    cap_mb=limits[TYPES[ext][0]]
    g.original_upload_size=size
    if not cap_mb or size>cap_mb*1_000_000:return jsonify(error=f'File exceeds the {cap_mb} MB upload limit' if cap_mb else 'This file type is disabled for uploads.'),413
    if request.form.get('avatar')=='1':
        if team or TYPES[ext][0]!='image' or size>10000000:return jsonify(error='Profile photo must be an image of at most 10 MB'),413

    head=f.stream.read(64); f.stream.seek(0)
    if not matches_upload(ext,head): return jsonify(error='File content does not match extension'),400
    upload_scan.scan_upload(f, cap_mb*1_000_000)
    if TYPES[ext][0]=='image':
        from PIL import Image, UnidentifiedImageError
        expected={'.jpg':'JPEG','.jpeg':'JPEG','.png':'PNG','.webp':'WEBP','.gif':'GIF'}[ext]
        try:
            with Image.open(f.stream,formats=[expected]) as image:
                if image.width*image.height>40_000_000:return jsonify(error='Image exceeds the 40 megapixel limit'),413
                image.verify()
        except (UnidentifiedImageError,OSError,SyntaxError,ValueError,Image.DecompressionBombError):
            return jsonify(error='Image could not be verified'),400
        finally:
            f.stream.seek(0)
        try:
            text = image_text(f.stream, expected)
        except OCRUnavailable:
            return jsonify(error='Image text scanning is temporarily unavailable. Please try uploading again.'),503
        if text:
            with closing(db()) as c:
                digests = {row[0] for row in c.execute('SELECT digest FROM access_keys')}
            if credential_location(text, digests):
                return jsonify(error='This image appears to show a credential. Remove it from the image and upload it again.'),422
        from portfolio_hub.features.upload_images import clean_image
        try:
            sanitized=clean_image(f.stream,ext)
        except (ValueError,TypeError,OverflowError,OSError,SyntaxError,Image.DecompressionBombError):
            return jsonify(error='Choose a readable photo or a smaller animation.'),400
        with sanitized:
            return store_upload(FileStorage(stream=sanitized,filename='clean'+ext),ext,actor,team)
    if ext=='.mov':
        cap=limits['video']*1_000_000
        if not MOV_LOCK.acquire(blocking=False):return jsonify(error='Video converter busy; try again shortly'),429
        try:
            import imageio_ffmpeg
            with tempfile.TemporaryDirectory() as tmp:
                src=Path(tmp)/'input.mov';dst=Path(tmp)/'output.mp4';f.save(src)
                cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-v','error','-y','-threads','1','-protocol_whitelist','file','-f','mov','-enable_drefs','0','-i',str(src),'-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-map_chapters','-1','-vf',"scale=w='min(1920,iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",'-c:v','libx264','-preset','veryfast','-crf','23','-pix_fmt','yuv420p','-threads','2','-c:a','aac','-b:a','128k','-movflags','+faststart','-fs',str(cap+1),str(dst)]
                from portfolio_hub.web.tour_video import media_environment
                result=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180,env=media_environment())
                if result.returncode or not dst.exists() or dst.stat().st_size>=cap:return jsonify(error='MOV conversion failed or exceeded video limit; export as MP4 and retry'),422
                # Reject output cut short by ffmpeg size limit (near-cap outputs conservatively rejected).
                if dst.stat().st_size>cap-65536:return jsonify(error='Converted video too large'),413
                with dst.open('rb') as stream:
                    converted=FileStorage(stream=stream,filename='converted.mp4')
                    upload_scan.scan_upload(converted,cap)
                    return store_upload(converted,'.mp4',actor,team)
        except (OSError,ImportError,RuntimeError,subprocess.TimeoutExpired):return jsonify(error='Video conversion unavailable or timed out; export as MP4 and retry'),422
        finally:MOV_LOCK.release()
    return store_upload(f,ext,actor,team)


def upload_gate(c,actor,team,size,kind):
    if actor!='owner' and account_preset(c,actor)==first_roles.MEMBER:
        return jsonify(error='FIRST member accounts can publish text and links without file storage.'),403
    cap=account_upload_allowance(c,actor)['limits'][kind]
    if cap==0 or max(size,g.get('original_upload_size',0))>cap*1_000_000:
        return jsonify(error='Upload exceeds the current limit.'),413
    if request.form.get('avatar')=='1' and size>10_000_000:
        return jsonify(error='Profile photo exceeds the size limit.'),413
    identity=profile_actor(c)
    if identity[0]!=actor: return jsonify(error='Session unavailable'),403
    storage_capacity.pause_writes(c)
    if team:
        team_quota_tables(c)
        if team not in team_ids(storage_capacity.state_value(c,'draft',{})) or (actor!='owner' and portfolio_roles(c,identity[1]).get(team)!='Admin'): return jsonify(error='Team upload not authorized'),403
        host=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(team,)).fetchone()
        used=c.execute('SELECT COALESCE(SUM(size),0) FROM account_media WHERE team=?',(team,)).fetchone()[0]
        if host and not storage_plan_bonus(c,'team',team) and not c.execute('SELECT 1 FROM team_quota_overrides WHERE pid=?',(team,)).fetchone():
            plan=active_plan(c,host[0])
            pool,hosting=pooled_usage(c,host[0])
            if not includes_unlimited_workspaces(c,host[0],plan) and not used and hosting>=2:return jsonify(error='Free plans can host storage for two teams.'),413
            if plan not in COMBINED_PLANS and not (plan=='free' and verified_pool(c,host[0])):used=pool
        available=max(0,team_quota_mb(c,team)*1_000_000-used)
        if host and active_plan(c,host[0])=='free' and verified_pool(c,host[0]):
            personal=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",host).fetchone()[0]
            total=personal+pooled_usage(c,host[0])[0]
            available=min(available,max(0,VERIFIED_CREATOR_POOL_BYTES-total))
        if size>available:return jsonify(error=f'Team storage has {available/1e6:.2f} MB left.'),413
    if not team and actor!='owner':
        used=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(actor,)).fetchone()[0]
        available=max(0,account_quota(c,actor)-used)
        if size>available:return jsonify(error=f'Personal storage has {available/1e6:.2f} MB left.'),413
    return None


def discard_uncommitted(name):
    try:
        with closing(db()) as c,c:
            if c.execute('SELECT 1 FROM account_media WHERE name=?',(name,)).fetchone():return
            c.execute('CREATE TABLE IF NOT EXISTS deleted_storage_queue (name TEXT PRIMARY KEY)')
            c.execute('INSERT OR IGNORE INTO deleted_storage_queue VALUES (?)',(name,))
        if BUCKET_ENABLED:
            bucket_client().delete_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+name)
        else:
            (MEDIA/name).unlink(missing_ok=True)
        with closing(db()) as c,c:
            c.execute('DELETE FROM deleted_storage_queue WHERE name=?',(name,))
    except Exception:
        app.logger.warning('Uncommitted file cleanup deferred')


def store_upload(f,ext,actor,team):
    kind,mime=TYPES[ext]
    name=secrets.token_hex(20)+ext
    if ext=='.pdf':
        from portfolio_hub.features import document_language
        with closing(db()) as doc_db,doc_db:
            public_language.tables(doc_db)
            doc_rules=public_language.rules(doc_db)
        pdf_hits=document_language.scan(f.stream,doc_rules)
    f.stream.seek(0,2)
    size=f.stream.tell()
    f.stream.seek(0)
    if not size: return jsonify(error='Empty upload'),400
    with closing(db()) as c,c:
        access_tables(c)
        workspace_tables(c)
        if denied:=upload_gate(c,actor,team,size,kind):return denied
        host=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(team,)).fetchone() if team else None
        before=c.execute('SELECT COALESCE(SUM(size),0) FROM account_media').fetchone()[0]
    # The unguessable object is not readable through /media until the commit.
    staged=False
    try:
        local,remote=storage_inventory()
        actual=sum(max(local.get(n,0),remote.get(n,0)) for n in set(local)|set(remote))
        if actual+size>storage_capacity.policy_limit(storage_limit(),100,get('storage_host_capacity')):
            return jsonify(error='Storage limit reached'),409
        staged=True
        if BUCKET_ENABLED:
            bucket_client().upload_fileobj(f.stream,bucket_name(),BUCKET_PREFIX+name,ExtraArgs={'ContentType':mime,'CacheControl':'private, no-store'})
        else:f.save(MEDIA/name)
        # Re-read all authorities after network IO, under the same lock as the insert.
        with RESET_LOCK,STORAGE_LOCK,closing(db()) as c,c:
            if (rejected:=maintenance_rejection(reset_state(),False)) is not None:return rejected
            c.execute('BEGIN IMMEDIATE')
            if denied:=upload_gate(c,actor,team,size,kind):return denied
            if team and c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(team,)).fetchone()!=host:
                return jsonify(error='Team ownership changed. Check storage and retry.'),409
            limit=storage_capacity.state_value(c,'storage_settings',{}).get('limit_bytes',10_000_000_000)
            ceiling=storage_capacity.state_value(c,'storage_host_capacity')
            now_used=c.execute('SELECT COALESCE(SUM(size),0) FROM account_media').fetchone()[0]
            if max(actual-before,0)+now_used+size>storage_capacity.policy_limit(limit,100,ceiling):
                return jsonify(error='Storage limit reached'),409
            c.execute('INSERT INTO account_media(name,kid,size,created,team) VALUES (?,?,?,?,?)',(name,actor,size,time.time(),team))
            if ext=='.pdf':
                c.execute('INSERT INTO language_documents VALUES (?,?,?)',(name,public_language.rules_id(doc_rules),pdf_hits))
        staged=False
    except storage_capacity.StorageAllocationConflict:
        raise
    except Exception:
        return bucket_failure()
    finally:
        if staged:discard_uncommitted(name)
    return jsonify(url=f'/media/{kind}/{name}',kind=kind)

@app.get('/media/<kind>/<name>')
def media(kind,name):
    if not re.fullmatch(r'[a-f0-9]{40}\.[a-z0-9]+',name): abort(404)
    typ=TYPES.get(Path(name).suffix)
    if not typ or typ[0]!=kind: abort(404)
    url=f'/media/{kind}/{name}'
    attachment=request.args.get('download')=='1'
    deadline=None
    if attachment:
        pid=request.args.get('portfolio','')
        with closing(db()) as c,c:
            portfolio=next((p for p in visible_snapshot(c)['portfolios'] if p['id']==pid),None)
            if not portfolio or not media_downloads.allowed(portfolio,url):abort(404)
            deadline=dropped_portfolios.deadline(portfolio)
    def contains(v):
        if isinstance(v,str): return v==url
        if isinstance(v,list): return any(contains(x) for x in v)
        if isinstance(v,dict): return any(contains(x) for x in v.values())
        return False
    avatar_visible=False
    if kind=='image' and not attachment:
        with closing(db()) as c,c:
            access_tables(c);profile_tables(c);actor,r=profile_actor(c)
            for kid,raw in c.execute('SELECT kid,data FROM personal_profiles'):
                if url in (json.loads(raw).get('avatar'),json.loads(raw).get('banner')) and profile_name(c,kid) and account_status(c,kid)=='Active' and profile_visible(c,kid,actor,r):
                    avatar_visible=True;break
    public_data=visible_snapshot() if not attachment and not is_owner() and not avatar_visible else {}
    private_book_image=kind=='image' and creative_library.account_image(public_data.get('portfolios',[]),url)
    public_sources=[p for p in public_data.get('portfolios',[]) if contains(p)]
    grant_sources={p['id'] for p in public_sources if p['id'] in session.get('portfolio_grants',{})}
    private_share=False
    if grant_sources:
        with closing(db()) as c:
            private_share=any(not c.execute("SELECT 1 FROM portfolio_visibility WHERE pid=? AND mode='public'",(pid,)).fetchone()
                              for pid in grant_sources)
    deadlines=[dropped_portfolios.deadline(p) for p in public_sources]
    if deadlines and all(value is not None for value in deadlines):
        deadline=max(deadlines)
    if not attachment and not is_owner() and not avatar_visible and not public_sources:
        with closing(db()) as c,c:
            access_tables(c);platform_tables(c);r=access_identity(c)
            workspace_tables(c)
            if r:
                profile_review.tables(c)
                if c.execute('SELECT 1 FROM sensitive_portfolios LIMIT 1').fetchone():
                    safety_tables(c)
                    if not age_access(c,r[0]):
                        marked={pid for pid, in c.execute('SELECT pid FROM sensitive_portfolios')}
                        if any(p['id'] in marked and contains(p) for key in ('draft','public')
                               for p in (get(key) or {}).get('portfolios',[])):abort(404)
            if not r or (not contains(scoped_draft(r)) and not (website_manager(c,r[0]) and contains(get('draft'))) and not any((not t and k==r[0]) or (t and portfolio_roles(c,r).get(t) in ('Admin','Member','Collaborator')) for k,t in c.execute('SELECT kid,team FROM account_media WHERE name=?',(name,)))): abort(404)
    if (MEDIA/name).is_symlink():abort(404)
    if (MEDIA/name).is_file():
        response=send_from_directory(MEDIA,name,mimetype=typ[1],conditional=True,as_attachment=attachment)
        if attachment:response.headers['Cache-Control']='private, no-store'
        return response
    if not BUCKET_ENABLED: abort(404)
    expires_in=60 if attachment else 900
    if deadline is not None:
        expires_in=min(expires_in,math.floor(deadline-time.time()))
        if expires_in<=0:abort(404)
    try:
        params={'Bucket':bucket_name(),'Key':BUCKET_PREFIX+name}
        if (private_book_image or attachment or avatar_visible or not public_sources or session.get('access_sid')
                or session.get('reader_session') or private_share):
            if request.headers.get('Range'):
                if not re.fullmatch(r'bytes=(?:[0-9]{1,18}-[0-9]{0,18}|-[0-9]{1,18})',request.headers['Range']):abort(416)
                params['Range']=request.headers['Range']
            obj=bucket_client().get_object(**params)
            stream=obj['Body']
            response=Response(stream.iter_chunks(64*1024),status=206 if obj.get('ContentRange') else 200,mimetype=typ[1])
            if obj.get('ContentRange'):response.headers['Content-Range']=obj['ContentRange']
            response.headers['Accept-Ranges']='bytes'
            if attachment:response.headers['Content-Disposition']='attachment; filename="'+name+'"'
            response.call_on_close(stream.close)
            response.content_length=obj['ContentLength']
            return response
        signed=bucket_client().generate_presigned_url('get_object',Params=params,ExpiresIn=expires_in)
        return redirect(signed,code=302)
    except HTTPException:raise
    except Exception: return bucket_failure()


# Database-only disaster recovery. Inspection never writes to the live database.
BACKUP_LOCK=Lock()


@app.get('/account-erasure-register')
@protected
def download_erasure_register():
    if not owner_recent():abort(403)
    with closing(db()) as c,c:
        access_tables(c)
        register=erasure_register.snapshot(c)
    response=jsonify(register)
    response.headers['Content-Disposition']='attachment; filename="nexovia-erasure-register.json"'
    response.headers['Cache-Control']='no-store'
    return response


@app.post('/api/database-backup')
@protected
def database_backup():
    from backup_crypto import BackupLimit, pack

    if not owner_recent():
        return jsonify(error='Verify your authenticator again before exporting a backup.'),403
    body=request.get_json(silent=True) or {}
    password=body.get('passphrase') if isinstance(body,dict) else None
    if not isinstance(password,str) or not 16<=len(password)<=256:
        return jsonify(error='Backup passphrase must contain 16–256 characters'),400
    if not BACKUP_LOCK.acquire(blocking=False):
        return jsonify(error='A database backup operation is already running'),429
    archive=None
    try:
        archive=tempfile.TemporaryFile(mode='w+b')
        with tempfile.TemporaryDirectory() as work:
            snapshot=Path(work)/'portfolio.sqlite3'
            store.snapshot(snapshot)
            with snapshot.open('rb') as raw:
                pack(raw,archive,password,bind_host=True)
        archive.seek(0)
        stamp=datetime.now(timezone.utc).strftime('%Y-%m-%d_%H-%M-%S')
        response=send_file(archive,mimetype='application/octet-stream',as_attachment=True,
                           download_name=f'nexovia-database-{stamp}.phbackup')
        email_alert('backup_completed')
        return response
    except BackupLimit as exc:
        archive.close()
        return jsonify(error=str(exc)),413
    except Exception:
        if archive is not None:archive.close()
        app.logger.exception('Database backup failed')
        email_alert('backup_failed')
        return jsonify(error='Database backup failed'),500
    finally:
        BACKUP_LOCK.release()


@app.post('/api/database-backup-inspect')
@protected
def database_backup_inspect():
    import gzip
    import zlib
    from cryptography.exceptions import InvalidTag
    from cryptography.fernet import InvalidToken
    from backup_crypto import BackupLimit, MAX_ARCHIVE, unpack
    from portfolio_hub.backup import check_sqlite_file

    if not owner_recent():
        return jsonify(error='Verify your authenticator again before checking a backup.'),403
    request.max_content_length=MAX_ARCHIVE+64*1024
    request.max_form_parts=3
    if not BACKUP_LOCK.acquire(blocking=False):
        return jsonify(error='A database backup operation is already running'),429
    try:
        password=request.form.get('passphrase','')
        upload=request.files.get('backup')
        if not upload or not 16<=len(password)<=256:
            return jsonify(error='Choose or paste a backup and enter its passphrase.'),400
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'inspection.data'
            with path.open('wb') as output:
                engine,size=unpack(upload.stream,output,password,expanded_limit=512*1024**2)
            if engine=='sqlite':
                check_sqlite_file(path)
        return jsonify(engine=engine,expanded_bytes=size,sqlite_checked=engine=='sqlite')
    except BackupLimit:
        return jsonify(error='This backup is too large for online inspection. Use the offline recovery tool.'),413
    except (InvalidTag,InvalidToken,ValueError,EOFError,gzip.BadGzipFile,zlib.error,sqlite3.DatabaseError):
        return jsonify(error='The backup could not be verified. Check the passphrase and use an original archive.'),400
    finally:
        BACKUP_LOCK.release()


@app.post('/api/backup')
@protected
def backup():
    return jsonify(error='Legacy unencrypted backup disabled; use encrypted database backup'),410


MAINTENANCE_START=Lock()
MAINTENANCE_STARTED=False

def maintenance_tables(c):
    workspace_tables(c);deletion_tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS auto_cleanup_queue (name TEXT PRIMARY KEY, since REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS maintenance_log (at REAL, removed INTEGER, bytes INTEGER, failed INTEGER)')
    c.execute("CREATE TRIGGER IF NOT EXISTS auto_cleanup_reset AFTER INSERT ON state WHEN NEW.name IN ('draft','public') OR NEW.name LIKE 'quarantine_%' OR NEW.name LIKE 'recycle_%' BEGIN DELETE FROM auto_cleanup_queue WHERE instr(NEW.value,'/'||name)>0; END")
    c.execute("CREATE TRIGGER IF NOT EXISTS auto_cleanup_reset_update AFTER UPDATE ON state WHEN NEW.name IN ('draft','public') OR NEW.name LIKE 'quarantine_%' OR NEW.name LIKE 'recycle_%' BEGIN DELETE FROM auto_cleanup_queue WHERE instr(NEW.value,'/'||name)>0; END")

def maintenance_config(c):
    row=c.execute("SELECT value FROM state WHERE name='maintenance_config'").fetchone()
    return json.loads(row[0]) if row else {'enabled':True,'hours':24}

def maintenance_pass():
    with RESET_LOCK:
        if reset_state()['phase']=='locked':return
        return maintenance_pass_unlocked()
from portfolio_hub.features import dormancy

def dormant_creator_eligible(c,kid):
    from portfolio_hub.features.membership import active_plan, scheduled_plan
    now=time.time()
    return (not account_overrides(c,kid).get('staff') and active_plan(c,kid,now)=='free'
            and not scheduled_plan(c,kid,now))

def maintenance_pass_unlocked():
    with STORAGE_LOCK, closing(db()) as c,c:
        maintenance_tables(c);access_tables(c);c.execute('BEGIN IMMEDIATE')
        platform_tables(c);social_tables(c);moderation_chat_tables(c)
        outreach.cleanup(c,app.secret_key)
        for name,raw in c.execute("SELECT name,value FROM state WHERE name LIKE 'webauthn:%'").fetchall():
            if json.loads(raw)['expires']<=time.time():c.execute('DELETE FROM state WHERE name=?',(name,))
        chat_language.tables(c)
        chat_language.restore_expired(c,time.time())
        finish_deletions(c)
        from portfolio_hub.features.membership import tables as membership_tables
        membership_tables(c)
        with app.app_context():
            for kid in dormancy.due(c,time.time(),dormant_creator_eligible):
                erase_creator_account(c,kid,reason='inactive')
            birthday_rotation.rotate_batch(c)
        c.execute('CREATE TABLE IF NOT EXISTS deleted_storage_queue (name TEXT PRIMARY KEY)')
        recycle_tables(c)
        expire_recycled(c)
        cfg=maintenance_config(c)
        pending=c.execute('SELECT name FROM deleted_storage_queue').fetchall()
        if not pending and not cfg['enabled']:return
        refs=protected_media_refs(c)
        documents=c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='language_documents'").fetchone()
        attempts=0
        for n, in pending:
            if n in refs or not valid_media_name(n):continue
            if attempts>=50:break
            attempts+=1
            try:
                f=MEDIA/n
                if f.is_symlink():raise RuntimeError('Unexpected symlink')
                if BUCKET_ENABLED:bucket_client().delete_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+n)
                if f.exists():f.unlink()
                if documents:c.execute('DELETE FROM language_documents WHERE name=?',(n,))
                c.execute('DELETE FROM account_media WHERE name=?',(n,));c.execute('DELETE FROM deleted_storage_queue WHERE name=?',(n,))
            except Exception:app.logger.warning('Deleted account media cleanup will retry')
        if not cfg['enabled']:return
        now=time.time()
        rows=c.execute('SELECT name,size,created FROM account_media').fetchall()
        for n in refs:c.execute('DELETE FROM auto_cleanup_queue WHERE name=?',(n,))
        for n,size,created in rows:
            if valid_media_name(n) and n not in refs:c.execute('INSERT OR IGNORE INTO auto_cleanup_queue VALUES (?,?)',(n,now))
        removed=total=failed=0
        for n,size in c.execute('SELECT a.name,a.size FROM account_media a JOIN auto_cleanup_queue q ON q.name=a.name WHERE q.since<=? AND a.created<=? LIMIT 10',(now-cfg['hours']*3600,now-cfg['hours']*3600)).fetchall():
            if n in refs or not valid_media_name(n):continue
            try:
                f=MEDIA/n
                if f.is_symlink():raise RuntimeError('Unexpected symlink')
                if BUCKET_ENABLED:bucket_client().delete_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+n)
                if f.exists():f.unlink()
                c.execute('DELETE FROM account_media WHERE name=?',(n,));c.execute('DELETE FROM auto_cleanup_queue WHERE name=?',(n,));removed+=1;total+=size
            except Exception:failed+=1
        c.execute('INSERT INTO maintenance_log VALUES (?,?,?,?)',(now,removed,total,failed))
        c.execute('DELETE FROM maintenance_log WHERE at<?',(now-30*86400,))

DELETION_MAIL_WAKE=Event()

@app.after_request
def wake_deletion_mail(response):
    if getattr(g,'deletion_email_queued',False) and response.status_code<400:
        DELETION_MAIL_WAKE.set()
    return response

def refresh_language_documents():
    from portfolio_hub.features import document_language
    with closing(db()) as c,c:
        public_language.tables(c)
        workspace_tables(c)
        words=public_language.rules(c)
        stamp=public_language.rules_id(words)
        rows=c.execute("""SELECT a.name,a.size FROM account_media a
            LEFT JOIN language_documents d ON d.name=a.name
            WHERE a.name LIKE '%.pdf' AND (d.rules IS NULL OR d.rules!=?)
            ORDER BY a.created LIMIT 2""",(stamp,)).fetchall()
    for name,size in rows:
        if not valid_media_name(name):continue
        hits=None
        path=MEDIA/name
        if size<=32*1024*1024:
            if path.is_file() and not path.is_symlink():
                with path.open('rb') as stream:hits=document_language.scan(stream,words)
            elif BUCKET_ENABLED:
                body=bucket_client().get_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+name,Range='bytes=0-33554432')['Body']
                with closing(body),tempfile.TemporaryFile() as stream:
                    for chunk in body.iter_chunks(chunk_size=65536):stream.write(chunk)
                    hits=document_language.scan(stream,words)
        with closing(db()) as c,c:
            c.execute("""INSERT INTO language_documents VALUES (?,?,?) ON CONFLICT(name)
                      DO UPDATE SET rules=excluded.rules,hits=excluded.hits""",(name,stamp,hits))


def maintenance_loop():
    next_maintenance=0
    while True:
        DELETION_MAIL_WAKE.clear()
        if not vault_host.live():
            DELETION_MAIL_WAKE.wait(60)
            continue
        if time.monotonic()>=next_maintenance:
            try:
                maintenance_pass()
                if reset_state()['phase']!='locked':
                    try:
                        from portfolio_hub.features.live_costs import checkpoint
                        checkpoint(db,monitor)
                    except Exception:
                        app.logger.warning('Hosting estimate checkpoint skipped')
                if reset_state()['phase']!='locked':
                    data_export.deliver_due(db,app.secret_key,mail_send)
                refresh_language_documents()
                if reset_state()['phase']!='locked':
                    dormancy.reminders(db,mail_send,dormant_creator_eligible)
            except Exception:app.logger.exception('Maintenance failed')
            next_maintenance=time.monotonic()+300
        try:
            if reset_state()['phase']!='locked':
                deletion_notices.deliver_due(db,mail_send,access_event)
        except Exception:app.logger.exception('Account deletion notice worker failed')
        DELETION_MAIL_WAKE.wait(max(0,next_maintenance-time.monotonic()))

VAULT_WAKE=Event()

def vault_delivery():
    with app.app_context():
        while True:
            VAULT_WAKE.clear()
            try:
                confidential.sweep()
            except Exception:
                app.logger.error('Confidential storage maintenance deferred')
            VAULT_WAKE.wait(60)

@app.before_request
def start_maintenance():
    global MAINTENANCE_STARTED
    with MAINTENANCE_START:
        if not MAINTENANCE_STARTED:
            MAINTENANCE_STARTED=True;Thread(target=maintenance_loop,daemon=True,name='portfolio-maintenance').start()
            Thread(target=vault_delivery,daemon=True,name='vault-maintenance').start()

@app.route('/api/management-dashboard',methods=['GET','POST'])
def management_dashboard():
    with closing(db()) as c,c:
        access_tables(c);maintenance_tables(c);actor,r=profile_actor(c)
        if not actor:abort(403)
        preview_role=request.args.get('preview','')
        preview=bool(preview_role)
        if preview and (actor!='owner' or request.method!='GET'):abort(403)
        if preview and preview_role not in ('moderator','manager'):abort(400)
        if actor!='owner' and 'inbox' not in actor_info(c)[2]:
            if request.method=='GET' and website_manager(c,actor):
                support_tables(c)
                school_count=application_counts(c)['school']
                return jsonify(owner=False,hosting_usage=True,school_approval=True,school_only=True,security_review=account_overrides(c,actor).get('staff')=='manager',counts={},moderation={'school-approval':school_count})
            abort(403)
        if request.method=='POST':
            if actor!='owner' or not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {}
            if type(q.get('enabled')) is not bool or type(q.get('hours')) is not int or not 24<=q['hours']<=720:abort(400)
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('maintenance_config',json.dumps({'enabled':q['enabled'],'hours':q['hours']})))
        d=get('draft') or {};live=get('public') or {}
        counts={'portfolios':len(d.get('portfolios',[])),'teams':len(team_ids(d)),'published':len(live.get('portfolios',[])),'cases':c.execute('SELECT COUNT(*) FROM moderation_cases WHERE resolved=0').fetchone()[0],'reports':c.execute('SELECT COUNT(*) FROM account_reports').fetchone()[0]}
        show_owner=actor=='owner' and not preview
        show_manager=preview_role=='manager' or (not preview and website_manager(c,actor))
        security_review=show_owner or preview_role=='manager' or (show_manager and account_overrides(c,actor).get('staff')=='manager')
        out={'owner':show_owner,'security_review':security_review,
             'school_approval':show_owner or show_manager,'hosting_usage':show_manager,'preview':preview,'counts':counts}
        if preview:out['preview_role']=preview_role
        out['moderation']=moderation_queue.counts(c,show_owner,show_manager)
        if show_owner:
            support_tables(c)
            out['applications']=application_counts(c)
            readers.tables(c)
            creator_counts=dict(c.execute("""SELECT COALESCE(p.preset,'creator'),COUNT(*)
                FROM account_credentials a JOIN access_keys k ON k.id=a.kid
                LEFT JOIN account_presets p ON p.kid=a.kid
                WHERE k.status!='revoked' GROUP BY COALESCE(p.preset,'creator')"""))
            counts.update(active_people=active_account_counts(c)['total'],
                          creators=creator_counts.get('creator',0),
                          verified_creators=creator_counts.get(VERIFIED_CREATOR,0),
                          verified_professions=professions.verified_summary(c)['total'],
                          browsing_accounts=c.execute("SELECT COUNT(*) FROM reader_accounts WHERE role='public'").fetchone()[0],
                          accounts=c.execute('SELECT COUNT(*) FROM access_keys').fetchone()[0],
                          deletions=c.execute('SELECT COUNT(*) FROM planned_deletions').fetchone()[0])
            out.update(config=maintenance_config(c),queued=c.execute('SELECT COUNT(*) FROM auto_cleanup_queue').fetchone()[0],runs=[dict(at=t,removed=n,bytes=b,failed=f) for t,n,b,f in c.execute('SELECT at,removed,bytes,failed FROM maintenance_log ORDER BY at DESC LIMIT 10')])
        return jsonify(out)

@app.errorhandler(413)
def too_large(e): return jsonify(error='Request exceeds the upload size limit for this account.' if request.endpoint=='upload' else 'Request exceeds this endpoint’s size limit.'),413


def account_overrides(c,kid):
    c.execute('CREATE TABLE IF NOT EXISTS account_overrides (kid TEXT PRIMARY KEY,data TEXT NOT NULL)')
    row=c.execute('SELECT data FROM account_overrides WHERE kid=?',(kid,)).fetchone()
    return json.loads(row[0]) if row else {}

def staff_access(c,kid):
    platform_tables(c)
    return bool(c.execute('SELECT 1 FROM managers WHERE kid=?',(kid,)).fetchone())

def account_upload_allowance(c,actor):
    base=upload_limits()
    plan=active_plan(c,actor) if actor!='owner' else 'free'
    custom=account_overrides(c,actor).get('upload')
    result=file_allowance(base,plan,custom)
    result.update(plan=plan,override_mb=custom)
    return result


def public_person_token(kid):
    import hmac
    return hmac.new(app.secret_key.encode(), ('public-person:'+kid).encode(), hashlib.sha256).hexdigest()

def discoverable_people(c):
    yield from browsing_profiles.searchable(c)
    access_tables(c);profile_tables(c);incident_tables(c)
    for kid,name,raw in c.execute("""SELECT k.id,k.display,p.data FROM access_keys k
            JOIN personal_profiles p ON p.kid=k.id
            WHERE k.status='active' AND k.display IS NOT NULL AND (k.expires IS NULL OR k.expires>?)
            AND NOT EXISTS (SELECT 1 FROM moderation_holds h WHERE h.kid=k.id)
            AND NOT EXISTS (SELECT 1 FROM auth_incidents i WHERE i.kid=k.id AND i.restriction!='none')
            ORDER BY k.display COLLATE NOCASE,k.id""",(time.time(),)):
        d=json.loads(raw)
        if d.get('visibility')=='public' and not ftc_pilot.participant(c,kid):yield kid,name,d

@app.get('/api/people-search')
def people_search():
    original=request.args.get('q','').strip()[:100]
    with closing(db()) as word_db,word_db:
        blocked_search=public_language.blocked_text(word_db,original)
    if blocked_search:
        return jsonify(error='Use different search terms.'),400
    search=Search(original)
    offset=max(0,request.args.get('offset',0,type=int))
    with closing(db()) as c,c:
        items=[]
        actor,_=profile_actor(c)
        trust=request.args.get('trust','')
        labels,eligible=professions.directory(c,trust,request.args.get('verified')=='1')
        for kid,name,d in discoverable_people(c):
            if eligible is not None and kid not in eligible:continue
            account_type='Browsing account' if kid.startswith('reader_') else 'Creator account'
            rank=search.rank(' '.join([name,account_type,d.get('headline',''),d.get('skills',''),d.get('bio',''),*labels.get(kid,())]))
            if rank is None:continue
            items.append(dict(token=public_person_token(kid),account_type=account_type,name=name,headline=d.get('headline',''),avatar=d.get('avatar',''),banner=d.get('banner',''),theme=d.get('theme',''),_kid=kid,_rank=rank))
        items.sort(key=lambda item:item['_rank'])
        page=items[offset:offset+30]
        libraries={}
        if page:visible_snapshot(c,True,library_index=libraries)
        for item in page:
            kid=item.pop('_kid')
            item.pop('_rank')
            item['friend']=is_friend(c,actor,kid)
            item['professions']=sorted(set(labels.get(kid,())),key=str.casefold)
            work=libraries.get(kid,[])
            item['count']=len(work)
            item['work']=[{'id':p['id'],'title':p.get('banner',{}).get('title') or 'Untitled portfolio'}
                          for p in work[:3]]
        return jsonify(items=page,more=len(items)>offset+30)

@app.get('/scout/<token>',endpoint='scout_page')
@app.get('/api/public-person')
def public_person(token=None):
    token=token or request.args.get('token','')
    if not re.fullmatch('[a-f0-9]{64}',token):abort(404)
    with closing(db()) as c,c:
        for kid,name,d in discoverable_people(c):
            if not secrets.compare_digest(public_person_token(kid),token):continue
            public=visible_snapshot(c,True)
            library=[dict(id=p['id'],title=p.get('banner',{}).get('title','Portfolio'),kind=p.get('kind','individual'),featured=p['id'] in d.get('featured',[]),banner=library_banner(p),published=True) for p in profile_library(c,kid,public)]
            report_protected=profile_review.protects_account(c,kid,time.time())
            if request.endpoint=='scout_page':
                return render_template('scouting.html',report_protected=report_protected,title=name,profile=d,work=library,badges=professions.badges(c,kid),special_trusted=profile_review.trusted(c,kid)),200,{'Cache-Control':'private, no-store'}
            actor,_=profile_actor(c)
            return jsonify(name=name,report_protected=report_protected,special_trusted=profile_review.trusted(c,kid),professions=professions.badges(c,kid),business=business_summary(c,kid,d,public),profile={k:d.get(k,'') for k in ('avatar','banner','theme','headline','bio','skills','pronouns')},
                           library=library,teams=[],editable=False,sponsored=kid in sponsor_accounts(c),
                           contact_account=kid if actor and actor!=kid and not kid.startswith('reader_') else None,
                           friend=is_friend(c,actor,kid),can_report=bool(actor and actor!=kid and kid!='owner'))
    abort(404)

@app.route('/api/owner-accounts',methods=['GET','POST'])
def owner_accounts():
    with closing(db()) as c,c:
        access_tables(c);workspace_tables(c);profile_tables(c);team_quota_tables(c)
        manager=management_actor(c)
        delegated=manager!='owner'
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            q=request.get_json(silent=True) or {};kid=q.get('id');c.execute('BEGIN IMMEDIATE')
            if delegated:
                guard_delegated(c,kid,q)
            if not isinstance(kid,str) or not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone():abort(404)
            if q.get('action')=='age':
                status=q.get('status')
                from werkzeug.exceptions import BadRequest, Conflict
                if status=='adult' and account_status(c,kid)!='Active':
                    return jsonify(error='Activate this account before confirming adult access.'),409
                try:
                    if set_managed_age(c,kid,status,q.get('confirmed')):
                        if not delegated:access_event(c,'owner','Updated age status for '+kid+' to '+status)
                except (BadRequest,Conflict) as exc:
                    c.rollback()
                    return jsonify(error=exc.description),exc.code
                record_manager_change(c)
                return jsonify(ok=True,age_status=managed_age_status(c,kid))
            before=storage_capacity.summary(c)
            if q.get('action')=='team':
                pid=q.get('pid');mb=q.get('mb')
                if pid not in team_ids(get('draft')) or not c.execute('SELECT 1 FROM portfolio_owners WHERE pid=? AND kid=?',(pid,kid)).fetchone():abort(404)
                if mb is None:c.execute('DELETE FROM team_quota_overrides WHERE pid=?',(pid,))
                elif type(mb) is int and 0<=mb<=100000 and mb*1000000<=storage_limit():c.execute('INSERT OR REPLACE INTO team_quota_overrides VALUES (?,?)',(pid,mb))
                else:abort(400)
            elif q.get('action')=='save':
                staff=q.get('staff');ps=q.get('permissions');preset=q.get('preset');name=q.get('name');quota=q.get('storage')
                if staff not in ('','manager','mod') or not isinstance(ps,list) or any(x not in ('inbox','remove') for x in ps) or ('remove' in ps and 'inbox' not in ps) or (preset not in ACCOUNT_PRESETS and not (preset==first_roles.MEMBER and account_preset(c,kid)==preset)):abort(400)
                existing=account_preset(c,kid)
                if (preset==VERIFIED_CREATOR or existing==VERIFIED_CREATOR) and preset!=existing:
                    if delegated:abort(403)
                    if preset==VERIFIED_CREATOR and account_status(c,kid)!='Active':
                        return jsonify(error='Enable this account before assigning Verified Creator.'),409
                    access_event(c,'owner','Creator verification updated through account settings')
                if not isinstance(name,str) or not 1<=len(name.strip())<=32 or c.execute('SELECT 1 FROM access_keys WHERE id!=? AND display=? COLLATE NOCASE',(kid,name.strip())).fetchone():abort(400)
                if name.strip().casefold() in ('owner','website manager','server mod'):abort(400)
                bounds={'upload':MEDIA_FILE_MAX_MB,'created':100,'memberships':100,'storage':ACCOUNT_STORAGE_OVERRIDE_MAX_MB,'support_storage_mb':10000}
                if any(q.get(k) is not None and (type(q[k]) is not int or not 0<=q[k]<=v) for k,v in bounds.items()):abort(400)
                stream_min=q.get('stream_refresh_min')
                if stream_min is not None and (type(stream_min) is not int or not STREAM_REFRESH_FASTEST<=stream_min<=STREAM_REFRESH_SLOWEST):
                    return jsonify(error='Minimum stream refresh must be 30–300 seconds.'),400
                updated={**account_overrides(c,kid),**{k:q.get(k) for k in ('upload','created','memberships')},'staff':staff}
                if 'stream_refresh_min' in q:
                    updated['stream_refresh_min']=stream_min
                if 'support_storage_mb' in q:
                    updated['support_storage_mb']=q['support_storage_mb']
                c.execute('INSERT OR REPLACE INTO account_overrides VALUES (?,?)',(kid,json.dumps(updated)))
                c.execute('UPDATE access_keys SET display=? WHERE id=?',(name.strip(),kid));c.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',(kid,preset))
                if preset==VERIFIED_CREATOR:
                    verification.resolve_request(c,kid,manager,'approved')
                set_account_storage_override(c,kid,quota)
                if staff:c.execute('INSERT OR REPLACE INTO managers VALUES (?,?)',(kid,json.dumps(ps)))
                else:c.execute('DELETE FROM managers WHERE kid=?',(kid,));c.execute("UPDATE moderation_cases SET handler=NULL,until=0 WHERE handler=? AND resolved=0",(kid,))
                c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
            else:abort(400)
            storage_capacity.check(c,before)
            if delegated:record_manager_change(c)
            else:access_event(c,'owner','account management '+q['action']+' '+kid)
            return jsonify(ok=True)
        kid=request.args.get('id');query=request.args.get('q','').strip().casefold()[:100]
        if not kid:
            return jsonify(items=[dict(id=k,name=n,username=u,staff=json.loads(overrides or '{}').get('staff','manager' if manager else ''))
                                  for k,n,u,overrides,manager in search_accounts(c,query)])
        row=c.execute("SELECT k.id,COALESCE(k.display,k.label),COALESCE(a.username,'') FROM access_keys k LEFT JOIN account_credentials a ON a.kid=k.id WHERE k.id=?",(kid,)).fetchone()
        if not row:abort(404)
        d=get('draft') or {};r=c.execute('SELECT id,display,portfolios,edit_projects FROM access_keys WHERE id=?',(kid,)).fetchone();roles=portfolio_roles(c,r);owned=profile_owned(c,kid,d);custom=account_overrides(c,kid);quota=c.execute('SELECT bytes FROM account_quotas WHERE kid=?',(kid,)).fetchone();perms=c.execute('SELECT permissions FROM managers WHERE kid=?',(kid,)).fetchone()
        return jsonify(id=kid,name=row[1],username=row[2],status=account_status(c,kid),age_status=managed_age_status(c,kid),preset=account_preset(c,kid),staff=custom.get('staff','manager' if perms else ''),permissions=json.loads(perms[0]) if perms else [],storage=quota[0]//1000000 if quota else None,storage_max=ACCOUNT_STORAGE_OVERRIDE_MAX_MB,storage_effective=account_quota(c,kid),support_storage_mb=custom.get('support_storage_mb'),used=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(kid,)).fetchone()[0],upload=custom.get('upload'),upload_max=MEDIA_FILE_MAX_MB,effective_upload=account_upload_allowance(c,kid),created=custom.get('created'),memberships=custom.get('memberships'),stream_refresh_min=custom.get('stream_refresh_min'),portfolios=[dict(id=p['id'],title=p.get('banner',{}).get('title','Portfolio'),team=p.get('kind')=='group',limit=team_quota_mb(c,p['id']) if p.get('kind')=='group' else None) for p in owned],teams=[dict(id=p['id'],title=p.get('banner',{}).get('title','Team'),role=roles[p['id']]) for p in d.get('portfolios',[]) if p.get('kind')=='group' and p['id'] in roles])


# Signed, same-installation portable backups. No credentials or media bytes.
def portable_signature(payload):
    return hmac.new(app.secret_key.encode() if isinstance(app.secret_key,str) else app.secret_key, b'portfolio-export-v1\0'+payload.encode(), hashlib.sha256).hexdigest()

@app.post('/api/portable-portfolios/all')
@protected
def portable_all():
    import io
    with closing(db()) as c,c:
        platform_tables(c);report_protection_tables(c)
        c.execute('BEGIN IMMEDIATE')
        row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
        portfolios=json.loads(row[0]).get('portfolios',[]) if row else []
        flagged={pid for pid, in c.execute('SELECT portfolio FROM moderation_cases WHERE resolved=0 GROUP BY portfolio HAVING COUNT(DISTINCT reporter)>=25')}
        output=io.BytesIO();included=0;skipped=0
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
            for p in portfolios:
                if p['id'] in flagged or p.get('kind')=='group':
                    skipped+=1;continue
                payload=json.dumps(p,ensure_ascii=True,separators=(',',':'),allow_nan=False)
                if len(payload)>1000000:
                    skipped+=1;continue
                archive.writestr('portfolio-'+p['id']+'.portfolio',json.dumps(dict(format='portfolio-v1',payload=payload,signature=portable_signature(payload))))
                included+=1
            archive.writestr('manifest.json',json.dumps(dict(included=included,skipped=skipped,media_included=False)))
        access_event(c,'owner','bulk portable portfolio export')
    output.seek(0)
    return send_file(output,mimetype='application/zip',as_attachment=True,download_name='portfolio-backups.zip')

@app.route('/api/portable-portfolios',methods=['GET','POST'])
def portable_portfolios():
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);workspace_tables(c);visibility_tables(c)
        actor,r=profile_actor(c)
        if not actor: abort(403)
        if request.method=='POST': c.execute('BEGIN IMMEDIATE')
        def read(k):
            row=c.execute('SELECT value FROM state WHERE name=?',(k,)).fetchone()
            return json.loads(row[0]) if row else None
        d=read('draft') or {'portfolios':[]}
        owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
        mine=[p for p in d['portfolios'] if p.get('kind')!='group' and owners.get(p['id'],'owner')==actor]
        if request.method=='GET':
            pid=request.args.get('id')
            if not pid:return jsonify(items=[{'id':p['id'],'title':p.get('banner',{}).get('title','Untitled')} for p in mine])
            p=next((p for p in mine if p['id']==pid),None)
            if p is None:abort(404)
            payload=json.dumps(p,ensure_ascii=True,separators=(',',':'),allow_nan=False)
            if len(payload)>1000000:return jsonify(error='Portfolio exceeds portable export limit'),413
            return jsonify(format='portfolio-v1',payload=payload,signature=portable_signature(payload))
        q=request.get_json(silent=True) or {}; f=q.get('file')
        if not isinstance(f,dict) or f.get('format')!='portfolio-v1' or not isinstance(f.get('payload'),str) or len(f['payload'])>1000000 or not isinstance(f.get('signature'),str) or not hmac.compare_digest(portable_signature(f['payload']),f['signature']):return jsonify(error='Invalid backup or signature; use an original export from this installation'),400
        if actor!='owner' and account_preset(c,actor) not in CREATOR_PRESETS:abort(403)
        p=json.loads(f['payload'])
        if not isinstance(p,dict) or p.get('kind')=='group' or not valid_draft({'portfolios':[p]}):return jsonify(error='Invalid portfolio'),400
        refs=set();media_refs(p,refs)
        # Never grant media access through an imported reference. Strip all local media for portable recovery.
        def clean(v):
            if isinstance(v,str):return '' if v.startswith('/media/') else v
            if isinstance(v,list):return [clean(x) for x in v if not (isinstance(x,str) and x.startswith('/media/'))]
            if isinstance(v,dict):return {k:clean(x) for k,x in v.items() if k not in ('__proto__','constructor','prototype')}
            return v
        p=clean(p);p['memberPortfolioIds']=[];p['onlinePublic']=False
        mapping={j['id']:'id_'+secrets.token_hex(16) for j in p.get('projects',[])}
        for j in p.get('projects',[]):j['id']=mapping[j['id']];j['onlinePublic']=False
        for t in p.get('todos',[]):
            if t.get('projectId'):t['projectId']=mapping.get(t['projectId'],'')
        p['id']='id_'+secrets.token_hex(16)
        if not valid_draft({'portfolios':[p]}):return jsonify(error='Backup contains unsupported content'),400
        if q.get('preview') is True:return jsonify(title=p.get('banner',{}).get('title','Untitled'),projects=len(p.get('projects',[])),missing_media=len(refs))
        if q.get('confirm') is not True:abort(400)
        if actor!='owner' and not website_manager(c,actor) and at_creation_limit(c,actor,p,d):return jsonify(error='Portfolio creation limit reached'),409
        old=deepcopy(d);d['portfolios'].append(p)
        if len(json.dumps(d))>5000000 or not valid_draft(d):return jsonify(error='Draft limit exceeded'),413
        if actor!='owner' and len(json.dumps([x for x in d['portfolios'] if x['id']==p['id'] or owners.get(x['id'])==actor]).encode())>1000000:return jsonify(error='Account draft quota exceeded'),413
        c.execute('INSERT INTO portfolio_owners VALUES (?,?)',(p['id'],actor))
        c.execute('INSERT INTO portfolio_visibility VALUES (?,?,?)',(p['id'],'private',secrets.token_urlsafe(24)))
        meta=read('portfolio_meta') or {};now=datetime.now(timezone.utc).isoformat();meta[p['id']]={'created_at':now,'updated_at':now}
        record_projects(c,old,d,actor,'Portfolio import')
        for k,v in [('draft',d),('portfolio_meta',meta)]:c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(k,json.dumps(v)))
        return jsonify(ok=True,id=p['id'])

# Two-factor authentication: encrypted secrets and session-bound verification.
import base64, struct
from cryptography.fernet import Fernet

def mfa_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS mfa_accounts (kid TEXT PRIMARY KEY, secret TEXT NOT NULL, generation TEXT NOT NULL, last_step INTEGER NOT NULL, recovery TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS mfa_attempts (kid TEXT PRIMARY KEY, started REAL NOT NULL, count INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS mfa_pending (sid TEXT PRIMARY KEY, secret TEXT NOT NULL, expires REAL NOT NULL)')

def mfa_cipher():
    return Fernet(base64.urlsafe_b64encode(hmac.new(app.secret_key.encode(),b'portfolio-mfa-encryption-v1',hashlib.sha256).digest()))

from portfolio_hub.features.finance import finance_role, register_finance
from portfolio_hub.features.account_directory import search_accounts
from portfolio_hub.features.text_search import Search
from portfolio_hub.features.server_management import SERVER_FIELDS, server_form_values
from portfolio_hub.features.age_safety import age_access, contact_age, first_birthday_prompt, private_chat_age_allowed, save_age_declaration, delete_age_data, guardian_2fa_required, guardian_restriction, managed_age_status, mixed_age_minor, safety_tables, set_managed_age, register_age_safety


def ordinary_passkey_allowed(c,kid):
    return (kid!='owner' and not kid.startswith('reader_') and
            not c.execute('SELECT 1 FROM mfa_accounts WHERE kid=?',(kid,)).fetchone()
            and not staff_access(c,kid) and not finance_role(c,kid) and not guardian_2fa_required(c,kid))


def mfa_actor(c):
    reader=readers.actor(c)
    if reader:
        if session.get('owner') or session.get('access_sid'):return None,None,False
        return reader,session['reader_session'],False
    if owner_password_session(c): return 'owner',session.get('sid'),True
    access_tables(c);r=access_identity(c)
    if r:return r[0],session.get('access_sid'),staff_access(c,r[0]) or finance_role(c,r[0]) or guardian_2fa_required(c,r[0])
    return None,None,False

def mfa_step(secret,code,last):
    if not re.fullmatch(r'[0-9]{6}',code):return None
    key=base64.b32decode(secret);step=int(time.time()//30)
    for t in (step-1,step,step+1):
        digest=hmac.new(key,struct.pack('>Q',t),hashlib.sha1).digest();i=digest[-1]&15
        expected=str((struct.unpack('>I',digest[i:i+4])[0]&0x7fffffff)%1000000).zfill(6)
        if t>last and hmac.compare_digest(expected,code):return t
    return None

def mfa_recovery_hash(kid,code):
    return hmac.new(app.secret_key.encode(),('mfa-recovery:'+kid+':'+code).encode(),hashlib.sha256).hexdigest()

# Additional step-up protection for selected sensitive Owner mutations.
@app.before_request
def owner_sensitive_actions():
    if request.method not in ('POST','PUT','PATCH','DELETE') or not session.get('owner'): return
    rules={'owner_accounts':None,'delete_portfolio':None,'moderation_portfolios':None,
           'planned_deletions':{'force','transfer'},'access_manage':{'delete','rotate','ban','revoke','suspend'},
           'storage_action':{'remove_local'},'auth_incidents':None,'storage_plans':None,'creator_verification':None}
    if request.endpoint not in rules or not is_owner(): return
    actions=rules[request.endpoint]
    q=request.get_json(silent=True) or {}
    if actions is not None and (not isinstance(q,dict) or q.get('action') not in actions): return
    if not owner_recent(): return jsonify(error='Recent verification required. Open Account & security → Two-factor authentication, verify again, then retry.'),403

@app.after_request
def audit_privileged_denial(response):
    if response.status_code in (401,403) and request.path.startswith('/api/'):
        if not getattr(g,'security_denial_counted',False):
            security_signals.record('api_denied')
        # Never log raw URLs, query strings, cookies, or submitted credentials.
        app.logger.warning('API access denied endpoint=%s method=%s status=%s',request.endpoint or 'unknown',request.method,response.status_code)
    return response


@app.before_request
def mfa_gate():
    return check_session_mfa(db,mfa_actor)

def check_session_mfa(connect,identify):
    # Only the presentation assets of the challenge are needed before verification.
    if (request.method in ('GET','HEAD') and request.endpoint=='frontend_asset'
            and request.view_args['name'] in AUTH_PAGE_ASSETS):
        return
    if 'reader_session' in session:
        if request.method not in ('GET','HEAD','OPTIONS') and request.endpoint not in ('reader_account','reader_portfolio','illegal_content_notice','professional_profile','two_factor','reader_authenticator_reset','sales_catalogue','sales_inquiries','offer_payment','age_safety','platform_policies.platform_policy_page') and request.path!='/api/platform-policy':
            return jsonify(error='This action is unavailable to browsing accounts.'),403
        if request.endpoint=='reader_account' and request.form.get('action')=='logout':return
    if request.endpoint in ('login','email_entry','reader_authenticator_reset') or request.path in ('/access-login','/sign-in','/create-account','/create-account/invite','/logout','/access-logout','/two-factor','/api/logout'):return
    if not any(k in session for k in ('owner','sid','access_sid','reader_session')):return
    with closing(connect()) as c,c:
        kid,sid,required=identify(c)
        if not kid:
            session.clear()
            if request.method not in ('GET','HEAD','OPTIONS'):return jsonify(error='Session expired. Sign in again.'),403
            return
        mfa_tables(c);row=c.execute('SELECT generation FROM mfa_accounts WHERE kid=?',(kid,)).fetchone()
        if not row and not required:return
        if row and session.get('mfa_verified')==[sid,row[0]]:
            if request.path not in ('/api/database-backup','/api/database-backup-inspect','/api/backup','/api/portable-portfolios/all','/api/server-maintenance','/api/owner-email') or request.method=='GET' or time.time()-session.get('mfa_at',0)<300:return
            return jsonify(error='Recent verification required. Open Account & security → Two-factor authentication, verify again, then retry.'),403
    if request.path.startswith('/api/'):return jsonify(error='Two-factor authentication required',two_factor=True),403
    return redirect('/two-factor')

def owner_login_completed(c):
    # Reset only the mail window, never password or MFA safeguards.
    c.execute("DELETE FROM state WHERE name='entry_mail_window'")
    g.owner_login_alert=True


def mfa_event(c,kid,context,result,method):
    incident_tables(c)
    if result=='failed':
        security_signals.record('owner_mfa' if kid=='owner' else 'account_mfa')
        incident_failure(c,kid,time.time())
    elif result=='success':
        c.execute('DELETE FROM auth_failure_state WHERE kid=?',(kid,))
        c.execute('UPDATE auth_incidents SET last_success=? WHERE kid=? AND resolved=0',(time.time(),kid))
    mfa_event_tables(c)
    name='Owner' if kid=='owner' else ('Public reader' if kid.startswith('reader_') else (profile_name(c,kid) or kid))
    c.execute('INSERT INTO mfa_events(at,kid,name,context,result,method) VALUES (?,?,?,?,?,?)',(time.time(),kid,name,context,result,method))
    c.execute('DELETE FROM mfa_events WHERE at<?',(time.time()-30*86400,))
    c.execute('DELETE FROM mfa_events WHERE id <= (SELECT id FROM mfa_events ORDER BY id DESC LIMIT 1 OFFSET 9999) AND id != (SELECT MAX(id) FROM mfa_events)')

def mfa_event_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS mfa_events(id INTEGER PRIMARY KEY AUTOINCREMENT,at REAL NOT NULL,kid TEXT NOT NULL,name TEXT NOT NULL,context TEXT NOT NULL,result TEXT NOT NULL,method TEXT NOT NULL)')

@app.get('/api/authentication-activity')
def authentication_activity():
    if not is_owner():abort(403)
    with closing(db()) as c,c:
        mfa_event_tables(c)
        page=max(0,min(200,request.args.get('page',0,type=int)))
        result=request.args.get('result','');q=request.args.get('q','')[:100].lower()
        where='at>=?';args=[time.time()-30*86400]
        if result in ('success','failed','limited'):
            where+=' AND result=?';args.append(result)
        scope,params=where,tuple(args)
        if q:
            where+=' AND (instr(lower(name),?)>0 OR instr(lower(kid),?)>0)';args.extend([q,q])
        rows=c.execute('SELECT id,at,kid,name,context,result,method FROM mfa_events WHERE '+where+' ORDER BY id DESC LIMIT 51 OFFSET ?',(*args,page*50)).fetchall()
        search=Search(q)
        if not page and len(rows)<50 and search.flexible:
            candidates=c.execute('SELECT id,at,kid,name,context,result,method FROM mfa_events WHERE '+scope+' ORDER BY id DESC LIMIT 1000',params)
            rows=search.supplement(rows,candidates,lambda r:(r[3] or '',r[2] or ''),50)
        return jsonify(events=[dict(zip(('id','at','kid','name','context','result','method'),r)) for r in rows[:50]],more=len(rows)>50,page=page)

DASHBOARD_TABS=('Overview','Accounts','Activity','Storage','Server','Settings')
DASHBOARD_PANELS=('account-keys','owner-email','provider-security','checkout-settings','chat-word-filter','storage-capacity')


def dashboard_tab(value):
    return value if value in DASHBOARD_TABS else 'Overview'


def mfa_return_path(kid):
    if session.get('security_intro') and session.get('access_sid') and kid!='owner':
        return '/sign-in/security'
    if request.args.get('return')=='security-review' and not kid.startswith('reader_'):
        tab=request.args.get('tab')
        if request.args.get('dashboard')=='1':
            return '/?management='+('Settings' if kid=='owner' else 'Overview')+'&panel=security-review'
        return '/management/security?tab='+dashboard_tab(tab) if tab else '/management/security'
    if request.args.get('return')=='access-keys' and not kid.startswith('reader_'):
        return '/?management=Accounts&panel=account-keys'
    if request.args.get('return')=='school-approval' and not kid.startswith('reader_'):
        return '/?management=Overview&panel=school-approval' if request.args.get('dashboard')=='1' else '/schools/provision'
    if kid.startswith('reader_'):return '/public-account'
    if request.args.get('return')=='account-email' and kid!='owner':
        return '/account-settings?section=email&reveal=1'
    if kid!='owner':return '/'
    target=request.args.get('return','')
    if target=='server' or reset_state().get('reason') in ('manual_maintenance','mandatory_update') or monitor.locked:
        return '/server-management'
    if target=='account-email':
        return '/?management=Settings&panel=owner-email&reveal-email=1'
    if target=='security-overview':
        return '/?management=Settings&panel=security-overview' if request.args.get('dashboard')=='1' else '/management/security-overview'
    if target=='school-management':
        return '/?management=Storage&panel=manage-schools' if request.args.get('dashboard')=='1' else '/schools/manage'
    if target=='managed-account':
        account=request.args.get('account','')
        if re.fullmatch(r'[A-Za-z0-9_-]{1,100}',account):
            return '/?management=Accounts&panel=account-detail&account='+account
    if target=='profession':
        account=request.args.get('account','')
        if re.fullmatch(r'[A-Za-z0-9_-]{1,100}',account):
            return '/management/professions/account/'+account
    if target=='dashboard':
        tab=dashboard_tab(request.args.get('tab'))
        panel=request.args.get('panel')
        return '/?management='+tab+('&panel='+panel if panel in DASHBOARD_PANELS else '')
    return '/'


@app.before_request
def security_intro_redirect():
    if (session.get('security_intro') and session.get('access_sid')
            and request.method=='GET' and request.path in ('/','/collaborator')):
        return redirect('/sign-in/security')


@app.route('/sign-in/security',methods=['GET','POST'])
def security_intro():
    pending=session.get('security_intro')
    if not pending or pending[0]!=session.get('access_sid'):
        session.pop('security_intro',None)
        return redirect('/' if session.get('access_sid') else '/sign-in',303)
    if request.method=='POST' and not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
        abort(403)
    with closing(db()) as c,c:
        if request.method=='POST':c.execute('BEGIN IMMEDIATE')
        identity=access_identity(c)
        if not identity:
            session.pop('security_intro',None)
            return redirect('/sign-in',303)
        kid=identity[0]
        if request.method=='POST' or passkeys.introduced(c,kid):
            if request.method=='POST':
                c.execute('INSERT OR IGNORE INTO state VALUES (?,?)',('security-intro:'+kid,'1'))
            session.pop('security_intro',None)
            target=pending[1]
            if target not in ('/age-safety','/collaborator') and not re.fullmatch(r'/[?]portfolio=[A-Za-z0-9_-]{1,100}',target):
                target='/'
            return redirect(target,303)
    return render_template('accounts/security_intro.html',token=csrf()),200,{'Cache-Control':'private, no-store'}


@app.route('/two-factor',methods=['GET','POST'])
def two_factor():
    error='';codes=[];setup='';enabled=False;verified=False
    with closing(db()) as c,c:
        mfa_tables(c);c.execute('BEGIN IMMEDIATE');kid,sid,required=mfa_actor(c)
        action=request.form.get('action','verify') if request.method=='POST' else None
        if not kid and action!='cancel':return redirect('/sign-in')
        if request.method=='POST' and not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)
        if not kid:
            session.clear()
            return redirect('/',303)
        row=c.execute('SELECT secret,generation,last_step,recovery FROM mfa_accounts WHERE kid=?',(kid,)).fetchone();enabled=bool(row)
        verified=bool(row and session.get('mfa_verified')==[sid,row[1]])
        scope='user:'+kid
        has_passkey=bool(row and passkeys.available(c,scope,row[1]))
        owner_slots=passkeys.owner_options(c,row[1]) if verified and kid=='owner' else ()
        managing=action in ('passkey-add','passkey-remove','passkey-start-add')
        primary_key=bool(not row and not required and request.args.get('passkey')=='1'
                         and ordinary_passkey_allowed(c,kid))
        if managing and not primary_key and (not verified or kid.startswith('reader_')):abort(403)
        can_register=bool(kid=='owner' or passkeys.introduced(c,kid))
        if action in ('passkey-start-add','passkey-add') and not can_register:
            abort(403)
        if request.args.get('passkey')=='1' and session.get('security_intro') and (verified or primary_key):
            return redirect('/sign-in/security',303)
        if action=='cancel':
            c.execute('DELETE FROM mfa_pending WHERE sid=?',(sid,))
            if not verified and (required or enabled):
                if kid=='owner':
                    c.execute("DELETE FROM state WHERE name='owner_session'")
                elif kid.startswith('reader_'):
                    c.execute('DELETE FROM reader_sessions WHERE sid=?',(readers.digest('reader-session',sid),))
                else:
                    c.execute('DELETE FROM access_sessions WHERE sid=? AND kid=?',(sid,kid))
                    login_conflict_tables(c)
                    c.execute('UPDATE login_conflicts SET attempts=0 WHERE sid=?',(sid,))
                idle_tables(c)
                c.execute('DELETE FROM session_activity WHERE sid=?',(sid,))
                c.execute('DELETE FROM state WHERE name IN (?,?)',('idle_confirmed:'+sid,'idle_confirmed_at:'+sid))
                forget_youtube_analytics(sid)
                session.clear()
            return redirect('/',303)
        reveal_email=request.args.get('return')=='account-email' and not kid.startswith('reader_')

        def page(message='',status=200,headers=None):
            return render_template('accounts/two_factor.html',error=message,codes=codes,setup=setup,
                                   enabled=enabled,verified=verified,required=required,owner_reset=kid=='owner',
                                   reader_reset=kid.startswith('reader_'),token=csrf(),return_path=mfa_return_path(kid),
                                   reveal_email=reveal_email,pending_signin=not verified and (required or enabled),
                                   owner_slots=owner_slots,
                                   has_passkey=has_passkey, primary_key=primary_key, can_register=can_register,
                                   locked=status!=200),status,headers or {}
        if primary_key and action != 'cancel':
            cred=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
            if not cred or not cred[0]:
                return page('Set a password in Account & security before adding a passkey.',403)
            version='password:'+cred[0]
            has_passkey=passkeys.available(c,scope,version)
            if request.method=='GET':return page()
            if not managing:abort(400)
            if action=='passkey-start-add':
                return passkeys.begin(c,scope,version,sid,True)
            if c.execute("SELECT COUNT(*) FROM access_audit WHERE kid=? AND event='credential change attempt' AND at>?",(kid,time.time()-300)).fetchone()[0]>=5:
                return page('Please wait five minutes before trying again.',429)
            access_event(c,kid,'credential change attempt')
            password=request.form.get('password','')
            if not 1<=len(password)<=128 or not check_password_hash(cred[0],password):
                return page('Check your current password and try again.')
            if action=='passkey-add':
                if not passkeys.complete(c,scope,version,sid,True):
                    return page('Passkey setup failed. Try again.')
            else:
                passkeys.forget(c,scope)
            access_event(c,kid,action)
            return redirect('/two-factor?passkey=1',303)
        if not row:
            c.execute('DELETE FROM mfa_pending WHERE expires<=?',(time.time(),))
            pending=c.execute('SELECT secret FROM mfa_pending WHERE sid=?',(sid,)).fetchone()
            if not pending:
                setup=base64.b32encode(secrets.token_bytes(20)).decode();c.execute('INSERT INTO mfa_pending VALUES (?,?,?)',(sid,mfa_cipher().encrypt(setup.encode()).decode(),time.time()+600))
            else:setup=mfa_cipher().decrypt(pending[0].encode()).decode()
        if request.method=='POST':
            now=time.time();incident_tables(c)
            context='enrolment' if not row else ('disable' if request.form.get('action')=='disable' else ('reverification' if verified else 'login'))
            code=request.form.get('code','').strip()
            if kid=='owner' and owner_guard.held(c):return page('Owner sign-in temporarily held.',429)
            if kid=='owner' and row and trip_owner_decoy(c,code,context):return page('Owner sign-in temporarily held.',423)
            lock=c.execute('SELECT locked_until FROM auth_failure_state WHERE kid=?',(kid,)).fetchone()
            if lock and lock[0]>now:
                mfa_event(c,kid,context,'limited','unknown')
                return page('Too many verification attempts. Retry after the lockout.',429,{'Retry-After':str(max(1,int(lock[0]-now)+1))})
            if not row:
                password=request.form.get('password','')
                if kid=='owner':cred=(PASSWORD,)
                elif kid.startswith('reader_'):cred=c.execute('SELECT password_hash FROM reader_accounts WHERE id=?',(kid,)).fetchone()
                else:cred=c.execute('SELECT password_hash FROM account_credentials WHERE kid=?',(kid,)).fetchone()
                step=mfa_step(setup,code,-1)
                if not cred or len(password)>1024 or not check_password_hash(cred[0],password) or step is None:error='Password or authenticator code incorrect.'
                else:
                    generation=secrets.token_hex(16);codes=[secrets.token_hex(10) for _ in range(8)]
                    c.execute('INSERT INTO mfa_accounts VALUES (?,?,?,?,?)',(kid,mfa_cipher().encrypt(setup.encode()).decode(),generation,step,json.dumps([mfa_recovery_hash(kid,x) for x in codes])))
                    passkeys.forget(c,scope)
                    c.execute('DELETE FROM mfa_pending WHERE sid=?',(sid,));session['mfa_verified']=[sid,generation];session['mfa_at']=time.time();enabled=True;verified=True;setup=''
                    c.execute('DELETE FROM mfa_attempts WHERE kid=?',(kid,))
                    if reveal_email:email_reveal.grant(c,kid,sid,generation)
                    if kid=='owner':owner_login_completed(c)
            else:
                if action in ('passkey-start','passkey-start-add'):
                    return passkeys.begin(c,scope,row[1],sid,managing)
                using_key=action=='passkey-login'
                if using_key and (verified or reveal_email):abort(403)
                step=mfa_step(mfa_cipher().decrypt(row[0].encode()).decode(),code,row[2]);recovery=json.loads(row[3]);digest=mfa_recovery_hash(kid,code);match=next((x for x in recovery if hmac.compare_digest(x,digest)),None)
                if using_key:
                    if not passkeys.complete(c,scope,row[1],sid,False):
                        mfa_event(c,kid,context,'failed','passkey')
                        return page('Passkey verification failed. Try your authenticator.')
                    session['mfa_verified']=[sid,row[1]]
                    session.pop('mfa_at',None)
                    if kid=='owner':owner_login_completed(c)
                    mfa_event(c,kid,context,'success','passkey')
                    c.execute('DELETE FROM mfa_attempts WHERE kid=?',(kid,))
                    return redirect(mfa_return_path(kid))
                if step is None and (not match or managing):error='Invalid or already used code.'
                elif managing:
                    c.execute('UPDATE mfa_accounts SET last_step=? WHERE kid=?',(step,kid))
                    if action=='passkey-add':
                        if not passkeys.complete(c,scope,row[1],sid,True):return page('Passkey setup failed. Try again with a fresh code.')
                    elif kid=='owner':
                        if not passkeys.remove_owner_key(c,row[1],request.form.get('remove_key','')):
                            return page('Passkey no longer available. Check the list and try again.')
                    else:passkeys.forget(c,scope)
                    mfa_event(c,kid,action,'success','totp')
                    return redirect('/two-factor?passkey=1',303)
                elif action=='disable' and (required or not verified):error='Two-factor authentication cannot be disabled for this session.'
                else:
                    if action=='disable':
                        passkeys.forget(c,scope)
                        c.execute('DELETE FROM mfa_accounts WHERE kid=?',(kid,));session.pop('mfa_verified',None)
                    else:
                        if match:
                            recovery.remove(match)
                            if kid=='owner' and verified:g.owner_recovery_alert=True
                        c.execute('UPDATE mfa_accounts SET last_step=?,recovery=? WHERE kid=?',(step if step is not None else row[2],json.dumps(recovery),kid));session['mfa_verified']=[sid,row[1]];session['mfa_at']=time.time()
                    if reveal_email and action=='verify':email_reveal.grant(c,kid,sid,row[1])
                    if kid=='owner' and not verified:owner_login_completed(c)
                    mfa_event(c,kid,context,'success','totp' if step is not None else 'recovery')
                    c.execute('DELETE FROM mfa_attempts WHERE kid=?',(kid,))
                    return redirect(mfa_return_path(kid))
            mfa_event(c,kid,context,'failed' if error else 'success','unknown' if error else 'totp')
            if incident_restricted(c,kid):return page('Account quarantined. Contact the website owner.',403)
    return page(error)



@app.route('/owner-authenticator-reset',methods=['GET','POST'])
def owner_authenticator_reset():
    if not is_owner():abort(403)
    error='';codes=[];setup=''
    with closing(db()) as c,c:
        mfa_tables(c);incident_tables(c)
        c.execute('CREATE TABLE IF NOT EXISTS owner_mfa_rotation(sid TEXT PRIMARY KEY, generation TEXT NOT NULL, secret TEXT NOT NULL, expires REAL NOT NULL)')
        c.execute('BEGIN IMMEDIATE')
        sid=session.get('sid');row=c.execute("SELECT secret,generation,last_step,recovery FROM mfa_accounts WHERE kid='owner'").fetchone()
        if not row or session.get('mfa_verified')!=[sid,row[1]]:abort(403)
        now=time.time()
        c.execute('DELETE FROM owner_mfa_rotation WHERE expires<=?',(now,))
        pending=c.execute('SELECT generation,secret FROM owner_mfa_rotation WHERE sid=?',(sid,)).fetchone()
        if request.method=='POST':
            if not hmac.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            lock=c.execute("SELECT locked_until FROM auth_failure_state WHERE kid='owner'").fetchone()
            if lock and lock[0]>now:
                mfa_event(c,'owner','rotation','limited','unknown')
                return 'Too many verification attempts. Retry after the lockout.',429,{'Retry-After':str(max(1,int(lock[0]-now)+1))}
            if not pending or pending[0]!=row[1]:return 'Setup expired. Reopen the reset page.',409
            setup=mfa_cipher().decrypt(pending[1].encode()).decode()
            password=request.form.get('password','');old=request.form.get('old_code','').strip();new=request.form.get('new_code','').strip()
            if trip_owner_decoy(c,old,'rotation'):return 'Owner sign-in temporarily held.',423
            old_step=mfa_step(mfa_cipher().decrypt(row[0].encode()).decode(),old,row[2])
            recovery=json.loads(row[3]);digest=mfa_recovery_hash('owner',old)
            match=any(hmac.compare_digest(x,digest) for x in recovery)
            new_step=mfa_step(setup,new,-1)
            if len(password)>1024 or not check_password_hash(PASSWORD,password) or (old_step is None and not match) or new_step is None:
                error='Password or verification code incorrect. Your existing authenticator is unchanged.'
                mfa_event(c,'owner','rotation','failed','unknown')
            else:
                generation=secrets.token_hex(16);codes=[secrets.token_hex(10) for _ in range(8)]
                c.execute("UPDATE mfa_accounts SET secret=?,generation=?,last_step=?,recovery=? WHERE kid='owner'",(pending[1],generation,new_step,json.dumps([mfa_recovery_hash('owner',x) for x in codes])))
                c.execute('DELETE FROM owner_mfa_rotation')
                mfa_event(c,'owner','rotation','success','totp' if old_step is not None else 'recovery')
                session['mfa_verified']=[sid,generation];session['mfa_at']=time.time()
        else:
            if not pending or pending[0]!=row[1]:
                setup=base64.b32encode(secrets.token_bytes(20)).decode()
                c.execute('INSERT OR REPLACE INTO owner_mfa_rotation VALUES (?,?,?,?)',(sid,row[1],mfa_cipher().encrypt(setup.encode()).decode(),now+600))
            else:setup=mfa_cipher().decrypt(pending[1].encode()).decode()
    return render_template('accounts/owner_recovery.html',error=error,codes=codes,setup=setup,token=csrf())


def incident_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS auth_failure_state(kid TEXT PRIMARY KEY,round INTEGER NOT NULL,count INTEGER NOT NULL,locked_until REAL NOT NULL)')
    c.execute("CREATE TABLE IF NOT EXISTS auth_incidents(kid TEXT PRIMARY KEY,opened REAL NOT NULL,updated REAL NOT NULL,failures INTEGER NOT NULL,resolved INTEGER NOT NULL DEFAULT 0,restriction TEXT NOT NULL DEFAULT 'none',due REAL,last_success REAL)")

def incident_restricted(c,kid):
    incident_tables(c)
    return bool(c.execute("SELECT 1 FROM auth_incidents WHERE kid=? AND restriction!='none'",(kid,)).fetchone())

def incident_failure(c,kid,now):
    r=c.execute('SELECT round,count,locked_until FROM auth_failure_state WHERE kid=?',(kid,)).fetchone() or (0,0,0)
    stage,count,until=r
    if until>now:return
    count+=1
    if count>=12:
        stage+=1;count=0;until=now+300
        if kid=='owner':
            owner_guard.hold(c,'password',(get('owner_email') or {}).get('security'),900)
        c.execute("INSERT INTO auth_incidents(kid,opened,updated,failures) VALUES (?,?,?,12) ON CONFLICT(kid) DO UPDATE SET updated=excluded.updated,failures=CASE WHEN resolved=1 THEN 12 ELSE failures+12 END,opened=CASE WHEN resolved=1 THEN excluded.opened ELSE opened END,resolved=0",(kid,now,now))
        if stage>=2 and kid!='owner':
            c.execute("UPDATE auth_incidents SET restriction='quarantine',due=NULL WHERE kid=? AND restriction='none'",(kid,))
            c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
        access_event(c,kid,'Authentication threshold reached: round '+str(stage))
    c.execute('INSERT OR REPLACE INTO auth_failure_state VALUES (?,?,?,?)',(kid,stage,count,until))

@app.route('/api/auth-incidents',methods=['GET','POST'])
def auth_incidents():
    if not is_owner():abort(403)
    with closing(db()) as c,c:
        access_tables(c);mfa_tables(c)
        if request.method=='POST':
            if not hmac.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            if time.time()-session.get('mfa_at',0)>=300:return jsonify(error='Verify 2FA again before changing security incidents.'),403
            c.execute('BEGIN IMMEDIATE');q=request.get_json();kid=q.get('kid');action=q.get('action');now=time.time()
            if not isinstance(kid,str) or not c.execute('SELECT 1 FROM auth_incidents WHERE kid=?',(kid,)).fetchone():abort(404)
            if action=='recover':
                if kid=='owner' or not c.execute('SELECT 1 FROM account_credentials WHERE kid=?',(kid,)).fetchone():abort(403)
                if c.execute("SELECT 1 FROM auth_incidents WHERE kid=? AND restriction='recovering'",(kid,)).fetchone():abort(409,'Recovery is already open.')
                c.execute("UPDATE auth_incidents SET restriction='recovering',due=?,updated=?,resolved=0 WHERE kid=?",(now+30*86400,now,kid))
                c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
                c.execute('CREATE TABLE IF NOT EXISTS contact_codes (kid TEXT PRIMARY KEY,digest TEXT UNIQUE,expires REAL)')
                c.execute('DELETE FROM contact_codes WHERE kid=?',(kid,))
                c.execute('DELETE FROM state WHERE name=?',('github_sso:'+kid,))
                visibility_tables(c)
                for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(kid,)).fetchall():
                    c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,'private',secrets.token_urlsafe(32)))
                SYNC_CACHE.clear()
                c.execute('DELETE FROM state WHERE name=?',('compromise_recovery:'+kid,))
                from portfolio_hub.features.membership import tables as membership_tables
                membership_tables(c)
                address=c.execute('SELECT address FROM account_email WHERE kid=?',(kid,)).fetchone()
                if address and address[0]:g.compromise_notice=address[0]
                access_event(c,kid,'Confirmed compromise: recovery opened and work made private')
                return jsonify(ok=True)
            if action=='resolve':c.execute('UPDATE auth_incidents SET resolved=1 WHERE kid=?',(kid,))
            elif kid=='owner':abort(403)
            elif not c.execute('SELECT 1 FROM access_keys WHERE id=?',(kid,)).fetchone():abort(404)
            elif action in ('corrupt','blacklist','lift','reset'):
                if action=='corrupt' and q.get('confirm')!='CORRUPT':abort(400)
                restriction={'corrupt':'corrupted','blacklist':'blacklisted','lift':'none','reset':'quarantine'}[action]
                c.execute('UPDATE auth_incidents SET restriction=?,due=?,updated=? WHERE kid=?',(restriction,now+14*86400 if action=='corrupt' else None,now,kid))
                c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,));c.execute('DELETE FROM auth_failure_state WHERE kid=?',(kid,))
                if action=='reset':
                    key=secrets.token_urlsafe(32)
                    c.execute('UPDATE access_keys SET digest=? WHERE id=?',(hashlib.sha256(key.encode()).hexdigest(),kid))
                    c.execute('DELETE FROM account_credentials WHERE kid=?',(kid,));c.execute('DELETE FROM mfa_accounts WHERE kid=?',(kid,))
                    access_event(c,kid,'Owner reset authentication; quarantine retained')
                    return jsonify(ok=True,key=key)
            else:abort(400)
            access_event(c,kid,'Owner authentication incident action: '+action);return jsonify(ok=True)
        rows=c.execute("SELECT kid,opened,updated,failures,resolved,restriction,due,last_success FROM auth_incidents ORDER BY resolved,CASE WHEN restriction IN ('recovering','corrupted','blacklisted') THEN 0 WHEN restriction='quarantine' THEN 1 WHEN failures>0 THEN 2 ELSE 3 END,updated DESC LIMIT 500").fetchall()
        return jsonify(items=[dict(zip(('kid','opened','updated','failures','resolved','restriction','due','last_success'),r),name=profile_name(c,r[0]) or r[0],priority=incident_priority(r[5],r[3])) for r in rows])


def incident_priority(restriction,failures):
    if restriction in ('recovering','corrupted','blacklisted'):return 'High'
    if restriction=='quarantine':return 'Medium'
    return 'Low' if failures else 'Unknown'


# Versioned platform terms; acceptance is not blanket consent for optional processing.
@app.before_request
def platform_policy_gate():
    path=request.path
    if request.endpoint in ('youtube_integration.youtube_policy','youtube_integration.youtube_player'):
        return
    if path in ('/platform-policy','/api/platform-policy','/login','/access-login','/sign-in','/create-account','/create-account/invite','/logout','/access-logout','/two-factor','/owner-authenticator-reset','/api/logout','/api/session-activity','/ban-appeal','/api/server-maintenance'):return
    write=request.method in ('POST','PUT','PATCH','DELETE') and path.startswith('/api/')
    feature_write=request.method=='POST' and (path in ('/membership','/account-settings','/showcase','/staff-contact','/publishing-network','/age-safety','/sensitive-posts') or path.startswith('/classroom/'))
    if not write and not feature_write:
        if path=='/':
            session['policy_start_query']={k:v for k,v in request.args.items() if k in ('portfolio','project','key') and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',v)}
        return
    with closing(db()) as c,c:
        kid,_=profile_actor(c)
        if path=='/age-safety' and not kid and session.get('reader_session'):
            kid=readers.signed_in(c)
            if kid and c.execute('SELECT 1 FROM reader_accounts WHERE id=? AND terms=?',(kid,POLICY_VERSION)).fetchone():return
        if policy_accepted(c,kid):return
        if feature_write:
            if path=='/publishing-network':
                session['policy_start_query']={'portfolio':request.args.get('portfolio','')[:100]}
            else:session['policy_return_path']=path
            return redirect('/platform-policy',303)
        if path=='/api/engagement' and (request.get_json(silent=True) or {}).get('action')=='view':
            return jsonify(ok=True,tracked=False)
        return jsonify(error='Please accept the current platform terms before continuing.',policy_required=True),428


from portfolio_hub.web.monitor import Monitor
from flask import g
monitor=Monitor(DATA,get('server_monitor_settings'),signals=security_signals)
monitor.start()
SERVER_RATE_LIMITS={**DEFAULT_API_LIMITS,**(get('server_rate_limits') or {})}

@app.before_request
def monitor_enter():
    if request.endpoint=='traffic_status':
        monitor.record_status_check()
        return traffic_status()
    monitor.start()
    # Keep static assets, status and authenticated owner recovery reachable.
    exempt = (request.endpoint in ('frontend_asset','service_status') or owner_recovery_request()
              or bool(monitor.locked and session.get('owner') and is_owner()))
    channel={'frontend_asset':'asset','service_status':'status'}.get(request.endpoint)
    if request.endpoint=='email_entry' and not monitor.locked:exempt=False
    if not monitor.enter(exempt,channel=channel):
        return outage_response(monitor.public_pause_reason() or 'traffic',retry=20)
    g.monitor_public=not exempt
    g.monitor_started=time.monotonic()

@app.teardown_request
def monitor_leave(error):
    started=g.pop('monitor_started',None)
    if started is not None:
        monitor.leave(time.monotonic()-started,500 if error else getattr(g,'monitor_status',200),g.monitor_public)

@app.after_request
def monitor_status(response):
    g.monitor_status=response.status_code
    return response

@app.get('/traffic-status')
def traffic_status():
    if reset_state()['phase']=='locked':
        return jsonify(paused=True),503
    reason=monitor.public_pause_reason()
    owner_can_continue=bool(reason and session.get('owner') and is_owner())
    return jsonify(paused=bool(reason and not owner_can_continue),
                   suspected=reason in ('suspected_flood','restart_review') and not owner_can_continue)


@app.get('/api/server-active-users')
def server_active_users():
    if not is_owner():
        abort(403)
    with closing(db()) as c:
        return jsonify(active_account_counts(c))


def active_account_counts(c):
    now=time.time()
    cutoff=now-300
    tables={name for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    counts=dict(creator=0,reader=0,school=0)
    if {'session_activity','access_sessions','access_keys','moderation_holds','auth_incidents'}<=tables:
        counts['creator']=c.execute("""SELECT count(DISTINCT k.id)
          FROM session_activity a JOIN access_sessions s ON s.sid=a.sid JOIN access_keys k ON k.id=s.kid
          WHERE a.touched>? AND s.expires>? AND k.status='active' AND (k.expires IS NULL OR k.expires>?)
          AND NOT EXISTS (SELECT 1 FROM moderation_holds h WHERE h.kid=k.id)
          AND NOT EXISTS (SELECT 1 FROM auth_incidents i WHERE i.kid=k.id AND i.restriction!='none')""",
          (cutoff,now,now)).fetchone()[0]
    if {'reader_activity','reader_sessions','reader_accounts'}<=tables:
        counts['reader']=c.execute("""SELECT count(DISTINCT p.id) FROM reader_activity a
          JOIN reader_sessions s ON s.sid=a.sid JOIN reader_accounts p ON p.id=s.kid
          WHERE a.touched>? AND s.expires>? AND p.role='public'""",(cutoff,now)).fetchone()[0]
    if {'school_sessions','school_people'}<=tables:
        counts['school']=c.execute("""SELECT count(DISTINCT p.id) FROM school_sessions s
          JOIN school_people p ON p.id=s.person WHERE s.touched>? AND s.expires>? AND p.active=1""",
          (cutoff,now)).fetchone()[0]
    return dict(total=sum(counts.values()),groups=counts,window_minutes=5)


@app.get('/api/server-latency')
def server_latency():
    if not is_owner():
        abort(403)
    return jsonify(ok=True)


@app.route('/api/server-monitor',methods=['GET','POST'])
def server_monitor():
    if not is_owner():abort(403)
    if request.method=='GET':
        snapshot=monitor.snapshot(request.args.get('after',0,type=int))
        if request.args.get('vault')=='1':
            with closing(db()) as c:
                snapshot['vault']=vault_usage(c)
            snapshot['vault']['requests']=confidential.recent_requests()
            snapshot['scan_required']=upload_scan.enabled()
        if hasattr(store,'connection_stats'):
            snapshot['database']=store.connection_stats()
        return jsonify(snapshot)
    q=request.get_json(silent=True) or {};cfg=q.get('settings');code=q.get('code','')
    if isinstance(cfg,dict) and 'adaptive' not in cfg:
        cfg={**cfg,'adaptive':monitor.snapshot(2**63-1)['settings']['adaptive']}
    if not isinstance(cfg,dict) or set(cfg)!={'enabled','adaptive','threshold','duration','restricted','refresh'} or type(cfg['enabled']) is not bool or type(cfg['adaptive']) is not bool or any(type(cfg[k]) is not int for k in ('threshold','duration','restricted','refresh')) or not 1<=cfg['threshold']<=100000 or not 0<=cfg['duration']<=60 or cfg['restricted'] not in (0,1) or cfg['refresh'] not in (2,5,10,30) or not isinstance(code,str) or not re.fullmatch(r'[0-9]{6}',code):return jsonify(error='Invalid settings or code'),400
    with closing(db()) as c,c:
        mfa_tables(c);incident_tables(c);access_tables(c);c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT secret,last_step FROM mfa_accounts WHERE kid=?',('owner',)).fetchone()
        lock=c.execute('SELECT locked_until FROM auth_failure_state WHERE kid=?',('owner',)).fetchone()
        if lock and lock[0]>time.time():return jsonify(error='Verification temporarily locked'),429
        step=mfa_step(mfa_cipher().decrypt(row[0].encode()).decode(),code,row[1]) if row else None
        if step is None:
            mfa_event(c,'owner','server protection','failed','totp');return jsonify(error='Invalid or used code'),403
        c.execute('UPDATE mfa_accounts SET last_step=? WHERE kid=?',(step,'owner'))
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('server_monitor_settings',json.dumps(cfg)))
        mfa_event(c,'owner','server protection','success','totp');access_event(c,'owner','Server protection settings updated')
    monitor.configure(cfg)
    return jsonify(ok=True)

# Count arrivals before per-client rejection and shed load before costly hooks.
for admission in (api_budget,monitor_enter):
    app.before_request_funcs[None].remove(admission)
    app.before_request_funcs[None].insert(0,admission)

@app.route('/api/community',methods=['GET','POST'])
def community():
    q=request.get_json(silent=True) if request.method=='POST' else request.args
    if not hasattr(q,'get'):return jsonify(error='Invalid request'),400
    pid=q.get('pid','')
    if not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid):return jsonify(error='Invalid portfolio'),400
    with closing(db()) as c,c:
        access_tables(c);platform_tables(c);social_tables(c)
        c.execute('CREATE TABLE IF NOT EXISTS community_config(pid TEXT PRIMARY KEY, data TEXT NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS community_votes(pid TEXT,poll TEXT,kid TEXT,choice INTEGER,PRIMARY KEY(pid,poll,kid))')
        c.execute('CREATE TABLE IF NOT EXISTS community_suggestions(id INTEGER PRIMARY KEY,pid TEXT,kid TEXT,body TEXT,at REAL,status TEXT)')
        c.execute('CREATE INDEX IF NOT EXISTS community_suggestion_scope ON community_suggestions(pid,kid,at)')
        if request.method=='POST':
            if not hmac.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):return jsonify(error='Invalid security token'),403
            c.execute('BEGIN IMMEDIATE')
        actor,r=profile_actor(c)
        draftrow=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
        draft=json.loads(draftrow[0]) if draftrow else {}
        p=next((p for p in draft.get('portfolios',[]) if p['id']==pid),None)
        own=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone();creator=own[0] if own else 'owner'
        manage=bool(p and actor and (actor=='owner' or actor==creator or (r and portfolio_roles(c,r).get(pid)=='Admin')))
        public=any(p['id']==pid and 'community' not in p.get('hiddenSections',[]) for p in visible_snapshot(c).get('portfolios',[]))
        if not p or not (manage or public):return jsonify(error='Portfolio unavailable'),404
        row=c.execute('SELECT data FROM community_config WHERE pid=?',(pid,)).fetchone()
        cfg=json.loads(row[0]) if row else dict(enabled=False,poll='',options=[],poll_id='',suggestions=False,update='',audience='accounts',ends=0,results=True)
        if 'polls' not in cfg:cfg['polls']=[{k:cfg[k] for k in ('poll','options','poll_id','ends','results')}] if cfg.get('poll') else []
        selected=next((x for x in cfg['polls'] if x['poll_id']==q.get('poll_id')),None)
        allowed=bool(actor and (cfg['audience']!='friends' or manage or c.execute('SELECT 1 FROM friends WHERE a=? AND b=? AND accepted=1',tuple(sorted((actor,creator)))).fetchone()) and not c.execute('SELECT 1 FROM social_blocks WHERE (kid=? AND target=?) OR (kid=? AND target=?)',(actor,creator,creator,actor)).fetchone())
        if request.method=='POST':
            action=q.get('action')
            if action=='configure' and manage:
                polls=q.get('polls');update=q.get('update','');aud=q.get('audience','accounts')
                if not isinstance(polls,list) or len(polls)>3 or not isinstance(update,str) or len(update)>2000 or aud not in ('accounts','friends'):return jsonify(error='Invalid configuration'),400
                old={x['poll_id']:x for x in cfg['polls']};new=[];seen=set()
                for x in polls:
                    if not isinstance(x,dict):return jsonify(error='Invalid poll'),400
                    question=x.get('poll');options=x.get('options');ends=x.get('ends',0);ident=x.get('poll_id','')
                    if not isinstance(question,str) or not 1<=len(question.strip())<=200 or not isinstance(options,list) or not 2<=len(options)<=10 or any(not isinstance(o,str) or not 1<=len(o.strip())<=120 for o in options) or type(ends) not in (int,float) or not math.isfinite(ends) or ends<0 or not isinstance(ident,str) or (ident and (ident not in old or ident in seen)):return jsonify(error='Invalid poll'),400
                    seen.add(ident)
                    prior=old.get(ident)
                    if not prior or prior['poll']!=question or prior['options']!=options:
                        ident=secrets.token_hex(12)
                        prior=None
                    mode=c.execute('SELECT mode FROM portfolio_visibility WHERE pid=?',(pid,)).fetchone()
                    live=public or (mode and mode[0]=='unlisted' and any(v['id']==pid and dropped_portfolios.is_live(v) and 'community' not in v.get('hiddenSections',[]) for v in (get('public') or {}).get('portfolios',[])))
                    published=publication_time(prior,live,q.get('enabled') is True)
                    new.append(dict(poll=question,options=options,poll_id=ident,ends=ends,results=x.get('results') is True,published_at=published))
                goals=q.get('goals',cfg.get('goals',{}))
                if not isinstance(goals,dict) or set(goals)-{'views','likes'}:return jsonify(error='Invalid goals'),400
                for k,v in goals.items():
                    if not isinstance(v,dict) or set(v)!={'target','title','description','color','position'} or type(v['target']) is not int or not 1<=v['target']<=1000000000 or not isinstance(v['title'],str) or len(v['title'])>120 or not isinstance(v['description'],str) or len(v['description'])>500 or not isinstance(v['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',v['color']) or type(v['position']) is not int or not 0<=v['position']<=3:return jsonify(error='Invalid goal settings'),400
                cfg=dict(enabled=q.get('enabled') is True,suggestions=q.get('suggestions') is True,update=update,audience=aud,polls=new,goals=goals)
                if public and cfg['enabled'] and public_language.blocked_text(c,json.dumps(cfg,ensure_ascii=False)):
                    return jsonify(error='Remove restricted wording before sharing this community update.'),422
                for ident in old.keys()-{x['poll_id'] for x in new}:c.execute('DELETE FROM community_votes WHERE pid=? AND poll=?',(pid,ident))
                c.execute('INSERT OR REPLACE INTO community_config VALUES (?,?)',(pid,json.dumps(cfg)))
            elif action=='status' and manage:
                if type(q.get('id')) is not int or q.get('status') not in ('New','Under consideration','Accepted','Declined','Completed'):return jsonify(error='Invalid status'),400
                c.execute('UPDATE community_suggestions SET status=? WHERE pid=? AND id=?',(q['status'],pid,q['id']))
            elif action=='vote' and allowed and public and cfg['enabled'] and selected and (not selected['ends'] or selected['ends']>time.time()):
                choice=q.get('choice')
                if type(choice) is not int or not 0<=choice<len(selected['options']):return jsonify(error='Invalid or changed poll'),400
                existing=c.execute('SELECT choice FROM community_votes WHERE pid=? AND poll=? AND kid=?',(pid,selected['poll_id'],actor)).fetchone()
                if existing and existing[0]!=choice and time.time()<editable_after(selected):
                    return jsonify(error='Votes can be changed one hour after the poll is published.'),409
                c.execute('INSERT INTO community_votes VALUES (?,?,?,?) ON CONFLICT(pid,poll,kid) DO UPDATE SET choice=excluded.choice',(pid,selected['poll_id'],actor,choice))
            elif action=='suggest' and allowed and public and cfg['enabled'] and cfg['suggestions']:
                body=q.get('body','')
                if not isinstance(body,str) or not 1<=len(body.strip())<=2000:return jsonify(error='Suggestion must contain 1–2000 characters'),400
                if c.execute('SELECT 1 FROM community_suggestions WHERE pid=? AND kid=? AND at>?',(pid,actor,time.time()-1800)).fetchone():return jsonify(error='Please wait 30 minutes between suggestions'),429
                if c.execute('SELECT COUNT(*) FROM community_suggestions WHERE pid=?',(pid,)).fetchone()[0]>=1000:return jsonify(error='Suggestion box full'),429
                c.execute('INSERT INTO community_suggestions(pid,kid,body,at,status) VALUES (?,?,?,?,?)',(pid,actor,body.strip(),time.time(),'New'))
            else:return jsonify(error='Action not permitted'),403
            return jsonify(ok=True)
        if not cfg['enabled'] and not manage:return jsonify(enabled=False,manage=False)
        if not manage and public_language.blocked_text(c,json.dumps(cfg,ensure_ascii=False)):return jsonify(enabled=False,manage=False)
        polls=[]
        for poll in cfg['polls']:
            vote=c.execute('SELECT choice FROM community_votes WHERE pid=? AND poll=? AND kid=?',(pid,poll['poll_id'],actor)).fetchone() if actor else None
            counts=dict(c.execute('SELECT choice,COUNT(*) FROM community_votes WHERE pid=? AND poll=? GROUP BY choice',(pid,poll['poll_id']))) if poll['results'] or manage else {}
            polls.append(dict(poll,choice=vote[0] if vote else None,counts=counts,change_after=editable_after(poll)))
        inbox=[dict(id=i,body=b,at=t,status=s) for i,b,t,s in c.execute('SELECT id,body,at,status FROM community_suggestions WHERE pid=? ORDER BY id DESC LIMIT 100',(pid,))] if manage else []
        goals={}
        if cfg['enabled'] or manage:
            engagement_tables(c)
            for k,v in cfg.get('goals',{}).items():
                table={'views':'engagement_views','likes':'engagement_likes'}[k]
                goals[k]=dict(v,count=c.execute('SELECT COUNT(*) FROM '+table+' WHERE portfolio=?',(pid,)).fetchone()[0])
        return jsonify(goals=goals,enabled=cfg['enabled'],suggestions=cfg['suggestions'],update=cfg['update'],audience=cfg['audience'],polls=polls,manage=manage,allowed=allowed,inbox=inbox)


# Central maintenance: persistent, non-destructive, single-process write barrier.
from flask import g
RESET_LOCK=RLock()
RESET_FILE=DATA/'server-maintenance.json'
def reset_state():
    try:
        state=json.loads(RESET_FILE.read_text(encoding='utf-8'))
        if not isinstance(state,dict) or state.get('phase') not in ('normal','announced','locked'):raise ValueError('Invalid maintenance state')
        return state
    except FileNotFoundError:return {'phase':'normal','deadline':0}
    except Exception:return {'phase':'locked','deadline':0,'error':'Maintenance state unreadable'}
def reset_store(d):
    tmp=RESET_FILE.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(d,f);f.flush();os.fsync(f.fileno())
    os.replace(tmp,RESET_FILE)

OWNER_DECOY_PATTERN=r'[A-Za-z0-9]{20,64}'


def trip_owner_decoy(c, code, context):
    if not re.fullmatch(OWNER_DECOY_PATTERN,code):
        return False
    stored=c.execute("SELECT value FROM state WHERE name='owner_decoy_recovery'").fetchone()
    if not stored or not hmac.compare_digest(json.loads(stored[0]),mfa_recovery_hash('owner',code)):
        return False
    owner_guard.hold(c,owner_guard.network_scope(),(get('owner_email') or {}).get('security'),3600)
    c.execute("DELETE FROM state WHERE name='owner_session'")
    session.clear()
    mfa_event(c,'owner',context,'security lock','decoy recovery')
    g.owner_decoy_alert=True
    return True


@app.route('/owner-decoy',methods=['GET','POST'])
def owner_decoy():
    if not is_owner():abort(403)
    notify=mail_configured() and bool((get('owner_email') or {}).get('security'))
    error=''
    with closing(db()) as c,c:
        if request.method=='POST':
            if not owner_recent() or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            c.execute('BEGIN IMMEDIATE')
            if request.form.get('action')=='disable':
                c.execute("DELETE FROM state WHERE name='owner_decoy_recovery'")
                mfa_event(c,'owner','decoy configuration','success','disarmed')
                return redirect(request.path,303)
            if request.form.get('action')!='arm':abort(400)
            code=request.form.get('code','').strip()
            if not notify:error='Configure and verify the Owner security email before arming the decoy.'
            elif not re.fullmatch(OWNER_DECOY_PATTERN,code):error='Use 20 to 64 letters and digits.'
            else:
                digest=mfa_recovery_hash('owner',code)
                recovery=c.execute("SELECT recovery FROM mfa_accounts WHERE kid='owner'").fetchone()
                if not recovery or any(hmac.compare_digest(digest,actual) for actual in json.loads(recovery[0])):
                    error='Choose a separate dummy code. An actual recovery code cannot be used.'
                else:
                    c.execute("INSERT OR REPLACE INTO state VALUES (?,?)",('owner_decoy_recovery',json.dumps(digest)))
                    mfa_event(c,'owner','decoy configuration','success','armed')
                    return redirect(request.path,303)
        armed=bool(c.execute("SELECT 1 FROM state WHERE name='owner_decoy_recovery'").fetchone())
    return render_template('accounts/owner_decoy.html',title='Decoy recovery code',armed=armed,notify=notify,error=error,csrf=csrf(),pattern=OWNER_DECOY_PATTERN)


@app.get('/api/server-maintenance')
def reset_status():
    d=reset_state()
    owner=is_owner()
    return jsonify(phase=d['phase'],deadline=d.get('deadline',0),now=time.time(),owner=owner,reason=d.get('reason') if owner else None)

@app.post('/api/server-maintenance')
@protected
def reset_action():
    if not owner_recent():return jsonify(error='Verify two-factor authentication again first.'),403
    return maintenance_transition((request.get_json(silent=True) or {}).get('action'))


def maintenance_transition(action):
    with RESET_LOCK:
        d=reset_state();now=time.time()
        if action=='manual_pause' and d['phase']!='locked':
            d={'phase':'locked','deadline':0,'locked':now,'reason':'manual_maintenance'}
        elif action=='security_lock' and d['phase']!='locked':
            d={'phase':'locked','deadline':0,'locked':now,'reason':'owner_security'}
        elif action=='funding_pause' and d['phase']!='locked':
            d={'phase':'locked','deadline':0,'locked':now,'reason':'funding'}
        elif action=='announce' and d['phase']=='normal':
            d={'phase':'announced','deadline':now+86400,'announced':now}
        elif action=='lock' and d['phase']=='announced' and now>=d['deadline']:
            d=dict(d,phase='locked',locked=now,reason='mandatory_update')
        elif action=='cancel' and d['phase']=='announced':d={'phase':'normal','deadline':0}
        elif action=='reopen' and (d['phase']=='locked' or monitor.locked):
            if d['phase']=='locked':d={'phase':'normal','deadline':0}
            monitor.resume()
            SYNC_CACHE.clear()
        else:return jsonify(error='Action unavailable; the mandatory 24-hour delay cannot be bypassed.'),409
        reset_store(d)
        app.logger.warning('Owner maintenance transition: %s',action)
        return jsonify(ok=True,**d)

@app.before_request
def reset_barrier():
    read=request.method in ('GET','HEAD','OPTIONS')
    blocked=maintenance_rejection(reset_state(),read)
    if blocked is not None:return blocked
    if not read and request.endpoint!='upload':
        RESET_LOCK.acquire()
        g.reset_lock=True
        return maintenance_rejection(reset_state(),read)


def maintenance_rejection(state,read):
    if state['phase']!='locked':return
    if state.get('reason') in ('manual_maintenance','mandatory_update') or state.get('error'):
        maintenance_asset=request.endpoint=='frontend_asset' and request.view_args['name'] in AUTH_PAGE_ASSETS
        if owner_recovery_request() or read and (maintenance_asset or request.endpoint=='service_status'):return
        return outage_response(outage_reason(state))
    if request.endpoint in ('login','email_entry') or request.path in ('/api/server-maintenance','/api/database-backup','/api/database-backup-inspect','/login','/two-factor','/logout','/api/logout','/access-login','/sign-in','/create-account','/create-account/invite','/access-logout','/api/session-activity','/owner-authenticator-reset','/platform-policy','/api/platform-policy'):return
    if read and request.endpoint in ('frontend_asset','service_status'):return
    if state.get('reason')=='funding' and request.endpoint in ('donate','stripe_webhook'):return
    if read and is_owner():return
    return outage_response(outage_reason(state))


def owner_recovery_request():
    if request.endpoint=='email_entry':return True
    if request.endpoint=='login':
        portal=(request.view_args or {}).get('portal')
        return (portal=='bookmark' and (bool(OWNER_PORTAL_PATH) or valid_mail_entry())) or (portal is None and OWNER_LOGIN_FALLBACK) or bool(portal and OWNER_PORTAL_PATH and secrets.compare_digest(portal.encode(),OWNER_PORTAL_PATH.encode()))
    if request.endpoint in ('two_factor','owner_authenticator_reset','server_management','reset_action','reset_status','server_monitor'):
        return bool(session.get('owner') and session.get('sid'))
    return False


OUTAGE_DETAILS={
    'manual_maintenance':'The owner paused activity for maintenance. Access resumes when the owner reopens the site.',
    'traffic':'Traffic is high for the current server capacity. Please try again shortly.',
    'suspected_flood':'We detected unusual traffic that could be a DDoS attack. Public activity is temporarily paused. This pause does not sign you out.',
    'restart_review':'Public activity remains paused after a restart during severe traffic. An administrator will check the service before reopening.',
    'owner_security':'Public access is paused while we investigate a possible security breach.',
    'decoy_recovery':'Public access is paused while we investigate a possible security breach.',
    'funding':'Nexovia Hub has paused public access because funding for hosting ran out.',
    'mandatory_update':'Public access is paused while we apply mandatory updates.',
    'unexpected':'Nexovia Hub is experiencing an unexpected server issue.',
}


def outage_reason(state):
    return state.get('reason') or ('unexpected' if state.get('error') else 'mandatory_update')


def outage_response(reason, detail=None, retry=300):
    if reason not in OUTAGE_DETAILS:reason='unexpected'
    message=detail or OUTAGE_DETAILS[reason]
    headers={'Retry-After':str(retry),'Cache-Control':'no-store'}
    if request.path.startswith('/api/'):
        return jsonify(error=message,reason=reason,status_url='/status'),503,headers
    return render_template('accounts/security_lock.html',message=message,funding=reason=='funding',
                           traffic_pause=reason in ('traffic','suspected_flood','restart_review'),
                           traffic_retry=reason in ('traffic','suspected_flood','restart_review') and request.method=='GET'),503,headers


@app.get('/status')
def service_status():
    state=reset_state()
    if state['phase']=='locked':return outage_response(outage_reason(state))
    if reason:=monitor.public_pause_reason():return outage_response(reason,retry=20)
    message='Mandatory updates are scheduled. Public access is open for now.' if state['phase']=='announced' else 'Nexovia Hub is available.'
    return render_template('accounts/security_lock.html',online=True,message=message),200,{'Cache-Control':'no-store'}


@app.errorhandler(500)
def server_error(error):
    return outage_response('unexpected')


@app.errorhandler(503)
def service_error(error):
    return outage_response('unexpected',error.description if error.description!=type(error).description else None)

SECURITY_REVIEW_DESTINATIONS=frozenset((
    '/management/security-overview','/schools/provision','/management/professions',
    '/management/payment-links','/sales/review-queue','/showcase','/management/ftc-awards',
    '/management/sales-counts','/management/creator-verification'
))


@app.context_processor
def security_review_context():
    path=request.path
    if path not in SECURITY_REVIEW_DESTINATIONS:
        return {}
    if request.args.get('from')=='security-review':
        entry=[path,dashboard_tab(request.args.get('tab'))]
        session['security_review_destination']=entry
    else:
        entry=session.get('security_review_destination',[])
        if request.headers.get('Sec-Fetch-Site')=='none':
            session.pop('security_review_destination',None)
            return {}
    if len(entry)==2 and entry[0]==path:
        return {'security_review_back':'/management/security?tab='+dashboard_tab(entry[1])}
    return {}


@app.route('/management/security',methods=['GET','POST'])
@app.get('/api/security-review')
def management_security():
    back_tab=dashboard_tab(request.args.get('tab'))
    with closing(db()) as c,c:
        actor=management_actor(c)
        if request.method=='POST':
            if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
            action=request.form.get('action')
            if action=='reviewed' and 0<=time.time()-session.get('mfa_at',0)<300:
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('dependency_review_at',json.dumps(time.time())))
            elif action=='seen' and actor=='owner':
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('manager_changes_seen',json.dumps(time.time())))
            else:abort(403)
            return redirect('/management/security'+('?tab='+back_tab if request.args.get('tab') else ''),303)
        support_tables(c)
        applications=application_counts(c)
        counts={'Creator applications':applications['creator'],'School applications':applications['school']}
        counts['Support requests']=c.execute("SELECT COUNT(*) FROM support_requests WHERE status='open' AND subject NOT IN (?,?)",('Creator account application','School application')).fetchone()[0]
        incident_tables(c)
        counts['Sign-in incidents']=c.execute('SELECT COUNT(*) FROM auth_incidents WHERE resolved=0').fetchone()[0]
        professions.tables(c)
        if actor=='owner':
            seen=c.execute('SELECT value FROM state WHERE name=?',('manager_changes_seen',)).fetchone()
            counts['New manager changes']=c.execute('SELECT COUNT(*) FROM access_audit WHERE event LIKE ? AND at>?',('Manager action %',json.loads(seen[0]) if seen else 0)).fetchone()[0]
        counts['Profession checks']=c.execute("SELECT COUNT(*) FROM professional_profiles WHERE status='pending'").fetchone()[0]
        tables={row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        queues=(
            ('Content reports','moderation_cases','SELECT COUNT(*) FROM moderation_cases WHERE resolved=0'),
            ('Chat reports','message_reports','SELECT COUNT(*) FROM message_reports WHERE resolved=0'),
            ('Account reports','account_reports','SELECT COUNT(*) FROM account_reports'),
            ('Appeals','ban_appeals',"SELECT COUNT(*) FROM ban_appeals WHERE status='pending'"),
            ('Bug reports','bug_reports',"SELECT COUNT(*) FROM bug_reports WHERE status='new'"),
            ('Payment links','seller_checkouts',"SELECT COUNT(*) FROM seller_checkouts WHERE state='pending'"),
            ('Customer review reports','sale_review_reports',"SELECT COUNT(*) FROM sale_review_reports WHERE resolution=''"),
            ('Showcase requests','showcase',"SELECT COUNT(*) FROM showcase WHERE status='pending'"),
            ('FIRST awards','ftc_awards',"SELECT COUNT(*) FROM ftc_awards WHERE status='pending'"),
            ('Creator verification','creator_qualification',"SELECT COUNT(*) FROM creator_qualification WHERE state='pending'"),
            ('External sales proof','external_sales_claims',"SELECT COUNT(*) FROM external_sales_claims WHERE status='pending'"),
        )
        for label,table,query in queues:
            counts[label]=c.execute(query).fetchone()[0] if table in tables else 0
        reviewed=c.execute('SELECT value FROM state WHERE name=?',('dependency_review_at',)).fetchone()
        if request.path.startswith('/api/'):
            from portfolio_hub.features import dependency_alerts
            return jsonify(counts=counts,advisories=dependency_alerts.current(),reviewed=json.loads(reviewed[0]) if reviewed else None,limited=api_limiter.limited,traffic=monitor.snapshot(10**18)['latest'])
        events=c.execute("SELECT kid,event FROM access_audit WHERE event LIKE 'Manager action %' ORDER BY at DESC LIMIT 15").fetchall()
    return render_template('security_review.html',title='Security review',counts=counts,events=events,token=csrf(),owner=actor=='owner',back_tab=back_tab)


def audit_security_overview(connection,status,detail):
    owner_activity_tables(connection)
    connection.execute('INSERT INTO owner_activity (at,operation,method,status,detail) VALUES (?,?,?,?,?)',
                       (time.time(),'Security overview download','POST',status,detail))
    connection.execute('DELETE FROM owner_activity WHERE id <= (SELECT MAX(id)-5000 FROM owner_activity)')


def security_overview_snapshot():
    return {
        'Access model':'Invitation-only creator preview' if app.config['PRIVATE_PREVIEW'] else 'Public browsing preview',
        'Database engine':'PostgreSQL' if os.environ.get('NEXOVIA_DB_BACKEND')=='postgres' else 'SQLite',
        'Object storage':'Configured' if BUCKET_ENABLED else 'Local storage',
        'Image text scanning':'Configured' if os.environ.get('NEXOVIA_OCR_BINARY') else 'Not configured',
        'Email delivery provider':'Configured' if mail_configured() else 'Not configured',
    }


from portfolio_hub.features import security_overview as security_overview_export
security_overview_export.register(
    app,db,owner_password_session,csrf,PASSWORD,lambda:mail_configured(),
    lambda *args:mail_send(*args),lambda event:email_alert(event),audit_security_overview,security_overview_snapshot,
)


@app.route('/server-management',methods=['GET','POST'])
def server_management():
    if not is_owner():abort(403)
    error=''
    if request.method=='POST':
        if not owner_recent() or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
        if request.form.get('section')=='discord-community':
            invite = '' if request.form.get('discord_action') == 'clear' else request.form.get('invite', '').strip()
            if invite and not discord_invite(invite):
                abort(400, 'Enter a Discord invite starting with https://discord.gg/ or https://discord.com/invite/.')
            else:
                with closing(db()) as c, c:
                    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',
                              (DISCORD_COMMUNITY_SETTING, json.dumps(invite)))
                    access_tables(c)
                    access_event(c, 'owner', 'Discord community link updated')
                return redirect('/server-management?discord=saved#discord-community', 303)
        elif request.form.get('section')=='birthday-rotation':
            raw=request.form.get('rotation_hours','')
            if not re.fullmatch(r'[0-9]{1,3}',raw) or not 0<=int(raw)<=720:abort(400)
            with closing(db()) as c,c:
                if int(raw) and not birthday_rotation.status(c)['configured']:
                    abort(409,'Provision a separate birthday key before enabling rotation.')
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(birthday_rotation.CONFIG,json.dumps(int(raw))))
                access_event(c,'owner','Private birthday rotation interval updated')
            return redirect('/server-management#encryption',303)
        if request.form.get('section')=='upload-processing':
            raw=request.form.get('processing_mb','').strip()
            if (not re.fullmatch(r'[0-9]{1,5}',raw)
                    or not 1_000<=int(raw)<=upload_processing.MAX_PROCESSING_MB):
                abort(400,'Enter a processing budget within the displayed bounds.')
            with closing(db()) as c,c:
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('upload_processing_mb',json.dumps(int(raw))))
                access_event(c,'owner','Upload processing budget updated')
            return redirect('/server-management#uploads',303)
        if request.form.get('section')=='owner-upload':
            raw=request.form.get('owner_upload','').strip()
            if raw and (not re.fullmatch(r'[0-9]{1,4}',raw) or int(raw)>MEDIA_FILE_MAX_MB):
                abort(400,f'Enter a whole number from 0 to {MEDIA_FILE_MAX_MB} MB, or leave it blank.')
            with STORAGE_LOCK,closing(db()) as c,c:
                settings=account_overrides(c,'owner')
                settings['upload']=int(raw) if raw else None
                c.execute('INSERT OR REPLACE INTO account_overrides VALUES (?,?)',('owner',json.dumps(settings)))
                access_event(c,'owner','Owner upload override updated')
            return redirect('/server-management#uploads',303)
        if 'action' in request.form:
            if request.form.get('confirmed')!='1':abort(400)
            result=maintenance_transition(request.form['action'])
            if not isinstance(result,tuple):return redirect('/server-management#activity',303)
            error=result[0].get_json()['error']
        else:
            section=request.form.get('section')
            if section not in SERVER_FIELDS:abort(400)
            try:values=server_form_values(request.form,section)
            except ValueError as exc:abort(400,str(exc))
            with STORAGE_LOCK,closing(db()) as c,c:
                if section=='storage':
                    c.execute('BEGIN IMMEDIATE')
                    before=storage_capacity.summary(c)
                    if 'media_mb' in values and values['media_mb']*1_000_000!=before['capacity']:
                        abort(403,'Change total capacity in the verified Storage allocation panel.')
                    saved={'team_limits':{k:values[k] for k in ('mb','created','memberships')},
                           'max_active_accounts':values['capacity']}
                else:
                    keys={'traffic':'server_rate_limits','overload':'server_monitor_settings',
                          'uploads':'upload_limits','sessions':'security_policy','cleanup':'maintenance_config'}
                    key=keys[section]
                    if section=='traffic':values={**SERVER_RATE_LIMITS,**values}
                    if section=='overload':values={**monitor.snapshot(2**63-1)['settings'],**values}
                    if section=='sessions':values['idle_defaults_version']=1
                    saved={key:values}
                c.executemany('INSERT OR REPLACE INTO state VALUES (?,?)',[(k,json.dumps(v)) for k,v in saved.items()])
                if section=='storage':storage_capacity.check(c,before)
                access_event(c,'owner','Server management limits updated: '+section)
            if section=='traffic':SERVER_RATE_LIMITS.update(values)
            if section=='overload':
                monitor.configure(values)
            return redirect('/server-management#'+section,303)
    state=reset_state();now=time.time()
    stats=monitor.snapshot(2**63-1)
    open_to_public=state['phase']=='normal' and not stats['locked']
    if state['phase']=='locked' or stats['locked']:
        actions=[('reopen','Enable server activity')]
        if state['phase']!='locked':
            actions.append(('manual_pause','Keep public activity paused for manual review'))
        message=OUTAGE_DETAILS.get(outage_reason(state),'') if state['phase']=='locked' else OUTAGE_DETAILS[stats['reason'] or 'traffic']
    else:
        actions=[('manual_pause','Pause all public activity'),('security_lock','Pause for security review'),('funding_pause','Pause for funding')]
        if state['phase']=='announced':
            message='Mandatory update announced for '+datetime.fromtimestamp(state['deadline'],timezone.utc).strftime('%d %b %Y %H:%M UTC')+'.'
            actions.append(('cancel','Cancel announcement'))
            if now>=state['deadline']:actions.append(('lock','Start scheduled maintenance'))
        else:
            message='Public activity is open.'
            actions.append(('announce','Announce a mandatory update'))
    with closing(db()) as c,c:
        _,maximum=active_account_capacity(c,now)
        owner_upload=account_upload_allowance(c,'owner')
        processing_mb=storage_capacity.state_value(c,'upload_processing_mb',upload_processing.DEFAULT_PROCESSING_MB)
        rotation=birthday_rotation.status(c)
        counters=security_signals.summary(c)
        groups=[('traffic','Traffic limits',SERVER_RATE_LIMITS),('overload','Overload protection',stats['settings']),
                ('uploads','Upload limits',upload_limits()),('storage','Storage and account limits',
                 {**team_limits(c),'media_mb':storage_limit()//1_000_000,'capacity':maximum}),
                ('sessions','Session and chat limits',security_policy(c)),('cleanup','Automatic cleanup',maintenance_config(c))]
    database=storage_label(DATABASE_LIMIT_BYTES//1_000_000) if DATABASE_LIMIT_BYTES else 'host default'
    return render_template('server_management.html',discord_invite=discord_invite(get(DISCORD_COMMUNITY_SETTING)),
                          discord_saved=request.args.get('discord')=='saved',title='Server management',fields=SERVER_FIELDS,
                          message=message,groups=groups,counters=counters,latest=stats['latest'],actions=actions,database=database,
                          owner_upload=owner_upload,media_file_max=MEDIA_FILE_MAX_MB,rotation=rotation,
                          processing_mb=processing_mb,processing_max_mb=upload_processing.MAX_PROCESSING_MB,
                          processing_slots=upload_processing.MAX_ACTIVE_UPLOADS,processing_active=UPLOAD_PROCESSING.status()[0],
                          open=open_to_public,csrf=csrf(),recent=owner_recent(),error=error)


@app.teardown_request
def reset_release(error):
    if g.pop('reset_lock',False):RESET_LOCK.release()

# Reject attack traffic before a write can queue behind the maintenance gate.
request_hooks=app.before_request_funcs[None]
request_hooks.remove(reset_barrier)
request_hooks.insert(request_hooks.index(monitor_enter)+1,reset_barrier)


def matches_upload(ext,head):
    signatures={'.jpg':head.startswith(b'\xff\xd8\xff'),'.jpeg':head.startswith(b'\xff\xd8\xff'),'.png':head.startswith(b'\x89PNG\r\n\x1a\n'),'.gif':head.startswith((b'GIF87a',b'GIF89a')),'.webp':head[:4]==b'RIFF' and head[8:12]==b'WEBP','.wav':head[:4]==b'RIFF' and head[8:12]==b'WAVE','.ogg':head.startswith(b'OggS'),'.flac':head.startswith(b'fLaC'),'.pdf':head.startswith(b'%PDF-'),'.mp4':head[4:8]==b'ftyp','.mov':len(head)>=12 and head[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free') and (int.from_bytes(head[:4],'big')>=8 or int.from_bytes(head[:4],'big') in (0,1)),'.m4a':head[4:8]==b'ftyp','.webm':head.startswith(b'\x1a\x45\xdf\xa3'),'.mp3':head.startswith(b'ID3') or (len(head)>1 and head[0]==255 and head[1]&224==224)}
    return ext in TYPES and bool(signatures.get(ext))


from portfolio_hub.features.github_connection import register_github
register_github(app,db,profile_actor,csrf)
from portfolio_hub.features.sso import register_sso, sso_binding
register_sso(app,db,access_identity,csrf,creator_signin,account_status)
google_signin.register_google_signin(app,db,access_identity,csrf,creator_signin,policy_accepted,access_event)
from portfolio_hub.features.compromise_recovery import register_recovery
register_recovery(app,db,csrf,lambda *args:mail_send(*args),access_event)
from portfolio_hub.features.identity_connections import register_identity_connections
register_identity_connections(app,db,profile_actor,policy_accepted)
from portfolio_hub.features.twitch_analytics import register_twitch_analytics
register_twitch_analytics(app,db,profile_actor,policy_accepted)
from portfolio_hub.features.repositories import register_repositories,valid_repo
from portfolio_hub.features.donations import register_donations
register_repositories(app,csrf)
register_donations(app,db,csrf,profile_actor)
from portfolio_hub.features.payments import register_payments

def stripe_payment_notice(kind,cents,currency,ref):
    address=(get('owner_email') or {}).get('security')
    if not address:raise ValueError('Owner security email is not configured')
    mail_send(address,'Nexovia Hub payment received',f'Stripe confirmed a {kind} payment of {cents/100:.2f} {currency.upper()}.\nPayment reference: {ref}\nReview it in the Stripe dashboard for details.')

register_payments(app,db,is_owner,owner_recent,stripe_payment_notice)
from portfolio_hub.features.plan_checkout import register_plan_checkout
from portfolio_hub.features.membership import storage_attention
register_plan_checkout(app,db,profile_actor,csrf,policy_accepted)
register_monthly_portal(app,db,profile_actor,csrf)
from portfolio_hub.features.provider_security import register_provider_security
register_provider_security(app,db,is_owner,owner_recent)
from portfolio_hub.features.costs import register_owner_costs
def can_read_hosting_usage(c):
    actor,_=profile_actor(c)
    return bool(actor and website_manager(c,actor))

register_owner_costs(app,db,is_owner,csrf,can_read_hosting_usage,monitor)
register_finance(app,db,profile_actor,owner_recent,csrf,mfa_tables,account_status,access_event)
register_age_safety(app,db,profile_actor,owner_recent,csrf,staff_access,account_status,access_event)
from portfolio_hub.features import guardian_portal

def send_guardian_email(address,subject,body):
    if not MAIL_SLOTS.acquire(False):return False
    try:
        mail_send(address,subject,body)
        return True
    except Exception:
        app.logger.warning('Guardian email delivery failed')
        return False
    finally:
        MAIL_SLOTS.release()


def guardian_hide_portfolio(c,kid,pid):
    if not c.execute('SELECT 1 FROM portfolio_owners WHERE kid=? AND pid=?',(kid,pid)).fetchone():return False
    visibility_tables(c)
    c.execute('INSERT OR REPLACE INTO portfolio_visibility VALUES (?,?,?)',(pid,'private',secrets.token_urlsafe(32)))
    SYNC_CACHE.clear()
    return True


def guardian_portfolio_titles(rows):
    if not rows:return []
    names={p['id']:p.get('banner',{}).get('title','Portfolio') for p in (get('public') or {}).get('portfolios',[])}
    return [(pid,names[pid]) for pid, in rows if pid in names]


guardian_portal.register_guardian_portal(app,db,profile_actor,csrf,account_status,access_event,
                                        send_guardian_email,guardian_hide_portfolio,guardian_portfolio_titles)
register_sponsors(app,db,is_owner,owner_recent,csrf,access_event)
def export_verify(c,kid,row,code):
    from cryptography.fernet import InvalidToken
    try:
        step=mfa_step(mfa_cipher().decrypt(row[3].encode()).decode(),code,row[4])
    except (ValueError,TypeError,InvalidToken):
        return False
    return step is not None and c.execute('UPDATE mfa_accounts SET last_step=? WHERE kid=? AND last_step=?',
                                           (step,kid,row[4])).rowcount==1

def export_file(name,size):
    if not valid_media_name(name):raise ValueError()
    path=MEDIA/name
    if path.is_file() and not path.is_symlink() and path.stat().st_size==size:
        return path.open('rb')
    if not BUCKET_ENABLED:raise FileNotFoundError()
    obj=bucket_client().get_object(Bucket=bucket_name(),Key=BUCKET_PREFIX+name)
    if obj['ContentLength']!=size:
        obj['Body'].close()
        raise ValueError()
    return obj['Body']

data_export.register(app,db,access_identity,csrf,export_verify,lambda *a,**kw:mail_send(*a,**kw),
                     valid_media_name,export_file)

def vault_principal(c,school):
    if school:
        from portfolio_hub.schools.store import digest
        token=session.get('school_session')
        if not token or not g.get('school_user'):return None
        now=time.time()
        row=c.execute("""SELECT p.school,p.id,p.email FROM school_sessions s
            JOIN school_people p ON p.id=s.person JOIN schools k ON k.id=p.school
            JOIN school_terms t ON t.person=p.id AND t.version=?
            WHERE s.digest=? AND p.id=? AND p.active=1 AND p.role='admin'
            AND s.expires>? AND s.touched>?""",
            (POLICY_VERSION,digest(token),g.school_user['id'],now,now-1800)).fetchone()
        if row and re.fullmatch('[a-zA-Z0-9-]{1,100}',row[0]) and valid_mail_address(row[2]):
            return Principal('school:'+row[0],row[1],token,row[2])
        return None
    if not owner_password_session(c) or owner_guard.held(c):return None
    row=c.execute("SELECT generation FROM mfa_accounts WHERE kid='owner'").fetchone()
    if not row or session.get('mfa_verified')!=[session['sid'],row[0]]:return None
    address=storage_capacity.state_value(c,'owner_email',{}).get('security')
    return Principal('owner','owner',session['sid'],address) if valid_mail_address(address) else None

def vault_step_up(c,password,code):
    row=c.execute("SELECT secret,last_step FROM mfa_accounts WHERE kid='owner'").fetchone()
    if not row or not 1<=len(password)<=1024 or not check_password_hash(PASSWORD,password):return False
    step=mfa_step(mfa_cipher().decrypt(row[0].encode()).decode(),code,row[1])
    if step is None:return False
    return c.execute("UPDATE mfa_accounts SET last_step=? WHERE kid='owner' AND last_step=?",(step,row[1])).rowcount==1

confidential=Vault(vault_host,db,vault_principal,vault_step_up,csrf,lambda:mail_configured(),
                   lambda *a,**kw:mail_send(*a,**kw),VAULT_WAKE,lambda:reset_release(None))

@app.route('/confidential-vault',methods=['GET','POST'])
def confidential_vault():
    return confidential.view()

app.extensions['confidential_vault']=confidential
register_schools(app,db,csrf,profile_actor,website_manager,lambda *args: mail_send(*args))
register_marketplace(app,db,profile_actor,profile_name,visible_snapshot,csrf,policy_accepted,owner_recent,
                     actor_info,access_event,incident_restricted)
@app.get('/api/world-growth')
def world_growth():
    with closing(db()) as c,c:
        plan_catalog(c)
        row=c.execute('SELECT unlocked FROM plan_growth WHERE id=1').fetchone()
    stamp=row[0] if row else 0
    return jsonify(announcement=stamp if 0<=time.time()-stamp<7*86400 else None)

professions.register_professions(app,db,profile_actor,actor_info,owner_recent,csrf,access_event)
browsing_profiles.register_reader_management(app,db,is_owner,owner_recent,csrf,access_event)
reader_portfolios.register(app,db,csrf,actor_info,access_event,credential_location)
readers.register_readers(app,db,csrf,lambda *args: mail_send(*args),mfa_tables)
register_reader_authenticator(app,db,csrf,lambda *args: mail_send(*args),mfa_tables,mfa_cipher,
                              mfa_step,mfa_recovery_hash,mfa_event,incident_restricted)
def homepage_account():
    if session.get('owner'):
        return is_owner(),False
    if session.get('access_sid') or session.get('reader_session'):
        with closing(db()) as connection, connection:
            identity=access_identity(connection)
            if identity:
                count=connection.execute('SELECT used FROM access_keys WHERE id=?',(identity[0],)).fetchone()
                return True,bool(count and 1<=count[0]<=10)
            return bool(readers.signed_in(connection)),False
    return False,False


def public_website_review_badges(connection, kid):
    preset = account_preset(connection, kid)
    label = {first_roles.MEMBER:'FIRST member', VERIFIED_CREATOR: 'Verified Creator', 'collaborator': 'Collaborator',
             'readonly': 'Read-only member'}.get(preset, 'Creator')
    labels = [label]
    if staff_access(connection, kid):
        labels.append('Nexovia Hub staff')
    if profile_review.trusted(connection, kid):
        labels.append('Special Trusted User')
    labels.extend(
        f"{'Certified' if badge['certified'] else 'Verified'} {badge['name']}"
        for badge in professions.badges(connection, kid) if badge['verified']
    )
    return labels


def homepage_review_count():
    with closing(db()) as connection:
        return website_reviews.published_count(connection)

register_public_routes(app,ROOT,csrf,homepage_account,homepage_review_count,get)
client_briefs.register(app,db,profile_actor,profile_name,visible_snapshot,commission_scope,csrf,policy_accepted)
website_reviews.register(app,db,profile_actor,profile_name,profile_data,managed_age_status,
                         public_website_review_badges,lambda c: 'inbox' in actor_info(c)[2],
                         csrf,policy_accepted,public_home,access_event)



@app.before_request
def private_preview_gate():
    if not app.config['PRIVATE_PREVIEW'] or request.endpoint is None:
        return
    path=request.path
    if path in ('/public-account','/browsing-portfolio','/browsing-authenticator-reset','/finance',
                '/membership','/api/owner-checkout',
                '/donate','/support/plans','/membership/checkout','/membership/billing','/api/storage-plans'):
        abort(404)
    if request.endpoint=='two_factor' and session.get('reader_session'):
        abort(404)
    if owner_recovery_request() or request.endpoint in (
        'sponsor_offer','frontend_asset','service_status','stripe_webhook','signed_provider_incident',
        'access_login','create_account','creator_invitation','creator_providers','creator_invite_check','creator_application','school_application','two_factor','ban_appeal','robots_file','illegal_content_notice',
        'account_deletion','compromise_recovery','guardian_signin','guardian_portal','sso_gate','sso_finish','github_return','google_signin_start','google_signin_callback','google_signin_finish',
        'schools.login','schools.setup','schools.verify','schools.join',
    ) or path in ('/schools/cookie-preferences','/platform-policy','/content-terms','/policies','/privacy-policy','/terms-of-service'):
        return
    school_user=getattr(g,'school_user',None)
    if school_user and school_user['role']!='applicant':
        return
    if session.get('owner') and is_owner():
        return
    if session.get('access_sid'):
        with closing(db()) as c,c:
            if access_identity(c):
                return
    if request.method in ('GET','HEAD') and request.endpoint in (
        'client_brief','account_data_open',
        'index','about_page','template_guide','security_blog','retention_page','intro_page','intro_video','intro_captions','intro_updates','sitemap_file','llms_file',
        'platform_policies.integration_policy_page',
        'discovery','state','creation_dates','live_sync','shared_portfolio','ftc_read',
        'engagement_get','people_search','public_person','scout_page','media','release_notes','updates_page',
        'website_review_page','write_website_review','age_safety',
    ):
        return
    if request.path.startswith('/api/'):
        return jsonify(error='An invited account is required.'),403
    abort(404)

app.jinja_env.globals.update(focus_labels=FOCUS, interest_groups=INTEREST_GROUPS)
register_tour(app,ROOT,db,is_owner,owner_recent,csrf,lambda: visible_snapshot(discovery=True))
register_memberships(app,db,profile_actor,csrf,mail_send,account_status,access_event,account_upload_allowance)
register_reviews(app,db,profile_actor,staff_access,visible_snapshot,csrf,access_event)
public_language.register(app,db,profile_actor,lambda c: is_owner() or 'inbox' in actor_info(c)[2],csrf)
profile_review.register(app,db,actor_info,website_manager,csrf,access_event)
offer_review.register(app,db,actor_info,csrf,access_event)
from portfolio_hub.features import moderation_history
moderation_history.register(app,db,management_actor,access_tables)
def pilot_tables(c):
    access_tables(c);platform_tables(c);team_invite_tables(c);notification_tables(c)

ftc_pilot.register(app,db,profile_actor,owner_recent,csrf,account_status,guardian_restriction,access_event,pilot_tables,portfolio_roles,visible_snapshot)

@app.before_request
def pilot_gate():
    if not ftc_pilot.enabled():return
    if request.endpoint in ('sponsor_offer','ftc_contact'):abort(403)
    if request.path.startswith(('/sales/','/offer/','/client-brief/','/membership/','/donate','/support/plans','/api/requests','/api/owner-checkout','/api/contact-code')):
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if actor and ftc_pilot.participant(c,actor):abort(403)

ftc_challenges.register(app,db,profile_actor,portfolio_roles,actor_info,csrf,access_event,
                        account_status,lambda c,kid:account_preset(c,kid)=='readonly',
                        lambda c,kid:kid=='owner' or not guardian_restriction(c,kid,'contact'),moderation_chat_tables)
with closing(db()) as publication_db,publication_db:
    publication_db.execute('BEGIN IMMEDIATE')
    access_tables(publication_db)
    platform_tables(publication_db)
    existing_public=publication_db.execute("SELECT value FROM state WHERE name='public'").fetchone()
    public_snapshot=json.loads(existing_public[0]) if existing_public else {}
    deadlines_added=False
    for existing_portfolio in public_snapshot.get('portfolios',[]):
        if existing_portfolio.get('status')=='dropped' and dropped_portfolios.deadline(existing_portfolio) is None:
            dropped_portfolios.stamp(existing_portfolio,None,time.time())
            deadlines_added=True
    if deadlines_added:
        publication_db.execute("UPDATE state SET value=? WHERE name='public'",(json.dumps(public_snapshot),))
    for existing_portfolio in public_snapshot.get('portfolios',[]):
        screen_publication(publication_db,existing_portfolio,None,False)
register_staff_contact(app,db,profile_actor,profile_name,staff_access,csrf,access_event)
outreach.register(app,db,csrf,visible_snapshot,lambda *args:mail_send(*args),valid_mail_address,moderation_chat_tables,storage_capacity.pause_writes)
register_classrooms(app,db,profile_actor,portfolio_roles,csrf,profile_name)
register_publishing_network(app,db,profile_actor,profile_owned,visible_snapshot,csrf)
register_helpdesk_routes(app,db=db,profile_actor=profile_actor,is_owner=is_owner,staff_access=staff_access,can_review_feedback=lambda c: "inbox" in actor_info(c)[2],csrf=csrf,policy_accepted=policy_accepted,review_urgent_notice=review_urgent_notice)
from portfolio_hub.features import creator_applications
creator_applications.register(app,db,profile_actor,is_owner,owner_recent,csrf,policy_accepted,
                              access_tables,support_tables,lambda *args:mail_send(*args),access_event)
register_commission_routes(app,db=db,csrf=csrf,visible_snapshot=visible_snapshot,profile_actor=profile_actor,
                           scope_for=commission_scope)
register_storage_plan_routes(app,db=db,profile_actor=profile_actor,teams_for=storage_plan_teams,
                             account_exists=lambda c,kid:account_status(c,kid)=='Active',
                             access_event=access_event)
register_verification_routes(app,db=db,access_tables=access_tables,platform_tables=platform_tables,
                             actor_info=actor_info,account_status=account_status,access_event=access_event,
                             account_preset=account_preset,profile_actor=profile_actor,csrf=csrf)
register_job_routes(app,db=db,profile_actor=profile_actor,visible_snapshot=visible_snapshot,
                    scope_for=commission_scope,profile_name=profile_name)
register_spreadsheet_routes(app,db=db,csrf=csrf,access_tables=access_tables,workspace_tables=workspace_tables,
                            profile_actor=profile_actor,get=get,portfolio_roles=portfolio_roles)
owner_checks=register_testing_centre(
    app,db=db,get=get,protected=protected,incident_tables=incident_tables,mfa_cipher=mfa_cipher,
    check_session_mfa=check_session_mfa,
    mfa_event=mfa_event,mfa_step=mfa_step,access_tables=access_tables,platform_tables=platform_tables,
    active_account_capacity=active_account_capacity,account_slot_available=account_slot_available,
    creator_presets=CREATOR_PRESETS,project_allowed=project_allowed,valid_draft=valid_draft,
    matches_upload=matches_upload,notification_address=notification_address,deliver_notification=deliver_notification,
)
app.register_blueprint(create_policy_blueprint(db,profile_actor,csrf,owner_recent))
app.register_blueprint(create_youtube_blueprint(
    db=db,csrf=csrf,profile_actor=profile_actor,access_tables=access_tables,
    access_identity=access_identity,account_preset=account_preset,workspace_tables=workspace_tables,
    account_overrides=account_overrides,access_event=access_event,account_quota=account_quota,secret_key=app.secret_key,
))

from portfolio_hub.web.readiness import with_readiness

app.wsgi_app=vault_host.guard(move_legacy_domain(with_readiness(app.wsgi_app,store.check_ready)))

if __name__=='__main__': app.run(host='127.0.0.1',port=8000)
