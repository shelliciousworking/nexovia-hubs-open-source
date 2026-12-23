"""Database connections for the PostgreSQL 18 schema installed by the importer."""
from contextlib import closing
from functools import lru_cache
import json
import os
import re
import sqlite3

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool

from .postgres_backup import BASELINE, postgres_snapshot


@lru_cache(maxsize=1)
def model():
    with closing(sqlite3.connect(':memory:')) as meta:
        meta.executescript(BASELINE.read_text(encoding='utf-8'))
        return {name: list(meta.execute('SELECT name,pk FROM pragma_table_info(?) ORDER BY cid',(name,)))
                for name, in meta.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")}


@lru_cache(maxsize=1)
def reviewed_ddl():
    return {' '.join(line.strip().rstrip(';').split())
            for line in BASELINE.read_text(encoding='utf-8').splitlines() if line.strip()}


class NamedRow(tuple):
    def __new__(cls, values, names):
        row = super().__new__(cls, values)
        row.names = names
        return row

    def keys(self):
        return self.names

    def __getitem__(self, key):
        return super().__getitem__(self.names.index(key) if isinstance(key,str) else key)


class Result:
    def __init__(self, rows=(), rowcount=-1, lastrowid=None):
        self.rows = iter(rows)
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def __iter__(self):
        return self.rows

    def fetchone(self):
        return next(self.rows,None)

    def fetchall(self):
        return list(self.rows)


@lru_cache(maxsize=2048)
def statement(query):
    q = query.strip()
    insert = re.match(r'INSERT (?:OR (IGNORE|REPLACE) )?INTO (\w+)',q,re.I)
    generated = False
    if insert:
        policy, table = insert.groups()
        if policy:
            q = q.replace('OR '+policy+' ','',1)
        if policy == 'IGNORE':
            q += ' ON CONFLICT DO NOTHING'
        elif policy == 'REPLACE':
            fields = model()[table]
            keys = [name for name,pk in sorted(fields,key=lambda r:r[1]) if pk]
            rest = [name for name,pk in fields if not pk]
            if not keys:
                raise ValueError(f'Missing PostgreSQL upsert key for {table}')
            q += ' ON CONFLICT ('+','.join(keys)+') DO '
            q += 'UPDATE SET '+','.join(f'{name}=excluded.{name}' for name in rest) if rest else 'NOTHING'
        if table in ('moderation_cases','sale_listings','sale_enquiries','sponsors') and 'RETURNING' not in q.upper():
            q += ' RETURNING id'
            generated = True
        q = q.replace('MAX(last_id,excluded.last_id)',f'GREATEST({table}.last_id,excluded.last_id)')
    q = q.replace('SET amount=amount+','SET amount=engagement_daily.amount+')
    if 'ON CONFLICT' in q:
        q=q.replace('SET count=count+1','SET count=reader_rates.count+1')
        if 'INSERT INTO auth_incidents' in q:
            q=q.replace('WHEN resolved=1','WHEN auth_incidents.resolved=1').replace('ELSE failures+','ELSE auth_incidents.failures+').replace('ELSE opened END','ELSE auth_incidents.opened END')
    q=q.replace('sqlite_schema','sqlite_master').replace('sqlite_master',"""(SELECT relname AS name,CASE WHEN relkind='i' THEN 'index' ELSE 'table' END AS type
        FROM pg_class WHERE relnamespace=current_schema()::regnamespace AND relkind IN ('r','i')) AS schema_objects""")
    q=q.replace("strftime('%s','now')",'EXTRACT(EPOCH FROM CURRENT_TIMESTAMP)').replace('credential IS ?','credential IS NOT DISTINCT FROM ?')
    q=re.sub(r'length\(CAST\((\w+(?:\.\w+)?) AS BLOB\)\)',r'octet_length(\1)',q,flags=re.I)
    q=q.replace('instr(','strpos(').replace('contact_fold(','casefold(').replace('account_casefold(','casefold(')
    q=q.replace('display=? COLLATE NOCASE','lower(display)=lower(?)')
    q=re.sub(r'(\b[\w.]+) COLLATE NOCASE',r'lower(\1)',q)
    if 'school_people WHERE' in q:
        q=re.sub(r'WHERE (username|email)=\?',r"WHERE translate(\1,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')=translate(?,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')",q)
    q=q.replace('GROUP BY k.id ORDER BY k.name','GROUP BY k.id,l.student_mb ORDER BY k.name')
    q=q.replace('? IS NULL','CAST(? AS TEXT) IS NULL').replace('(?=0','(CAST(? AS INTEGER)=0').replace('(? OR','(CAST(? AS BOOLEAN) OR')
    q=q.replace('COALESCE(a.username,"")',"COALESCE(a.username,'')")
    q = re.sub(r'channel="(dm|team|staff)"', r"channel='\1'", q)
    q = q.replace("image=X''", "image=decode('','hex')")
    # Bind separately through libpq. Question marks inside SQL literals are text.
    parts=re.split(r"('(?:[^']|'')*')",q.replace('%','%%'))
    parts[::2]=[part.replace('?','%s') for part in parts[::2]]
    return ''.join(parts), generated


class Connection:
    def __init__(self, raw):
        self.raw = raw
        self.row_factory = None
        self.writing = False

    def __enter__(self):
        return self

    def __exit__(self, exc, *info):
        self.rollback() if exc else self.commit()

    def commit(self):
        self.raw.commit()
        self.writing = False

    def rollback(self):
        self.raw.rollback()
        self.writing = False

    def close(self):
        self.raw.close()

    def create_function(self,name,argc,func,deterministic=False):
        if name not in ('contact_fold','account_casefold') or argc!=1 or func!=str.casefold:
            raise ValueError('Unmapped database function')

    def executescript(self,script):
        for query in script.split(';'):
            if query.strip():
                self.execute(query)

    def executemany(self,query,records):
        for record in records:
            self.execute(query,record)

    def execute(self, query, params=()):
        q=query.strip()
        if q.upper().startswith(('CREATE TABLE IF NOT EXISTS ','CREATE INDEX IF NOT EXISTS ','CREATE UNIQUE INDEX IF NOT EXISTS ','CREATE TRIGGER IF NOT EXISTS ')):
            if ' '.join(q.split()) not in reviewed_ddl():
                raise RuntimeError('Database definition requires a PostgreSQL schema migration.')
            return Result()
        if q=='PRAGMA foreign_keys=ON':
            return Result()
        info=re.fullmatch(r'PRAGMA table_info\((\w+)\)',q)
        if info:
            return Result(enumerate(name for name,pk in model().get(info[1],())))
        if q=='BEGIN':
            self.raw.execute('BEGIN ISOLATION LEVEL REPEATABLE READ')
            return Result()
        immediate=q=='BEGIN IMMEDIATE'
        if immediate or re.match(r'(?:INSERT|UPDATE|DELETE)\b',q,re.I):
            if not self.writing:
                if self.raw.info.transaction_status==psycopg.pq.TransactionStatus.IDLE:
                    self.raw.execute('BEGIN')
                self.raw.execute("SELECT pg_advisory_xact_lock(current_schema()::regnamespace::oid::bigint)")
                self.writing=True
            if immediate:
                return Result()
        query,generated=statement(q)
        try:
            cursor=self.raw.execute(query,params)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError('Database constraint failed') from exc
        if not cursor.description:
            return Result(rowcount=cursor.rowcount)
        if generated:
            row=cursor.fetchone()
            return Result(rowcount=cursor.rowcount,lastrowid=row[0] if row else None)
        if self.row_factory is sqlite3.Row:
            names=[column.name for column in cursor.description]
            return Result((NamedRow(row,names) for row in cursor),cursor.rowcount)
        return cursor


class PostgresStore:
    def __init__(self,dsn,schema='nexovia'):
        self.schema = schema
        max_size = int(os.environ.get('NEXOVIA_DB_POOL_MAX', '16'))
        if not 4 <= max_size <= 128:
            raise ValueError('NEXOVIA_DB_POOL_MAX must be between 4 and 128 per process')
        self.pool = ConnectionPool(
            dsn, min_size=1, max_size=max_size, timeout=15, close_returns=True,
            kwargs={'autocommit':True, 'connect_timeout':8},
            configure=self.configure, reset=self.reset, check=ConnectionPool.check_connection, open=True,
        )
        try:
            self.apply_schema_updates()
        except Exception:
            self.pool.close()
            raise

    def apply_schema_updates(self):
        versions = ('002_review_workflows.sql', '003_website_reviews.sql', '004_publication_language.sql')
        migration = '\n'.join(BASELINE.with_name(name).read_text(encoding='utf-8') for name in versions)
        required = re.findall(r'^CREATE TABLE IF NOT EXISTS (\w+)', migration, re.MULTILINE)
        with closing(self.raw()) as conn,conn.transaction():
            can_create=conn.execute("SELECT has_schema_privilege(current_schema(), 'CREATE')").fetchone()[0]
            if can_create:
                conn.execute("SELECT pg_advisory_xact_lock(current_schema()::regnamespace::oid::bigint)")
                conn.execute(migration)
            missing=conn.execute("""SELECT name FROM unnest(%s::text[]) AS names(name)
                WHERE to_regclass(format('%%I.%%I',current_schema(),name)) IS NULL""",(required,)).fetchall()
            if missing:
                raise RuntimeError('The PostgreSQL administrator must apply the reviewed migrations through 004_publication_language before starting this release.')

    def configure(self,conn):
        conn.execute(sql.SQL('SET search_path TO {}, pg_catalog').format(sql.Identifier(self.schema)))
        if conn.execute('SELECT current_schema()').fetchone()[0]!=self.schema:
            raise ValueError('PostgreSQL application schema unavailable')
        conn.execute("SET lock_timeout='12s'")

    @staticmethod
    def reset(conn):
        conn.execute('DISCARD TEMP')

    def raw(self):
        return self.pool.getconn()

    def connect(self):
        return Connection(self.raw())

    def check_ready(self):
        with self.pool.connection(timeout=2) as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout='2s'")
            conn.execute('SELECT name FROM state LIMIT 0')

    def connection_stats(self):
        stats = self.pool.get_stats()
        return {'open': stats['pool_size'], 'limit': stats['pool_max'],
                'available': stats['pool_available'], 'waiting': stats.get('requests_waiting', 0)}

    def read_state(self,name):
        with closing(self.raw()) as c:
            row=c.execute('SELECT value FROM state WHERE name=%s',(name,)).fetchone()
            return json.loads(row[0]) if row else None

    def write_state(self,name,value):
        with closing(self.connect()) as c,c:
            c.execute('INSERT INTO state VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',(name,json.dumps(value)))

    def snapshot(self,path):
        with closing(self.raw()) as conn:
            postgres_snapshot(conn,self.schema,path)

    def database_bytes(self):
        with closing(self.raw()) as conn:
            return conn.execute('SELECT pg_database_size(current_database())').fetchone()[0]
