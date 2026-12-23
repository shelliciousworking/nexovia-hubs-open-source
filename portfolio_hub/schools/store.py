"""Private school identities, cohorts and records live outside public portfolio state."""
from contextlib import contextmanager, closing
from hashlib import sha256
import re
import secrets
import sqlite3
import time

from flask import abort, g, has_request_context, request, session


SCHEMA = """
CREATE TABLE IF NOT EXISTS schools (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, quota INTEGER NOT NULL,
 application TEXT NOT NULL UNIQUE, public INTEGER NOT NULL DEFAULT 0, prospectus TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS school_classes (
 id TEXT PRIMARY KEY, school TEXT NOT NULL REFERENCES schools(id), name TEXT NOT NULL,
 archived INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS school_classes_school ON school_classes(school);
CREATE TABLE IF NOT EXISTS school_people (
 id TEXT PRIMARY KEY, school TEXT REFERENCES schools(id), role TEXT NOT NULL,
 username TEXT UNIQUE COLLATE NOCASE, name TEXT NOT NULL, password TEXT, email TEXT COLLATE NOCASE,
 renamed INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS school_person_email ON school_people(email) WHERE email IS NOT NULL AND active=1;
CREATE TABLE IF NOT EXISTS school_members (
 class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 person TEXT NOT NULL REFERENCES school_people(id), muted INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(class,person)
);
CREATE TABLE IF NOT EXISTS school_cohorts(id TEXT PRIMARY KEY, class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 name TEXT NOT NULL, UNIQUE(class,name));
CREATE TABLE IF NOT EXISTS school_cohort_members(cohort TEXT NOT NULL REFERENCES school_cohorts(id) ON DELETE CASCADE,person TEXT NOT NULL, PRIMARY KEY(cohort,person));
CREATE TABLE IF NOT EXISTS school_invites (
 digest TEXT PRIMARY KEY, class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 label TEXT NOT NULL, kind TEXT NOT NULL, capacity INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0,
 cohort TEXT REFERENCES school_cohorts(id) ON DELETE CASCADE, expires REAL, revoked INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS school_invites_class ON school_invites(class);
CREATE TABLE IF NOT EXISTS school_sessions (digest TEXT PRIMARY KEY, person TEXT NOT NULL, expires REAL NOT NULL,touched REAL NOT NULL);
CREATE TABLE IF NOT EXISTS school_codes (id TEXT PRIMARY KEY, person TEXT NOT NULL, purpose TEXT NOT NULL,
 digest TEXT NOT NULL, expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS school_terms(person TEXT NOT NULL,version TEXT NOT NULL,accepted REAL NOT NULL,PRIMARY KEY(person,version));
CREATE TABLE IF NOT EXISTS school_rate (scope TEXT PRIMARY KEY, starts REAL NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS school_tasks (id TEXT PRIMARY KEY,class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 title TEXT NOT NULL, instructions TEXT NOT NULL,due REAL NOT NULL,target TEXT,cohort TEXT REFERENCES school_cohorts(id));
CREATE INDEX IF NOT EXISTS school_tasks_class ON school_tasks(class);
CREATE TABLE IF NOT EXISTS school_work (task TEXT NOT NULL REFERENCES school_tasks(id) ON DELETE CASCADE,
 person TEXT NOT NULL, body TEXT NOT NULL, filename TEXT, document BLOB, submitted REAL NOT NULL,
 grade INTEGER, feedback TEXT, PRIMARY KEY(task,person));
CREATE TABLE IF NOT EXISTS school_resources (id TEXT PRIMARY KEY,school TEXT NOT NULL,title TEXT NOT NULL,filename TEXT NOT NULL, document BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS school_chat (id INTEGER PRIMARY KEY,class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 person TEXT NOT NULL,body TEXT NOT NULL,created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS school_chat_class ON school_chat(class,id);
CREATE TABLE IF NOT EXISTS school_events(id TEXT PRIMARY KEY,class TEXT NOT NULL REFERENCES school_classes(id) ON DELETE CASCADE,
 title TEXT NOT NULL,kind TEXT NOT NULL,capacity INTEGER NOT NULL,deadline REAL NOT NULL,cohort TEXT REFERENCES school_cohorts(id));
CREATE TABLE IF NOT EXISTS school_bookings(event TEXT NOT NULL REFERENCES school_events(id) ON DELETE CASCADE,
 person TEXT NOT NULL, PRIMARY KEY(event,person));
CREATE TABLE IF NOT EXISTS school_applications(school TEXT NOT NULL REFERENCES schools(id),person TEXT NOT NULL,
 path TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',PRIMARY KEY(school,person,path));
CREATE TABLE IF NOT EXISTS school_studies(id TEXT PRIMARY KEY, school TEXT NOT NULL REFERENCES schools(id),name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS school_audit(id INTEGER PRIMARY KEY,school TEXT,actor TEXT,event TEXT,created REAL);
"""

