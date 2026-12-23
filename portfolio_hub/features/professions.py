"""Optional professional identities. Badges never grant application permissions."""
from contextlib import closing
import io
import re
import zipfile
from datetime import datetime, timezone
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
import secrets
import time
from .policies import POLICY_VERSION, policy_accepted
from flask import abort, redirect, render_template, request, session

PROFESSIONS = {
    'artist':'Artist', 'researcher':'Researcher', 'writer':'Writer', 'manga':'Manga artist',
    'animator':'Animator', 'developer':'Developer', 'engineer':'Engineer', 'musician':'Musician',
    'educator':'Educator', 'designer':'Designer', 'product-designer':'Product designer',
    'photographer':'Photographer', 'videographer':'Videographer', 'architect':'Architect',
    'journalist':'Journalist', 'consultant':'Consultant', 'publisher':'Publisher', 'maker':'Craftsperson'
}


PROFESSION_GROUPS = {
    'Visual arts & media': ('artist','manga','animator','designer','photographer','videographer','musician'),
    'Writing & publishing': ('writer','journalist','publisher'),
    'Technology & design': ('developer','engineer','architect','product-designer','maker'),
    'Education & research': ('educator','researcher'),
    'Business & consulting': ('consultant',),
}


def profession_label(key):
    if key in PROFESSIONS:
        return PROFESSIONS[key]
    if key.startswith('other:'):
        label=key.removeprefix('other:')
        if re.fullmatch(r'[^\W_][\w &+().,/-]{1,47}',label) and any(ch.isalpha() for ch in label):
            return label
    return None


