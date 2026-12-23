"""Bounded migration of private birthdays to a separately provisioned key."""
import base64
import hashlib
import hmac
import json
import os
import time
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from flask import current_app

CONFIG = 'birthday_rotation_hours'
PROGRESS = 'birthday_rotation_progress'
BATCH_SIZE = 25


def separate_keys():
    return tuple(value.strip() for value in os.environ.get('NEXOVIA_BIRTHDAY_KEYS','').split(',') if value.strip())


@lru_cache(maxsize=4)
def build_keyring(secret, keys):
    previous=base64.urlsafe_b64encode(hmac.digest(secret.encode(),b'nexovia:private-birthdays:v1','sha256'))
    return tuple(Fernet(key) for key in (*keys,previous))


def keyset_id(keys):
    return hashlib.sha256(','.join(keys).encode()).hexdigest()


def birthday_cipher(c=None,now=None):
    keys=separate_keys()
    ring=build_keyring(current_app.secret_key,keys)
    if keys and c is not None:
        progress=read_value(c,PROGRESS,{})
        until=progress.get('retire_after')
        if (progress.get('key')==keyset_id(keys) and until is not None
                and (time.time() if now is None else now)>=until):
            return MultiFernet(ring[:1])
    return MultiFernet(ring)


def read_value(c,name,default):
    row=c.execute('SELECT value FROM state WHERE name=?',(name,)).fetchone()
    return json.loads(row[0]) if row else default


def status(c):
    try:
        keys=separate_keys()
        if keys:
            build_keyring(current_app.secret_key,keys)
        configured=bool(keys)
        invalid=False
    except (TypeError, ValueError):
        configured=False
        invalid=True
    return {'configured':configured,'invalid':invalid,'hours':read_value(c,CONFIG,0),
            'progress':read_value(c,PROGRESS,{})}


def rotate_batch(c,now=None):
    keys=separate_keys()
    if not keys:
        return
    hours=read_value(c,CONFIG,0)
    if not hours:
        return
    try:
        keys_ready=build_keyring(current_app.secret_key,keys)
    except (ValueError,TypeError):
        return
    now=time.time() if now is None else now
    key_id=keyset_id(keys)
    prior=read_value(c,PROGRESS,{})
    progress=prior if prior.get('key')==key_id else {'key':key_id,'cursor':'','rotated':0,'unreadable':0}
    if progress.get('complete') or now-progress.get('checked_at',0)<hours*3600:
        return
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='private_birthdays'").fetchone():
        return
    rows=c.execute('SELECT kid,encrypted FROM private_birthdays WHERE kid>? ORDER BY kid LIMIT ?',
                   (progress['cursor'],BATCH_SIZE+1)).fetchall()
    primary=keys_ready[0]
    ring=MultiFernet(keys_ready)
    for kid,encrypted in rows[:BATCH_SIZE]:
        try:
            primary.decrypt(encrypted)
        except InvalidToken:
            try:
                replacement=ring.rotate(encrypted)
            except InvalidToken:
                progress['unreadable']+=1
            else:
                c.execute('UPDATE private_birthdays SET encrypted=? WHERE kid=? AND encrypted=?',(replacement,kid,encrypted))
                progress['rotated']+=1
        progress['cursor']=kid
    progress.update(checked_at=now,complete=len(rows)<=BATCH_SIZE)
    if progress['complete'] and not progress['unreadable']:
        progress['retire_after']=now+300
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(PROGRESS,json.dumps(progress)))
