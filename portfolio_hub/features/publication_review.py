"""Publication screening and staff-curated discovery. Evidence never contains matched secrets."""
import hashlib
import json
import re
import secrets
import time
import unicodedata
from calendar import monthrange
from contextlib import closing
from datetime import datetime, timezone
from .text_search import Search
from flask import abort, request, redirect, render_template
from .content_language import has_public_language_issue
from . import public_language

PRIVATE_IDENTIFIER=re.compile(
    r'(?i)\b(?:bsn|burgerservicenummer|social[ -]+security[ -]+number|ssn)'
    r'\s*[:=]\s*(?:[0-9]{9}|[0-9]{3}[ -][0-9]{2}[ -][0-9]{4})(?![0-9])'
)
KEY_TOKEN=re.compile(r'(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])')
PRIVATE_KEY=re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----')
REPORT_CATEGORIES={'immediate':'Immediate safety concern','unlabelled':'Unlabelled sensitive content','privacy':'Private information','harassment':'Harassment','fraud':'Scam or harmful link','other':'Other policy issue'}

FIELDS={'title','subtitle','text','body','note','description','url','bio','name','value','label','content'}


def showcase_expiry(featured_at):
    """Keep placement for three UTC calendar months, clamping short months."""
    start=datetime.fromtimestamp(featured_at,timezone.utc)
    year_offset,month_index=divmod(start.month-1+3,12)
    year,month=start.year+year_offset,month_index+1
    return start.replace(year=year,month=month,day=min(start.day,monthrange(year,month)[1]))


def showcase_status(status,updated,now):
    return 'expired' if status=='featured' and showcase_expiry(updated).timestamp()<=now else status


def active_showcase_ids(c,now):
    rows=c.execute("SELECT pid,updated FROM showcase WHERE status='featured'")
    return {pid for pid,updated in rows if showcase_status('featured',updated,now)=='featured'}


