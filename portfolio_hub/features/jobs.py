"""Published positions and private application requests."""
import re
import secrets
import time
from contextlib import closing

from flask import abort, jsonify, request


PORTFOLIO_ACTIONS = ('share', 'projectShare', 'reactions', 'commissions', 'apply', 'references', 'links')
POSITION_LIMIT = 20
APPLICATION_STATES = ('new', 'reviewing', 'shortlisted', 'declined', 'closed')


def action_available(portfolio, action):
    return action not in portfolio.get('privateActions', [])


def valid_job_settings(portfolio):
    actions = portfolio.get('privateActions', [])
    if not isinstance(actions, list) or len(actions) > len(PORTFOLIO_ACTIONS):
        return False
    if any(not isinstance(action, str) or action not in PORTFOLIO_ACTIONS for action in actions):
        return False
    if len(set(actions)) != len(actions):
        return False
    if 'jobs' not in portfolio:
        return True
    jobs = portfolio['jobs']
    if not isinstance(jobs, dict) or set(jobs) != {'seeking', 'positions'} or type(jobs['seeking']) is not bool:
        return False
    positions = jobs['positions']
    if not isinstance(positions, list) or len(positions) > POSITION_LIMIT:
        return False
    seen = set()
    for row in positions:
        if not isinstance(row, dict) or set(row) != {'id', 'title', 'location', 'description', 'status'}:
            return False
        if any(not isinstance(row[key], str) or len(row[key]) > limit
               for key, limit in [('id', 100), ('title', 120), ('location', 120), ('description', 2000)]):
            return False
        if (not re.fullmatch(r'[A-Za-z0-9_-]+', row['id']) or row['id'] in seen
                or not row['title'].strip() or row['status'] not in ('open', 'closed', 'private')):
            return False
        seen.add(row['id'])
    return True


def sanitize_job_settings(portfolio):
    if not action_available(portfolio, 'references'):
        portfolio['memberPortfolioIds'] = []
    if not action_available(portfolio, 'links'):
        for item in [*portfolio.get('profiles', []), *portfolio.get('projects', [])]:
            item.pop('links', None)
    if 'jobs' not in portfolio:
        return
    if 'jobs' in portfolio.get('hiddenSections', []):
        portfolio.pop('jobs')
    else:
        portfolio['jobs']['positions'] = [row for row in portfolio['jobs']['positions'] if row['status'] != 'private']


def available_position(portfolio, position_id):
    if 'jobs' in portfolio.get('hiddenSections', []) or not action_available(portfolio, 'apply'):
        return None
    return next((row for row in portfolio.get('jobs', {}).get('positions', [])
                 if row['id'] == position_id and row['status'] == 'open'), None)


