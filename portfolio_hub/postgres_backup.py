"""Build the portable database snapshot used by the encrypted owner backup."""
from contextlib import closing
from pathlib import Path
import sqlite3

from psycopg import sql

from portfolio_hub.backup import SESSION_TABLES, TRANSIENT_STATE, TRANSIENT_STATE_PATTERNS, sqlite_checks


BASELINE = Path(__file__).resolve().parents[1] / 'ops/postgres/portable_backup.sql'


def postgres_snapshot(source, schema, destination):
    """Use a fresh psycopg connection and private, new output path."""
    destination = Path(destination)
    destination.touch(exist_ok=False)
    try:
        with source.transaction(), closing(sqlite3.connect(destination)) as target:
            source.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            source.execute(sql.SQL('SET LOCAL search_path TO {}, pg_catalog').format(sql.Identifier(schema)))
            target.executescript(BASELINE.read_text(encoding='utf-8'))
            tables = dict(target.execute("SELECT name,sql FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"))
            columns = {}
            for table, field in source.execute("""
                SELECT table_name,column_name FROM information_schema.columns
                WHERE table_schema=%s ORDER BY ordinal_position""", (schema,)):
                columns.setdefault(table, []).append(field)
            if set(tables) != set(columns):
                raise ValueError('Portable backup schema differs from PostgreSQL.')
            # Load state before cleanup queues, since restoring state fires their triggers.
            for table in sorted(tables, key=lambda name: (name != 'state',name)):
                fields = [r[0] for r in target.execute('SELECT name FROM pragma_table_info(?) ORDER BY cid',(table,))]
                if table in ('school_invites','access_audit'):
                    fields.append('rowid')
                if fields != columns[table]:
                    raise ValueError(f'Portable column mapping differs for {table}.')
                if table in SESSION_TABLES:
                    continue
                names = sql.SQL(',').join(map(sql.Identifier, fields))
                query = sql.SQL('SELECT {} FROM {}').format(names,sql.Identifier(table))
                params = None
                if table == 'state':
                    query += sql.SQL(' WHERE NOT (name=ANY(%s)) AND NOT (name LIKE ANY(%s))')
                    params = (list(TRANSIENT_STATE),list(TRANSIENT_STATE_PATTERNS))
                quoted = ','.join('"'+f.replace('"','""')+'"' for f in fields)
                placeholders = ','.join('?' for _ in fields)
                with source.cursor(name='snapshot_rows') as cursor:
                    cursor.itersize = 64
                    cursor.execute(query,params)
                    target.executemany(f'INSERT INTO "{table}" ({quoted}) VALUES ({placeholders})',cursor)
                if 'AUTOINCREMENT' in tables[table].upper():
                    seq = source.execute("SELECT pg_get_serial_sequence(%s,'id')",(table,)).fetchone()[0]
                    if seq:
                        high = source.execute('SELECT pg_sequence_last_value(%s::regclass)',(seq,)).fetchone()[0]
                        if high is not None:
                            target.execute('DELETE FROM sqlite_sequence WHERE name=?',(table,))
                            target.execute('INSERT INTO sqlite_sequence VALUES (?,?)',(table,high))
            target.commit()
            if target.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('Portable backup has a broken foreign key.')
            sqlite_checks(target,full=True)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
