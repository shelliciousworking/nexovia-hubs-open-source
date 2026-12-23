"""SQLite connections and the shared JSON state table."""
import json
import sqlite3
from contextlib import closing


class SQLiteStore:
    def __init__(self, path, max_bytes=None):
        self.path = path
        self.max_bytes = max_bytes

    def connect(self):
        connection = sqlite3.connect(self.path, timeout=15)
        try:
            if self.max_bytes:
                page_size=connection.execute('PRAGMA page_size').fetchone()[0]
                max_pages=max(1,self.max_bytes//page_size)
                connection.execute(f'PRAGMA max_page_count={max_pages}')
            connection.execute('CREATE TABLE IF NOT EXISTS state (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        except Exception:
            connection.close()
            raise
        return connection

    def check_ready(self):
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
            conn.execute('SELECT name FROM state LIMIT 0')

    def read_state(self, name):
        with closing(self.connect()) as connection, connection:
            row = connection.execute('SELECT value FROM state WHERE name=?', (name,)).fetchone()
            return json.loads(row[0]) if row else None

    def write_state(self, name, value):
        with closing(self.connect()) as connection, connection:
            connection.execute('INSERT INTO state(name,value) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value', (name, json.dumps(value)))

    def snapshot(self,path):
        from .backup import sqlite_snapshot
        sqlite_snapshot(self.connect,path)

    def database_bytes(self):
        return sum(f.stat().st_size for f in self.path.parent.glob(self.path.name+'*') if f.is_file())
