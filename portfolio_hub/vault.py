"""Confidential records. Each state transition runs under the store's writer lock."""
from contextlib import closing
from collections import deque
from threading import Lock
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import base64
import json
import os
import re
import secrets
import time

from cryptography.exceptions import InvalidTag
from flask import Response, abort, current_app, make_response, render_template, request

from .vault_crypto import LIMIT, INTERVALS, Rejected, encode, same, wipe
from .schools.store import used_bytes
from .features.storage_capacity import state_value

TEMP = 'vault-temp:'
# A deployment restored from a raw snapshot must not resume a previous challenge.
BOOT = os.environ.get('RAILWAY_DEPLOYMENT_ID') or secrets.token_hex(32)
RECORD = 'vault:data:'
HELD = 'vault:held:'
CASE = 'vault:case:'
METER = 'vault-usage:'
ALERT = 'vault-alert:'
TUNING = 'vault:interval'
ERRORS = (Rejected, InvalidTag, UnicodeError, json.JSONDecodeError)
ACTIONS = {
    'store': {'category'}, 'sealed-store': {'category'}, 'request': {'record', 'purpose'},
    'hold': {'case', 'through', 'password', 'authenticator'},
    'purge-request': {'case', 'reference', 'ack'},
    'purge-confirm': {'case', 'reference', 'ack', 'password', 'authenticator', 'code'},
    'confirm-delete': {'record', 'code', 'ack'},
    'confirm': {'record', 'code'}, 'settings': {'minutes'},
    'apply': {'minutes', 'code', 'password', 'authenticator'},
}


def meter_transfer(c, direction, size):
    """Count successful transfers in the same writer transaction as the release or store."""
    today = datetime.now(timezone.utc).date()
    key = METER + today.isoformat()
    counter = state_value(c, key, {})
    if not counter:
        c.execute('DELETE FROM state WHERE name LIKE ? AND name < ?',
                  (METER+'%', METER+(today-timedelta(days=30)).isoformat()))
    for field, amount in ((direction+'s', 1), (direction+'_bytes', size)):
        counter[field] = counter.get(field, 0) + amount
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (key, json.dumps(counter)))


def usage(c):
    today = datetime.now(timezone.utc).date().isoformat()
    fields = ('uploads', 'downloads', 'upload_bytes', 'download_bytes')
    month = dict.fromkeys(fields, 0)
    day = month.copy()
    for key, raw in c.execute('SELECT name,value FROM state WHERE name LIKE ?',
                              (METER+today[:7]+'-%',)):
        counter = json.loads(raw)
        for field in fields:
            month[field] += counter.get(field, 0)
            if key == METER+today:
                day[field] = counter.get(field, 0)
    count, size = c.execute('SELECT count(*),coalesce(sum(length(CAST(value AS BLOB))),0) '
                            'FROM state WHERE name LIKE ? OR name LIKE ?', (RECORD+'%',HELD+'%')).fetchone()
    # Payload estimate only. SQL metadata, indexes and shared service costs cannot be attributed.
    return dict(records=count, stored_bytes=size, today=day, month=month, date=today,
                storage_usd=size*0.15/1e9, transfer_usd=month['download_bytes']*0.05/1e9)


@dataclass(frozen=True)
class Principal:
    scope: str
    person: str
    session_id: str
    address: str


def read(c, name):
    row = c.execute('SELECT value FROM state WHERE name=?', (name,)).fetchone()
    return row[0] if row else None


def write(c, name, value):
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (name, value))


def remove(c, name):
    c.execute('DELETE FROM state WHERE name=?', (name,))


def plain_text(buffer):
    try:
        if not 0 < len(buffer) <= LIMIT or any(b < 32 and b not in (9, 10, 13) for b in buffer):
            raise Rejected()
        if not buffer.decode('utf-8').strip():
            raise Rejected()
    except UnicodeError:
        raise Rejected() from None


def check_grant(host, grant, key, identity, seal, code, now):
    if (not grant or grant.get('phase') != 'issued' or now >= grant['until']
            or not same(grant['identity'], identity) or not same(grant['seal'], seal)
            or not same(grant['receipt'], host.tag('handoff', key, grant['nonce'], identity, seal))
            or not same(grant['digest'], host.tag('email', key, grant['nonce'], code))):
        raise Rejected()


