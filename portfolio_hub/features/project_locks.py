"""Per-project editing leases and persistent team safeguards."""
import hashlib
import json
import secrets
import time

LEASES = 'team_project_edit_leases'
PROTECTIONS = 'team_project_edit_protections'
LEASE_SECONDS = 300


def load(connection, name):
    row = connection.execute('SELECT value FROM state WHERE name=?', (name,)).fetchone()
    return json.loads(row[0]) if row else {}


def save(connection, name, entries):
    connection.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (name, json.dumps(entries)))


def scope(portfolio, project):
    return json.dumps([portfolio, project], separators=(',', ':'))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class ProjectLocks:
    """Read and change locks on the same connection as the draft transaction."""

    def __init__(self, connection, actor, admin=False):
        self.connection = connection
        self.actor = actor
        self.admin = admin
        now = time.time()
        self.leases = {key: value for key, value in load(connection, LEASES).items()
                       if value['until'] > now}
        self.protections = load(connection, PROTECTIONS)

    def for_team(self, portfolio):
        return any(json.loads(key)[0] == portfolio for key in self.leases)

    def state(self, key):
        holder = self.protections.get(key)
        return dict(editing=key in self.leases, protected=holder is not None,
                    mine=holder == self.actor, can_unlock=self.admin or holder == self.actor,
                    can_edit=holder is None or self.admin or holder == self.actor)

    def owns_lease(self, key, token, binding):
        lease = self.leases.get(key)
        return (lease is not None and lease['actor'] == self.actor and
                isinstance(token, str) and 1 <= len(token) <= 100 and
                secrets.compare_digest(lease['token'], digest(token)) and
                secrets.compare_digest(lease['binding'], digest(binding)))

    def error(self, key, token=None, binding='', require_lease=False):
        if not self.state(key)['can_edit']:
            return 'This project is locked while its editor is away.'
        if key in self.leases and not self.owns_lease(key, token, binding):
            return 'Someone is already editing this project.'
        if (require_lease or token is not None) and not self.owns_lease(key, token, binding):
            return 'Your edit lock expired. Copy your changes before reopening the project.'
        return None

    def acquire(self, key, binding):
        token = secrets.token_urlsafe(24)
        self.leases[key] = dict(actor=self.actor, binding=digest(binding), token=digest(token),
                                until=time.time() + LEASE_SECONDS)
        save(self.connection, LEASES, self.leases)
        return token

    def refresh(self, key):
        self.leases[key]['until'] = time.time() + LEASE_SECONDS
        save(self.connection, LEASES, self.leases)

    def release(self, key):
        if self.leases.pop(key, None) is not None:
            save(self.connection, LEASES, self.leases)

    def protect(self, key, enabled):
        if enabled:
            self.protections[key] = self.actor
        else:
            self.protections.pop(key, None)
        save(self.connection, PROTECTIONS, self.protections)


def forget(connection, keys=(), actor=None):
    keys = set(keys)
    for name in (PROTECTIONS, LEASES):
        entries = load(connection, name)
        remaining = {key: value for key, value in entries.items() if key not in keys and
                     (actor is None or (value if name == PROTECTIONS else value['actor']) != actor)}
        if remaining != entries:
            save(connection, name, remaining)
