"""Scoped lexical retrieval. Recheck sources before releasing untrusted evidence."""
import json
import sqlite3
from .config import number, require
from .index import snapshot, terms
from .safety import clean, sensitive


def wire(obj):
    # ASCII JSON: byte count equals length, including all keys and escape sequences.
    return json.dumps(obj, separators=(',', ':'), ensure_ascii=True)


def candidates(db, task):
    for row in db.execute("""SELECT * FROM journal WHERE task IN ('', ?)
                             AND kind!='checkpoint' ORDER BY id DESC""", (task,)):
        if not sensitive(row['text']) and not sensitive(row['source']):
            yield dict(row), '', '', ' '.join(terms(row['text']))
    rows = db.execute("""SELECT path,digest,indexed,line,end_line,symbols,terms
                         FROM chunks JOIN files ON file_id=files.id ORDER BY path,line""")
    for row in rows:
        item = dict(row)
        item['kind'] = 'file'
        body = item.pop('terms')
        symbols = ' '.join(terms(item.pop('symbols')))
        yield item, ' '.join(terms(item['path'])), symbols, body


def ranked(db, task, words, fts):
    # Durable terms; only materialize a temporary FTS index within the caller's scope.
    entries = []
    wanted = set(words)
    if fts:
        db.execute('CREATE VIRTUAL TABLE temp.hits USING fts5(path,symbols,body)')
    for item, path, symbols, body in candidates(db, task):
        matched = wanted.intersection((path + ' ' + symbols + ' ' + body).split())
        if not matched:
            continue
        score = (len(matched), len(wanted.intersection(symbols.split())),
                 len(wanted.intersection(path.split())), bool(item.get('task')))
        entries.append((score, item))
        if fts:
            db.execute('INSERT INTO hits(rowid,path,symbols,body) VALUES(?,?,?,?)',
                       (len(entries), path, symbols, body))
    scores = {}
    if fts:
        query = ' OR '.join('"' + w + '"' for w in words)
        scores = dict(db.execute('SELECT rowid, -bm25(hits,3,5,1) FROM hits WHERE hits MATCH ?',
                                 (query,)))
    order = sorted(range(len(entries)), key=lambda i: (entries[i][0], scores.get(i+1, 0)),
                   reverse=True)
    return [entries[i][1] for i in order]


def fit(item, room):
    if len(wire(item)) <= room:
        return item
    if not item.get('text'):
        return None
    # Adapted from compressForContext (see NOTICE). Bound escaped bytes, not lines.
    text = item['text']
    low, high, best = 1, len(text)//2, None
    while low <= high:
        size = (low + high)//2
        marker = f'...[{len(text)-2*size} characters omitted]...'
        cut = dict(item, text=text[:size] + marker + text[-size:])
        if len(wire(cut)) <= room:
            best = cut
            low = size + 1
        else:
            high = size - 1
    return best


def search(db, policy, task, req, fts):
    query = clean(req.pop('query', ''), 256)
    budget = req.pop('budget', policy.budget)
    limit = req.pop('limit', 6)
    words = list(dict.fromkeys(terms(query)))
    require(not req and 1 <= len(words) <= 16 and number(limit, 1, 10)
            and number(budget, 512, policy.budget))
    try:
        rows = ranked(db, task, words, fts)
    except sqlite3.OperationalError:
        if not fts:
            raise
        fts = False
        rows = ranked(db, task, words, False)
    out = dict(engine='fts5' if fts else 'lexical', items=[], stale=0, untrusted=True,
               budget=budget, truncated=False)
    seen = set()
    for row in rows:
        if row['kind'] == 'file' and row['path'] in seen:
            continue
        # Cap distinct file probes, not matching chunks of a single file.
        if len(out['items']) == limit or len(seen) >= 80:
            out['truncated'] = True
            break
        if row['kind'] == 'file':
            path = row['path']
            seen.add(path)
            current = snapshot(policy.root, path) if path in policy.files else None
            if not current or current[0] != row['digest']:
                out['stale'] += 1
                db.execute('DELETE FROM files WHERE path=?', (path,))
                continue
            if not policy.metadata_only:
                row['text'] = '\n'.join(current[1].splitlines()[row['line']-1:row['end_line']])
        elif policy.metadata_only:
            row.pop('text')
            row.pop('source')
        room = budget - len(wire(dict(ok=True, **out))) - 3  # comma + stale count growth
        fitted = fit(row, room)
        if fitted != row:
            out['truncated'] = True
        if fitted:
            out['items'].append(fitted)
    require(len(wire(dict(ok=True, **out))) <= budget, 'budget_exceeded')
    return out