def job_tables(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS job_applications (
        id TEXT PRIMARY KEY, portfolio TEXT NOT NULL, position TEXT NOT NULL,
        portfolio_title TEXT NOT NULL, position_title TEXT NOT NULL,
        applicant TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL,
        created REAL NOT NULL, revision INTEGER NOT NULL,
        UNIQUE (portfolio, position, applicant)
    )''')
    connection.execute('CREATE INDEX IF NOT EXISTS job_applicant ON job_applications(applicant, created)')


def register_job_routes(app, *, db, profile_actor, visible_snapshot, scope_for, profile_name):
    @app.route('/api/job-applications', methods=['GET', 'POST'])
    def job_applications():
        with closing(db()) as connection, connection:
            actor, _ = profile_actor(connection)
            if not actor:
                abort(403)
            if request.method == 'POST':
                connection.execute('BEGIN IMMEDIATE')
            job_tables(connection)
            owned = scope_for(connection, actor)
            if request.method == 'GET':
                if request.args.get('mine') == '1':
                    return jsonify(items=applications(connection, 'applicant=?', (actor,)))
                pid = request.args.get('portfolio')
                if pid and pid not in owned:
                    abort(404)
                if not owned:
                    return jsonify(items=[])
                scope = (pid,) if pid else tuple(owned)
                items = applications(connection, 'portfolio IN ('+','.join('?' for _ in scope)+')', scope)
                for item in items:
                    item['name'] = profile_name(connection, item['applicant']) or 'Account unavailable'
                return jsonify(items=items)

            body = request.get_json()
            action = body.get('action')
            if action == 'apply':
                return submit_application(connection, actor, owned, body, visible_snapshot)
            if action not in ('status', 'withdraw', 'delete'):
                abort(400)
            record_id = body.get('id')
            if not isinstance(record_id, str) or len(record_id) != 24 or type(body.get('revision')) is not int:
                abort(400)
            entry = connection.execute(
                "SELECT portfolio,applicant,status,revision FROM job_applications WHERE id=? AND position NOT LIKE 'brief:%'", (record_id,)
            ).fetchone()
            if not entry or (entry[1] != actor if action == 'withdraw' else entry[0] not in owned):
                abort(404)
            if entry[3] != body['revision'] or (entry[2] == 'withdrawn' and action != 'delete'):
                return jsonify(error='Application changed. Refresh and try again.'), 409
            if action == 'delete':
                if entry[2] not in ('closed', 'withdrawn', 'declined'):
                    return jsonify(error='Close the application before deleting it.'), 409
                connection.execute('DELETE FROM job_applications WHERE id=?', (record_id,))
            elif action == 'withdraw':
                connection.execute("UPDATE job_applications SET status='withdrawn',message='',revision=revision+1 WHERE id=?", (record_id,))
            else:
                status = body.get('status')
                if status not in APPLICATION_STATES:
                    abort(400)
                connection.execute('UPDATE job_applications SET status=?,revision=revision+1 WHERE id=?', (status, record_id))
            return jsonify(ok=True)


def applications(connection, condition, arguments):
    fields = ('id', 'portfolio', 'position', 'portfolio_title', 'position_title',
              'applicant', 'message', 'status', 'created', 'revision')
    query = 'SELECT '+','.join(fields)+" FROM job_applications WHERE position NOT LIKE 'brief:%' AND ("+condition+') ORDER BY created DESC LIMIT 200'
    return [dict(zip(fields, row)) for row in connection.execute(query, arguments)]


def submit_application(connection, actor, owned, body, visible_snapshot):
    pid, position = body.get('portfolio'), body.get('position')
    if any(not isinstance(item, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', item) for item in (pid, position)):
        abort(400)
    message = body.get('message')
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 2000 or body.get('consent') is not True:
        return jsonify(error='Enter an application message and confirm who can see it.'), 400
    if pid in owned:
        return jsonify(error='You already manage this listing.'), 409
    portfolio = next((p for p in visible_snapshot(connection).get('portfolios', []) if p['id'] == pid), None)
    row = available_position(portfolio, position) if portfolio else None
    if not row:
        return jsonify(error='This position is unavailable.'), 404
    now = time.time()
    if connection.execute('SELECT COUNT(*) FROM job_applications WHERE applicant=? AND created>?',
                          (actor, now-86400)).fetchone()[0] >= 20:
        return jsonify(error='Daily application limit reached.'), 429
    if connection.execute('SELECT COUNT(*) FROM job_applications WHERE portfolio=?', (pid,)).fetchone()[0] >= 500:
        return jsonify(error='This application inbox is at capacity.'), 429
    changed = connection.execute('''INSERT INTO job_applications VALUES (?,?,?,?,?,?,?,?,?,1)
        ON CONFLICT (portfolio, position, applicant) DO NOTHING''',
        (secrets.token_hex(12), pid, position, portfolio.get('banner', {}).get('title', 'Portfolio'),
         row['title'], actor, message.strip(), 'new', now)).rowcount
    if not changed:
        return jsonify(error='You already applied for this position.'), 409
    return jsonify(ok=True), 201
