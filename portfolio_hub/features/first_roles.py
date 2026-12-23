"""FIRST badges describe reviewed team affiliation only. They are never age proofs."""
import hashlib
import json

MEMBER = 'first_member'
PROGRAMS = {'ftc-team':'FTC','frc-team':'FRC','fll-team':'FLL'}


def maker_key(program, number, kid):
    return 'maker:'+program+':'+number+':'+hashlib.sha256(kid.encode()).hexdigest()


def approvals(c, actor=None):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ftc_awards'").fetchone():
        return {}
    result = {}
    query="""SELECT a.pid,o.kid,a.number FROM ftc_awards a
            JOIN portfolio_owners o ON o.pid=a.pid
            WHERE a.status='approved' AND a.number LIKE 'maker:%'"""
    if actor is not None:
        query+=' AND o.kid=?'
    for pid,kid,key in c.execute(query,(actor,) if actor is not None else ()):
        if key.count(':')!=3:continue
        _, program, number, digest = key.split(':',3)
        if program in PROGRAMS.values() and key == maker_key(program,number,kid):
            result[pid]=(kid,program,number)
    return result


def has_pool(c, kid):
    return bool(approvals(c,kid))


def badges(c, visible=None):
    """Only publicly display affiliations to teams visible to this viewer."""
    result={}
    approved=approvals(c)
    if not approved:return {}
    for pid,(owner,code,number) in approved.items():
        if visible is not None and pid not in visible:
            continue
        result.setdefault(owner,set()).add('Verified '+code+' Team Maker')
    for pid,kid in c.execute("""SELECT m.pid,m.kid FROM portfolio_members m WHERE m.role IN ('Member','Admin','Collaborator')
            AND EXISTS (SELECT 1 FROM ftc_awards a WHERE a.pid=m.pid AND a.status='approved' AND a.number LIKE 'maker:%')"""):
        if pid not in approved or (visible is not None and pid not in visible):continue
        owner,code,_=approved[pid]
        if kid!=owner:result.setdefault(kid,set()).add('Verified '+code+' Member')
    return {k:sorted(labels) for k,labels in result.items()}


def programs(c, actor, roles):
    if not roles and actor!='owner':
        return []
    row=c.execute("SELECT value FROM state WHERE name='draft'").fetchone()
    if not row:
        return []
    owned={pid for pid, in c.execute('SELECT pid FROM portfolio_owners WHERE kid=?',(actor,))}
    return sorted({PROGRAMS[p['template']] for p in json.loads(row[0]).get('portfolios',[])
                   if p.get('template') in PROGRAMS and (p['id'] in owned or roles.get(p['id']) in ('Member','Admin','Collaborator','Mentor'))})


def transfer(c,pid):
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ftc_awards'").fetchone():
        c.execute("UPDATE ftc_awards SET status='transferred',evidence='' WHERE pid=? AND number LIKE 'maker:%'",(pid,))
    c.execute("INSERT OR REPLACE INTO state VALUES (?,?)",('first-transferred:'+pid,'true'))
