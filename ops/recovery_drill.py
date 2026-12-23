"""Rehearse a host-bound PostgreSQL restore with synthetic media, vault and later erasures.

Standalone only. No external DSN, real bucket, host key or backup is accepted.
"""
import argparse
from contextlib import closing, contextmanager
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
import psycopg
from psycopg.conninfo import make_conninfo
from werkzeug.security import generate_password_hash

from backup_crypto import pack, unpack
from ops.postgres_import import migrate
from portfolio_hub import erasure_register
from portfolio_hub.postgres_backup import BASELINE, postgres_snapshot
from portfolio_hub.postgres_store import PostgresStore
from portfolio_hub.vault import RECORD, meter_transfer, usage
from portfolio_hub.vault_crypto import Host, configuration, wipe


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def cluster(binary, root):
    password = secrets.token_hex(24)
    secret = root/'password'
    secret.write_text(password+'\n', encoding='ascii')
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    ctl = [binary/'pg_ctl', '-D', 'db', '-w', '-t', '40']
    subprocess.run([binary/'initdb', '-D', 'db', '-E', 'UTF8', '--locale=C', '-U', 'drill',
                    '--auth=scram-sha-256', '--pwfile=password'], cwd=root,
                   stdout=subprocess.DEVNULL, check=True, timeout=60)
    secret.unlink()
    try:
        subprocess.run(ctl+['-l', 'drill.log', '-o', f'-h 127.0.0.1 -p {port}', 'start'],
                       cwd=root, check=True, timeout=50)
        yield make_conninfo(host='127.0.0.1', port=port, user='drill', password=password,
                            dbname='postgres', connect_timeout=5)
    finally:
        if (root/'db'/'postmaster.pid').exists():
            subprocess.run(ctl+['-m', 'fast', 'stop'], cwd=root, check=True, timeout=50)


def exercise(root, dsn):
    record = RECORD+'owner:company:'+secrets.token_hex(16)
    payload = b'Fictional, isolated company document.'
    host = Host(os.environ)
    objects = {}
    hashes = {}
    now = time.time()
    with closing(sqlite3.connect(':memory:')) as db, psycopg.connect(dsn, autocommit=True) as pg:
        db.executescript(BASELINE.read_text(encoding='utf-8'))
        host.pin(db)
        db.execute('INSERT INTO state VALUES (?,?)', (record, host.seal(record, bytearray(payload))))
        db.execute('INSERT INTO state VALUES (?,?)', ('vault-temp:grant:example','temporary'))
        db.execute('INSERT INTO state VALUES (?,?)', ('personal-export:keep','temporary'))
        with ZipFile(root/'media.zip','w') as archive:
            for kid, color in [('keep','green'), ('erase','blue')]:
                name = objects[kid] = secrets.token_hex(20)+'.png'
                buf = BytesIO()
                Image.new('RGB',(16,16),color).save(buf,'PNG')
                raw = buf.getvalue()
                hashes[name] = hashlib.sha256(raw).digest()
                archive.writestr(name,raw)
                db.execute('INSERT INTO access_keys(id,digest,label,display,used,created,hours,portfolios) '
                           'VALUES (?,?,?,?,?,?,?,?)',(kid,secrets.token_hex(32),'Creator','Sample',1,now,1,'[]'))
                db.execute('INSERT INTO access_sessions VALUES (?,?,?)',(secrets.token_hex(32),kid,now+3600))
                db.execute('INSERT INTO account_media VALUES (?,?,?,?,?)',(name,kid,len(raw),now,''))
        db.commit()
        migrate(db,pg,'nexovia',True)
        postgres_snapshot(pg,'nexovia',root/'snapshot.sqlite3')
    password = secrets.token_urlsafe(32)
    with (root/'snapshot.sqlite3').open('rb') as source, (root/'backup').open('xb') as archive:
        pack(source,archive,password,bind_host=True)
    (root/'snapshot.sqlite3').unlink()

    os.environ.update(NEXOVIA_DB_BACKEND='postgres', DATABASE_URL=dsn)
    import app
    require(not app.BUCKET_ENABLED and app.DATA == root/'workspace', 'Isolation check failed')
    with closing(app.store.pool), app.app.app_context():
        with closing(app.db()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            app.erase_creator_account(c,'erase')
            manifest = erasure_register.snapshot(c)
            require('erase' in manifest['records'], 'Account erasure was not recorded')
        (root/'erasures.json').write_text(json.dumps(manifest),encoding='utf-8')

    with (root/'backup').open('rb') as archive, (root/'restore.sqlite3').open('xb') as target:
        unpack(archive,target,password)
    with closing(sqlite3.connect(root/'restore.sqlite3')) as db, psycopg.connect(dsn,autocommit=True) as pg:
        migrate(db,pg,'nexovia_recovered',True)
    with ZipFile(root/'media.zip') as archive:
        for name, digest in hashes.items():
            raw = archive.read(name)
            require(app.valid_media_name(name) and hashlib.sha256(raw).digest()==digest,'Media mismatch')
            (app.MEDIA/name).write_bytes(raw)
    restored = PostgresStore(dsn,'nexovia_recovered')
    with closing(restored.pool), patch.multiple(app, store=restored, db=restored.connect,
            get=restored.read_state, put=restored.write_state), app.app.app_context():
        with closing(app.db()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            host.pin(c)
            require(not c.execute('SELECT 1 FROM access_sessions').fetchone(),'Restored a login session')
            require(not c.execute("SELECT 1 FROM state WHERE name LIKE 'vault-temp:%' "
                                  "OR name LIKE 'personal-export:%'").fetchone(),'Restored a temporary grant')
            app.apply_account_erasures(c,erasure_register.load(root/'erasures.json'))
        app.maintenance_pass_unlocked()
        with closing(app.db()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            require(c.execute('SELECT id FROM access_keys').fetchall()==[('keep',)],'Incorrect restored users')
            require(c.execute('SELECT name FROM account_media').fetchall()==[(objects['keep'],)],'Wrong media')
            require(not (app.MEDIA/objects['erase']).exists(),'Erased file still present')
            name = objects['keep']
            require(hashlib.sha256((app.MEDIA/name).read_bytes()).digest()==hashes[name],'Lost retained media')
            opened = host.open(record,c.execute('SELECT value FROM state WHERE name=?',(record,)).fetchone()[0])
            try:
                require(opened==payload,'Vault content mismatch')
                meter_transfer(c,'download',len(opened))
                stats = usage(c)
                require(stats['records']==1 and stats['month']['download_bytes']==len(payload),'Meter mismatch')
            finally:
                wipe(opened)
    print('PASS: PostgreSQL snapshot and restore, local media integrity, vault access, '
          'erasure replay, session and temporary grant exclusion.')


def run(binary):
    require('app' not in sys.modules, 'Run as a standalone process')
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        env = {k:v for k,v in os.environ.items() if k.upper() in
               {'PATH','SYSTEMROOT','WINDIR','COMSPEC','SYSTEMDRIVE','LANG','LC_ALL'}}
        env.update(configuration(), LOCAL_DEV='1', SECRET_KEY=secrets.token_hex(32),
                   OWNER_PASSWORD_HASH=generate_password_hash(secrets.token_hex(32)),
                   DATA_DIR=str(root/'workspace'), TMP=str(root), TEMP=str(root), TMPDIR=str(root))
        with patch.dict(os.environ,env,clear=True), cluster(binary,root) as dsn:
            exercise(root,dsn)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin', type=Path, required=True, help='Directory containing PostgreSQL 18 tools')
    run(parser.parse_args().bin.resolve(strict=True))
