"""Owner-reviewed public sponsor listings."""

import re
from contextlib import closing
from urllib.parse import urlsplit

from flask import abort, redirect, render_template, request
from secrets import compare_digest


def sponsor_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS sponsors (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL DEFAULT '',
        account TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1
    )""")


def public_sponsors(c):
    sponsor_tables(c)
    return [dict(id=i, name=n, url=url) for i,n,url in c.execute(
        'SELECT id,name,url FROM sponsors WHERE active=1 ORDER BY id LIMIT 100')]


def sponsor_accounts(c):
    sponsor_tables(c)
    return {account for account, in c.execute("SELECT account FROM sponsors WHERE active=1 AND account!=''")}


def valid_sponsor_url(value):
    if not value:
        return True
    try:
        parts=urlsplit(value)
        return bool(parts.scheme=='https' and parts.hostname and '.' in parts.hostname
                    and not parts.username and not parts.password and not re.search(r'[\s\\]',value))
    except ValueError:
        return False


def register_sponsors(app, db, is_owner, owner_recent, csrf, access_event):
    @app.route('/sponsors', methods=['GET','POST'])
    def sponsors():
        if not is_owner():
            abort(403)
        with closing(db()) as c,c:
            sponsor_tables(c)
            if request.method=='POST':
                f=request.form
                if not owner_recent() or not compare_digest(f.get('csrf','').encode(),csrf().encode()):
                    abort(403)
                action=f.get('action')
                sid=f.get('id',type=int)
                if action=='save':
                    name,url,account=(f.get(k,'').strip() for k in ('name','url','account'))
                    if not 1<=len(name)<=80 or len(url)>250 or not valid_sponsor_url(url):
                        abort(400,'Enter a name and a valid HTTPS sponsor website.')
                    if account and not c.execute("SELECT 1 FROM access_keys WHERE id=? AND display!=''",(account,)).fetchone():
                        abort(400,'Enter an activated account ID or leave it blank.')
                    if sid is None:
                        if c.execute('SELECT COUNT(*) FROM sponsors').fetchone()[0]>=100:
                            abort(409,'Remove an old entry before adding another sponsor.')
                        sid=c.execute('INSERT INTO sponsors(name,url,account,active) VALUES (?,?,?,?)',
                                      (name,url,account,int(f.get('active')=='1'))).lastrowid
                    elif not c.execute('UPDATE sponsors SET name=?,url=?,account=?,active=? WHERE id=?',
                                       (name,url,account,int(f.get('active')=='1'),sid)).rowcount:
                        abort(404)
                elif action=='remove' and sid:
                    c.execute('DELETE FROM sponsors WHERE id=?',(sid,))
                else:
                    abort(400)
                access_event(c,'owner','Sponsor listing '+action+': '+str(sid))
                return redirect('/sponsors',303)
            rows=c.execute('SELECT id,name,url,account,active FROM sponsors ORDER BY id').fetchall()
            return render_template('sponsors.html',title='Sponsors',rows=rows,recent=owner_recent(),csrf=csrf())
