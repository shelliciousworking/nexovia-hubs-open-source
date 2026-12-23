"""Externally purchased storage add-ons and owner-confirmed assignments."""
import json
import os
import re
import time
from contextlib import closing
from urllib.parse import urlsplit

from flask import abort, jsonify, request


def configured_plans():
    try:
        items = json.loads(os.environ.get('STORAGE_PLANS_JSON', '[]'))
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    plans = {}
    for item in items[:10]:
        if not isinstance(item, dict):
            continue
        key, name, price, mb, checkout = (item.get(field) for field in ('id', 'name', 'price', 'mb', 'checkout'))
        if (not isinstance(key, str) or not re.fullmatch(r'[a-z0-9-]{1,40}', key)
                or not isinstance(name, str) or not 1 <= len(name.strip()) <= 80
                or not isinstance(price, str) or not 1 <= len(price.strip()) <= 80
                or type(mb) is not int or not 1 <= mb <= 100_000
                or not isinstance(checkout, str) or not 1 <= len(checkout) <= 2048):
            continue
        try:
            url = urlsplit(checkout)
            if url.scheme != 'https' or not url.hostname or url.username or url.password or url.port is not None:
                continue
        except ValueError:
            continue
        plans[key] = dict(id=key, name=name.strip(), price=price.strip(), mb=mb, checkout=checkout)
    return list(plans.values())


def storage_plan_tables(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS storage_plan_assignments (
        kind TEXT NOT NULL, target TEXT NOT NULL, plan TEXT NOT NULL, name TEXT NOT NULL,
        mb INTEGER NOT NULL, assigned REAL NOT NULL, PRIMARY KEY (kind,target)
    )''')


def storage_plan_bonus(connection, kind, target):
    storage_plan_tables(connection)
    row = connection.execute('SELECT mb FROM storage_plan_assignments WHERE kind=? AND target=?', (kind, target)).fetchone()
    return row[0] if row else 0


def register_storage_plan_routes(app, *, db, profile_actor, teams_for, account_exists, access_event):
    @app.route('/api/storage-plans', methods=['GET', 'POST'])
    def storage_plans():
        with closing(db()) as connection, connection:
            actor, identity = profile_actor(connection)
            if not actor:
                abort(403)
            if request.method == 'POST':
                if actor != 'owner':
                    abort(403)
                connection.execute('BEGIN IMMEDIATE')
            storage_plan_tables(connection)
            teams = teams_for(connection, actor, identity)
            plans = configured_plans()
            if request.method == 'POST':
                from . import storage_capacity
                before=storage_capacity.summary(connection)
                body = request.get_json()
                kind, target, action = body.get('kind'), body.get('target'), body.get('action')
                if (kind not in ('personal', 'team') or not isinstance(target, str) or not 1 <= len(target) <= 100
                        or action not in ('assign', 'remove')):
                    abort(400)
                if action == 'remove':
                    changed = connection.execute('DELETE FROM storage_plan_assignments WHERE kind=? AND target=?',
                                                 (kind, target)).rowcount
                    if not changed:
                        abort(404)
                else:
                    if (kind == 'team' and target not in teams) or (kind == 'personal' and not account_exists(connection, target)):
                        abort(404)
                    plan = next((p for p in plans if p['id'] == body.get('plan')), None)
                    if not plan or body.get('confirmed') is not True:
                        return jsonify(error='Choose a paid plan and confirm its payment.'), 400
                    connection.execute('INSERT OR REPLACE INTO storage_plan_assignments VALUES (?,?,?,?,?,?)',
                                       (kind, target, plan['id'], plan['name'], plan['mb'], time.time()))
                storage_capacity.check(connection,before)
                access_event(connection,actor,'storage plan '+action+' '+kind+' '+target)
                return jsonify(ok=True)

            rows = connection.execute('SELECT kind,target,plan,name,mb FROM storage_plan_assignments ORDER BY assigned DESC')
            assignments = [
                dict(kind=kind, target=target, plan=plan, name=name, mb=mb)
                for kind,target,plan,name,mb in rows
                if actor=='owner' or (kind=='personal' and target==actor) or (kind=='team' and target in teams)
            ]
            return jsonify(plans=plans, assignments=assignments, account=actor if identity else None,
                           teams=[dict(id=pid,name=name) for pid,name in teams.items()], owner=actor=='owner')