EXTRA_SCHEMA = """
CREATE TABLE IF NOT EXISTS school_storage_rules(school TEXT PRIMARY KEY, upload_mb INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS school_class_storage(class TEXT PRIMARY KEY REFERENCES school_classes(id) ON DELETE CASCADE,
 student_mb INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS school_task_video(task TEXT PRIMARY KEY REFERENCES school_tasks(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS school_notices(id INTEGER PRIMARY KEY, school TEXT NOT NULL, class TEXT REFERENCES school_classes(id) ON DELETE CASCADE,
 body TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS school_notices_scope ON school_notices(school,class,id);
"""

REMEMBERED_BROWSER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS school_remembered_browsers (
 digest TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES school_people(id) ON DELETE CASCADE,
 expires REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS school_remembered_expires ON school_remembered_browsers(expires);
'''


@contextmanager
def connection(db, write=False):
    with closing(db()) as c, c:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='school_audit'").fetchone():
            c.executescript(SCHEMA)
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='school_notices'").fetchone():
            c.executescript(EXTRA_SCHEMA)
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='school_remembered_expires'").fetchone():
            c.executescript(REMEMBERED_BROWSER_SCHEMA)
        if write:
            c.execute('BEGIN IMMEDIATE')
            if has_request_context() and g.get('school_user') is not None:
                now=time.time()
                if not c.execute("""SELECT 1 FROM school_sessions s JOIN school_people p ON p.id=s.person
                   WHERE s.digest=? AND p.id=? AND p.active=1 AND s.expires>? AND s.touched>?""",
                   (digest(session.get('school_session','')),g.school_user['id'],now,now-1800)).fetchone():
                    abort(403,'Your school session has ended. Sign in again.')
        yield c


def identifier():
    return secrets.token_hex(16)


def digest(value):
    return sha256(value.encode()).hexdigest()


def available_invite(c, raw):
    return c.execute("""SELECT i.*,k.school FROM school_invites i JOIN school_classes k ON k.id=i.class
        WHERE i.digest=? AND i.revoked=0 AND k.archived=0 AND i.used<i.capacity
        AND (i.expires IS NULL OR i.expires>?)""",(digest(raw),time.time())).fetchone()


def field(name, maximum, minimum=1):
    value = request.form.get(name, '').strip()
    if not minimum <= len(value) <= maximum or '\0' in value:
        abort(400, 'Check the field length and try again.')
    return value


def number(name, lo, hi):
    val = request.form.get(name, type=int)
    if val is None or not lo <= val <= hi:
        abort(400, 'Choose a number in the allowed range.')
    return val


def email_field():
    email = field('email',254).lower()
    if not re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+', email):
        abort(400,'Enter a valid email address.')
    return email


def audit(c,school,actor,message):
    c.execute('INSERT INTO school_audit(school,actor,event,created) VALUES (?,?,?,?)',(school,actor,message,time.time()))


def used_bytes(c,school):
    return school_storage_usage(c,school).get(school,0)


def school_storage_usage(c, school=None):
    resources_filter='WHERE school=?' if school is not None else ''
    work_filter='WHERE k.school=?' if school is not None else ''
    params=(school,school) if school is not None else ()
    totals = dict(c.execute(f"""SELECT school,SUM(size) FROM (
      SELECT school,SUM(length(document)) AS size FROM school_resources {resources_filter} GROUP BY school
      UNION ALL
      SELECT k.school,SUM(COALESCE(length(w.document),0)+length(CAST(w.body AS BLOB))) AS size
      FROM school_work w JOIN school_tasks t ON t.id=w.task JOIN school_classes k ON k.id=t.class
      {work_filter} GROUP BY k.school
    ) AS storage_totals GROUP BY school""",params))
    tail=(school+':' if school is not None else '')+'%'
    for name,size in c.execute('SELECT name,length(value) FROM state WHERE name LIKE ? OR name LIKE ?',
                               ('vault:data:school:'+tail,'vault:held:school:'+tail)):
        sid=name.split(':')[3]
        totals[sid]=totals.get(sid,0)+size
    return totals


def upload_mb(c,school):
    row=c.execute('SELECT upload_mb FROM school_storage_rules WHERE school=?',(school,)).fetchone()
    return row[0] if row else 8


def class_storage(c,cid):
    row=c.execute('SELECT student_mb FROM school_class_storage WHERE class=?',(cid,)).fetchone()
    return row[0] if row else 0


def student_bytes(c,cid,person):
    return c.execute("""SELECT COALESCE(SUM(COALESCE(length(w.document),0)+length(CAST(w.body AS BLOB))),0)
      FROM school_work w JOIN school_tasks t ON t.id=w.task WHERE t.class=? AND w.person=?""",(cid,person)).fetchone()[0]


def class_for(c, person, cid, *, manage=False, write=False):
    row = c.execute('SELECT * FROM school_classes WHERE id=? AND school=?',(cid,person['school'])).fetchone()
    if not row or (person['role'] != 'admin' and not c.execute(
        'SELECT 1 FROM school_members WHERE class=? AND person=?',(cid,person['id'])).fetchone()):
        abort(404)
    if manage and person['role'] not in ('teacher','admin'):
        abort(403)
    if write and row['archived']:
        abort(409,'This class is archived and read-only.')
    return row

