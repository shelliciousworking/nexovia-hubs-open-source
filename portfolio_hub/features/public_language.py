"""Version-bound language checks for material shared outside a private workspace."""
import hashlib
import json
import re
import time
from contextlib import closing
from functools import lru_cache
from secrets import compare_digest
from .text_search import Search
from flask import abort, redirect, render_template, request
from . import chat_language as chat, content_language as language


def tables(c):
    chat.tables(c)
    c.execute('CREATE TABLE IF NOT EXISTS language_attempts(pid TEXT PRIMARY KEY, actor TEXT, version TEXT, hits TEXT, journalist INTEGER)')
    c.execute('CREATE TABLE IF NOT EXISTS language_requests(pid TEXT,version TEXT,actor TEXT,kind TEXT,hits TEXT,explanation TEXT,background TEXT,status TEXT,at REAL, PRIMARY KEY(pid,version))')
    c.execute('CREATE INDEX IF NOT EXISTS language_requests_actor ON language_requests(actor,at)')
    c.execute('CREATE TABLE IF NOT EXISTS language_documents(name TEXT PRIMARY KEY,rules TEXT,hits TEXT)')


def rules(c):
    return tuple(sorted(set(language.BLOCKED_TERMS+chat.ABUSE+chat.ADULT_ONLY+chat.SUPPORT+tuple(chat.custom_terms(c)))))


def blocked_text(c,text):
    chat.tables(c)
    return bool(matcher(rules(c)).search(language.normalized(text)))


@lru_cache(maxsize=8)
def matcher(words):
    return chat.pattern(words)


def find(text,words,hits):
    text=language.normalized(text)
    for match in matcher(words).finditer(text):
        term=' '.join(match.group().lower().split())
        if term not in hits:
            hits[term]=text[max(0,match.start()-45):match.end()+45]


def inspect(c,portfolio,words):
    hits={}
    missing=False
    def walk(value):
        nonlocal missing
        if isinstance(value,dict):
            for key,child in value.items():
                if key not in ('id','discoverAddedAt','discoverRecentAt'):walk(child)
        elif isinstance(value,list):
            for child in value:walk(child)
        elif isinstance(value,str):
            pdf=re.fullmatch(r'/media/pdf/([a-f0-9]{40}\.pdf)',value)
            if pdf:
                row=c.execute('SELECT hits FROM language_documents WHERE name=? AND rules=?',(pdf[1],rules_id(words))).fetchone()
                if not row or row[0] is None:missing=True
                else:hits.update(json.loads(row[0]))
            else:find(value,words,hits)
    walk(portfolio)
    return hits,missing


@lru_cache(maxsize=8)
def rules_id(words):
    return hashlib.sha256(json.dumps(words).encode()).hexdigest()


def check(c,p,words,actor=None):
    hits,missing=inspect(c,p,words)
    if missing:return 'This PDF has no current readable text check. Older files are rechecked automatically. If this continues, replace it with a searchable PDF under 32 MiB or remove it before sharing.'
    if not hits:return ''
    payload={k:v for k,v in p.items() if k not in ('discoverAddedAt','discoverRecentAt')}
    version=hashlib.sha256(json.dumps([payload,sorted(hits)],sort_keys=True).encode()).hexdigest()
    pid=p['id']
    if c.execute("SELECT 1 FROM language_requests WHERE pid=? AND version=? AND status='approved'",(pid,version)).fetchone():return ''
    if actor:
        c.execute('''INSERT INTO language_attempts VALUES (?,?,?,?,?) ON CONFLICT(pid) DO UPDATE SET
                  actor=excluded.actor,version=excluded.version,hits=excluded.hits,journalist=excluded.journalist
                  WHERE language_attempts.version!=excluded.version OR language_attempts.actor!=excluded.actor''',
                  (pid,actor,version,json.dumps(hits),int(p.get('template')=='journalist')))
    return 'These words are restricted when sharing: '+', '.join(sorted(hits))+'. Remove them or request a language review.'


def register(app,db,profile_actor,can_moderate,csrf):
    @app.route('/publication-language/<pid>',methods=['GET','POST'])
    def language_request(pid):
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            actor,_=profile_actor(c)
            tables(c)
            row=c.execute('SELECT version,hits,journalist FROM language_attempts WHERE pid=? AND actor=?',(pid,actor)).fetchone()
            owner=c.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(pid,)).fetchone()
            if not actor or not row or actor!=(owner[0] if owner else 'owner'):abort(403)
            version,raw,journalist=row
            hits=json.loads(raw)
            state=c.execute('SELECT status FROM language_requests WHERE pid=? AND version=?',(pid,version)).fetchone()
            if request.method=='POST':
                if not compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                if version!=request.form.get('version') or state:abort(409,'This version changed or already has a review.')
                kind=request.form.get('kind')
                if kind!='false positive' and not (kind=='journalism' and journalist):abort(400)
                notes={word:request.form.get('term-'+word,'').strip() for word in hits}
                background=request.form.get('background','').strip()
                if len(background)>2000 or any(not 5<=len(v)<=500 for v in notes.values()):abort(400)
                now=time.time()
                if c.execute('SELECT 1 FROM language_requests WHERE actor=? AND at>?',(actor,now-86400)).fetchone():
                    abort(429,'You can send one language review request every 24 hours.')
                c.execute("INSERT INTO language_requests VALUES (?,?,?,?,?,?,?,'pending',?)",(pid,version,actor,kind,raw,json.dumps(notes),background,now))
                return redirect(request.path,303)
            return render_template('language_request.html',title='Publication language review',hits=hits,version=version,journalist=journalist,state=state and state[0],csrf=csrf())

    @app.route('/management/publication-language',methods=['GET','POST'])
    def language_queue():
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            if not can_moderate(c):abort(403)
            tables(c)
            if request.method=='POST':
                if not compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                status=request.form.get('decision')
                if status not in ('approved','denied'):abort(400)
                if not c.execute("""UPDATE language_requests SET status=?,hits='{}',explanation='{}',background=''
                                   WHERE pid=? AND version=? AND status='pending'""",(status,request.form.get('pid'),request.form.get('version'))).rowcount:abort(409)
                c.execute("UPDATE language_attempts SET hits='{}' WHERE pid=? AND version=?",
                          (request.form.get('pid'),request.form.get('version')))
                return redirect(request.path,303)
            rows=[(pid,version,kind,json.loads(hits),json.loads(notes),bg) for pid,version,kind,hits,notes,bg in c.execute(
                "SELECT pid,version,kind,hits,explanation,background FROM language_requests WHERE status='pending' ORDER BY at")]
            query=language.normalized(request.args.get('word','')[:60]).casefold().strip()
            return render_template('language_queue.html',title='Publication language reviews',rows=rows,query=query,
                                   matches=Search(query).ranked(rules(c),lambda word:(word,)) if query else [],csrf=csrf())
