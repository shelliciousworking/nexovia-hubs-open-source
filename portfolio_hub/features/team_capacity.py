"""Capacity and support requests for creator team portfolios."""
import json

DEFAULT_LIMIT = 10
MAX_LIMIT = 10000
SUBJECT = 'Team member limit'


def member_ids(connection, portfolio):
    owner = connection.execute('SELECT kid FROM portfolio_owners WHERE pid=?',(portfolio,)).fetchone()
    roles = dict(connection.execute('SELECT kid,role FROM portfolio_members WHERE pid=?',(portfolio,)))
    members = {kid for kid,role in roles.items() if role!='Removed'}
    for kid,raw in connection.execute('SELECT id,portfolios FROM access_keys WHERE instr(portfolios,?)>0',
                                      (json.dumps(portfolio),)):
        if kid not in roles and portfolio in json.loads(raw):
            members.add(kid)
    members.add(owner[0] if owner else 'owner')
    return members


def limit(connection, portfolio):
    row = connection.execute('SELECT value FROM state WHERE name=?',('team_member_limit:'+portfolio,)).fetchone()
    return json.loads(row[0]) if row else DEFAULT_LIMIT


def capacity(connection, portfolio, now):
    members = member_ids(connection,portfolio)
    invited = {target for target, in connection.execute(
        "SELECT target FROM team_invites WHERE pid=? AND status='pending' AND expires>?",(portfolio,now))}
    return dict(members=len(members),pending=len(invited-members),limit=limit(connection,portfolio))


def prefix(portfolio):
    return 'Team ID: '+portfolio+'\n'


def pending_request(connection, portfolio):
    start=prefix(portfolio)
    row=connection.execute("""SELECT id,body FROM support_requests
        WHERE subject=? AND status='open' AND substr(body,1,?)=? ORDER BY created LIMIT 1""",
        (SUBJECT,len(start),start)).fetchone()
    if row:
        lines=row[1][len(start):].split('\n',1)
        if lines[0].isdigit():
            return dict(id=row[0],requested=int(lines[0]),reason=lines[1] if len(lines)>1 else '')
    return None
