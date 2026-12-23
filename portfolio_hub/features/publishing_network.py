"""Opt-in public creator discovery and publisher recommendations."""
import json
import secrets
from contextlib import closing
from .text_search import Search
from flask import abort, request, redirect, render_template, url_for

CREATIVE = {'writer','journalist','animator','mangaka','art','creator'}


def register_publishing_network(app, db, profile_actor, profile_owned, visible_snapshot, csrf):
    @app.route('/publishing-network',methods=['GET','POST'])
    def publishing_network():
        pid=request.args.get('portfolio','')
        with closing(db()) as c,c:
            if request.method=='POST':c.execute('BEGIN IMMEDIATE')
            actor,_=profile_actor(c)
            row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
            draft=json.loads(row[0]) if row else {}
            owned=next((p for p in profile_owned(c,actor,draft) if p['id']==pid),None) if actor else None
            public={p['id']:p for p in visible_snapshot(c,True)['portfolios']}
            portfolio=owned or public.get(pid)
            if not portfolio:abort(404)
            publisher=portfolio.get('template')=='publisher'
            if not publisher and (not owned or portfolio.get('template') not in CREATIVE):abort(404)
            c.execute('CREATE TABLE IF NOT EXISTS publishing_opt_in(pid TEXT PRIMARY KEY,owner TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS publishing_features(publisher TEXT,creator TEXT,PRIMARY KEY(publisher,creator))')
            owners=dict(c.execute('SELECT pid,kid FROM portfolio_owners'))
            opted={p for p,k in c.execute('SELECT pid,owner FROM publishing_opt_in') if owners.get(p,'owner')==k}
            featured={k for k, in c.execute('SELECT creator FROM publishing_features WHERE publisher=?',(pid,))}
            candidates={p:v for p,v in public.items() if p in opted and v.get('template') in CREATIVE}
            if request.method=='POST':
                if not owned or not secrets.compare_digest(request.form.get('csrf','').encode(),csrf().encode()):abort(403)
                action=request.form.get('action')
                if action=='opt_in' and not publisher:
                    c.execute('INSERT INTO publishing_opt_in VALUES (?,?) ON CONFLICT(pid) DO UPDATE SET owner=excluded.owner',(pid,actor))
                elif action=='opt_out' and not publisher:
                    c.execute('DELETE FROM publishing_opt_in WHERE pid=?',(pid,))
                    c.execute('DELETE FROM publishing_features WHERE creator=?',(pid,))
                elif publisher and action in ('feature','remove'):
                    target=request.form.get('target','')
                    if action=='feature':
                        if target not in candidates:abort(404)
                        if target not in featured and len(featured)>=50:abort(409,'This catalogue already has fifty featured creators.')
                        c.execute('INSERT INTO publishing_features VALUES (?,?) ON CONFLICT DO NOTHING',(pid,target))
                    else:c.execute('DELETE FROM publishing_features WHERE publisher=? AND creator=?',(pid,target))
                else:abort(400)
                return redirect(url_for('publishing_network',portfolio=pid),303)
            title=lambda item:item.get('banner',{}).get('title') or 'Portfolio'
            query=request.args.get('q','').strip()[:100].casefold()
            eligible=((key,item) for key,item in candidates.items() if owned or key in featured)
            matches=Search(query).ranked(eligible,lambda r:(title(r[1])+' '+r[1].get('template','')+' '+r[1].get('category',''),))
            entries=[(key,title(item),item.get('template'),key in featured) for key,item in matches[:100]]
            return render_template('publishing_network.html',title='Publishing network',publisher=publisher,editable=bool(owned),
                                   pid=pid,portfolio=title(portfolio),opted=pid in opted,entries=entries,query=query,csrf=csrf())
