"""A single text portfolio per reader, with an independent publication review."""
import json
import secrets
from contextlib import closing
from datetime import datetime, timezone

from flask import abort, redirect, render_template, request, session

from . import readers, public_language
from .age_safety import guardian_restriction
from .policies import POLICY_VERSION, policy_accepted


FIELDS = {'title': 100, 'subtitle': 160, 'body': 8000}


def records(c):
    return [(kid,json.loads(value),name,status) for kid,value,name,status in c.execute("""
        SELECT a.id,s.value,p.name,COALESCE(r.status,'active') FROM reader_accounts a
        JOIN state s ON s.name='reader_portfolio:' || a.id
        LEFT JOIN reader_profiles p ON a.id=p.kid LEFT JOIN reader_controls r ON a.id=r.kid
        ORDER BY a.id""")]


def save(c,kid,entry):
    c.execute("INSERT INTO state(name,value) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
              ('reader_portfolio:'+kid,json.dumps(entry,ensure_ascii=False)))


def revoke(c,kid):
    row=c.execute('SELECT value FROM state WHERE name=?',('reader_portfolio:'+kid,)).fetchone()
    if row:
        entry=json.loads(row[0])
        entry.update(pending=None,review=None,published=None,decision='Removed from Discover')
        save(c,kid,entry)


def snapshot(pid, source):
    content = json.loads(source)
    return dict(id=pid, kind='individual', template='blank', onlinePublic=True,
                banner=dict(title=content['title'], subtitle=content['subtitle'], type='preset', preset='slate'),
                sectionOrder=['custom_reader_text'], hiddenSections=['about','projects','artworks','music','certs',
                    'commissions','jobs','goals','upcoming','todos','interests','archive','finance','resources','community','courses'],
                customSections=[dict(id='custom_reader_text', title='Portfolio', private=False,
                                     items=[dict(title='Overview', text=content['body'], url='')])])


def published(c):
    readers.tables(c)
    return [(kid,dict(snapshot(entry['pid'],entry['published']),discoverAddedAt=entry.get('first_published')))
            for kid,entry,_,status in records(c)
            if status=='active' and entry.get('published') and not guardian_restriction(c,kid,'publish')]


def register(app, db, csrf, actor_info, access_event, credential_location):
    def authorized_form():
        if request.mimetype != 'application/x-www-form-urlencoded':
            abort(415)
        if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
            abort(403)

    @app.route('/browsing-portfolio', methods=['GET','POST'])
    def reader_portfolio():
        with closing(db()) as c,c:
            if request.method=='POST':
                request.max_content_length=128 * 1024
                authorized_form()
                c.execute('BEGIN IMMEDIATE')
            readers.tables(c)
            kid=readers.signed_in(c)
            if not kid:
                if request.method=='GET':return redirect('/public-account?mode=login',303)
                abort(403)
            row=c.execute('SELECT value FROM state WHERE name=?',('reader_portfolio:'+kid,)).fetchone()
            entry=json.loads(row[0]) if row else {}
            if request.method=='POST':
                action=request.form.get('action')
                if action not in ('save','request','withdraw','cancel'):abort(400)
                if action in ('cancel','withdraw'):
                    if entry:
                        entry.update(pending=None,review=None,decision='')
                        if action=='withdraw':entry['published']=None
                        save(c,kid,entry)
                    return redirect(request.path,303)
                if (not c.execute('SELECT 1 FROM reader_accounts WHERE id=? AND terms=?',(kid,POLICY_VERSION)).fetchone()
                        and not policy_accepted(c,kid)):
                    session['policy_return_path']=request.path
                    return redirect('/platform-policy',303)
                if action=='request' and guardian_restriction(c,kid,'publish'):abort(403,'Parental controls limit publishing.')
                if entry.get('revision','')!=request.form.get('revision',''):
                    abort(409,'This draft changed in another tab. Reload before saving.')
                if action=='request' and entry.get('pending'):
                    abort(409,'A version is already in review. Withdraw it before submitting another.')
                content={key:request.form.get(key,'').strip() for key in FIELDS}
                if not content['title'] or any(len(content[key])>limit for key,limit in FIELDS.items()):abort(400)
                draft=json.dumps(content,ensure_ascii=False)
                revision=secrets.token_hex(16)
                if not entry: entry['pid']='reader_portfolio_'+secrets.token_hex(16)
                entry.update(draft=draft,revision=revision)
                if action=='request':entry.update(pending=draft,review=revision,decision='')
                save(c,kid,entry)
                return redirect(request.path,303)
            pid,draft,revision,pending,live,decision=(entry.get(k) for k in ('pid','draft','revision','pending','published','decision'))
            draft=draft or '{}'
            return render_template('accounts/reader_portfolio.html',title='My browsing portfolio',form=json.loads(draft),
                                   pid=pid,revision=revision or '',pending=bool(pending),live=bool(live),
                                   differs=live is not None and live!=draft,decision=decision,csrf=csrf()),200,{'Cache-Control':'no-store'}

    @app.route('/management/browsing-portfolios', methods=['GET','POST'])
    def reader_portfolio_review():
        with closing(db()) as c,c:
            if request.method=='POST':
                request.max_content_length=4096
                authorized_form()
                c.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(c)
            if not actor or (actor!='owner' and 'inbox' not in permissions):abort(403)
            readers.tables(c)
            if request.method=='POST':
                pid=request.form.get('pid','')
                action=request.form.get('action')
                row=next(((kid,entry,status) for kid,entry,_,status in records(c) if entry['pid']==pid),None)
                if not row:abort(404)
                kid,entry,status=row
                pending,review,live=(entry.get(k) for k in ('pending','review','published'))
                if action in ('approve','decline'):
                    if not pending or review!=request.form.get('review'):abort(409,'The submission changed. Reload the review queue.')
                    if action=='approve':
                        if status!='active' or guardian_restriction(c,kid,'publish'):abort(409,'This account cannot publish.')
                        issue=credential_location(snapshot(pid,pending),{v for v, in c.execute('SELECT digest FROM access_keys')})
                        if issue: issue='Credentials detected in this submission. Decline it and ask the account holder to remove them.'
                        else:
                            public_language.tables(c)
                            issue=public_language.check(c,snapshot(pid,pending),public_language.rules(c))
                        if issue: return render_template('accounts/reader_portfolio_review.html',title='Browsing portfolio reviews',
                                                         blocked=issue,rows=[],csrf=csrf()),422,{'Cache-Control':'no-store'}
                        entry.setdefault('first_published',None if live else datetime.now(timezone.utc).isoformat())
                        live=pending
                elif action=='remove':
                    live=None
                else:abort(400)
                decision={'approve':'Approved','decline':'Declined','remove':'Removed from Discover'}[action]
                entry.update(pending=None,review=None,published=live,decision=decision)
                save(c,kid,entry)
                access_event(c,actor,'browsing portfolio '+action+' '+pid)
                return redirect(request.path,303)
            rows=[dict(pid=entry['pid'],pending=json.loads(entry['pending']) if entry.get('pending') else None,
                       live=json.loads(entry['published']) if entry.get('published') else None,
                       review=entry.get('review'),name=name or 'Browsing account')
                  for _,entry,name,_ in records(c) if entry.get('pending') or entry.get('published')]
            return render_template('accounts/reader_portfolio_review.html',title='Browsing portfolio reviews',
                                   rows=rows,csrf=csrf()),200,{'Cache-Control':'no-store'}
