"""Verify the database/media pair of an offline recovery or migration rehearsal."""
import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def inventory(database, media):
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)) as connection:
        connection.execute('PRAGMA trusted_schema=OFF')
        if connection.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
            raise ValueError('Database integrity check failed')
        tables=[r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if 'state' not in tables:
            raise ValueError('Missing Nexovia state')
        schema={name:sql for name,sql in connection.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")}
        counts={t:connection.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in tables}
        expected=dict(connection.execute('SELECT name,size FROM account_media')) if 'account_media' in counts else {}
    objects={}
    missing=[]
    for name in sorted(set(expected)|{p.name for p in media.iterdir() if re.fullmatch(r'[a-f0-9]{40}\.[a-z0-9]+',p.name)}):
        if not re.fullmatch(r'[a-f0-9]{40}\.[a-z0-9]+',name):
            raise ValueError('Invalid media name in database')
        file=media/name
        if file.is_symlink() or not file.is_file():
            missing.append(name)
            continue
        size=file.stat().st_size
        with file.open('rb') as stream:
            objects[name]={'bytes':size,'sha256':hashlib.file_digest(stream,'sha256').hexdigest()}
        if name in expected and size!=expected[name]:
            missing.append(name)
    return dict(rows=counts,schema=schema,objects=objects,missing_or_wrong_size=missing)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database',type=Path)
    parser.add_argument('media_copy',type=Path)
    parser.add_argument('manifest',type=Path)
    args=parser.parse_args()
    result=inventory(args.database,args.media_copy)
    with args.manifest.open('x',encoding='utf-8') as output:
        json.dump(result,output,indent=2)
    if result['missing_or_wrong_size']:
        raise SystemExit('Media verification failed. See the manifest.')