def verified_summary(c):
    tables(c)
    by_profession=dict(c.execute("SELECT profession, COUNT(*) FROM professional_profiles WHERE status='verified' GROUP BY profession"))
    groups={name:sum(by_profession.get(key,0) for key in keys) for name,keys in PROFESSION_GROUPS.items()}
    groups['Other']=sum(count for key,count in by_profession.items() if key not in PROFESSIONS and profession_label(key))
    people=c.execute("SELECT COUNT(DISTINCT kid) FROM professional_profiles WHERE status='verified'").fetchone()[0]
    return {'total':sum(groups.values()),'accounts':people,'groups':groups}


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS professional_profiles (
        kid TEXT NOT NULL, profession TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT NOT NULL DEFAULT '',
        updated REAL NOT NULL, PRIMARY KEY(kid,profession))""")
    c.execute('CREATE INDEX IF NOT EXISTS profession_reviews ON professional_profiles(status,updated)')


    c.execute("""CREATE TABLE IF NOT EXISTS profession_consent (
        kid TEXT, profession TEXT, agreed REAL NOT NULL, PRIMARY KEY(kid,profession))""")
    c.execute("""CREATE TABLE IF NOT EXISTS profession_history (
        id INTEGER PRIMARY KEY, kid TEXT, profession TEXT, event TEXT, at REAL, reviewer TEXT)""")
    c.execute('CREATE INDEX IF NOT EXISTS profession_history_account ON profession_history(kid,event,at)')
    c.execute('CREATE INDEX IF NOT EXISTS profession_history_recent ON profession_history(at)')


def utc_date(at):
    return datetime.fromtimestamp(at,timezone.utc).strftime('%Y-%m-%d')


def document_excerpt(upload):
    """Extract plain text only. Uploaded files and names are never persisted."""
    raw=upload.read(256001)
    if len(raw)>256000:abort(413,'Choose a proof document under 256 KB.')
    suffix=upload.filename.lower().rsplit('.',1)[-1]
    try:
        if suffix=='txt':
            value=raw.decode('utf-8-sig')
        elif suffix=='docx':
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entry=archive.getinfo('word/document.xml')
                if entry.file_size>512000 or len(archive.infolist())>200:raise ValueError()
                root=ElementTree.fromstring(archive.read(entry))
                value=' '.join(node.text or '' for node in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
        else:abort(415,'Choose a .docx or UTF-8 .txt file.')
    except (ValueError, KeyError, RuntimeError, zipfile.BadZipFile, ElementTree.ParseError, DefusedXmlException, OSError):
        abort(400,'Could not read the document. Save it as a new DOCX or plain text file.')
    if any(ord(ch)<32 and ch not in '\t\r\n' for ch in value):abort(400,'Use a text document.')
    value=' '.join(value.split())
    if not 10<=len(value)<=4000:abort(400,'Include 10 to 4,000 characters of text in your proof document.')
    return value


def review_method(c,kid,key,status):
    if status not in ('verified','pending'):
        return 'work'
    events=('certificate_approved','approve') if status=='verified' else ('certificate_submitted','submitted')
    row=c.execute('SELECT event FROM profession_history WHERE kid=? AND profession=? AND event IN (?,?) ORDER BY at DESC,id DESC LIMIT 1',(kid,key,*events)).fetchone()
    return 'certificate' if row and row[0]==events[0] else 'work'


def requested_method():
    method=request.form.get('method','work')
    if method not in ('work','certificate'):
        abort(400,'Choose work samples or a certificate.')
    return method


def badges(c,kid):
    tables(c)
    return [dict(name=profession_label(key),verified=status=='verified',certified=status=='verified' and review_method(c,kid,key,status)=='certificate',
                 reviewed=utc_date(updated) if status=='verified' else None)
            for key,status,updated in c.execute("""SELECT p.profession,p.status,p.updated
                FROM professional_profiles p JOIN profession_consent v USING(kid,profession)
                WHERE p.kid=? ORDER BY p.profession""",(kid,)) if profession_label(key)]


def directory(c, trust, reviewed_only=False):
    """Public labels and the eligible accounts for the people finder."""
    if trust not in ('', 'profession', 'certified', 'business'):
        abort(400)
    tables(c)
    labels = {}
    reviewed = set()
    for kid, key, status in c.execute("""SELECT kid,profession,status FROM professional_profiles
            JOIN profession_consent USING(kid,profession)"""):
        label = profession_label(key)
        if label:
            labels.setdefault(kid, []).append(('verified ' if status == 'verified' else '') + label)
            if status == 'verified':
                reviewed.add(kid)
    # Older clients may still have the former directory options open.
    if trust == 'business':
        from .marketplace import sales_tables
        sales_tables(c)
        eligible = {kid for kid, in c.execute('SELECT kid FROM verified_companies')}
    elif trust == 'certified':
        eligible = {kid for kid, in c.execute("""SELECT DISTINCT p.kid FROM professional_profiles p
            JOIN profession_consent v USING(kid,profession)
            WHERE p.status='verified' AND 'certificate_approved'=(
                SELECT h.event FROM profession_history h WHERE h.kid=p.kid AND h.profession=p.profession
                AND h.event IN ('approve','certificate_approved') ORDER BY h.at DESC,h.id DESC LIMIT 1
            )""")}
    else:
        eligible = reviewed if trust == 'profession' else None
    if reviewed_only:
        from .verification import VERIFIED_CREATOR
        legacy = reviewed.union(kid for kid, in c.execute(
            'SELECT kid FROM account_presets WHERE preset=?', (VERIFIED_CREATOR,)))
        eligible = legacy if eligible is None else eligible & legacy
    return labels, eligible


def check_form(csrf,documents=False):
    request.max_form_parts=8
    request.max_content_length=272000 if documents else 8192
    allowed=('application/x-www-form-urlencoded','multipart/form-data') if documents else ('application/x-www-form-urlencoded',)
    if request.mimetype not in allowed:abort(415)
    if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)


def selection(form):
    key=form.get('profession','')
    if key=='other':
        key='other:'+' '.join(form.get('other_name','').split())
    elif key not in PROFESSIONS:
        abort(400,'Choose a listed profession.')
    if not profession_label(key):
        abort(400,'Enter a short profession name for Other.')
    return key


def check_capacity(c,kid,key):
    existing={row[0].casefold():row[0] for row in c.execute('SELECT profession FROM professional_profiles WHERE kid=?',(kid,))}
    if key.casefold() in existing and existing[key.casefold()]!=key:
        abort(409,'This profession already exists on the account.')
    if len(existing)>=6 and key.casefold() not in existing:
        abort(400,'Choose up to six professions.')


def register_professions(app, db, profile_actor, actor_info, owner_recent, csrf, access_event):
    from . import readers

    @app.route('/professions',methods=['GET','POST'])
    def professional_profile():
        with closing(db()) as c,c:
            readers.tables(c)
            tables(c)
            if request.method=='POST':
                check_form(csrf,documents=True)
                upload=request.files.get('document')
                if upload and upload.filename and request.form.get('action')=='request':
                    if not profile_actor(c)[0] and not (session.get('reader_session') and readers.signed_in(c)):
                        abort(403)
                    from portfolio_hub.upload_scan import scan_upload
                    scan_upload(upload, 256000)
                c.execute('BEGIN IMMEDIATE')
            kid,_=profile_actor(c)
            if not kid and session.get('reader_session'):kid=readers.signed_in(c)
            if not kid:abort(403)
            if request.method=='POST':
                if not policy_accepted(c,kid) and not c.execute('SELECT 1 FROM reader_accounts WHERE id=? AND terms=?',(kid,POLICY_VERSION)).fetchone():
                    session['policy_return_path']='/professions'
                    return redirect('/platform-policy',303)
                action=request.form.get('action')
                key=selection(request.form) if action in ('add','add_private') else request.form.get('profession','')
                if not profession_label(key):abort(400,'Choose a profession or enter a short profession name for Other.')
                now=time.time()
                if action in ('add','share') and request.form.get('share')!='1':abort(400,'Agree to display this profession first.')
                if action in ('add','add_private'):
                    check_capacity(c,kid,key)
                    c.execute("INSERT OR IGNORE INTO professional_profiles VALUES (?,?,'claimed','',?)",(kid,key,now))
                    if action=='add':
                        c.execute('INSERT OR REPLACE INTO profession_consent VALUES (?,?,?)',(kid,key,now))
                    else:
                        c.execute('DELETE FROM profession_consent WHERE kid=? AND profession=?',(kid,key))
                elif action in ('share','hide'):
                    if not c.execute('SELECT 1 FROM professional_profiles WHERE kid=? AND profession=?',(kid,key)).fetchone():abort(404)
                    if action=='hide':
                        c.execute('DELETE FROM profession_consent WHERE kid=? AND profession=?',(kid,key))
                    else:
                        c.execute('INSERT OR REPLACE INTO profession_consent VALUES (?,?,?)',(kid,key,now))
                elif action=='remove':
                    submitted=c.execute("SELECT 1 FROM profession_history WHERE kid=? AND profession=?",(kid,key)).fetchone()
                    state=c.execute('SELECT status FROM professional_profiles WHERE kid=? AND profession=?',(kid,key)).fetchone()
                    if submitted or state and state[0]!='claimed':abort(409,'You can hide a profession. A submitted review stays on record.')
                    c.execute('DELETE FROM profession_consent WHERE kid=? AND profession=?',(kid,key))
                    c.execute('DELETE FROM professional_profiles WHERE kid=? AND profession=?',(kid,key))
                elif action=='request':
                    evidence=request.form.get('evidence','').strip()
                    last=c.execute("SELECT max(at) FROM profession_history WHERE kid=? AND event IN ('submitted','certificate_submitted')",(kid,)).fetchone()[0]
                    legacy=c.execute("SELECT max(updated) FROM professional_profiles WHERE kid=? AND status='pending'",(kid,)).fetchone()[0]
                    last=max(last or 0,legacy or 0)
                    if last and now-last<86400:
                        return 'You can submit again 24 hours after your last request.',429,{'Retry-After':str(int(86400-now+last)+1)}
                    if len(evidence)>500:abort(400,'Keep the reference within 500 characters.')
                    method=requested_method()
                    upload=request.files.get('document')
                    if method=='certificate' and not (upload and upload.filename):abort(400,'Attach a document from the school or organisation that issued your certificate.')
                    from portfolio_hub.features.storage_capacity import pause_writes
                    if upload and upload.filename:pause_writes(c)
                    if upload and upload.filename:evidence=(evidence+'\n'+document_excerpt(upload)).strip()
                    if len(evidence)<10:abort(400,'Add a reference or a document containing your work.')
                    c.execute('INSERT INTO profession_history(kid,profession,event,at) VALUES (?,?,?,?)',(kid,key,'certificate_submitted' if method=='certificate' else 'submitted',now))
                    if not c.execute("""UPDATE professional_profiles SET status='pending',evidence=?,updated=?
                            WHERE kid=? AND profession=? AND status IN ('claimed','declined')""",
                            (evidence,time.time(),kid,key)).rowcount:abort(409,'Choose a claimed profession first.')
                else:abort(400)
                return redirect('/professions',303)
            rows=c.execute('SELECT p.profession,p.status,v.agreed,p.updated,EXISTS(SELECT 1 FROM profession_history h WHERE h.kid=p.kid AND h.profession=p.profession) FROM professional_profiles p LEFT JOIN profession_consent v USING(kid,profession) WHERE p.kid=? ORDER BY p.profession',(kid,)).fetchall()
            return render_template('professions.html',title='My professions',creator_request=bool(kid!='owner' and not kid.startswith('reader_') and c.execute("SELECT 1 FROM account_presets WHERE kid=? AND preset IN ('creator','special_creator')",(kid,)).fetchone()),options=PROFESSIONS,groups=PROFESSION_GROUPS,label=profession_label,rows=rows,methods={row[0]:review_method(c,kid,row[0],row[1]) for row in rows},date=utc_date,csrf=csrf()),200,{'Cache-Control':'private, no-store'}

    @app.route('/management/professions/account/<kid>',methods=['GET','POST'])
    def manage_account_professions(kid):
        with closing(db()) as c,c:
            actor,_,_=actor_info(c)
            if actor!='owner':abort(403)
            person=c.execute('SELECT COALESCE(display,label) FROM access_keys WHERE id=?',(kid,)).fetchone()
            if not person:abort(404)
            tables(c)
            if request.method=='POST':
                if not owner_recent():abort(403,'Verify owner 2FA first.')
                check_form(csrf)
                if request.form.get('confirmed')!='1':abort(400,'Confirm you reviewed evidence for this profession.')
                c.execute('BEGIN IMMEDIATE')
                if not c.execute("SELECT 1 FROM access_keys WHERE id=? AND status='active'",(kid,)).fetchone():
                    abort(409,'The account needs to be active.')
                action=request.form.get('action')
                if action=='verify_existing':
                    key=request.form.get('existing','')
                    if not profession_label(key) or not c.execute('SELECT 1 FROM professional_profiles WHERE kid=? AND profession=?',(kid,key)).fetchone():
                        abort(404)
                elif action=='add_verified':
                    key=selection(request.form)
                else:
                    abort(400)
                check_capacity(c,kid,key)
                now=time.time()
                c.execute("""INSERT INTO professional_profiles VALUES (?,?,'verified','',?)
                    ON CONFLICT(kid,profession) DO UPDATE SET status='verified',evidence='',updated=excluded.updated""",(kid,key,now))
                c.execute("INSERT INTO profession_history(kid,profession,event,at,reviewer) VALUES (?,?,?,?,'owner')",(kid,key,'certificate_approved' if requested_method()=='certificate' else 'approve',now))
                access_event(c,'owner','Profession verified for account '+kid)
                return redirect(request.path+'?saved=1',303)
            rows=c.execute("""SELECT p.profession,p.status,v.agreed FROM professional_profiles p
                LEFT JOIN profession_consent v USING(kid,profession) WHERE p.kid=? ORDER BY p.profession""",(kid,)).fetchall()
            return render_template('owner_professions.html',title='Manage professions',person=person[0],kid=kid,rows=rows,
                                   groups=PROFESSION_GROUPS,options=PROFESSIONS,label=profession_label,csrf=csrf(),
                                   recent=owner_recent(),saved=request.args.get('saved')=='1')

    @app.route('/management/professions',methods=['GET','POST'])
    def profession_reviews():
        with closing(db()) as c,c:
            tables(c)
            if request.method=='POST':
                check_form(csrf)
                c.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(c)
            if not actor or 'inbox' not in permissions:abort(403)
            can_decide='remove' in permissions
            if request.method=='POST':
                if not can_decide or actor=='owner' and not owner_recent():abort(403,'Professional verification requires authorized moderation and fresh owner 2FA.')
                kid=request.form.get('kid','')
                key=request.form.get('profession','')
                if kid==actor or not profession_label(key):abort(403)
                decision=request.form.get('decision')
                states={'approve':('pending','verified'),'decline':('pending','declined'),'revoke':('verified','claimed')}
                if decision not in states:abort(400)
                old,new=states[decision]
                event='certificate_approved' if decision=='approve' and review_method(c,kid,key,'pending')=='certificate' else decision
                if not c.execute("""UPDATE professional_profiles SET status=?,evidence='',updated=?
                       WHERE kid=? AND profession=? AND status=? AND updated=?""",
                       (new,time.time(),kid,key,old,request.form.get('version',''))).rowcount:abort(409,'This request has changed.')
                c.execute('INSERT INTO profession_history(kid,profession,event,at,reviewer) VALUES (?,?,?,?,?)',(kid,key,event,time.time(),actor))
                access_event(c,actor,'profession '+decision+' '+key+' '+kid)
                return redirect('/management/professions',303)
            readers.tables(c)
            state='verified' if request.args.get('state')=='verified' else 'pending'
            page=max(0,min(10000,request.args.get('page',0,type=int)))
            if request.args.get('state')=='history':
                rows=c.execute('SELECT kid,profession,event,at,reviewer FROM profession_history ORDER BY at DESC,id DESC LIMIT 31 OFFSET ?',(page*30,)).fetchall()
                return render_template('profession_reviews.html',title='Professional verification',rows=rows[:30],more=len(rows)>30,
                                       page=page,state='history',date=utc_date,label=profession_label,summary=verified_summary(c) if actor=='owner' else None),200,{'Cache-Control':'private, no-store'}
            rows=c.execute("""SELECT p.kid,p.profession,p.evidence,p.updated,COALESCE(NULLIF(r.name,''),k.display,'Browsing account')
                    FROM professional_profiles p LEFT JOIN access_keys k ON k.id=p.kid LEFT JOIN reader_profiles r ON r.kid=p.kid
                    WHERE p.status=? ORDER BY p.updated,p.kid,p.profession LIMIT 31 OFFSET ?""",(state,page*30)).fetchall()
            return render_template('profession_reviews.html',title='Professional verification',rows=rows[:30],more=len(rows)>30,
                                   page=page,state=state,date=utc_date,label=profession_label,summary=verified_summary(c) if actor=='owner' else None,csrf=csrf(),methods={(row[0],row[1]):review_method(c,row[0],row[1],state) for row in rows[:30]},can_decide=can_decide),200,{'Cache-Control':'private, no-store'}
