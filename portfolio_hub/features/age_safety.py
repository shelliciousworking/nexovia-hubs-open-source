"""Age review, guardian permissions and reviewed sensitive text posts."""

from contextlib import closing
from datetime import date
from .birthday_rotation import birthday_cipher
import secrets
import time

from flask import abort, redirect, render_template, request, session



def under_eighteen(born,today):
    return today.year-born.year-((today.month,today.day)<(born.month,born.day))<18

def safety_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS age_declarations (kid TEXT PRIMARY KEY, category TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS adult_key_labels(kid TEXT PRIMARY KEY)')
    c.execute('CREATE TABLE IF NOT EXISTS private_birthdays(kid TEXT PRIMARY KEY, encrypted BLOB NOT NULL)')
    c.execute("""CREATE TABLE IF NOT EXISTS age_profiles (
        kid TEXT PRIMARY KEY, minor INTEGER NOT NULL DEFAULT 0, review TEXT NOT NULL DEFAULT '',
        adult INTEGER NOT NULL DEFAULT 0, guardian TEXT, guardian_requested INTEGER NOT NULL DEFAULT 0,
        restrict_contact INTEGER NOT NULL DEFAULT 0, restrict_publish INTEGER NOT NULL DEFAULT 0
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS age_profiles_guardian ON age_profiles(guardian)')
    c.execute("""CREATE TABLE IF NOT EXISTS sensitive_posts (
        id INTEGER PRIMARY KEY, author TEXT NOT NULL, topic TEXT NOT NULL, body TEXT NOT NULL,
        state TEXT NOT NULL, created REAL NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sensitive_posts_state ON sensitive_posts(state,id)')
    c.execute('CREATE TABLE IF NOT EXISTS sensitive_post_reports (post INTEGER, reporter TEXT, PRIMARY KEY(post,reporter))')


def delete_age_data(c, kid):
    safety_tables(c)
    c.execute('UPDATE age_profiles SET guardian=NULL WHERE guardian=?', (kid,))
    c.execute('CREATE TABLE IF NOT EXISTS adult_friend_consent (a TEXT,b TEXT,minor TEXT,PRIMARY KEY(a,b))')
    c.execute('DELETE FROM adult_friend_consent WHERE a=? OR b=?',(kid,kid))
    c.execute('DELETE FROM adult_key_labels WHERE kid=?',(kid,))
    c.execute('DELETE FROM age_declarations WHERE kid=?',(kid,))
    c.execute('DELETE FROM private_birthdays WHERE kid=?',(kid,))
    c.execute('DELETE FROM age_profiles WHERE kid=?', (kid,))
    c.execute('DELETE FROM sensitive_post_reports WHERE reporter=? OR post IN (SELECT id FROM sensitive_posts WHERE author=?)',
              (kid, kid))
    c.execute('DELETE FROM sensitive_posts WHERE author=?', (kid,))


def mixed_age_minor(c, first, second):
    safety_tables(c)
    ages = {kid: contact_age(c, kid) for kid in (first, second)}
    for minor, adult in ((first, second), (second, first)):
        if ages[minor] == 'Under 18' and (adult == 'owner' or ages[adult] in ('Verified adult', 'Self-declared adult', 'Adult label')):
            return minor
    return None

def private_birthday(c, kid):
    row = c.execute('SELECT encrypted FROM private_birthdays WHERE kid=?', (kid,)).fetchone()
    return date.fromisoformat(birthday_cipher(c).decrypt(row[0]).decode()) if row else None


def contact_age(c, kid):
    status = managed_age_status(c, kid)
    entry = c.execute('SELECT category FROM age_declarations WHERE kid=?', (kid,)).fetchone()
    if status == 'minor' and entry == ('birthday-minor',):
        born = private_birthday(c, kid)
        if born and not under_eighteen(born, date.today()):
            c.execute("UPDATE age_profiles SET minor=0,guardian=NULL,guardian_requested=0,restrict_contact=0,restrict_publish=0 WHERE kid=?", (kid,))
            c.execute("UPDATE age_declarations SET category='adult' WHERE kid=?", (kid,))
            return 'Self-declared adult'
    if status == 'unverified' and entry == ('adult',):
        return 'Self-declared adult'
    return {'adult':'Verified adult', 'minor':'Under 18', 'adult-label':'Adult label', 'unverified':'Age undeclared'}[status]


def first_birthday_prompt(c, kid):
    safety_tables(c)
    if c.execute('SELECT 1 FROM private_birthdays WHERE kid=?',(kid,)).fetchone():
        return False
    return bool(c.execute("INSERT OR IGNORE INTO age_declarations VALUES (?,'prompted')",(kid,)).rowcount)


def private_chat_age_allowed(c, first, second):
    ages = {contact_age(c,kid) if kid!='owner' else 'Adult label' for kid in (first,second)}
    return 'Under 18' not in ages or ages == {'Under 18'}


def parse_declaration(value, choice):
    try:
        born = date.fromisoformat(value)
    except ValueError:
        abort(400, 'Enter a valid date of birth.')
    today = date.today()
    if born > today or born.year < 1900 or choice not in ('birthday','minor','adult','review'):
        abort(400, 'Check your birthday and age selection.')
    minor = under_eighteen(born, today)
    if (choice == 'minor' and not minor) or (choice == 'adult' and minor):
        abort(400, 'Choose the age group that matches your birthday.')
    return born, minor


def save_age_declaration(c, kid, value, choice='birthday'):
    born,minor = parse_declaration(value,choice)
    today=date.today()
    safety_tables(c)
    status = managed_age_status(c, kid)
    old = private_birthday(c, kid)
    if status == 'minor' and ((old and born < old) or not minor and (not old or under_eighteen(old,today))):
        abort(409, 'Ask support to review a correction that would bring your 18th birthday forward.')
    if old and not under_eighteen(old,today):
        contact_age(c,kid)
        status = managed_age_status(c,kid)
    previous = c.execute('SELECT category FROM age_declarations WHERE kid=?',(kid,)).fetchone()
    c.execute('INSERT OR REPLACE INTO private_birthdays VALUES (?,?)',(kid,birthday_cipher().encrypt(value.encode())))
    if minor:
        c.execute('DELETE FROM adult_key_labels WHERE kid=?',(kid,))
        c.execute("INSERT INTO age_profiles(kid,minor) VALUES (?,1) ON CONFLICT(kid) DO UPDATE SET minor=1,adult=0", (kid,))
    # An explicitly imposed protection can only be lifted by moderation.
    category = 'birthday-minor' if minor else 'adult'
    if status == 'minor' and previous != ('birthday-minor',):
        category = 'protected'
    c.execute('INSERT OR REPLACE INTO age_declarations VALUES (?,?)',(kid,category))
    if choice == 'review' and status != 'adult':
        c.execute("INSERT INTO age_profiles(kid,review) VALUES (?,'personal') ON CONFLICT(kid) DO UPDATE SET review='personal'",(kid,))


def managed_age_status(c,kid):
    safety_tables(c)
    row=c.execute('SELECT minor,adult FROM age_profiles WHERE kid=?',(kid,)).fetchone()
    if row and row[0]:return 'minor'
    if row and row[1]:return 'adult'
    if c.execute('SELECT 1 FROM adult_key_labels WHERE kid=?',(kid,)).fetchone():return 'adult-label'
    return 'unverified'


def set_managed_age(c,kid,status,confirmed):
    before=managed_age_status(c,kid)
    if status not in ('minor','adult','adult-label','unverified'):abort(400)
    if status==before:
        if status=='minor':c.execute('DELETE FROM age_declarations WHERE kid=?',(kid,))
        return False
    if before=='minor' and status!='adult':
        abort(409,'Removing minor protections requires independent adult verification.')
    if status in ('adult','adult-label'):
        if confirmed is not True:abort(400,'Confirm you verified the personâ€™s age outside Nexovia Hub.')
        birth=c.execute('SELECT encrypted FROM private_birthdays WHERE kid=?',(kid,)).fetchone()
        if birth and under_eighteen(date.fromisoformat(birthday_cipher(c).decrypt(birth[0]).decode()),date.today()):
            abort(409,'Resolve the conflicting birth date in Age & guardian settings before marking this person as an adult.')
    c.execute('DELETE FROM adult_key_labels WHERE kid=?',(kid,))
    c.execute('DELETE FROM age_declarations WHERE kid=?',(kid,))
    if status=='adult-label':c.execute('INSERT INTO adult_key_labels VALUES (?)',(kid,))
    c.execute('''INSERT INTO age_profiles(kid,minor,adult) VALUES (?,?,?)
      ON CONFLICT(kid) DO UPDATE SET minor=excluded.minor,adult=excluded.adult,review='' ''',
      (kid,int(status=='minor'),int(status=='adult')))
    if status=='adult':
        c.execute('''UPDATE age_profiles SET guardian=NULL,guardian_requested=0,restrict_contact=0,restrict_publish=0
             WHERE kid=?''',(kid,))
    else:
        c.execute('UPDATE age_profiles SET guardian=NULL WHERE guardian=?',(kid,))
    c.execute('CREATE TABLE IF NOT EXISTS adult_friend_consent (a TEXT,b TEXT,minor TEXT,PRIMARY KEY(a,b))')
    c.execute('DELETE FROM adult_friend_consent WHERE a=? OR b=?',(kid,kid))
    return True


def guardian_restriction(c, actor, action):
    safety_tables(c)
    column = {'contact': 'restrict_contact', 'publish': 'restrict_publish'}[action]
    row = c.execute(f'SELECT {column} FROM age_profiles WHERE kid=? AND minor=1', (actor,)).fetchone()
    return bool(row and row[0])


def guardian_2fa_required(c, actor):
    safety_tables(c)
    return bool(c.execute('SELECT 1 FROM age_profiles WHERE guardian=? AND minor=1', (actor,)).fetchone())


def age_access(c, actor):
    row = c.execute('SELECT adult,minor FROM age_profiles WHERE kid=?', (actor,)).fetchone()
    return bool(row and row[0] and not row[1])


def register_age_safety(app, db, profile_actor, owner_recent, csrf, staff_access, account_status, access_event):
    @app.route('/age-safety', methods=['GET', 'POST'])
    def age_safety():
        with closing(db()) as c, c:
            safety_tables(c)
            if request.method == 'POST':
                c.execute('BEGIN IMMEDIATE')
            actor, identity = profile_actor(c) if session.get('sid') or session.get('access_sid') else (None, None)
            from . import readers
            reader = readers.signed_in(c) if not actor and session.get('reader_session') else None
            if reader: actor,identity=reader,reader
            if not actor:
                if request.method in ('GET', 'HEAD'):
                    return redirect('/parent')
                abort(403)
            owner = actor == 'owner'
            if owner:readers.tables(c)
            if request.method == 'POST':
                form = request.form
                if not secrets.compare_digest(form.get('csrf', '').encode(), csrf().encode()):
                    abort(403)
                action = form.get('action')
                target = form.get('target', '')
                if reader and action not in ('birthday','clear-birthday','declare-minor','apply'):abort(403)
                if action in ('birthday','clear-birthday') and identity:
                    if action=='clear-birthday':
                        c.execute("UPDATE age_declarations SET category='protected' WHERE kid=? AND category='birthday-minor'",(actor,))
                        c.execute('DELETE FROM private_birthdays WHERE kid=?',(actor,))
                    else:
                        save_age_declaration(c,actor,form.get('birthday',''),form.get('age_choice','birthday'))
                    return redirect('/age-safety',303)
                if action == 'declare-minor' and identity:
                    c.execute('DELETE FROM age_declarations WHERE kid=?',(actor,))
                    c.execute('DELETE FROM adult_key_labels WHERE kid=?',(actor,))
                    c.execute("""INSERT INTO age_profiles(kid,minor) VALUES (?,1)
                        ON CONFLICT(kid) DO UPDATE SET minor=1, adult=0, review=''""", (actor,))
                elif action == 'apply' and identity:
                    purpose = form.get('purpose')
                    if purpose not in ('personal', 'education', 'work') or age_access(c, actor):
                        abort(400)
                    c.execute("""INSERT INTO age_profiles(kid,review) VALUES (?,?)
                        ON CONFLICT(kid) DO UPDATE SET review=excluded.review""", (actor, purpose))
                elif action == 'request-guardian' and identity:
                    if not c.execute('UPDATE age_profiles SET guardian_requested=1 WHERE kid=? AND minor=1 AND guardian IS NULL', (actor,)).rowcount:
                        abort(409)
                elif owner and owner_recent():
                    row = c.execute('SELECT minor,review,adult FROM age_profiles WHERE kid=?', (target,)).fetchone()
                    if not row:
                        abort(404)
                    minor, review, adult = row
                    if action == 'confirm' and review in ('personal', 'education', 'work') and form.get('confirmed') == '1' and (account_status(c, target) == 'Active' or target.startswith('reader_') and c.execute('SELECT 1 FROM reader_accounts WHERE id=?',(target,)).fetchone()):
                        set_managed_age(c,target,'adult',True)
                    elif action == 'decline' and review in ('personal', 'education', 'work'):
                        c.execute("UPDATE age_profiles SET review='declined' WHERE kid=?", (target,))
                    elif action == 'remove-adult' and adult:
                        set_managed_age(c,target,'unverified',False)
                    elif action == 'ban' and not target.startswith('reader_') and adult and form.get('confirmed') == '1':
                        c.execute("UPDATE age_profiles SET adult=0, minor=1, review='' WHERE kid=?", (target,))
                        c.execute('UPDATE age_profiles SET guardian=NULL WHERE guardian=?', (target,))
                        c.execute("UPDATE access_keys SET status='banned' WHERE id=?", (target,))
                        c.execute('DELETE FROM access_sessions WHERE kid=?', (target,))
                    elif action == 'link' and minor and form.get('confirmed') == '1':
                        guardian = form.get('guardian', '').strip()
                        if target == guardian or not age_access(c, guardian) or account_status(c, guardian) != 'Active':
                            abort(400, 'Enter the account ID of an externally confirmed adult.')
                        if not c.execute("""UPDATE age_profiles SET guardian=?, guardian_requested=0,
                            restrict_contact=1, restrict_publish=1 WHERE kid=? AND guardian_requested=1""", (guardian, target)).rowcount:
                            abort(409)
                    elif action == 'revoke-email-guardian':
                        from .guardian_portal import revoke
                        revoke(c,target)
                        c.execute('UPDATE age_profiles SET guardian_requested=0,restrict_contact=0,restrict_publish=0 WHERE kid=? AND guardian IS NULL',(target,))
                    elif action == 'unlink' and minor:
                        c.execute('UPDATE age_profiles SET guardian=NULL, guardian_requested=0 WHERE kid=?', (target,))
                    else:
                        abort(400)
                    access_event(c, actor, 'Age safety ' + action + ': ' + target)
                elif action == 'guards' and identity and age_access(c, actor):
                    if not c.execute("""UPDATE age_profiles SET restrict_contact=?,restrict_publish=?
                            WHERE kid=? AND minor=1 AND guardian=?""",
                            (int(form.get('contact') == '1'), int(form.get('publish') == '1'), target, actor)).rowcount:
                        abort(403)
                    access_event(c, actor, 'Guardian protections updated: ' + target)
                else:
                    abort(403)
                return redirect('/age-safety', 303)
            from .guardian_portal import state
            link=state(c,'guardian_link:'+actor) if not owner else None
            born=private_birthday(c,actor)
            label=contact_age(c,actor)
            account = c.execute("""SELECT minor,review,adult,guardian,guardian_requested,restrict_contact,restrict_publish
                FROM age_profiles WHERE kid=?""", (actor,)).fetchone()
            children = c.execute("""SELECT p.kid,k.display,p.restrict_contact,p.restrict_publish FROM age_profiles p
                JOIN access_keys k ON k.id=p.kid WHERE p.guardian=? AND p.minor=1""", (actor,)).fetchall() if age_access(c, actor) else []
            accounts = c.execute("""SELECT p.kid,COALESCE(k.display,'Browsing account'),p.minor,p.review,p.adult,p.guardian_requested,p.guardian,g.name
                FROM age_profiles p LEFT JOIN access_keys k ON k.id=p.kid
                LEFT JOIN state g ON g.name='guardian_link:' || p.kid
                WHERE p.review IN ('personal','education','work') OR p.adult=1 OR p.guardian_requested=1 OR p.guardian IS NOT NULL OR g.name IS NOT NULL
                ORDER BY p.guardian_requested DESC,p.review!='' DESC,k.created DESC LIMIT 100""").fetchall() if owner else []
            return render_template('age_safety.html', age_label=label,reader=reader,back_url=session.get('age_return_path') or ('/public-account' if reader else '/collaborator'),birthday=born.isoformat() if born else '',today=date.today().isoformat(), title='Age & guardian settings', account=account,
                                   owner=owner, recent=owner and owner_recent(), children=children,
                                   accounts=accounts, csrf=csrf(), guardian_signup=bool(not owner and state(c,'guardian_signup:'+actor)), guardian_link=link is not None, guardian_active=bool(link and link['active']),
                                   can_remove_guardian=bool(born and not under_eighteen(born,date.today()))), 200, {'Cache-Control': 'private, no-store'}

    @app.route('/sensitive-posts', methods=['GET', 'POST'])
    def sensitive_posts():
        with closing(db()) as c, c:
            safety_tables(c)
            if request.method == 'POST':
                c.execute('BEGIN IMMEDIATE')
            actor, identity = profile_actor(c) if session.get('access_sid') else (None, None)
            if not identity or not age_access(c, actor):
                abort(403, 'Externally confirmed adult access is required.')
            reviewer = staff_access(c, actor)
            if request.method == 'POST':
                form = request.form
                if not secrets.compare_digest(form.get('csrf', '').encode(), csrf().encode()):
                    abort(403)
                action = form.get('action')
                post = form.get('post', type=int)
                now = time.time()
                if action == 'submit':
                    topic, body = form.get('topic'), form.get('body', '').strip()
                    if topic not in ('Distressing events', 'Grief and loss', 'Other sensitive subject') or not 1 <= len(body) <= 1500:
                        abort(400)
                    from .public_language import blocked_text
                    if blocked_text(c,body):abort(422,'Remove restricted wording before submitting this post.')
                    if c.execute("SELECT COUNT(*) FROM sensitive_posts WHERE author=? AND created>?", (actor, now-86400)).fetchone()[0] >= 5:
                        abort(429)
                    c.execute("INSERT INTO sensitive_posts(author,topic,body,state,created) VALUES (?,?,?,'pending',?)",
                              (actor, topic, body, now))
                elif action == 'report':
                    if not c.execute("SELECT 1 FROM sensitive_posts WHERE id=? AND state='published' AND author!=?", (post, actor)).fetchone():
                        abort(404)
                    c.execute('INSERT OR IGNORE INTO sensitive_post_reports VALUES (?,?)', (post, actor))
                elif action == 'withdraw':
                    c.execute("UPDATE sensitive_posts SET state='withdrawn' WHERE author=? AND id=?", (actor, post))
                elif action in ('approve', 'remove') and reviewer:
                    if action == 'approve':
                        if not c.execute("""UPDATE sensitive_posts SET state='published' WHERE id=? AND state='pending'
                                AND author!=? AND author IN (SELECT kid FROM age_profiles WHERE adult=1 AND minor=0)""",
                                (post, actor)).rowcount:
                            abort(409)
                    else:
                        c.execute("UPDATE sensitive_posts SET state='removed' WHERE id=? AND state IN ('published','pending')", (post,))
                    access_event(c, actor, 'Sensitive post ' + action + ': ' + str(post))
                else:
                    abort(403)
                return redirect('/sensitive-posts', 303)
            posts = c.execute("""SELECT s.id,s.topic,s.body,s.state,s.author,
                CASE WHEN ? THEN (SELECT COUNT(*) FROM sensitive_post_reports r WHERE r.post=s.id) ELSE 0 END AS reports
                FROM sensitive_posts s
                JOIN age_profiles p ON p.kid=s.author AND p.adult=1 AND p.minor=0
                JOIN access_keys k ON k.id=s.author AND k.status='active'
                WHERE (k.expires IS NULL OR k.expires>?) AND NOT EXISTS (SELECT 1 FROM moderation_holds WHERE kid=s.author)
                AND (s.state='published' OR (s.state='pending' AND (s.author=? OR ?))) ORDER BY reports DESC,s.id DESC LIMIT 100""",
                (reviewer, time.time(), actor, reviewer)).fetchall()
            return render_template('sensitive_posts.html', title='Sensitive posts', csrf=csrf(), posts=posts,
                                   reviewer=reviewer, actor=actor), 200, {'Cache-Control': 'private, no-store'}
