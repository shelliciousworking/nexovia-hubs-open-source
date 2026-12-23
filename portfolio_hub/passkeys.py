"""User-verified WebAuthn credentials. The owner can keep three independent registrations."""
import hashlib
import json
import secrets
import time

from flask import abort, jsonify, request
from fido2.server import Fido2Server, reject_cross_origin
from fido2.utils import websafe_encode, websafe_decode
from fido2.webauthn import (AttestedCredentialData, PublicKeyCredentialRpEntity,
                            PublicKeyCredentialUserEntity, UserVerificationRequirement, ResidentKeyRequirement,
                            PublicKeyCredentialDescriptor, PublicKeyCredentialType,
                            AuthenticationResponse)
from portfolio_hub.web.origin import public_host

UV = UserVerificationRequirement.REQUIRED


def server():
    host=public_host()
    expected_origin='https://'+host
    return Fido2Server(PublicKeyCredentialRpEntity(id=host, name='Nexovia Hub'),
                        verify_origin=lambda origin: origin == expected_origin,
                        verify_top_origin=reject_cross_origin, timeout=90000)


def key(scope):
    return 'passkey:'+scope


def school(user):
    return 'school:'+str(user['school'])+':'+user['id']


def read(c, name):
    row = c.execute('SELECT value FROM state WHERE name=?', (name,)).fetchone()
    return json.loads(row[0]) if row else {}


def save(c, name, data):
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)', (name, json.dumps(data)))


def bound(version):
    return hashlib.sha256(version.encode()).hexdigest()


def challenge(session_id):
    return 'webauthn:'+bound(session_id)


def forget(c, scope):
    c.execute('DELETE FROM state WHERE name=?', (key(scope),))


def introduced(c, kid):
    return bool(c.execute("SELECT 1 FROM state WHERE name=? AND value='1'",
                          ('security-intro:'+kid,)).fetchone())


OWNER = 'user:owner'
OWNER_SLOTS = {'laptop': 'Laptop 1', 'second': 'Laptop 2', 'phone': 'Phone'}


def owner_keys(current, version):
    if current.get('binding') != bound(version):
        return {}
    if 'credential' in current:  # Existing registration, migrated on the first change.
        return {'laptop': {k: current[k] for k in ('credential', 'counter')}}
    return current.get('keys', {})


def owner_options(c, version):
    keys = owner_keys(read(c,key(OWNER)), version)
    return [(slot, label, bound(keys[slot]['credential']) if slot in keys else '')
            for slot,label in OWNER_SLOTS.items()]


def remove_owner_key(c, version, selected):
    current = read(c,key(OWNER))
    keys = owner_keys(current,version)
    for slot, item in list(keys.items()):
        if bound(item['credential']) == selected:
            del keys[slot]
            if keys:
                save(c,key(OWNER),dict(handle=current['handle'],binding=bound(version),keys=keys))
            else:
                forget(c,OWNER)
            return True
    return False


def available(c, scope, version):
    return read(c,key(scope)).get('binding') == bound(version)


def begin(c, scope, version, sid, register):
    service = server()
    current = read(c,key(scope))
    slot = None
    existing = []
    if scope == OWNER:
        keys = owner_keys(current,version)
        existing = [AttestedCredentialData(websafe_decode(item['credential'])) for item in keys.values()]
        if register:
            slot = request.form.get('slot')
            if slot not in OWNER_SLOTS or slot in keys or len(keys) >= len(OWNER_SLOTS):
                abort(409)
    handle = current.get('handle') or websafe_encode(secrets.token_bytes(32))
    if register:
        options, state = service.register_begin(PublicKeyCredentialUserEntity(
            id=websafe_decode(handle), name='Nexovia Hub · '+handle[:8], display_name='Nexovia Hub · '+handle[:8]),
            credentials=existing or None, resident_key_requirement=ResidentKeyRequirement.REQUIRED, user_verification=UV)
    elif scope.startswith('school:'):
        allowed = (AttestedCredentialData(websafe_decode(current['credential']))
                   if current.get('binding')==bound(version)
                   else PublicKeyCredentialDescriptor(type=PublicKeyCredentialType.PUBLIC_KEY,id=secrets.token_bytes(32)))
        options, state = service.authenticate_begin([allowed],user_verification=UV)
    else:
        if current.get('binding') != bound(version):
            abort(403)
        options, state = service.authenticate_begin(
            existing or [AttestedCredentialData(websafe_decode(current['credential']))], user_verification=UV)
    save(c, challenge(sid), dict(scope=scope, binding=bound(version), register=register,
                                 slot=slot, handle=handle, state=state, expires=time.time()+120))
    response = jsonify(dict(options))
    response.cache_control.no_store = True
    return response


def begin_primary(c, username, sid):
    # Discoverable credentials keep the challenge independent of account existence.
    options, state = server().authenticate_begin(None, user_verification=UV)
    save(c, challenge(sid), dict(username=bound(username), state=state, expires=time.time()+120))
    response = jsonify(dict(options))
    response.cache_control.no_store = True
    return response


def complete(c, scope, version, sid, register, *, username=None):
    # Caller holds the DB write transaction through account checks and session issuance.
    name = challenge(sid)
    pending = read(c,name)
    c.execute('DELETE FROM state WHERE name=?',(name,))
    if pending.get('expires',0) <= time.time():
        return False
    if username is not None:
        if register or pending.get('username') != bound(username):
            return False
    elif (pending.get('scope') != scope or pending.get('binding') != bound(version)
          or pending.get('register') is not register):
        return False
    try:
        raw = request.form.get('credential','')
        if not raw or len(raw)>12000:
            return False
        response = json.loads(raw)
        service = server()
        if register:
            auth = service.register_complete(pending['state'], response)
            credential = auth.credential_data
            if not credential or websafe_encode(credential.credential_id) != response['rawId']:
                return False
            item = dict(credential=websafe_encode(credential),counter=auth.counter)
            if scope == OWNER:
                current = read(c,key(scope))
                keys = owner_keys(current,version)
                slot = pending.get('slot')
                if (slot not in OWNER_SLOTS or slot in keys or len(keys) >= len(OWNER_SLOTS)
                        or (keys and current['handle'] != pending['handle'])):
                    return False
                if any(AttestedCredentialData(websafe_decode(k['credential'])).credential_id
                       == credential.credential_id for k in keys.values()):
                    return False
                keys[slot] = item
                item = dict(keys=keys)
            save(c,key(scope),dict(handle=pending['handle'],binding=bound(version),**item))
        else:
            current = read(c,key(scope))
            if current.get('binding') != bound(version):
                return False
            answer = AuthenticationResponse.from_dict(response)
            handle = answer.response.user_handle
            if handle is None and username is not None:
                return False
            if handle is not None and handle != websafe_decode(current['handle']):
                return False
            entries = owner_keys(current, version) if scope == OWNER else {'single': current}
            item = next((entry for entry in entries.values()
                         if AttestedCredentialData(websafe_decode(entry['credential'])).credential_id == answer.raw_id), None)
            if item is None:
                return False
            service.authenticate_complete(pending['state'],
                [AttestedCredentialData(websafe_decode(item['credential']))], answer)
            count = answer.response.authenticator_data.counter
            if item['counter'] and count <= item['counter']:
                return False
            item['counter'] = count
            if scope == OWNER:
                current = dict(handle=current['handle'],binding=bound(version),keys=entries)
            save(c,key(scope),current)
        return True
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError, OverflowError):
        return False
