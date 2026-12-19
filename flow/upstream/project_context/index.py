"""Incremental index of explicit relative paths. Never import or execute user code."""
from hashlib import sha256
import os
from pathlib import Path
import re
import stat

from .config import linked, require
from .safety import sensitive
from .store import get_metadata, set_metadata

FILE_MAX = 256 * 1024
TOTAL_MAX = 16 * 1024 * 1024
ALLOWED = set('py pyi md rst txt js jsx ts tsx css html sql go rs java cs c h cpp hpp rb'.split())
IGNORE = set('build dist target vendor node_modules venv __pycache__ coverage out config'.split())
BLOCK = re.compile(r'secret|password|credential|passwd|private[-_]?key|id_(rsa|ed25519|dsa)|'
                   r'(^|[. _-])(env|key|authdata|token|keys|pwd|cookies?|backup|credentials?)($|[. _-])|'
                   r'^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)', re.I)
SYMBOL = re.compile(r'^\s*(?:(?:export|public|async|pub|default|static)\s+)*'
                    r'(?:class|def|fn|func|function|interface|struct|type|const)\s+(\w+)', re.M)
WORD = re.compile(r'[^\W_]+')
CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')


def terms(text):
    return WORD.findall(CAMEL.sub(' ', text).casefold())


def snapshot(root, name):
    """Return verified (digest, text, bytes) or None. Treat mutable roots as untrusted data."""
    if Path(name).suffix[1:].lower() not in ALLOWED or sensitive(name):
        return None
    try:
        path = root
        for part in name.split('/'):
            if (not part or part.startswith('.') or part.casefold() in IGNORE or BLOCK.search(part)
                    or ':' in part or '\\' in part or '~' in part):
                return None
            path = path / part
            info = path.lstat()
            if linked(info):
                return None
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > FILE_MAX
                or path.resolve(strict=True) != path or not path.is_relative_to(root)):
            return None
        with path.open('rb') as f:
            opened = os.fstat(f.fileno())
            if not os.path.samestat(info, opened) or opened.st_nlink != 1:
                return None
            raw = f.read(FILE_MAX + 1)
        if len(raw) > FILE_MAX or b'\0' in raw:
            return None
        text = raw.decode('utf-8-sig')
        if sensitive(text) or any(len(line) > 4096 for line in text.splitlines()):
            return None
        return sha256(raw).hexdigest(), text, len(raw)
    except (OSError, UnicodeError, ValueError, RuntimeError):
        return None


def chunks(text, metadata):
    if metadata:
        yield 1, 1, '', ''
        return
    lines = text.splitlines() or ['']
    for start in range(0, len(lines), 32):
        block = lines[start:start+32]
        body = '\n'.join(block)
        symbols = ' '.join(SYMBOL.findall(body))
        yield start + 1, start + len(block), symbols, ' '.join(terms(body))


def reconcile(db, policy):
    # Revoke stale paths immediately, even if the operator has not reindexed yet.
    mode = ['terms-v1', policy.metadata_only]
    if get_metadata(db, 'index_mode') != mode:
        db.execute('DELETE FROM files')
        set_metadata(db, 'index_mode', mode)
    allowed = set(policy.files)
    obsolete = [(r[0],) for r in db.execute('SELECT path FROM files') if r[0] not in allowed]
    db.executemany('DELETE FROM files WHERE path=?', obsolete)


def index(db, policy, now):
    total = count = unchanged = 0
    for name in policy.files:
        item = snapshot(policy.root, name)
        if item is None:
            db.execute('DELETE FROM files WHERE path=?', (name,))
            continue
        digest, text, size = item
        total += size
        require(total <= TOTAL_MAX, 'index_capacity')
        count += 1
        hit = db.execute('UPDATE files SET indexed=? WHERE path=? AND digest=?', (now, name, digest))
        if hit.rowcount:
            unchanged += 1
            continue
        db.execute('DELETE FROM files WHERE path=?', (name,))
        key = db.execute('INSERT INTO files(path,digest,indexed) VALUES(?,?,?)',
                         (name, digest, now)).lastrowid
        db.executemany('INSERT INTO chunks VALUES(?,?,?,?,?)',
                       ((key, *row) for row in chunks(text, policy.metadata_only)))
        require(db.execute('SELECT count(*) FROM chunks').fetchone()[0] <= 20000, 'index_capacity')
    return dict(indexed=count, skipped=len(policy.files)-count, unchanged=unchanged)
