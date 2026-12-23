"""Copy an offline Nexovia SQLite snapshot to a new PostgreSQL schema.

Use standard libpq environment variables for the target. Without --apply, verify
the entire copy and roll the transaction back. Never replaces an existing schema.
"""
import argparse
from contextlib import closing
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path
import re
import sqlite3
import struct

import psycopg
from psycopg import sql


BASELINE = Path(__file__).with_name('postgres') / '001_schema.sql'
ROWID_TABLES = {'access_audit', 'school_invites'}


def sqlite_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def row_digest(row):
    """Frame field types and lengths so NULL, empty text and empty bytes differ."""
    digest = sha256()
    for value in row:
        if value is None:
            digest.update(b'N')
        elif isinstance(value, int):
            digest.update(b'I' + struct.pack('>q', value))
        elif isinstance(value, float):
            digest.update(b'F' + struct.pack('>d', value))
        else:
            binary = isinstance(value, bytes)
            data = value if binary else value.encode('utf-8')
            digest.update((b'B' if binary else b'S') + struct.pack('>Q', len(data)))
            digest.update(data)
    return int.from_bytes(digest.digest(), 'big')


def copy_table(source, target, table, columns):
    identifiers = sql.SQL(', ').join(map(sql.Identifier, columns))
    fields = ', '.join(map(sqlite_identifier, columns))
    name = sql.Identifier(table)
    read = source.execute(f'SELECT {fields} FROM {sqlite_identifier(table)}')
    count, checksum = 0, 0
    with target.cursor() as cursor, cursor.copy(
        sql.SQL('COPY {} ({}) FROM STDIN').format(name, identifiers)
    ) as stream:
        for record in read:
            stream.write_row(record)
            count += 1
            checksum += row_digest(record)
    # Stream back from PostgreSQL, including bytea and double precision columns.
    # A commutative checksum also covers duplicate rows in tables without keys.
    with target.cursor(name='verify_import') as cursor:
        cursor.itersize = 128
        cursor.execute(sql.SQL('SELECT {} FROM {}').format(identifiers, name))
        for record in cursor:
            checksum -= row_digest(record)
            count -= 1
    if count or checksum:
        raise ValueError(f'Row verification failed in {table}.')


def migrate(source, target, schema, apply=False):
    if not re.fullmatch(r'nexovia(?:_[a-z0-9_]{1,48})?', schema):
        raise ValueError('Choose nexovia or a nexovia_ prefixed schema name.')
    source.execute('PRAGMA trusted_schema=OFF')
    source.execute('PRAGMA query_only=ON')
    source.execute('BEGIN')
    if source.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('The source failed its SQLite integrity check.')
    if source.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('The source contains broken foreign keys.')
    sources = {r[0] for r in source.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'")}
    if 'state' not in sources:
        raise ValueError('Missing Nexovia platform state.')
    sequences = {}
    if source.execute("SELECT 1 FROM sqlite_schema WHERE name='sqlite_sequence'").fetchone():
        sequences = dict(source.execute('SELECT name,seq FROM sqlite_sequence'))
    with target.transaction(force_rollback=not apply):
        target.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        target.execute(sql.SQL('SET LOCAL search_path TO {}, pg_catalog').format(sql.Identifier(schema)))
        target.execute(BASELINE.read_text(encoding='utf-8'))
        for migration in ('002_review_workflows.sql', '003_website_reviews.sql', '004_publication_language.sql'):
            target.execute(BASELINE.with_name(migration).read_text(encoding='utf-8'))
        column_rows = target.execute("""
            SELECT table_name,column_name,is_identity FROM information_schema.columns
            WHERE table_schema=%s ORDER BY ordinal_position""", (schema,)).fetchall()
        columns = {}
        for table, column, identity in column_rows:
            columns.setdefault(table, {})[column] = identity == 'YES'
        unknown = sources - columns.keys()
        if unknown:
            raise ValueError(f'{len(unknown)} source tables need a schema migration.')
        parents = {table: set() for table in sources}
        for child, parent in target.execute("""
            SELECT t.relname, p.relname FROM pg_constraint k
            JOIN pg_class t ON t.oid=k.conrelid JOIN pg_class p ON p.oid=k.confrelid
            WHERE k.connamespace=current_schema()::regnamespace AND k.contype='f'"""):
            if child in sources and parent in sources:
                parents[child].add(parent)
        # Import historical cleanup queues after state triggers have run.
        for queue in ('auto_cleanup_queue', 'media_cleanup_pending'):
            if queue in sources:
                parents[queue].add('state')
        imported = 0
        for table in TopologicalSorter(parents).static_order():
            fields = [r[0] for r in source.execute(
                'SELECT name FROM pragma_table_xinfo(?) ORDER BY cid', (table,))]
            if table in ROWID_TABLES:
                fields.append('rowid')
            if set(fields) - columns[table].keys():
                raise ValueError(f'Unexpected source columns in {table}.')
            copy_table(source, target, table, fields)
            rows = target.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]
            imported += rows
            for column, identity in columns[table].items():
                if not identity:
                    continue
                maximum = target.execute(sql.SQL('SELECT max({}) FROM {}').format(
                    sql.Identifier(column), sql.Identifier(table))).fetchone()[0]
                high = max(maximum or 0, sequences.get(table, 0))
                target.execute('SELECT setval(pg_get_serial_sequence(%s,%s),%s,%s)',
                               (table, column, max(1, high), high > 0))
        return len(sources), imported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--schema', default='nexovia_rehearsal')
    parser.add_argument('--apply', action='store_true', help='Keep the verified new schema')
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.snapshot.resolve().as_uri()+'?mode=ro', uri=True)) as source:
            with psycopg.connect(autocommit=True, connect_timeout=10) as target:
                tables, rows = migrate(source, target, args.schema, args.apply)
    except psycopg.Error as error:
        # PostgreSQL diagnostics may include entire rows, identities or credentials.
        parser.exit(1, f'PostgreSQL import failed ({error.sqlstate or type(error).__name__}).\n')
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Import failed: {error}\n')
    outcome = 'committed' if args.apply else 'rolled back after verification'
    print(f'{tables} source tables and {rows} rows verified; {outcome}.')


if __name__ == '__main__':
    main()
