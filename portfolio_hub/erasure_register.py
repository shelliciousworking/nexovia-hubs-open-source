"""Minimal erasure register for replay against older offline backups."""
import json
import re
import time

PREFIX = 'erasure_record:'


def record(connection, account, kind):
    if kind not in ('creator', 'reader') or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', account) or account == 'owner':
        raise ValueError('Invalid account erasure record.')
    connection.execute('INSERT OR IGNORE INTO state VALUES (?,?)',
                       (PREFIX+account, json.dumps([kind,time.time()])))


def snapshot(connection):
    records = {key.removeprefix(PREFIX): json.loads(value)
               for key,value in connection.execute('SELECT name,value FROM state WHERE name LIKE ?', (PREFIX+'%',))}
    # Include creator closures recorded before this register was introduced.
    for account,at in connection.execute("""SELECT kid,MAX(at) FROM access_audit
        WHERE event='planned deletion completed' AND NOT EXISTS
        (SELECT 1 FROM access_keys WHERE id=access_audit.kid) GROUP BY kid"""):
        if account != 'owner' and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',account):
            records.setdefault(account,['creator',at])
    for event,at in connection.execute("""SELECT event,MAX(at) FROM access_audit
        WHERE kid='owner' AND event LIKE 'browsing account delete reader_%' GROUP BY event"""):
        account=event.removeprefix('browsing account delete ')
        if re.fullmatch(r'reader_[A-Za-z0-9_-]{1,93}',account):
            records.setdefault(account,['reader',at])
    return {'version':1,'exported_at':time.time(),'records':records}


def load(path):
    if path.stat().st_size>8_000_000:
        raise ValueError('Erasure register is too large.')
    data=json.loads(path.read_text(encoding='utf-8'))
    if type(data) is not dict or data.get('version')!=1 or type(data.get('records')) is not dict:
        raise ValueError('A current Nexovia Hub erasure register is required.')
    for account,entry in data['records'].items():
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',account) or account=='owner' or type(entry) is not list or len(entry)!=2 or entry[0] not in ('creator','reader') or type(entry[1]) not in (int,float) or not 0<entry[1]<=time.time()+300:
            raise ValueError('Invalid entry in erasure register.')
    return data['records']
