"""Verify and recover an authenticated archive to a new offline database file."""
import argparse
import getpass
import os
import secrets
from contextlib import closing
import shutil
import tempfile
from pathlib import Path

from backup_crypto import unpack
from portfolio_hub.backup import TRANSIENT_STATE_PATTERNS, check_sqlite_file
from portfolio_hub.erasure_register import load


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--erasure-register',type=Path,required=True,
                        help='Latest register from live production, stored separately from this backup.')
    parser.add_argument('--extract-native-for-staging',action='store_true',
                        help='Extract a raw PostgreSQL dump for isolated staging only. No personal data is removed from this dump.')
    args=parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists; choose a new file.')
    try:
        records=load(args.erasure_register)
        password=getpass.getpass('Backup passphrase: ')
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'portfolio.sqlite3'
            with args.backup.open('rb') as source,path.open('wb') as target:
                kind,_=unpack(source,target,password)
            if kind=='postgres' and args.extract_native_for_staging:
                if args.output.suffix!='.dump':
                    raise ValueError('Use a .dump output file for offline PostgreSQL staging.')
                with path.open('rb') as source,args.output.open('xb') as target:
                    shutil.copyfileobj(source,target)
                print('Raw PostgreSQL dump extracted for isolated staging only. Erasures have not been replayed.')
                return
            if kind!='sqlite' or args.extract_native_for_staging:
                raise ValueError('Native PostgreSQL dumps require --extract-native-for-staging and isolated PostgreSQL staging.')
            check_sqlite_file(path,full=True)
            os.environ.update(DATA_DIR=work,NEXOVIA_DB_BACKEND='sqlite',LOCAL_DEV='1',
                              SECRET_KEY=secrets.token_urlsafe(48),OWNER_PASSWORD_HASH='offline-recovery')
            from app import apply_account_erasures, db
            with closing(db()) as connection:
                with connection:
                    connection.execute('BEGIN IMMEDIATE')
                    apply_account_erasures(connection,records)
                    connection.executemany('DELETE FROM state WHERE name LIKE ?',
                                           ((pattern,) for pattern in TRANSIENT_STATE_PATTERNS))
                connection.execute('VACUUM')
                connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            check_sqlite_file(path,full=True)
            with path.open('rb') as source,args.output.open('xb') as target:
                shutil.copyfileobj(source,target)
        print(f'{kind} database archive recovered to {args.output} after erasure replay. Keep it in staging until media and restore checks are complete.')
    except Exception as error:
        raise SystemExit('Recovery failed: '+(str(error) or 'Incorrect passphrase or damaged backup.')) from None


if __name__=='__main__':
    main()
