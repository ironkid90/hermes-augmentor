"""Operator-owned, explicitly scoped settings. No repository discovery."""
from dataclasses import dataclass
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat


from .errors import Denied, require
from .safety import sensitive


def number(n, low, high):
    return type(n) is int and low <= n <= high


def identifier(s):
    return (isinstance(s, str) and re.fullmatch('[a-z0-9][a-z0-9_-]{0,63}', s)
            and not sensitive(s))


def unique(pairs):
    out = dict(pairs)
    require(len(out) == len(pairs))
    return out


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 1024)


def directory(value, *, allow_missing=False):
    require(isinstance(value, str) and not value.startswith(('//', '\\\\')))
    p = Path(value)
    require(p.is_absolute() and '..' not in p.parts and p.parent != p)
    if allow_missing and not os.path.lexists(p):
        require(p.resolve() == p)
        return p
    require(p.resolve(strict=True) == p and p.is_dir() and not linked(p.lstat()))
    return p.resolve()


def overlaps(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


@dataclass(frozen=True)
class Policy:
    root: Path
    board: str
    files: tuple
    tasks: dict
    tools: str
    metadata_only: bool
    days: int
    budget: int
    db: Path
    project: str


def load(data, project, board):
    try:
        base = directory(os.fspath(data))
        path = base / 'settings.json'
        if not path.exists():
            raise Denied('not_configured')
        require(not linked(path.lstat()) and path.stat().st_size <= 524288)
        raw = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)
        require(isinstance(raw, dict) and not raw.keys() - {
            'version', 'slot', 'projects', 'retention_days', 'budget'})
        require(number(raw['version'], 1, 1))
        slot = raw.get('slot', 'local')
        days, budget = raw.get('retention_days', 90), raw.get('budget', 4096)
        require(identifier(slot) and number(days, 1, 3650) and number(budget, 512, 16384))
        require(isinstance(raw['projects'], dict))
        protected = base.parent.parent if base.parent.name.casefold() == 'plugin-data' else base
        policies = {}
        roots, bindings = [], set()
        for name, spec in raw['projects'].items():
            require(identifier(name) and isinstance(spec, dict) and not spec.keys() - {
                'root', 'files', 'board', 'tools', 'tasks', 'metadata_only'})
            root = directory(spec['root'])
            require(root != Path.home().resolve() and not overlaps(root, protected))
            require(not any(overlaps(root, old) for old in roots))
            roots.append(root)
            files = spec['files']
            require(isinstance(files, list) and len(files) <= 2000)
            for f in files:
                require(isinstance(f, str) and 0 < len(f) <= 240 and '\\' not in f and ':' not in f)
                require(not PureWindowsPath(f).drive and all(
                    part not in ('', '.', '..') and not part.endswith((' ', '.'))
                    for part in f.split('/')))
            require(len({s.casefold() for s in files}) == len(files))
            mode, meta = spec.get('tools', 'off'), spec.get('metadata_only', False)
            require(identifier(spec['board']) and mode in ('off', 'read', 'append'))
            require(type(meta) is bool and isinstance(spec.get('tasks', {}), dict))
            tasks = {}
            for task, workdir in spec.get('tasks', {}).items():
                require(identifier(task))
                work = directory(workdir, allow_missing=True)
                require(not any(overlaps(work, old) for old in bindings))
                bindings.add(work)
                tasks[task] = work
            db = base / f'ctx.{slot}.{name}.sqlite3'
            policies[name] = Policy(root, spec['board'], tuple(files), tasks, mode, meta,
                                    days, budget, db, name)
        for item in policies.values():
            board_dir = protected / 'kanban'
            if item.board != 'default':
                board_dir = board_dir / 'boards' / item.board
            for task, work in item.tasks.items():
                require(work != Path.home().resolve() and not overlaps(work, base))
                if overlaps(work, protected):
                    # A scratch workspace may bind a task, never become an index root.
                    require(work == board_dir / 'workspaces' / task)
                for root in roots:
                    if overlaps(work, root):
                        require(root == item.root and work.parent == root / '.worktrees')
    except (ValueError, TypeError, OSError, KeyError, RuntimeError, Denied) as exc:
        if isinstance(exc, Denied) and str(exc) == 'not_configured':
            raise
        raise Denied('invalid_config') from None
    require(identifier(project) and project in policies and policies[project].board == board,
            'scope_denied')
    return policies[project]
