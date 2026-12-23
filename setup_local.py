"""Loopback-only development instance, isolated from the original database."""
import getpass
import json
import os
from pathlib import Path
import re
import secrets
from werkzeug.security import generate_password_hash
from portfolio_hub.vault_crypto import KEYS, configuration


def configure(root):
    directory = root / 'data' / 'local-dev'
    directory.mkdir(parents=True, exist_ok=True)
    config = root / '.env.local.json'
    if not config.exists():
        if (directory / 'portfolio.sqlite3').exists():
            raise SystemExit('Restore .env.local.json before opening the existing local database.')
        password = getpass.getpass('Choose a local owner password (12+ characters): ')
        if len(password) < 12 or password != getpass.getpass('Confirm password: '):
            raise SystemExit('Password too short or passwords differ. Run setup again.')
        settings = dict(OWNER_PASSWORD_HASH=generate_password_hash(password),
                        SECRET_KEY=secrets.token_hex(32),
                        OWNER_PORTAL_PATH=secrets.token_urlsafe(48), **configuration())
        with config.open('x', encoding='utf8') as stream:
            json.dump(settings, stream)
    settings = json.loads(config.read_text(encoding='utf8'))
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', settings['OWNER_PORTAL_PATH']):
        raise SystemExit('Invalid local portal path.')
    for key in ('OWNER_PASSWORD_HASH', 'SECRET_KEY', 'OWNER_PORTAL_PATH', *KEYS):
        if not settings[key]:
            raise SystemExit('Missing local setting: ' + key)
        os.environ[key] = settings[key]
    os.environ.update(DATA_DIR=str(directory), LOCAL_DEV='1', OWNER_LOGIN_FALLBACK='0',
                      OWNER_EMERGENCY_PORTAL_PATH=settings['OWNER_PORTAL_PATH'])
    return 'http://127.0.0.1:8000/owner-portal/' + settings['OWNER_PORTAL_PATH']


if __name__ == '__main__':
    url = configure(Path(__file__).resolve().parent)
    from app import app
    print('Private local owner URL (do not share):', url)
    app.run(host='127.0.0.1', port=8000, debug=False, use_reloader=False)
