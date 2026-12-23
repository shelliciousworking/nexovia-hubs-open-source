"""Staff-managed public profile recognition and report protections."""
import secrets
import time
from datetime import datetime, timezone
from contextlib import closing
from urllib.parse import urlencode

from flask import abort, redirect, render_template, request


def tables(connection):
    connection.execute('CREATE TABLE IF NOT EXISTS trusted_creators (kid TEXT PRIMARY KEY, actor TEXT NOT NULL, reviewed REAL NOT NULL)')
    connection.execute('CREATE TABLE IF NOT EXISTS profile_report_protection (kid TEXT PRIMARY KEY, actor TEXT NOT NULL, expires REAL NOT NULL)')
    connection.execute('CREATE TABLE IF NOT EXISTS sensitive_portfolios (pid TEXT PRIMARY KEY, actor TEXT NOT NULL, marked REAL NOT NULL)')


def protection_expiry(connection, kid, now=None):
    tables(connection)
    row=connection.execute('SELECT expires FROM profile_report_protection WHERE kid=? AND expires>?',
                           (kid,time.time() if now is None else now)).fetchone()
    return row[0] if row else None


def protects_account(connection, kid, now):
    return protection_expiry(connection,kid,now) is not None


def trusted(connection, kid):
    tables(connection)
    return bool(connection.execute('SELECT 1 FROM trusted_creators WHERE kid=?',(kid,)).fetchone())


def register(app, db, actor_info, website_manager, csrf, access_event):
    @app.route('/management/profile-safeguards', methods=['GET', 'POST'])
    def profile_safeguards():
        with closing(db()) as connection,connection:
            if request.method=='POST':
                connection.execute('BEGIN IMMEDIATE')
            actor,_,permissions=actor_info(connection)
            if 'inbox' not in permissions:
                abort(403)
            manager=actor=='owner' or website_manager(connection,actor)
            tables(connection)
            target=(request.form if request.method=='POST' else request.args).get('account','').strip()
            account=connection.execute('SELECT COALESCE(display,label) FROM access_keys WHERE id=?',(target,)).fetchone()
            if request.method=='POST':
                if not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                operation=request.form.get('action')
                if operation=='clear-sensitive':
                    if not manager:
                        abort(403)
                    pid=request.form.get('portfolio','')
                    if not connection.execute('DELETE FROM sensitive_portfolios WHERE pid=?',(pid,)).rowcount:
                        abort(404)
                    access_event(connection,actor,'Sensitive restriction removed from '+pid)
                    return redirect(request.path,303)
                if not account or target==actor or target=='owner':
                    abort(404)
                if operation=='protect':
                    days=request.form.get('days',type=int)
                    if not days or not 1<=days<=90 or request.form.get('checked')!='1':
                        abort(400,'Confirm an unfair report and enter 1–90 days.')
                    if not connection.execute('SELECT 1 FROM account_reports WHERE target=?',(target,)).fetchone():
                        abort(409,'There is no open report about this profile.')
                    connection.execute('INSERT OR REPLACE INTO profile_report_protection VALUES (?,?,?)',
                                       (target,actor,time.time()+days*86400))
                elif operation=='remove-protection':
                    connection.execute('DELETE FROM profile_report_protection WHERE kid=?',(target,))
                elif operation in ('trusted','remove-trusted'):
                    if not manager:
                        abort(403)
                    if operation=='trusted':
                        if request.form.get('checked')!='1':
                            abort(400,'Confirm that you reviewed the creator’s history.')
                        connection.execute('INSERT OR REPLACE INTO trusted_creators VALUES (?,?,?)',(target,actor,time.time()))
                    else:
                        connection.execute('DELETE FROM trusted_creators WHERE kid=?',(target,))
                else:
                    abort(400)
                access_event(connection,actor,'Profile safeguard '+operation+' '+target)
                return redirect(request.path+'?'+urlencode({'account':target}),303)
            expires=protection_expiry(connection,target) if account else None
            expiry=datetime.fromtimestamp(expires,timezone.utc).strftime('%Y-%m-%d %H:%M UTC') if expires else None
            flagged=connection.execute('SELECT pid FROM sensitive_portfolios ORDER BY marked DESC LIMIT 100').fetchall() if manager else []
            return render_template('profile_safeguards.html',title='Profile safeguards',account=account,target=target,
                                   protected=bool(expiry),expiry=expiry,recognized=trusted(connection,target) if account else False,
                                   manager=manager,flagged=flagged,token=csrf())
