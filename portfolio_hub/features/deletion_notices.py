"""Commit account removal and its verified-recipient notice together."""
import secrets
import time
from contextlib import closing

from flask import abort, g, has_request_context
from ..web.origin import public_origin


MANUAL_REASONS = {
    'administrative': 'An administrator closed your account.',
    'requested': 'Your account was closed following an account-closure request.',
    'scam': 'Moderation closed your account for confirmed scam or harmful activity.',
    'conduct': 'Moderation closed your account for a confirmed violation of our content or conduct rules.',
    'privacy': 'Moderation closed your account for a confirmed violation of our privacy or credential-sharing rules.',
}
REASONS = {
    **MANUAL_REASONS,
    'sales': 'Moderation closed your account for confirmed scam or harmful activity.',
    'appeal': 'Your account was closed after moderation rejected the appeal of a policy ban.',
    'inactive': 'Your account was closed after three years of inactivity and two reminders.',
    'recovery': 'Your account was closed when its security recovery period expired.',
}
RETENTION = 7 * 86400


def manual_reason(value):
    if not isinstance(value,str) or value not in MANUAL_REASONS:
        abort(400,'Choose a listed reason for the account deletion.')
    return value


def tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS deletion_email_queue (
        id TEXT PRIMARY KEY, account TEXT UNIQUE, address TEXT NOT NULL, reason TEXT NOT NULL,
        created REAL NOT NULL, due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        claim TEXT NOT NULL DEFAULT '')""")
    c.execute('CREATE INDEX IF NOT EXISTS deletion_email_due ON deletion_email_queue(due)')


def enqueue(c,account,address,reason,log):
    if reason not in REASONS:raise ValueError('Unknown deletion reason')
    if not address:
        log(c,account,'account deletion email unavailable: no verified address')
        return
    tables(c)
    now=time.time()
    event=secrets.token_hex(16)
    if c.execute('INSERT OR IGNORE INTO deletion_email_queue(id,account,address,reason,created,due) VALUES (?,?,?,?,?,?)',
                 (event,account,address,reason,now,now)).rowcount:
        log(c,account,'account deletion email queued; reference '+event)
        if has_request_context():g.deletion_email_queued=True


def enqueue_creator(c,account,reason,log):
    if not c.execute("SELECT 1 FROM sqlite_schema WHERE name='account_email' AND type='table'").fetchone():
        return enqueue(c,account,None,reason,log)
    row=c.execute('SELECT address FROM account_email WHERE kid=?',(account,)).fetchone()
    enqueue(c,account,row[0] if row else None,reason,log)
    c.execute('DELETE FROM account_email WHERE kid=?',(account,))


def deliver_due(db,send,log,now=None):
    now=time.time() if now is None else now
    for _ in range(20):
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            tables(c)
            for account, in c.execute('DELETE FROM deletion_email_queue WHERE created<=? RETURNING account',(now-RETENTION,)):
                log(c,account,'account deletion email delivery expired')
            row=c.execute('SELECT id,account,address,reason,attempts FROM deletion_email_queue WHERE due<=? ORDER BY due LIMIT 1',(now,)).fetchone()
            if not row:return
            event,account,address,reason,attempts=row
            claim=secrets.token_hex(12)
            c.execute('UPDATE deletion_email_queue SET due=?,claim=?,attempts=attempts+1 WHERE id=?',(now+300,claim,event))
        message=(f'Your Nexovia Hub account has been deleted and can no longer sign in. {REASONS[reason]}\n\n'
                 'You can read our rules at '+public_origin()+'/content-terms. '
                 'If this was unexpected or you think the decision was wrong, contact support at '
                 +public_origin()+'/?support=account. Include the reference below. '
                 'Never send passwords, recovery codes or payment information.\n\nReference: '+event)
        if reason=='requested':
            message=('Your Nexovia Hub account has been deleted and can no longer sign in. '
                     'We’re sorry to see you go. We’re always working to improve Nexovia Hub. '
                     'If you have questions about your data or this was unexpected, contact us at '
                     +public_origin()+'/privacy-request. Never share passwords or verification codes.\n\nReference: '+event)
        try:
            send(address,'Your Nexovia Hub account was deleted',message,idempotency_key='deletion-'+event)
        except Exception:
            with closing(db()) as c,c:
                c.execute('UPDATE deletion_email_queue SET due=?,claim=? WHERE id=? AND claim=?',
                          (now+min(300*2**min(attempts,8),21600),'',event,claim))
                if attempts==0:log(c,account,'account deletion email delivery delayed')
        else:
            with closing(db()) as c,c:
                if c.execute('DELETE FROM deletion_email_queue WHERE id=? AND claim=?',(event,claim)).rowcount:
                    log(c,account,'account deletion email accepted; reference '+event)
