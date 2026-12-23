"""Temporary support conversations with role-only sender labels."""
import secrets
import time
from contextlib import closing
from .account_directory import search_accounts
from . import supervised_sharing
from flask import abort, jsonify, request, redirect, render_template, url_for

DURATION=7*86400


def staff_contact_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS staff_conversations(id TEXT PRIMARY KEY,staff TEXT NOT NULL,kid TEXT NOT NULL,updated REAL NOT NULL,UNIQUE(staff,kid))")
    c.execute("CREATE TABLE IF NOT EXISTS staff_contact_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,thread TEXT NOT NULL,sender TEXT NOT NULL,body TEXT NOT NULL,created REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS staff_contact_thread ON staff_contact_messages(thread,id)")


def register_staff_contact(app,db,profile_actor,profile_name,staff_access,csrf,access_event):
    @app.get('/api/staff-account-search')
    def staff_account_search():
        with closing(db()) as c,c:
            actor,_=profile_actor(c)
            if not actor or actor!='owner' and not staff_access(c,actor):abort(403)
            if actor=='owner':staff_access(c,actor)  # Ensure the directory schema is available on an empty install.
            return jsonify(items=[dict(id=k,name=n) for k,n,*_ in search_accounts(c,request.args.get('q',''),active_only=True,exclude=actor)])

    @app.route('/staff-contact',methods=['GET','POST'])
    def staff_contact():
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            actor,identity=profile_actor(c)
            if not actor:abort(403)
            staff=actor=='owner' or staff_access(c,actor)
            staff_contact_tables(c)
            now=time.time()
            thread=request.values.get('thread','')
            record=c.execute("SELECT id,staff,kid FROM staff_conversations WHERE id=? AND updated>?",(thread,now-DURATION)).fetchone() if thread else None
            if thread and (not record or not (actor==record[2] or (staff and actor==record[1]))):abort(404)
            if request.method=='POST':
                f=request.form
                if not secrets.compare_digest(f.get('csrf','').encode(),csrf().encode()):abort(403)
                action=f.get('action')
                if action=='start' and staff:
                    target=f.get('target','')
                    if supervised_sharing.participant(c,target) or supervised_sharing.participant(c,actor):abort(403)
                    if target in ('owner',actor) or not profile_name(c,target):abort(404)
                    c.execute("INSERT INTO staff_conversations VALUES (?,?,?,?) ON CONFLICT(staff,kid) DO UPDATE SET updated=excluded.updated",(secrets.token_hex(16),actor,target,now))
                    thread=c.execute("SELECT id FROM staff_conversations WHERE staff=? AND kid=?",(actor,target)).fetchone()[0]
                elif action=='send' and record:
                    if supervised_sharing.participant(c,record[2]) or supervised_sharing.participant(c,record[1]):abort(403)
                    if not profile_name(c,record[2]):abort(403)
                    body=f.get('body','').strip()
                    if not 1<=len(body)<=1000:abort(400)
                    last=c.execute("SELECT MAX(created) FROM staff_contact_messages WHERE thread=? AND sender=?",(thread,actor)).fetchone()[0]
                    if last and now-last<2:abort(429)
                    from portfolio_hub.features.storage_capacity import pause_writes
                    pause_writes(c)
                    c.execute("INSERT INTO staff_contact_messages(thread,sender,body,created) VALUES (?,?,?,?)",(thread,actor,body,now))
                    c.execute("UPDATE staff_conversations SET updated=? WHERE id=?",(now,thread))
                elif action=='report' and record and actor==record[2]:
                    match=c.execute("SELECT id,sender,body FROM staff_contact_messages WHERE thread=? AND id=? AND sender=?",(thread,f.get('message',type=int),record[1])).fetchone()
                    if not match:abort(404)
                    c.execute("CREATE TABLE IF NOT EXISTS staff_contact_reports(message INTEGER PRIMARY KEY,reporter TEXT NOT NULL,sender TEXT NOT NULL,body TEXT NOT NULL,created REAL NOT NULL)")
                    c.execute("INSERT INTO staff_contact_reports VALUES (?,?,?,?,?) ON CONFLICT(message) DO NOTHING",(match[0],actor,match[1],match[2],now))
                else:abort(403)
                access_event(c,actor,'staff contact '+action)
                return redirect(url_for('staff_contact',thread=thread),303)
            names=[]
            query=request.args.get('q','').strip()[:100]
            if staff and query:
                names=[(kid,name) for kid,name,*_ in search_accounts(c,query,active_only=True,exclude=actor)]
            threads=[(i,profile_name(c,k) if sender==actor else 'Nexovia Hub staff') for i,sender,k in c.execute("SELECT id,staff,kid FROM staff_conversations WHERE updated>? AND (kid=? OR (staff=? AND ?)) ORDER BY updated DESC LIMIT 100",(now-DURATION,actor,actor,staff))]
            rows=[]
            if record:
                for mid,sender,body in reversed(c.execute("SELECT id,sender,body FROM staff_contact_messages WHERE thread=? ORDER BY id DESC LIMIT 100",(thread,)).fetchall()):
                    rows.append((mid,'You' if sender==actor else 'Website manager' if sender=='owner' else 'Nexovia Hub staff' if sender==record[1] else profile_name(c,sender),body,actor==record[2] and sender==record[1]))
            reports=[]
            if actor=='owner' and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='staff_contact_reports'").fetchone():
                reports=c.execute("SELECT reporter,sender,body FROM staff_contact_reports ORDER BY created DESC LIMIT 100").fetchall()
            return render_template('staff_contact.html',title='Staff conversations',staff=staff,query=query,names=names,threads=threads,thread=thread,rows=rows,reports=reports,csrf=csrf())
