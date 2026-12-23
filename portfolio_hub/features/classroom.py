"""Private coursework for members of Education teams."""
import time
import secrets
from contextlib import closing
from datetime import datetime, timezone
from flask import abort, request, redirect, render_template


def classroom_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS lessons(id TEXT PRIMARY KEY,team TEXT NOT NULL,title TEXT NOT NULL,brief TEXT NOT NULL,due REAL NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS lessons_team ON lessons(team,due)")
    c.execute("CREATE TABLE IF NOT EXISTS coursework(lesson TEXT NOT NULL,student TEXT NOT NULL,answer TEXT,submitted REAL,score INTEGER,PRIMARY KEY(lesson,student))")


def register_classrooms(app, db, profile_actor, portfolio_roles, csrf, profile_name):
    @app.route('/classroom/<team>',methods=['GET','POST'])
    def classroom(team):
        import json
        with closing(db()) as c,c:
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
            actor,identity=profile_actor(c)
            if not actor:
                abort(403)
            row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
            portfolio=next((p for p in (json.loads(row[0]) if row else {}).get('portfolios',[]) if p['id']==team),None)
            if not portfolio or portfolio.get('template')!='education' or portfolio.get('kind')!='group':
                abort(404)
            role=portfolio_roles(c,identity).get(team) if identity else None
            teacher=role=='Admin' or actor=='owner'
            if not teacher and role!='Member':
                abort(403)
            classroom_tables(c)
            roster=dict(c.execute("SELECT m.kid,COALESCE(k.display,k.label) FROM portfolio_members m JOIN access_keys k ON k.id=m.kid WHERE m.pid=? AND m.role='Member' AND k.status='active'",(team,)))
            if request.method=='POST':
                f=request.form
                if not secrets.compare_digest(f.get('csrf','').encode(),csrf().encode()):abort(403)
                action=f.get('action')
                if action=='assign' and teacher:
                    title=f.get('title','').strip()
                    brief=f.get('brief','').strip()
                    selected=set(f.getlist('students'))
                    try: due=datetime.fromisoformat(f.get('due','')+'+00:00').timestamp()
                    except (ValueError,OverflowError,OSError):abort(400)
                    if not (0<len(title)<=120 and len(brief)<=4000 and due>time.time() and selected and selected<=roster.keys()):abort(400)
                    lesson=secrets.token_hex(12)
                    c.execute('INSERT INTO lessons VALUES (?,?,?,?,?)',(lesson,team,title,brief,due))
                    c.executemany('INSERT INTO coursework(lesson,student) VALUES (?,?)',[(lesson,k) for k in selected])
                else:
                    lesson=f.get('lesson','')
                    entry=c.execute('SELECT due FROM lessons WHERE team=? AND id=?',(team,lesson)).fetchone()
                    if not entry:abort(404)
                    if action=='submit' and not teacher:
                        if time.time()>=entry[0]:abort(409,'The submission deadline has passed.')
                        answer=f.get('answer','').strip()
                        if not 1<=len(answer)<=12000:abort(400)
                        changed=c.execute('UPDATE coursework SET answer=?,submitted=?,score=NULL WHERE lesson=? AND student=?',(answer,time.time(),lesson,actor)).rowcount
                    elif action=='grade' and teacher:
                        score=f.get('score',type=int)
                        if score is None or not 0<=score<=100:abort(400)
                        changed=c.execute('UPDATE coursework SET score=? WHERE lesson=? AND student=? AND submitted IS NOT NULL',(score,lesson,f.get('student'))).rowcount
                    else:abort(403)
                    if not changed:abort(404)
                return redirect(request.path,303)
            lessons=[]
            for lesson,title,brief,due in c.execute('SELECT id,title,brief,due FROM lessons WHERE team=? ORDER BY due DESC',(team,)):
                sql='SELECT student,answer,submitted,score FROM coursework WHERE lesson=?'
                args=(lesson,) if teacher else (lesson,actor)
                rows=c.execute(sql if teacher else sql+' AND student=?',args).fetchall()
                if not rows and not teacher:continue
                results=[dict(id=k,name=profile_name(c,k),answer=a,submitted=t,score=v) for k,a,t,v in rows]
                lessons.append(dict(id=lesson,title=title,brief=brief,deadline=datetime.fromtimestamp(due,timezone.utc).strftime('%d %b %Y %H:%M UTC'),closed=time.time()>=due,results=results,finished=sum(bool(r['submitted']) for r in results)))
            return render_template('classroom.html',title=portfolio.get('banner',{}).get('title','Classroom'),teacher=teacher,roster=roster,lessons=lessons,csrf=csrf(),team=team)
