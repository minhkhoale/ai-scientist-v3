"""Durable record of every submitted job. Survives harness restarts."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .states import ACTIVE

_SCHEMA = """CREATE TABLE IF NOT EXISTS jobs (
  key INTEGER PRIMARY KEY AUTOINCREMENT, slurm_id TEXT, candidate TEXT NOT NULL, commit_id TEXT NOT NULL DEFAULT '',
  stage TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 1, resume INTEGER NOT NULL DEFAULT 0,
  spec TEXT NOT NULL, log_path TEXT NOT NULL, result_path TEXT NOT NULL DEFAULT '', failure_class TEXT NOT NULL DEFAULT '',
  exit_code TEXT NOT NULL DEFAULT '', elapsed TEXT NOT NULL DEFAULT '', parent_key INTEGER, notified INTEGER NOT NULL DEFAULT 0,
  submitted TEXT NOT NULL, updated TEXT NOT NULL)"""
_COLUMNS = ('slurm_id', 'state', 'attempts', 'resume', 'log_path', 'result_path', 'failure_class', 'exit_code', 'elapsed',
            'notified')


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class JobRegistry:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute(_SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _row(row):
        data = dict(row)
        data['spec'] = json.loads(data['spec'])
        return data

    def add(self, *, slurm_id, candidate, commit_id, stage, spec, log_path, attempts=1, resume=False, parent_key=None,
            result_path=''):
        stamp = _now()
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                'INSERT INTO jobs (slurm_id, candidate, commit_id, stage, state, attempts, resume, spec, log_path, parent_key,'
                ' result_path, submitted, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (slurm_id, candidate, commit_id, stage, 'submitted', attempts, int(resume), json.dumps(spec), str(log_path),
                 parent_key, str(result_path), stamp, stamp))
            return cursor.lastrowid

    def get(self, key):
        with closing(self._connect()) as db:
            row = db.execute('SELECT * FROM jobs WHERE key=?', (key,)).fetchone()
        if row is None:
            raise KeyError(f'unknown job {key}')
        return self._row(row)

    def update(self, key, **fields):
        unknown = set(fields) - set(_COLUMNS)
        if unknown:
            raise ValueError(f'cannot update {sorted(unknown)}')
        if not fields:
            return
        assignments = ', '.join(f'{name}=?' for name in fields)
        with closing(self._connect()) as db, db:
            db.execute(f'UPDATE jobs SET {assignments}, updated=? WHERE key=?', (*fields.values(), _now(), key))

    def active(self):
        marks = ','.join('?' * len(ACTIVE))
        with closing(self._connect()) as db:
            rows = db.execute(f'SELECT * FROM jobs WHERE state IN ({marks}) ORDER BY key', ACTIVE).fetchall()
        return [self._row(r) for r in rows]

    def unnotified_finished(self):
        marks = ','.join('?' * len(ACTIVE))
        with closing(self._connect()) as db:
            rows = db.execute(f'SELECT * FROM jobs WHERE state NOT IN ({marks}) AND notified=0 ORDER BY key', ACTIVE).fetchall()
        return [self._row(r) for r in rows]

    def all(self):
        with closing(self._connect()) as db:
            return [self._row(r) for r in db.execute('SELECT * FROM jobs ORDER BY key')]
