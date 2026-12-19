"""Private local SQLite. Metadata helpers adapted from code-index-mcp; see NOTICE."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import sqlite3
import time

from .config import linked, require

SCHEMA = 2
# DDL is transactional. Do not use executescript (it can implicitly commit).
V1 = (
    'CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)',
    '''CREATE TABLE journal (
        id INTEGER PRIMARY KEY AUTOINCREMENT, task TEXT NOT NULL, kind TEXT NOT NULL,
        text TEXT NOT NULL, source TEXT NOT NULL, actor TEXT NOT NULL,
        created INTEGER NOT NULL, updated INTEGER NOT NULL)''',
    'CREATE INDEX scope ON journal(task,kind,id)',
    'PRAGMA user_version=1',
)
V2 = (
    'ALTER TABLE journal ADD COLUMN revision INTEGER NOT NULL DEFAULT 1',
    '''CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL,
        digest TEXT NOT NULL, indexed INTEGER NOT NULL)''',
    '''CREATE TABLE chunks (file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        line INTEGER NOT NULL, end_line INTEGER NOT NULL, symbols TEXT NOT NULL,
        terms TEXT NOT NULL, PRIMARY KEY(file_id, line))''',
    'PRAGMA user_version=2',
)


def set_metadata(conn, key, value):
    conn.execute("""INSERT INTO metadata(key, value) VALUES(?, ?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                 (key, json.dumps(value)))


def get_metadata(conn, key):
    row = conn.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
    return None if not row else json.loads(row['value'])


def identity(policy):
    path = os.path.normcase(str(policy.root))
    return [policy.project, policy.board, sha256(path.encode()).hexdigest()]


def migrate(db, policy):
    version = db.execute('PRAGMA user_version').fetchone()[0]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    require(0 <= version <= SCHEMA, 'incompatible_schema')
    if not version:
        require(not tables, 'incompatible_schema')
        for statement in V1:
            db.execute(statement)
        set_metadata(db, 'identity', identity(policy))
    else:
        require({'metadata', 'journal'} <= tables, 'incompatible_schema')
        require(get_metadata(db, 'identity') == identity(policy), 'identity_mismatch')
    if version < 2:
        for statement in V2:
            db.execute(statement)
    else:
        require({'files', 'chunks'} <= tables, 'incompatible_schema')


@contextmanager
def transaction(policy):
    path = policy.db
    for suffix in ('', '-journal', '-wal', '-shm'):
        candidate = path.with_name(path.name + suffix)
        if os.path.lexists(candidate):
            info = candidate.lstat()
            require(not linked(info) and info.st_nlink == 1 and candidate.is_file(),
                    'unsafe_storage')
    db = sqlite3.connect(path, timeout=2, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('BEGIN IMMEDIATE')
        migrate(db, policy)
        now = int(time.time())
        cutoff = now - policy.days * 86400
        db.execute('DELETE FROM journal WHERE updated <= ?', (cutoff,))
        db.execute('DELETE FROM files WHERE indexed <= ?', (cutoff,))
        yield db, now
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
