"""Один документ на студию. Чтение и изменение внутри одной сериализуемой транзакции."""
import json

import sqlite3
import threading
from contextlib import closing, contextmanager
from mailing import setup


from salon import initial


def run(fn, raw):
    data = json.loads(raw) if raw else initial()
    result = fn(data)
    updated = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(updated.encode()) > 900000:
        raise RuntimeError("Studio capacity exceeded")
    return result, updated if raw != updated else None


class Postgres:
    def __init__(self, url):
        import psycopg
        self.connections = threading.BoundedSemaphore(4)
        self.connect = lambda: psycopg.connect(url, connect_timeout=7)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS bloom_studio(id INTEGER PRIMARY KEY, body TEXT)")
            db.execute("INSERT INTO bloom_studio(id) VALUES(1) ON CONFLICT DO NOTHING")
            setup(db.execute)

    @contextmanager
    def mail(self):
        with self.connections, self.connect() as db:
            db.execute("LOCK TABLE bloom_campaigns IN SHARE ROW EXCLUSIVE MODE")
            yield lambda sql, args=(): db.execute(sql.replace("?", "%s"), args)

    def transact(self, fn):
        with self.connections, self.connect() as db:
            raw, = db.execute("SELECT body FROM bloom_studio WHERE id=1 FOR UPDATE").fetchone()
            result, value = run(fn, raw)
            if value is not None:
                db.execute("UPDATE bloom_studio SET body=%s WHERE id=1", (value,))
            return result


class Local:
    def __init__(self, file):
        self.file = file
        with closing(sqlite3.connect(file)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS studio(id INTEGER PRIMARY KEY, body TEXT)")
            setup(db.execute)
            db.commit()

    @contextmanager
    def mail(self):
        with closing(sqlite3.connect(self.file, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db.execute

    def transact(self, fn):
        with closing(sqlite3.connect(self.file, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body FROM studio WHERE id=1").fetchone()
            result, value = run(fn, row and row[0])
            if value is not None:
                db.execute("INSERT OR REPLACE INTO studio VALUES(1,?)", (value,))
            return result
