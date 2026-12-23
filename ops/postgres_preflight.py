"""Inventory a restored SQLite snapshot without exporting row contents."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3


PORTING_AREAS = {
    'write_transactions': r'\bBEGIN\s+IMMEDIATE\b',
    'sqlite_upserts': r'\b(?:INSERT|UPDATE)\s+OR\s+(?:IGNORE|REPLACE)\b',
    'generated_ids': r'\bAUTOINCREMENT\b|\.lastrowid\b',
    'sqlite_metadata': r'\bPRAGMA\b|\bsqlite_(?:master|schema|sequence)\b',
    'sqlite_expressions': r'\bCOLLATE\s+NOCASE\b|\b(?:group_concat|strftime|instr|json_each)\s*\(',
    'sqlite_triggers': r'\bCREATE\s+TRIGGER\b',
    'sqlite_blob_io': r'\.blobopen\s*\(',
}


def snapshot_inventory(source):
    with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('The restored snapshot failed SQLite integrity checks.')
        tables = {}
        names = db.execute(
            "SELECT name, sql FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*' ORDER BY name"
        )
        for name, definition in names:
            identifier = '"' + name.replace('"', '""') + '"'
            columns = db.execute(
                'SELECT name, type, "notnull", pk, hidden FROM pragma_table_xinfo(?) ORDER BY cid', (name,)
            )
            tables[name] = {
                'rows': db.execute(f'SELECT count(*) FROM {identifier}').fetchone()[0],
                'columns': [
                    {'name': col, 'declared_type': kind, 'required_declared': bool(required),
                     'primary_key_position': pk, 'hidden': hidden}
                    for col, kind, required, pk, hidden in columns
                ],
                'uses_autoincrement': bool(re.search(r'\bAUTOINCREMENT\b', definition or '', re.I)),
                'foreign_keys': len({row[0] for row in db.execute('SELECT * FROM pragma_foreign_key_list(?)', (name,))}),
            }
        if 'state' not in tables:
            raise ValueError('The database does not contain Nexovia state.')
        return {
            'tables': tables,
            'triggers': db.execute("SELECT count(*) FROM sqlite_schema WHERE type='trigger'").fetchone()[0],
            'views': db.execute("SELECT count(*) FROM sqlite_schema WHERE type='view'").fetchone()[0],
            'foreign_key_violations': sum(1 for _ in db.execute('PRAGMA foreign_key_check')),
        }


def source_inventory(root):
    files = [root / 'app.py', *sorted((root / 'portfolio_hub').rglob('*.py'))]
    patterns = {kind: re.compile(pattern, re.I) for kind, pattern in PORTING_AREAS.items()}
    findings = {kind: [] for kind in patterns}
    for path in files:
        for line, text in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
            for kind, pattern in patterns.items():
                if pattern.search(text):
                    findings[kind].append(f'{path.relative_to(root).as_posix()}:{line}')
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path, help='Restored offline SQLite snapshot')
    parser.add_argument('output', type=Path, help='New JSON report path')
    args = parser.parse_args()
    try:
        report = {
            'snapshot': snapshot_inventory(args.snapshot),
            'source_review_locations': source_inventory(Path(__file__).resolve().parents[1]),
        }
        with args.output.open('x', encoding='utf-8') as output:
            json.dump(report, output, indent=2)
            output.write('\n')
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f'Preflight failed: {error}\n')
    print(f'Preflight complete. {len(report["snapshot"]["tables"])} tables inventoried.')


if __name__ == '__main__':
    main()
