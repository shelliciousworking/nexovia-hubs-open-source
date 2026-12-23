"""Encrypt a trusted, sanitized PostgreSQL custom-format dump for offline recovery."""
import argparse
import getpass
import shutil
from pathlib import Path
from tempfile import TemporaryFile

from backup_crypto import pack


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump',type=Path)
    parser.add_argument('archive',type=Path)
    args=parser.parse_args()
    if args.archive.exists():
        parser.error('Archive already exists; choose a new path.')
    password=getpass.getpass('Backup passphrase: ')
    if password!=getpass.getpass('Confirm backup passphrase: '):
        parser.error('Passphrases do not match.')
    try:
        with args.dump.open('rb') as source,TemporaryFile() as sealed:
            pack(source,sealed,password,kind='postgres',bind_host=True)
            sealed.seek(0)
            with args.archive.open('xb') as destination:
                shutil.copyfileobj(sealed,destination)
    except (OSError,ValueError) as error:
        raise SystemExit(str(error)) from None


if __name__=='__main__':
    main()
