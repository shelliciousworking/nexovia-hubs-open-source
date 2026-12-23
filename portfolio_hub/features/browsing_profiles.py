"""Text-only browsing profiles and owner-managed browsing credentials."""
from contextlib import closing
import secrets
import time

from flask import abort, redirect, render_template, request, session
from werkzeug.security import generate_password_hash

from . import deletion_notices
from .age_safety import delete_age_data, guardian_restriction
from .account_limits import NAME_WINDOW, normalized_name, name_taken
from .owner_guard import digest


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS reader_profiles (
        kid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', bio TEXT NOT NULL DEFAULT '',
        headline TEXT NOT NULL DEFAULT '', searchable INTEGER NOT NULL DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS reader_controls (
        kid TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'active', proof TEXT UNIQUE, expires REAL)""")
    c.execute("CREATE TABLE IF NOT EXISTS display_changes(kid TEXT NOT NULL,at REAL NOT NULL)")


def profile(c,kid):
    row=c.execute('SELECT name,headline,bio,searchable FROM reader_profiles WHERE kid=?',(kid,)).fetchone()
    return row or ('','','',0)


def save_profile(c,kid,form,now):
    if set(form)-{'csrf','action','name','bio','headline','searchable'}:
        abort(400,'Unknown browsing profile field.')
    name=form.get('name','').strip()
    headline=form.get('headline','').strip()
    bio=form.get('bio','').strip()
    if not 1<=len(name)<=32 or len(headline)>120 or len(bio)>1500:
        abort(400,'Use a name of 1–32 characters, a headline within 120 and a bio within 1,500.')
    if normalized_name(name) in ('owner','admin','administrator','system','creator','website manager','moderator','staff','collaborator','visitor','team admin') or name_taken(c,name,kid):
        abort(409,'Choose another display name.')
    previous=profile(c,kid)[0]
    if previous and name!=previous:
        if rename_count(c,kid,now)>=2:
            abort(429,'You have used both name changes in the last 14 days.')
        c.execute('INSERT INTO display_changes VALUES (?,?)',(kid,now))
    public=form.get('searchable')=='1'
    if public and guardian_restriction(c,kid,'publish'):
        abort(403,'Parental controls limit public profiles.')
    c.execute('INSERT OR REPLACE INTO reader_profiles(kid,name,headline,bio,searchable) VALUES (?,?,?,?,?)',
              (kid,name,headline,bio,int(public)))


def rename_count(c,kid,now):
    return c.execute('SELECT count(*) FROM display_changes WHERE kid=? AND at>?',(kid,now-NAME_WINDOW)).fetchone()[0]


def searchable(c):
    tables(c)
    from . import readers
    readers.tables(c)
    for kid,name,headline,bio in c.execute("""SELECT p.kid,p.name,p.headline,p.bio FROM reader_profiles p
            JOIN reader_accounts a ON a.id=p.kid LEFT JOIN reader_controls r ON r.kid=p.kid
            WHERE p.searchable=1 AND p.name!='' AND COALESCE(r.status,'active')='active'
            ORDER BY p.name COLLATE NOCASE,p.kid"""):
        if not guardian_restriction(c,kid,'publish'):
            yield kid,name,dict(headline=headline,bio=bio,visibility='public',featured=[])


def delete_reader(c,kid,email):
    from portfolio_hub import erasure_register
    erasure_register.record(c,kid,'reader')
    existing={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'sale_enquiries' in existing:
        enquiries=[row[0] for row in c.execute('SELECT id FROM sale_enquiries WHERE buyer=?',(kid,))]
        for enquiry in enquiries:
            anonymous='deleted_'+secrets.token_hex(16)
            c.execute('UPDATE sale_enquiries SET buyer=?,closed=1 WHERE id=?',(anonymous,enquiry))
            if 'sale_buy_requests' in existing:
                c.execute("UPDATE sale_buy_requests SET buyer=?,status=CASE WHEN status='pending' THEN 'declined' ELSE status END WHERE enquiry=?",(anonymous,enquiry))
            for table in ('sale_messages','sale_review_reports','sale_review_ready'):
                if table in existing:c.execute(f'DELETE FROM {table} WHERE enquiry=?',(enquiry,))
            if 'sale_review_content' in existing:
                c.execute("UPDATE sale_review_content SET body='' WHERE enquiry=?",(enquiry,))
        if 'sale_alerts' in existing and enquiries:
            c.executemany('DELETE FROM sale_alerts WHERE thread=?',((enquiry,) for enquiry in enquiries))
    delete_age_data(c,kid)
    if 'reader_activity' in existing:
        c.execute('DELETE FROM reader_activity WHERE sid IN (SELECT sid FROM reader_sessions WHERE kid=?)',(kid,))
    for table in ('reader_controls','reader_profiles','reader_sessions','reader_mfa_resets',
                  'mfa_accounts','mfa_attempts','auth_failure_state','display_changes','content_preferences',
                  'platform_policy_acceptance','profession_consent','professional_profiles'):
        if table in existing:c.execute(f'DELETE FROM {table} WHERE kid=?',(kid,))
    if 'account_reports' in existing:
        c.execute('DELETE FROM account_reports WHERE target=? OR reporter=?',(kid,kid))
    c.execute('DELETE FROM reader_rates WHERE scope=?',(digest('reader-rate','send:'+email),))
    if 'browser_signin_hints' in existing:
        c.execute("DELETE FROM browser_signin_hints WHERE account=? AND kind='reader'",(kid,))
    c.execute('DELETE FROM reader_invites WHERE email=?',(email,))
    c.execute('DELETE FROM state WHERE name=?',('reader_portfolio:'+kid,))
    c.execute('DELETE FROM reader_accounts WHERE id=?',(kid,))


def register_reader_management(app,db,is_owner,owner_recent,csrf,access_event):
    from . import readers

    @app.route('/management/browsing-accounts',methods=['GET','POST'])
    def browsing_management():
        if not is_owner():abort(403)
        with closing(db()) as c,c:
            readers.tables(c)
            issued=None
            if request.method=='POST':
                request.max_content_length=4096
                if request.mimetype!='application/x-www-form-urlencoded':abort(415)
                if not owner_recent():abort(403,'Verify owner 2FA and try again.')
                if not secrets.compare_digest(csrf().encode(),request.form.get('csrf','').encode()):abort(403)
                c.execute('BEGIN IMMEDIATE')
                kid=request.form.get('kid','')
                row=c.execute("SELECT email FROM reader_accounts WHERE id=? AND role='public'",(kid,)).fetchone()
                if not row:abort(404)
                action=request.form.get('action')
                if action not in ('ban','revoke','restore','end-sessions','reset-name','rotate','delete'):abort(400)
                if action=='delete' and request.form.get('confirm')!=kid:abort(400,'Enter the account ID to confirm deletion.')
                if action=='delete':
                    reason=deletion_notices.manual_reason(request.form.get('reason','administrative'))
                    deletion_notices.enqueue(c,kid,row[0],reason,access_event)
                    delete_reader(c,kid,row[0])
                else:
                    c.execute('INSERT OR IGNORE INTO reader_controls(kid) VALUES (?)',(kid,))
                    if action in ('ban','revoke','restore'):
                        if action in ('ban','revoke'):
                            from .reader_portfolios import revoke
                            revoke(c,kid)
                        status={'ban':'banned','revoke':'revoked','restore':'active'}[action]
                        c.execute('UPDATE reader_controls SET status=?,proof=NULL,expires=NULL WHERE kid=?',(status,kid))
                    elif action=='reset-name':
                        c.execute("UPDATE reader_profiles SET name='',searchable=0 WHERE kid=?",(kid,))
                        c.execute('DELETE FROM display_changes WHERE kid=?',(kid,))
                    elif action=='rotate':
                        if c.execute('SELECT status FROM reader_controls WHERE kid=?',(kid,)).fetchone()[0]!='active':abort(409,'Restore this account first.')
                        issued=secrets.token_urlsafe(32)
                        c.execute('UPDATE reader_controls SET proof=?,expires=? WHERE kid=?',
                                  (digest('reader-rotation',issued),time.time()+900,kid))
                        c.execute('UPDATE reader_accounts SET password_hash=? WHERE id=?',
                                  (generate_password_hash(secrets.token_urlsafe(48)),kid))
                    c.execute('DELETE FROM reader_sessions WHERE kid=?',(kid,))
                access_event(c,'owner','browsing account '+action+' '+kid)
                if not issued:return redirect('/management/browsing-accounts',303)
            accounts=c.execute("""SELECT a.id,a.email,p.name,COALESCE(r.status,'active') FROM reader_accounts a
                LEFT JOIN reader_profiles p ON p.kid=a.id LEFT JOIN reader_controls r ON r.kid=a.id
                ORDER BY a.created DESC""").fetchall()
            return render_template('accounts/browsing_management.html',title='Browsing accounts',accounts=accounts,
                                   csrf=csrf(),issued=issued,recent=owner_recent()),200,{'Cache-Control':'no-store'}


def redeem_rotation(c,form,now):
    code=form.get('code','')
    password=form.get('password','')
    if len(code)!=43 or not 12<=len(password)<=128:
        abort(400,'Enter the replacement code and a password of 12–128 characters.')
    c.execute('BEGIN IMMEDIATE')
    row=c.execute("""UPDATE reader_controls SET proof=NULL,expires=NULL WHERE proof=? AND expires>?
                     AND status='active' RETURNING kid""",(digest('reader-rotation',code),now)).fetchone()
    if not row:abort(400,'This replacement code is unavailable or expired.')
    c.execute('UPDATE reader_accounts SET password_hash=? WHERE id=?',(generate_password_hash(password),row[0]))
    c.execute('DELETE FROM reader_sessions WHERE kid=?',(row[0],))
    session.clear()
    return redirect('/public-account?mode=login',303)
