"""Public JSON contract. Never return exception text, paths or SQL."""
import sqlite3
from contextlib import closing

from .config import Denied, identifier, load, number, require
from .store import SCHEMA, transaction
from .safety import clean
from .journal import append, change, checkpoint
from .index import index, reconcile
from .retrieval import search, wire


def fts_available():
    try:
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE VIRTUAL TABLE probe USING fts5(body)')
        return True
    except sqlite3.Error:
        return False


def dispatch(policy, req, actor='owner'):
    op = req.pop('op', None)
    task = req.pop('task', '')
    require(task == '' or identifier(task))
    with transaction(policy) as (db, now):
        reconcile(db, policy)
        if op == 'search':
            return search(db, policy, task, req, fts_available())
        if op == 'index':
            require(not task and not req)
            return index(db, policy, now)
        if op == 'status':
            require(not req)
            return dict(fts5=fts_available(), sqlite=sqlite3.sqlite_version, tools=policy.tools,
                        budget=policy.budget, metadata_only=policy.metadata_only,
                        schema=SCHEMA, retention_days=policy.days,
                        files=db.execute('SELECT count(*) FROM files').fetchone()[0])
        if op == 'save':
            require(req.keys() == {'text', 'kind', 'source'})
            kind = req['kind']
            require(kind in ('decision', 'memory', 'progress'))
            require(task or kind != 'progress', 'task_required')
            return append(db, task, kind, clean(req['text'], 4096), clean(req['source'], 128),
                          actor, now)
        if op in ('checkpoint', 'resume'):
            result = checkpoint(db, task, req, actor, now, op == 'resume')
            if op == 'checkpoint':
                # A committed replacement must still be readable by the native tool.
                # Check the exact envelope (including its new id) before COMMIT.
                head = checkpoint(db, task, {}, actor, now, True)
                require(len(wire(dict(ok=True, **head))) <= policy.budget, 'budget_exceeded')
            return result
        if op in ('correct', 'delete'):
            return change(db, task, op, req, now)
        if op == 'scopes':
            require(not task and not req)
            rows = db.execute('SELECT task,count(*) AS count FROM journal GROUP BY task ORDER BY task')
            return dict(items=[dict(r) for r in rows])
        if op == 'inspect':
            after = req.pop('after', 0)
            require(not req and number(after, 0, 2**63-1))
            rows = db.execute('SELECT * FROM journal WHERE task=? AND id>? ORDER BY id LIMIT 26',
                              (task, after)).fetchall()
            return dict(items=[dict(r) for r in rows[:25]], more=len(rows) > 25)
    raise Denied('invalid_request')


def run(data, request):
    try:
        require(isinstance(request, dict))
        req = request.copy()
        policy = load(data, req.pop('project', None), req.pop('board', None))
        return dict(ok=True, **dispatch(policy, req))
    except Denied as err:
        return dict(ok=False, error=str(err))
    except (OSError, sqlite3.Error):
        return dict(ok=False, error='storage_unavailable')
    except (ValueError, TypeError, OverflowError, RecursionError):
        return dict(ok=False, error='invalid_request')