class Vault:
    def __init__(self, host, db, principal, verify_owner, csrf, configured, send, wake, end_write):
        self.host, self.db, self.principal = host, db, principal
        self.verify_owner, self.csrf = verify_owner, csrf
        self.configured, self.send, self.wake = configured, send, wake
        self.end_write = end_write
        self._traffic = deque(maxlen=60)
        self._traffic_lock = Lock()

    def recent_requests(self, count=False):
        """Rolling per-process count in one-second buckets, without identities or request paths."""
        with self._traffic_lock:
            now = int(time.monotonic())
            while self._traffic and self._traffic[0][0] <= now-60:
                self._traffic.popleft()
            if count:
                if not self._traffic or self._traffic[-1][0] != now:
                    self._traffic.append([now, 0])
                self._traffic[-1][1] += 1
            return sum(n for _, n in self._traffic)

    def save(self, c, key, data):
        write(c, key, self.host.seal(key, bytearray(encode(data))))

    def load(self, c, key, default=None):
        value = read(c, key)
        if value is None:
            return default
        buf = self.host.open(key, value)
        try:
            return json.loads(buf)
        finally:
            wipe(buf)

    def alert(self, c, event):
        # No document identifiers, names, email codes, input or exception messages.
        key = ALERT + secrets.token_hex(16)
        self.save(c, key, dict(event=event, at=int(time.time()), retry=0))

    def interval(self, c):
        value = self.load(c, TUNING, 15)
        if type(value) is not int or value not in INTERVALS:
            raise Rejected()
        return value

    def workspace(self, who):
        return self.host.tag('offline-workspace-v1', who.scope)[:32]

    def packet(self, who, data):
        prefix = b'NEXOVIA-SEALED-1:' + self.workspace(who).encode() + b':'
        if not data.startswith(prefix):
            return False
        body = data[len(prefix):]
        try:
            binary = base64.b64decode(body, validate=True)
        except ValueError:
            return False
        # Public framing check only. Only the offline recipient can validate the contents.
        return 1136 < len(binary) <= 1136 + 190 * 1024 and base64.b64encode(binary) == body

    def store(self, c, who, category, offline=False):
        if category not in (('source', 'company') if who.scope == 'owner' else ('school',)):
            raise Rejected()
        if state_value(c, 'storage_allocation_paused', False):
            raise Rejected()
        prefix = RECORD + who.scope + ':'
        if c.execute('SELECT COUNT(*) FROM state WHERE name LIKE ? OR name LIKE ?', (prefix+'%', HELD+who.scope+':%')).fetchone()[0] >= 128:
            raise Rejected()
        part = request.files['document']
        name = prefix + category + ':' + secrets.token_hex(16)
        data = bytearray(LIMIT+1)
        try:
            count = part.stream.readinto(data)
            if not count or count > LIMIT:
                raise Rejected()
            del data[count:]
            filename = (part.filename or '').lower()
            if offline:
                if not filename.endswith('.nvx') or not self.packet(who, data):
                    raise Rejected()
            elif (filename.endswith(('.nvx', '.nvprivate', '.nvpublic', '.nvreceipt'))
                  or data.lstrip().startswith((b'NEXOVIA-SEALED-', b'["NV-PRIVATE-', b'["NV-PUBLIC-'))):
                raise Rejected()
            sealed = self.host.seal(name, data, self.interval(c))
        finally:
            wipe(data)
            part.close()
        # Staging validates the sealed packet before the storage handoff.
        staged = self.host.open(name, sealed)
        try:
            plain_text(staged)
        finally:
            wipe(staged)
        if who.scope != 'owner':
            school = who.scope.split(':')[1]
            quota = c.execute('SELECT quota FROM schools WHERE id=?', (school,)).fetchone()
            if not quota or used_bytes(c, school) + len(sealed) > quota[0]:
                raise Rejected()
        c.execute('INSERT INTO state VALUES (?,?)', (name, sealed))
        meter_transfer(c, 'upload', count)

    def identity(self, who):
        return self.host.tag('recipient', BOOT, who.scope, who.person, who.session_id, who.address)

    def issue(self, c, who, key, seal, purpose, now):
        identity = self.identity(who)
        previous = self.load(c, key)
        # Another request cannot replace a live challenge or send more emails.
        if previous:
            if previous['until'] > now:
                return 'request already pending'
            if 'nonce' in previous:
                remove(c, TEMP+'ingress:'+previous['nonce'])
        budget = TEMP + 'budget:' + self.host.tag('rate', who.person, who.scope)
        times = [n for n in self.load(c, budget, {}).get('times', []) if n > now-900]
        if len(times) >= 3 or (times and now-times[-1] < 60):
            return 'request throttled'
        self.save(c, budget, dict(times=times+[now], until=now+900))
        nonce, code = secrets.token_hex(32), f'{secrets.randbelow(10**10):010d}'
        school = who.scope.startswith('school:')
        ttl = 300 if school or purpose == 'permanent-erasure' or purpose.startswith('interval-') else 1200
        # The independently sealed ingress and staging receipts must agree.
        ingress = TEMP + 'ingress:' + nonce
        self.save(c, ingress, dict(boot=BOOT, nonce=nonce, until=now+ttl, binding=self.host.tag('request', key, purpose, identity, seal)))
        grant = dict(phase='queued', boot=BOOT, identity=identity, nonce=nonce, until=now+ttl, seal=seal,
                     purpose=purpose, digest=self.host.tag('email', key, nonce, code),
                     receipt=self.host.tag('handoff', key, nonce, identity, seal),
                     mail=[who.address, code], minutes=ttl//60, school=school, retry=0)
        self.save(c, key, grant)
        return 'confirmation requested'

    def consume_receipt(self, c, key, grant, who, seal, now):
        name = TEMP + 'ingress:' + grant['nonce']
        receipt = self.load(c, name)
        remove(c, name)
        if (not receipt or now >= receipt['until'] or not same(receipt['nonce'], grant['nonce'])
                or not same(receipt['binding'], self.host.tag('request', key, grant['purpose'], self.identity(who), seal))):
            raise Rejected()

    def hide(self, c, name, value, now):
        # Keep the original encrypted bytes and authentication context. No active
        # record or download grant remains, including for earlier app versions.
        held = HELD + name[len(RECORD):]
        if read(c, held) is not None:
            raise Rejected()
        case = secrets.token_hex(16)
        self.save(c, CASE + case, dict(record=name, binding=self.host.tag('held', name, value),
                                       since=int(now), through=''))
        c.execute('UPDATE state SET name=? WHERE name=?', (held, name))

    def retention(self, c, who, action, form, now):
        denied = ('retention action refused', None)
        case = form['case']
        if who.scope != 'owner' or not re.fullmatch('[0-9a-f]{32}', case):
            return denied
        item = self.load(c, CASE + case)
        if not item:
            return denied
        name = item['record']
        held = HELD + name[len(RECORD):]
        value = read(c, held)
        if not value or not same(item['binding'], self.host.tag('held', name, value)):
            return denied
        self.host.verify(name, value)
        key = TEMP + 'grant:' + self.host.tag('erasure', case)
        grant = self.load(c, key)
        today = datetime.now(timezone.utc).date().isoformat()
        if action == 'hold':
            try:
                through = datetime.strptime(form['through'], '%Y-%m-%d').date().isoformat()
            except ValueError:
                return denied
            if (through < today or through <= item['through']
                    or not self.verify_owner(c,form['password'],form['authenticator'])):
                return denied
            item['through'] = through
            self.save(c, CASE + case, item)
            if grant and 'nonce' in grant:
                remove(c, TEMP+'ingress:'+grant['nonce'])
                remove(c, key)
            return 'retention extended', None
        ref = form['reference'].strip()
        if (item['through'] >= today or form['ack'] != 'authorised'
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9./_-]{3,79}', ref)):
            return denied
        seal = self.host.tag('erasure', case, item['binding'], item['through'], ref)
        if action == 'purge-request':
            return self.issue(c,who,key,seal,'permanent-erasure',now), None
        if not grant or grant.get('purpose') != 'permanent-erasure':
            return denied
        try:
            check_grant(self.host,grant,key,self.identity(who),seal,form['code'],time.time())
            self.consume_receipt(c,key,grant,who,seal,time.time())
            if (not self.verify_owner(c,form['password'],form['authenticator'])
                    or not self.host.live() or self.principal(c,False) != who
                    or time.time() >= grant['until']):
                raise Rejected()
        except ERRORS:
            remove(c, TEMP+'ingress:'+grant['nonce'])
            self.save(c, key, dict(phase='locked', until=now+3600))
            return denied
        # Retain no document or raw government reference in notification logs.
        remove(c, held)
        remove(c, CASE + case)
        remove(c, key)
        return 'manual erasure after owner attestation', None

    def process(self, c, who, school, now):
        form = request.form
        action = form.get('action')
        record = form.get('record', '')
        key = None
        name = None
        pending = None
        if re.fullmatch(r'(?:source|company|school):[a-f0-9]{32}', record):
            name = RECORD + who.scope + ':' + record
            if read(c, name) is not None:
                key = TEMP + 'grant:' + self.host.tag('resource', name)
        elif action in ('settings', 'apply') and who.scope == 'owner':
            name, key = TUNING, TEMP + 'grant:interval'
        try:
            if key:
                pending = self.load(c, key)
                if pending and pending['phase'] == 'locked' and pending['until'] > now:
                    return 'locked record attempt', None
            if (action not in ACTIONS or set(form) != ACTIONS[action] | {'csrf', 'action'}
                    or any(len(form.getlist(f)) != 1 for f in form)
                    or request.args or (action in ('store', 'sealed-store') and
                        (set(request.files) != {'document'} or len(request.files.getlist('document')) != 1))
                    or (action not in ('store', 'sealed-store') and request.files)):
                raise Rejected()
            if action in ('hold','purge-request','purge-confirm'):
                if school or record:
                    raise Rejected()
                return self.retention(c,who,action,form,now)
            if action in ('store', 'sealed-store'):
                self.store(c, who, form['category'], action == 'sealed-store')
                return 'record stored', None
            if not key:
                raise Rejected()
            tuning = name == TUNING
            if tuning:
                if form['minutes'] not in {str(n) for n in INTERVALS}:
                    raise Rejected()
                seal = self.host.tag('interval', form['minutes'], self.interval(c))
                purpose = 'interval-' + form['minutes']
            else:
                value = read(c, name)
                self.host.verify(name, value)
                seal = self.host.tag('output', name, value)
                purpose = form.get('purpose')
            if action in ('request', 'settings'):
                if not tuning and purpose not in ('download', 'delete'):
                    raise Rejected()
                return self.issue(c, who, key, seal, purpose, now), None

            if action == 'confirm-delete' and not school:
                return 'request rejected', None
            if school:
                if not pending or pending.get('boot') != BOOT or now >= pending['until']:
                    if pending:
                        if 'nonce' in pending:
                            remove(c, TEMP+'ingress:'+pending['nonce'])
                        remove(c, key)
                    return 'school confirmation expired', None
                if not same(self.identity(who), pending['identity']):
                    return 'request rejected', None
                if pending['purpose'] == 'delete':
                    if action != 'confirm-delete' or form.get('ack') != 'delete':
                        return 'deletion not confirmed', None
                elif action != 'confirm' or pending['purpose'] != 'download':
                    return 'request rejected', None
            check_grant(self.host, pending, key, self.identity(who), seal, form['code'], time.time())
            self.consume_receipt(c, key, pending, who, seal, now)
            if not self.host.live() or self.principal(c, school) != who:
                raise Rejected()
            if tuning:
                if not same(purpose, pending['purpose']) or not self.verify_owner(c, form['password'], form['authenticator']):
                    raise Rejected()
                self.save(c, TUNING, int(form['minutes']))
                result = 'interval changed', None
            elif pending['purpose'] == 'delete':
                self.hide(c, name, value, now)
                result = 'record hidden pending retention review', None
            elif pending['purpose'] == 'download':
                buf = self.host.open(name, value)
                try:
                    plain_text(buf)
                    filename = 'confidential.nvx' if self.packet(who, buf) else 'confidential.txt'
                    result = 'record released', Response(bytes(buf), mimetype='application/octet-stream',
                        headers={'Content-Disposition': f'attachment; filename="{filename}"',
                                 'X-Content-Type-Options': 'nosniff'})
                finally:
                    wipe(buf)
            else:
                raise Rejected()
            remove(c, key)
            return result
        except ERRORS:
            if key:
                if pending and 'nonce' in pending:
                    remove(c, TEMP+'ingress:'+pending['nonce'])
                self.save(c, key, dict(phase='locked', until=now+3600))
                return 'verification rejected and record locked', None
            return 'request rejected', None

    def overview(self, c, who, now):
        prefix = RECORD + who.scope + ':'
        records = []
        deadlines = {}
        for name, in c.execute('SELECT name FROM state WHERE name LIKE ? ORDER BY name', (prefix+'%',)):
            record = name[len(prefix):]
            if (not re.fullmatch(r'(?:source|company|school):[a-f0-9]{32}', record)
                    or record.startswith('school:') != (who.scope != 'owner')):
                raise Rejected()
            grant = self.load(c, TEMP + 'grant:' + self.host.tag('resource', name))
            status = 'stored'
            if grant and grant['until'] > now:
                status = 'locked' if grant['phase']=='locked' else 'pending'
                if grant['phase']=='issued' and same(self.identity(who), grant['identity']):
                    status = grant['purpose']
                    if grant.get('school'):
                        deadlines[record] = datetime.fromtimestamp(grant['until'], timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
            records.append((record, status))
        tuning = None
        cases = []
        if who.scope == 'owner':
            for case_key, in c.execute('SELECT name FROM state WHERE name LIKE ? ORDER BY name',(CASE+'%',)):
                case = case_key[len(CASE):]
                item = self.load(c, case_key)
                decision = self.load(c, TEMP + 'grant:' + self.host.tag('erasure', case))
                state = 'ready'
                if item['through'] >= datetime.now(timezone.utc).date().isoformat():
                    state = 'held'
                elif decision and decision['until'] > now:
                    state = decision['phase']
                    if state == 'issued' and not same(self.identity(who),decision['identity']):
                        state = 'pending'
                cases.append(dict(id=case, reference=item['record'].split(':')[-1][:12],
                                  school=item['record'].startswith(RECORD+'school:'),
                                  since=datetime.fromtimestamp(item['since'],timezone.utc).date().isoformat(),
                                  through=item['through'],state=state))
            cases.sort(key=lambda item:item['since'])
            grant = self.load(c, TEMP + 'grant:interval')
            if grant and grant['until'] > now and grant['phase']=='issued' and same(self.identity(who), grant['identity']):
                tuning = grant['purpose'].split('-')[1]
        return render_template('vault.html', title='Confidential vault', records=records, deadlines=deadlines, cases=cases, workspace=self.workspace(who),
                               school=who.scope != 'owner', csrf=self.csrf(), tuning=tuning,
                               minutes=self.interval(c), intervals=INTERVALS)

    def view(self, school=False):
        start = time.monotonic()
        post = request.method == 'POST'
        if post and not same(request.form.get('csrf'), self.csrf()):
            abort(403)
        result = None
        with closing(self.db()) as c, c:
            if post:
                c.execute('BEGIN IMMEDIATE')
            who = self.principal(c, school)
            if not who:
                abort(403)
            self.recent_requests(count=True)
            ready = self.configured() and bool(state_value(c, 'owner_email', {}).get('security')) and bool(who.address)
            if not ready:
                abort(503)
            if post:
                event, result = self.process(c, who, school, time.time())
                if event == 'record released':
                    meter_transfer(c, 'download', result.content_length)
                self.alert(c, event)
            else:
                try:
                    result = self.overview(c, who, time.time())
                except ERRORS:
                    self.alert(c, 'record check failed')
                    result = Response('Service unavailable', status=503)
        if post:
            # The response floor must not stall unrelated writers.
            self.end_write()
            self.wake.set()
            if result is None:
                result = render_template('vault_receipt.html', title='Confidential vault', school=school)
            # A response floor reduces variation. Network and DB latency are not constant.
            time.sleep(max(0, .30 - (time.monotonic()-start)))
        response = make_response(result)
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response

    def sweep(self):
        """One short transaction to expire grants and claim deliveries, no network under locks."""
        if not self.host.live():
            return
        now = time.time()
        jobs = []
        with closing(self.db()) as c, c:
            if not c.execute('SELECT 1 FROM state WHERE name LIKE ? OR name LIKE ? LIMIT 1',
                             (TEMP+'%', ALERT+'%')).fetchone():
                return
            c.execute('BEGIN IMMEDIATE')
            admin = state_value(c, 'owner_email', {}).get('security')
            keys = c.execute('SELECT name FROM state WHERE name LIKE ? OR name LIKE ? ORDER BY name DESC',
                             (TEMP+'%', ALERT+'%')).fetchall()
            for key, in keys:
                try:
                    item = self.load(c, key)
                except ERRORS:
                    if key.startswith(TEMP+'grant:'):
                        self.save(c, key, dict(phase='locked', until=now+3600))
                    else:
                        remove(c, key)
                    self.alert(c, 'invalid temporary state')
                    continue
                alert = key.startswith(ALERT)
                if not alert and (now >= item['until'] or item.get('boot', BOOT) != BOOT):
                    remove(c, key)
                    continue
                if (not admin or not self.configured() or len(jobs) >= 20 or item.get('retry', 0) > now
                        or (not alert and item.get('phase') != 'queued')):
                    continue
                item['retry'] = now + 90
                self.save(c, key, item)
                jobs.append((key, item, admin))
        for key, item, admin in jobs:
            if not self.host.live():
                return
            alert = key.startswith(ALERT)
            if alert:
                stamp = datetime.fromtimestamp(item['at'], timezone.utc).isoformat()
                address, subject = admin, 'Nexovia Hub confidential vault activity'
                body = f"Vault event at {stamp} UTC. {item['event']}. Review any unexpected activity."
                reference = key.split(':')[-1]
            else:
                if time.time() >= item['until']:
                    continue
                with closing(self.db()) as c:
                    if self.load(c,key) != item:
                        continue
                address, code = item['mail']
                subject = 'Nexovia Hub confidential vault confirmation'
                minutes = item.get('minutes', 5 if item['purpose'].startswith('interval-') else 20)
                action = 'hide for review' if item['purpose']=='delete' else item['purpose']
                start = 'dispatch' if item.get('school') else 'your request'
                body = (f"Action: {action}. Code: {code}. Valid for up to {minutes} minutes from "
                        f"{start}. Never share this code. Report any unexpected request.")
                reference = item['nonce']
            try:
                self.send(address, subject, body, idempotency_key='vault-'+reference)
                accepted = time.time()
            except Exception:
                current_app.logger.warning('Vault notification delivery deferred')
                continue
            with closing(self.db()) as c, c:
                c.execute('BEGIN IMMEDIATE')
                if self.load(c, key) != item:
                    continue
                if alert or time.time() >= item['until']:
                    remove(c, key)
                else:
                    if item.get('school'):
                        # The queue has its own deadline. Start the confirmation
                        # window once, atomically with the independent receipt.
                        ingress = TEMP + 'ingress:' + item['nonce']
                        receipt = self.load(c, ingress)
                        if (not receipt or receipt.get('boot') != BOOT
                                or receipt.get('nonce') != item['nonce']
                                or receipt.get('until') != item['until']):
                            remove(c, key)
                            self.alert(c, 'missing school confirmation receipt')
                            continue
                        receipt['until'] = item['until'] = accepted + 300
                        self.save(c, ingress, receipt)
                    item.pop('mail')
                    item['phase'] = 'issued'
                    self.save(c, key, item)
