"""Database backup snapshots and safe offline inspection."""
from contextlib import closing
import sqlite3

SESSION_TABLES=(
    'deletion_email_queue','creator_deletion_requests','creator_application_verification','external_sales_evidence','report_submit_limits','access_sessions','session_activity','mfa_pending','mfa_attempts','youtube_connections',
    'owner_devices','owner_holds','login_devices','reader_sessions','reader_invites',
    'reader_rates','reader_activity','school_sessions','school_codes','school_remembered_browsers','browser_signin_hints','donation_references',
)
TRANSIENT_STATE_PATTERNS=('webauthn:%','passkey:%','account_deletion_code:%','dormant-creator:%','vault-temp:%','vault-alert:%','personal-export:%','export-rate:%')
TRANSIENT_STATE=(
    'entry_mail_window','email_address_reveal_grants','team_project_edit_leases','owner_session','login_attempts','owner_email_pending','owner_email_test_pending','owner_security_overview_challenge',
)


def sqlite_checks(connection,full=False):
    mode='integrity_check' if full else 'quick_check'
    if connection.execute(f'PRAGMA {mode}').fetchall()!=[('ok',)]:
        raise ValueError('SQLite integrity check failed.')
    if not connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='state'").fetchone():
        raise ValueError('Missing Nexovia Hub platform state.')


def sqlite_snapshot(connect,path):
    with closing(connect()) as source,closing(sqlite3.connect(path)) as target:
        source.backup(target)
        with target:
            tables={row[0] for row in target.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            for table in SESSION_TABLES:
                if table in tables:
                    target.execute('DELETE FROM '+table)
            target.executemany('DELETE FROM state WHERE name=?',((key,) for key in TRANSIENT_STATE))
            target.executemany('DELETE FROM state WHERE name LIKE ?',((pattern,) for pattern in TRANSIENT_STATE_PATTERNS))
        target.execute('VACUUM')
        sqlite_checks(target)


def check_sqlite_file(path,full=False):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as connection:
        connection.execute('PRAGMA trusted_schema=OFF')
        sqlite_checks(connection,full=full)
