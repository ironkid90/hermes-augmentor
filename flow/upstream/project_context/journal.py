"""Task journal, explicit corrections, and compare-and-swap recovery heads."""
import json
from .config import number, require, unique
from .safety import clean


def validated_payload(fields):
    require(isinstance(fields, dict) and fields.keys() == {'phase', 'text', 'next_step'})
    phase = fields['phase']
    require(phase in ('plan', 'working', 'blocked', 'review', 'done'))
    return dict(phase=phase, text=clean(fields['text'], 1024),
                next_step=clean(fields['next_step'], 512))


def append(db, task, kind, text, source, actor, now):
    require(db.execute('SELECT count(*) FROM journal').fetchone()[0] < 5000, 'journal_full')
    cursor = db.execute("""INSERT INTO journal(task,kind,text,source,actor,created,updated)
                           VALUES(?,?,?,?,?,?,?)""", (task, kind, text, source, actor, now, now))
    return dict(id=cursor.lastrowid, revision=1)


def checkpoint(db, task, req, actor, now, resume):
    require(task, 'task_required')
    row = db.execute("SELECT * FROM journal WHERE kind='checkpoint' AND task=?", (task,)).fetchone()
    if resume:
        require(not req)
        if not row:
            return dict(checkpoint=None)
        record = dict(row)
        clean(record['source'], 128)
        require(record['actor'] in ('owner', 'agent'))
        record.update(validated_payload(json.loads(record.pop('text'), object_pairs_hook=unique)))
        return dict(checkpoint=record, untrusted=True)
    require(req.keys() == {'expected', 'phase', 'text', 'next_step', 'source'})
    require(number(req['expected'], 0, 2**63-1))
    require(req['expected'] == (row['id'] if row else 0), 'conflict')
    source = clean(req['source'], 128)
    payload = validated_payload({k: req[k] for k in ('phase', 'text', 'next_step')})
    if row:
        db.execute('DELETE FROM journal WHERE id=?', (row['id'],))
    return append(db, task, 'checkpoint', json.dumps(payload, ensure_ascii=False), source, actor, now)


def change(db, task, op, req, now):
    key = req.pop('id', None)
    revision = req.pop('revision', None)
    require(number(key, 1, 2**63-1) and number(revision, 1, 2**63-1))
    scope = (key, task, revision)
    if op == 'delete':
        require(not req)
        result = db.execute('DELETE FROM journal WHERE id=? AND task=? AND revision=?', scope)
        require(result.rowcount == 1, 'conflict')
        return dict(deleted=key)
    require(req.keys() == {'text', 'source'})
    values = (clean(req['text'], 4096), clean(req['source'], 128), now)
    result = db.execute("""UPDATE journal SET text=?,source=?,updated=?,actor='owner',
                           revision=revision+1 WHERE id=? AND task=? AND revision=?
                           AND kind!='checkpoint'""", values + scope)
    require(result.rowcount == 1, 'conflict')
    return dict(id=key, revision=revision+1)
