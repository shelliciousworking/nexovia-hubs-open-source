"""Moderator-controlled creator verification with a legacy-safe role identifier."""
import secrets
import time
from contextlib import closing

from .text_search import Search
from flask import abort, jsonify, redirect, render_template, request


VERIFIED_CREATOR = 'special_creator'


def request_tables(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS creator_qualification (
        kid TEXT PRIMARY KEY, evidence TEXT NOT NULL, state TEXT NOT NULL, submitted REAL NOT NULL,
        reviewed REAL, reviewer TEXT, note TEXT NOT NULL DEFAULT ''
    )""")
    connection.execute('CREATE INDEX IF NOT EXISTS creator_qualification_queue ON creator_qualification(state,submitted)')


def resolve_request(connection,kid,actor,decision,note=''):
    request_tables(connection)
    connection.execute("""UPDATE creator_qualification SET evidence='',state=?,reviewed=?,reviewer=?,note=?
        WHERE kid=? AND state='pending'""",(decision,time.time(),actor,note,kid))


def basic_available(connection,kid):
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='account_presets'").fetchone():
        return True
    from . import first_roles
    return not (connection.execute('SELECT 1 FROM account_presets WHERE kid=? AND preset=?',(kid,VERIFIED_CREATOR)).fetchone() or first_roles.has_pool(connection,kid))


def register_verification_routes(app, *, db, access_tables, platform_tables, actor_info, account_status,
                                 access_event, account_preset, profile_actor, csrf):
    @app.route('/api/creator-verification', methods=['GET', 'POST'])
    def creator_verification():
        with closing(db()) as connection, connection:
            access_tables(connection)
            platform_tables(connection)
            if request.method == 'POST':
                connection.execute('BEGIN IMMEDIATE')
            actor, _, permissions = actor_info(connection)
            if not actor or 'inbox' not in permissions:
                abort(403)
            if request.method == 'GET':
                query = request.args.get('q', '').strip().casefold()[:100]
                rows = connection.execute('''SELECT k.id,COALESCE(k.display,k.label),COALESCE(p.preset,'creator')
                    FROM access_keys k LEFT JOIN account_presets p ON p.kid=k.id
                    WHERE k.id!=? AND k.used>0 AND k.status='active'
                    AND (k.expires IS NULL OR k.expires>strftime('%s','now'))
                    AND COALESCE(p.preset,'creator') IN ('creator',?)
                    ORDER BY CASE WHEN p.preset=? THEN 0 ELSE 1 END,k.created DESC''',
                    (actor, VERIFIED_CREATOR, VERIFIED_CREATOR))
                items = [dict(id=k, name=n, verified=p==VERIFIED_CREATOR)
                         for k,n,p in Search(query).ranked(rows,lambda row:(row[1],row[0]))]
                return jsonify(items=items[:75])
            body = request.get_json()
            kid, verified = body.get('id'), body.get('verified')
            if not isinstance(kid, str) or not 1 <= len(kid) <= 100 or type(verified) is not bool:
                abort(400)
            if kid == actor:
                abort(403)
            row = connection.execute('SELECT used FROM access_keys WHERE id=?', (kid,)).fetchone()
            if not row or not row[0] or account_status(connection, kid) != 'Active':
                abort(404)
            current = account_preset(connection, kid)
            if current not in ('creator', VERIFIED_CREATOR):
                return jsonify(error='Only active creator accounts can be verified.'), 409
            destination = VERIFIED_CREATOR if verified else 'creator'
            if current != destination:
                from . import storage_capacity
                before=storage_capacity.summary(connection)
                connection.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)', (kid, destination))
                storage_capacity.check(connection,before)
                access_event(connection,actor,('Verified creator '+kid) if verified else ('Removed creator verification '+kid))
            resolve_request(connection,kid,actor,'approved' if verified else 'declined')
            return jsonify(ok=True, verified=verified)

    @app.route('/account/creator-verification',methods=['GET','POST'])
    def creator_qualification_request():
        from .policies import policy_accepted
        from flask import session
        with closing(db()) as connection,connection:
            access_tables(connection)
            platform_tables(connection)
            request_tables(connection)
            kid,identity=profile_actor(connection)
            if not identity or account_preset(connection,kid) not in ('creator',VERIFIED_CREATOR):
                abort(403)
            verified=account_preset(connection,kid)==VERIFIED_CREATOR
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
                if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                if account_preset(connection,kid)==VERIFIED_CREATOR:
                    return redirect(request.path,303)
                if not policy_accepted(connection,kid):
                    session['policy_return_path']=request.path
                    return redirect('/platform-policy',303)
                evidence=request.form.get('evidence','').strip()
                if not 10<=len(evidence)<=1000:
                    abort(400,'Describe your work or include a public work link.')
                row=connection.execute('SELECT state,submitted FROM creator_qualification WHERE kid=?',(kid,)).fetchone()
                if row and row[0]=='pending':
                    return redirect(request.path,303)
                if row and time.time()-row[1]<86400:
                    abort(429,'You can apply again 24 hours after your last request.')
                connection.execute("""INSERT INTO creator_qualification (kid,evidence,state,submitted)
                    VALUES (?,?,'pending',?) ON CONFLICT(kid) DO UPDATE SET evidence=excluded.evidence,
                    state='pending',submitted=excluded.submitted,reviewed=NULL,reviewer=NULL,note=''""",
                    (kid,evidence,time.time()))
                return redirect(request.path,303)
            row=connection.execute('SELECT state,note FROM creator_qualification WHERE kid=?',(kid,)).fetchone()
            from .account_limits import VERIFIED_CREATOR_POOL_MB
            return render_template('creator_qualification.html',title='Creator verification',verified=verified,
                                   storage_gb=VERIFIED_CREATOR_POOL_MB//1000, pending=not verified and row and row[0]=='pending',state=row,token=csrf()),200,{'Cache-Control':'private, no-store'}

    @app.route('/management/creator-verification',methods=['GET','POST'])
    def creator_qualification_queue():
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            access_tables(connection)
            platform_tables(connection)
            request_tables(connection)
            actor,_,permissions=actor_info(connection)
            if 'inbox' not in permissions:
                abort(403)
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
                if 'remove' not in permissions or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                kid=request.form.get('account','')
                decision=request.form.get('decision')
                note=request.form.get('note','').strip()
                if kid==actor or decision not in ('approved','declined') or len(note)>500:
                    abort(400)
                if not connection.execute("SELECT 1 FROM creator_qualification WHERE kid=? AND state='pending'",(kid,)).fetchone():
                    abort(409)
                if decision=='approved':
                    if account_status(connection,kid)!='Active' or account_preset(connection,kid)!='creator':
                        abort(409,'This request needs an active creator account.')
                    from . import storage_capacity
                    before=storage_capacity.summary(connection)
                    connection.execute('INSERT OR REPLACE INTO account_presets VALUES (?,?)',(kid,VERIFIED_CREATOR))
                    storage_capacity.check(connection,before)
                resolve_request(connection,kid,actor,decision,note)
                access_event(connection,actor,'Creator verification '+decision+' '+kid)
                return redirect(request.path,303)
            rows=connection.execute("""SELECT q.kid,COALESCE(k.display,k.label),q.evidence FROM creator_qualification q
                JOIN access_keys k ON k.id=q.kid WHERE q.state='pending' ORDER BY q.submitted LIMIT 100""").fetchall()
            return render_template('creator_qualification_queue.html',title='Creator verification requests',
                                   rows=rows,token=csrf(),can_decide='remove' in permissions),200,{'Cache-Control':'private, no-store'}
