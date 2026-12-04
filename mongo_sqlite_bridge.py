"""MongoDB-persisted SQLite compatibility layer for the legacy Flask app.

MongoDB is the durable source of truth. Each Flask request gets an isolated
in-memory SQLite connection for the app's existing SQL queries. On commit,
changed rows are upserted/deleted in their corresponding MongoDB collections.
The SQLite database is never written to Render's local disk.
"""
from __future__ import annotations
import os, sqlite3
from typing import Any
from pymongo import MongoClient, ReplaceOne, DeleteOne

DB_NAME = os.environ.get('MONGODB_DATABASE', 'school_records').strip() or 'school_records'
TABLES = ('records','fields','settings','parents','att_daily','staff_users','audit',
          'class_teachers','class_teacher_assign','notice_reads','exam_names')
_client = None
_database = None

SCHEMA = '''
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY AUTOINCREMENT, module TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS fields(id INTEGER PRIMARY KEY AUTOINCREMENT, module TEXT, label TEXT, type TEXT, options TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS parents(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, pw TEXT, name TEXT, students TEXT, must_change INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS att_daily(sid INTEGER, d TEXT, status TEXT, PRIMARY KEY(sid,d));
CREATE TABLE IF NOT EXISTS staff_users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, pw TEXT, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, who TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS class_teachers(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, username TEXT UNIQUE COLLATE NOCASE, phone TEXT, pw TEXT, active INTEGER DEFAULT 1, must_change INTEGER DEFAULT 1, last_login TEXT);
CREATE TABLE IF NOT EXISTS class_teacher_assign(tid INTEGER, cls TEXT, section TEXT, PRIMARY KEY(tid,cls,section));
CREATE TABLE IF NOT EXISTS notice_reads(nid INTEGER, pid INTEGER, ts TEXT, PRIMARY KEY(nid,pid));
CREATE TABLE IF NOT EXISTS exam_names(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE, sort INTEGER DEFAULT 0);
'''

def database():
    global _client, _database
    if _database is not None:
        return _database
    uri = os.environ.get('MONGODB_URI', '').strip()
    if not uri:
        raise RuntimeError('MONGODB_URI environment variable is not set')
    _client = MongoClient(uri, serverSelectionTimeoutMS=15000, connectTimeoutMS=15000)
    _client.admin.command('ping')
    _database = _client[DB_NAME]
    return _database

def _pk_columns(conn, table):
    return [r[1] for r in sorted((r for r in conn.execute(f'PRAGMA table_info("{table}")') if r[5]), key=lambda r:r[5])]

def _mongo_id(row, pk):
    if len(pk) == 1:
        return row[pk[0]]
    return '|'.join(str(row[k]) for k in pk)

def _snapshot(conn):
    snap = {}
    for table in TABLES:
        pk = _pk_columns(conn, table)
        rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
        snap[table] = {_mongo_id(dict(r), pk): dict(r) for r in rows}
    return snap

class MongoSQLiteConnection(sqlite3.Connection):
    _baseline: dict[str, dict[Any, dict]] | None = None
    _syncing = False
    def commit(self):
        super().commit()
        if self._baseline is not None and not self._syncing:
            self._persist()
    def _persist(self):
        self._syncing = True
        try:
            db = database()
            current = _snapshot(self)
            for table in TABLES:
                old, new = self._baseline.get(table, {}), current.get(table, {})
                ops = []
                for key, row in new.items():
                    if key not in old or row != old[key]:
                        doc = dict(row); doc['_id'] = key
                        ops.append(ReplaceOne({'_id': key}, doc, upsert=True))
                for key in old.keys() - new.keys():
                    ops.append(DeleteOne({'_id': key}))
                if ops:
                    db[table].bulk_write(ops, ordered=True)
            self._baseline = current
        finally:
            self._syncing = False

def connect():
    db = database()
    conn = sqlite3.connect(':memory:', factory=MongoSQLiteConnection)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    for table in TABLES:
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]
        docs = list(db[table].find({}))
        if not docs:
            continue
        placeholders = ','.join('?' for _ in cols)
        col_sql = ','.join('"'+c+'"' for c in cols)
        values = []
        for doc in docs:
            values.append(tuple(doc.get(c) for c in cols))
        conn.executemany(f'INSERT OR REPLACE INTO "{table}" ({col_sql}) VALUES ({placeholders})', values)
    conn._baseline = _snapshot(conn)
    return conn

def export_sqlite(path: str):
    """Create a point-in-time SQLite backup file from MongoDB collections."""
    source = connect()
    target = sqlite3.connect(path)
    try:
        source.backup(target)
        target.commit()
    finally:
        target.close(); source.close()

def upload_media(stream, filename: str, content_type: str | None = None) -> str:
    """Store an upload in MongoDB GridFS and return a stable media key."""
    from gridfs import GridFS
    file_id = GridFS(database()).put(stream, filename=filename, content_type=content_type or 'application/octet-stream')
    return 'mongo:' + str(file_id)

def read_media(file_id: str):
    from bson import ObjectId
    from gridfs import GridFS
    return GridFS(database()).get(ObjectId(file_id))

def delete_media(file_id: str):
    from bson import ObjectId
    from gridfs import GridFS
    try:
        GridFS(database()).delete(ObjectId(file_id))
    except Exception:
        pass
