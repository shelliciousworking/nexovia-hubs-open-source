"""Run against a disposable PostgreSQL 18 database using libpq's PG* settings."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import secrets
import sqlite3
import unittest

import psycopg
from psycopg import sql

from ops.postgres_import import migrate
from portfolio_hub.features.payments import CLAIM_RECEIPT_NOTICE
from portfolio_hub.schools.auth import CLAIM_INVITE


class PostgresImportTests(unittest.TestCase):
    def setUp(self):
        self.target = psycopg.connect(autocommit=True, connect_timeout=5)
        self.addCleanup(self.target.close)
        self.source = sqlite3.connect(':memory:')
        self.addCleanup(self.source.close)
        self.schema = 'nexovia_test_' + secrets.token_hex(8)
        self.source.executescript("""
            CREATE TABLE state(name TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO state VALUES ('draft','{}');
            CREATE TABLE access_audit(at REAL,kid TEXT,event TEXT);
            INSERT INTO access_audit(rowid,at,kid,event) VALUES(7,3.0123456789,'acct','event');
            CREATE TABLE schools(id TEXT PRIMARY KEY,name TEXT,quota INTEGER,application TEXT UNIQUE,
                public INTEGER,prospectus TEXT);
            INSERT INTO schools VALUES ('s','school',60000000000,'a',0,'');
            CREATE TABLE school_classes(id TEXT PRIMARY KEY,school TEXT REFERENCES schools(id),
                name TEXT,archived INTEGER);
            INSERT INTO school_classes VALUES ('c','s','class',0);
            CREATE TABLE school_resources(id TEXT PRIMARY KEY,school TEXT,title TEXT,filename TEXT,document BLOB);
            INSERT INTO school_resources VALUES ('r','s','document','file',X'00FF00');
            CREATE TABLE moderation_cases(id INTEGER PRIMARY KEY AUTOINCREMENT,at REAL,reporter TEXT);
            INSERT INTO moderation_cases(id,at,reporter) VALUES(20,1.123456789,NULL),(80,1.2,'old');
            DELETE FROM moderation_cases WHERE id=80;
        """)

    def exists(self):
        return self.target.execute('SELECT to_regnamespace(%s)', (self.schema,)).fetchone()[0] is not None

    def test_round_trip(self):
        with self.target.transaction(force_rollback=True):
            self.assertEqual(migrate(self.source, self.target, self.schema, apply=True), (6, 6))
            self.target.execute(sql.SQL('SET LOCAL search_path TO {}, pg_catalog').format(sql.Identifier(self.schema)))
            for query, expected in (
                ('SELECT document FROM school_resources', bytes.fromhex('00ff00')),
                ('SELECT quota FROM schools', 60000000000),
                ("INSERT INTO moderation_cases(reporter) VALUES ('new') RETURNING id", 81),
                ("INSERT INTO access_audit(at) VALUES(44) RETURNING rowid", 8),
            ):
                self.assertEqual(self.target.execute(query).fetchone(), (expected,))
        self.assertFalse(self.exists())

    def test_dry_run_and_unknown_column(self):
        self.assertEqual(migrate(self.source,self.target,self.schema), (6,6))
        self.assertFalse(self.exists())
        self.source.rollback()
        self.source.execute('PRAGMA query_only=OFF')
        self.source.execute('ALTER TABLE state ADD COLUMN unported TEXT')
        with self.assertRaisesRegex(ValueError,'Unexpected source columns'):
            migrate(self.source,self.target,self.schema,apply=True)
        self.assertFalse(self.exists())

    def test_racing_claims(self):
        migrate(self.source, self.target, self.schema, apply=True)
        self.addCleanup(self.target.execute,
                        sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
        path = sql.SQL('SET search_path TO {}, pg_catalog').format(sql.Identifier(self.schema))
        self.target.execute(path)
        self.target.execute("""INSERT INTO school_invites(digest,class,label,kind,capacity)
                               VALUES ('invite','c','Example','class',1)""")
        self.target.execute("""INSERT INTO stripe_receipts(session,kind,cents,currency)
                               VALUES ('example','donation',100,'eur')""")
        for statement, values in ((CLAIM_INVITE, ('invite',1000)),
                                  (CLAIM_RECEIPT_NOTICE, (-1000,'example',-940))):
            barrier = Barrier(2,timeout=10)
            def claim():
                with psycopg.connect(connect_timeout=5) as connection:
                    connection.execute(path)
                    barrier.wait()
                    return connection.execute(statement.replace('?', '%s'),values).rowcount
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(claim) for _ in range(2)]
                self.assertEqual(sorted(job.result() for job in results), [0,1])
        self.assertEqual(self.target.execute('SELECT used FROM school_invites').fetchone(),(1,))

    def test_recover_portable_backup(self):
        from portfolio_hub.postgres_backup import postgres_snapshot
        self.source.execute("INSERT INTO state VALUES ('owner_session','private')")
        self.source.commit()
        migrate(self.source,self.target,self.schema,apply=True)
        self.addCleanup(self.target.execute,
                        sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))
        with TemporaryDirectory() as folder:
            snapshot = Path(folder)/'recovered.sqlite3'
            postgres_snapshot(self.target,self.schema,snapshot)
            with closing(sqlite3.connect(snapshot)) as recovered:
                self.assertEqual(recovered.execute('SELECT name FROM state').fetchall(), [('draft',)])
                self.assertEqual(recovered.execute('SELECT document FROM school_resources').fetchone(),
                                 (bytes.fromhex('00ff00'),))
                self.assertEqual(recovered.execute("SELECT seq FROM sqlite_sequence WHERE name='moderation_cases'").fetchone(),(80,))
                _,rows = migrate(recovered,self.target,self.schema+'_restore')
                self.assertEqual(rows,6)

    def test_existing_schema_preserved(self):
        with self.target.transaction(force_rollback=True):
            self.target.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
            with self.assertRaises(psycopg.errors.DuplicateSchema):
                migrate(self.source,self.target,self.schema,apply=True)
            self.assertTrue(self.exists())


if __name__ == '__main__':
    unittest.main()