def review_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS showcase(pid TEXT PRIMARY KEY,status TEXT NOT NULL,updated REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS publication_flags(pid TEXT PRIMARY KEY,category TEXT NOT NULL,field TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS publication_strikes(kid TEXT NOT NULL,pid TEXT NOT NULL,at REAL NOT NULL)")
    c.execute('CREATE TABLE IF NOT EXISTS case_categories (id INTEGER PRIMARY KEY, category TEXT NOT NULL, priority INTEGER NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS public_review_holds (pid TEXT PRIMARY KEY, case_id INTEGER NOT NULL, at REAL NOT NULL)')

    c.execute('CREATE TABLE IF NOT EXISTS language_reviews (pid TEXT PRIMARY KEY, version TEXT NOT NULL, approved INTEGER NOT NULL)')


def credential_location(value,digests,field='content'):
    if isinstance(value,str):
        normalized=unicodedata.normalize('NFKC',value)
        normalized=''.join(character for character in normalized if unicodedata.category(character)!='Cf')
        if PRIVATE_KEY.search(normalized):return ('Private key',field)
        if PRIVATE_IDENTIFIER.search(normalized):return ('Personal identification number',field)
        if any(hashlib.sha256(m.group().encode()).hexdigest() in digests for m in KEY_TOKEN.finditer(normalized)):return ('Nexovia Hub access key',field)
    elif isinstance(value,(list,dict)):
        items=value.items() if isinstance(value,dict) else enumerate(value)
        for key,item in items:
            found=credential_location(item,digests,key if key in FIELDS else field)
            if found:return found
    return None


def screen_publication(c,portfolio,actor,attempt,check_language=True):
    review_tables(c)
    pid=portfolio['id']
    if c.execute('SELECT 1 FROM public_review_holds WHERE pid=?',(pid,)).fetchone():
        return 'Public access is paused for a safety review. Contact support if you need to appeal.'
    match=credential_location(portfolio,{row[0] for row in c.execute('SELECT digest FROM access_keys')})
    flag=c.execute('SELECT category,field FROM publication_flags WHERE pid=?',(pid,)).fetchone()
    if not match:
        if check_language:
            public_language.tables(c)
            reason=public_language.check(c,portfolio,public_language.rules(c),actor if attempt else None)
            if reason:return reason
        if check_language and has_public_language_issue(portfolio,emoji_only=True):
            version=hashlib.sha256(json.dumps(portfolio,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            review=c.execute('SELECT version,approved FROM language_reviews WHERE pid=?',(pid,)).fetchone()
            if review==(version,1) and not flag:
                return None
            if not flag or flag[0]=='Language review':
                c.execute('INSERT OR REPLACE INTO language_reviews VALUES (?,?,0)',(pid,version))
            if not flag:
                c.execute('INSERT INTO publication_flags VALUES (?,?,?)',(pid,'Language review','public text'))
                c.execute('INSERT INTO moderation_cases(at,reporter,portfolio,reason) VALUES (?,?,?,?)',
                          (time.time(),'Publication protection',pid,'Public text needs a language review.'))
            return 'This portfolio contains text or emoji that need review. Update the text or contact moderation.'
        if flag and flag[0]=='Language review' and attempt:
            c.execute('DELETE FROM publication_flags WHERE pid=?',(pid,))
            c.execute('DELETE FROM language_reviews WHERE pid=?',(pid,))
            return None
        return 'This portfolio is awaiting a moderation review.' if flag else None
    now=time.time()
    reason=f'{match[0]} detected in {match[1]} (value redacted).'
    if not flag or flag[0]=='Language review':
        c.execute('INSERT OR REPLACE INTO publication_flags VALUES (?,?,?)',(pid,*match))
        c.execute('INSERT INTO moderation_cases(at,reporter,portfolio,reason) VALUES (?,?,?,?)',(now,'Publication protection',pid,reason))
    # Withhold the published snapshot. Drafts remain available for correction.
    row=c.execute("SELECT value FROM state WHERE name='public'").fetchone()
    if row:
        public=json.loads(row[0])
        public['portfolios']=[p for p in public.get('portfolios',[]) if p['id']!=pid]
        c.execute("UPDATE state SET value=? WHERE name='public'",(json.dumps(public),))
    if not attempt or actor=='owner':return reason+' Publication withheld.'
    last=c.execute('SELECT MAX(at) FROM publication_strikes WHERE kid=? AND pid=?',(actor,pid)).fetchone()[0]
    if last is None or now-last>3:c.execute('INSERT INTO publication_strikes VALUES (?,?,?)',(actor,pid,now))
    count=c.execute('SELECT COUNT(*) FROM publication_strikes WHERE kid=?',(actor,)).fetchone()[0]
    if count>=3:
        c.execute("UPDATE access_keys SET status='banned' WHERE id=?",(actor,))
        c.execute('DELETE FROM access_sessions WHERE kid=?',(actor,))
        return reason+' Third strike. Account restricted. Submit an appeal at /ban-appeal.'
    return reason+f' Policy warning {count} of 3. Remove the credential and contact support.'


def register_reviews(app,db,profile_actor,staff_access,visible_snapshot,csrf,access_event):
    @app.route('/showcase',methods=['GET','POST'])
    def showcase_page():
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            actor,identity=profile_actor(c)
            if not actor:abort(403)
            review_tables(c)
            staff=actor=='owner' or staff_access(c,actor)
            public=visible_snapshot(c,True)['portfolios']
            owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
            candidates={}
            for portfolio in public:
                pid=portfolio['id']
                if not staff and owners.get(pid,'owner')!=actor:continue
                title=portfolio.get('banner',{}).get('title') or 'Portfolio'
                candidates[pid]=(title,pid)
                for project in portfolio.get('projects',[]):
                    candidates[pid+':'+project['id']]=(title+' / '+(project.get('title') or 'Project'),pid)
            if request.method=='POST':
                f=request.form
                if not secrets.compare_digest(f.get('csrf','').encode(),csrf().encode()):abort(403)
                pid=f.get('pid','')
                action=f.get('action')
                now=time.time()
                if action=='release' and staff:
                    flag=c.execute('SELECT category FROM publication_flags WHERE pid=?',(pid,)).fetchone()
                    if flag and flag[0]=='Language review':
                        c.execute('UPDATE language_reviews SET approved=1 WHERE pid=?',(pid,))
                    if not c.execute('DELETE FROM publication_flags WHERE pid=?',(pid,)).rowcount:abort(404)
                elif pid not in candidates:abort(404)
                elif action=='request':
                    if owners.get(candidates[pid][1],'owner')!=actor:abort(403)
                    row=c.execute('SELECT status,updated FROM showcase WHERE pid=?',(pid,)).fetchone()
                    if row and (showcase_status(*row,now) in ('pending','featured') or now-row[1]<86400):abort(409)
                    c.execute("INSERT OR REPLACE INTO showcase VALUES (?,'pending',?)",(pid,now))
                elif staff and action in ('featured','denied','removed'):
                    row=c.execute('SELECT status,updated FROM showcase WHERE pid=?',(pid,)).fetchone()
                    if action=='featured' and row and showcase_status(*row,now)=='featured':abort(409)
                    c.execute('INSERT OR REPLACE INTO showcase VALUES (?,?,?)',(pid,action,now))
                else:abort(403)
                access_event(c,actor,'showcase/review '+action+' '+pid)
                return redirect(request.path,303)
            now=time.time()
            placements={}
            for pid,status,updated in c.execute('SELECT pid,status,updated FROM showcase'):
                status=showcase_status(status,updated,now)
                until=showcase_expiry(updated).date().isoformat() if status=='featured' else ''
                placements[pid]=(status,until)
            query=request.args.get('q','').strip().casefold()
            matches=Search(query).ranked(candidates.items(),lambda r:(r[1][0],r[0]))
            items=[(pid,title,*placements.get(pid,('',''))) for pid,(title,parent) in matches]
            flags=c.execute('SELECT pid,category,field FROM publication_flags').fetchall() if staff else []
            return render_template('showcase.html',title='Featured showcase',items=items,flags=flags,staff=staff,csrf=csrf(),query=query)
