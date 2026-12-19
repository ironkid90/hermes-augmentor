"""Self-checking demo; always works on disposable data. Run from the distribution root."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from project_context import register, run


def expect(ok, label):
    if not ok:
        raise RuntimeError(label)


def demo(with_host):
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        base = Path(tmp).resolve()
        profile, root, work = base / 'profile', base / 'shop', base / 'work'
        data = profile / 'plugin-data' / 'project-context'
        for directory in (data, root, work):
            directory.mkdir(parents=True)
        (root / 'pricing.py').write_text('def round_invoice(cents):\n    return round(cents)\n')
        (root / 'README.md').write_text('How to round an invoice.')
        (root / 'fixture.txt').write_text('password = demo-only')
        config = dict(version=1, projects={'shop': dict(root=str(root), tools='append',
                      files=['pricing.py', 'README.md', 'fixture.txt'], board='demo',
                      tasks={'t_sample': str(work)})})
        (data / 'settings.json').write_text(json.dumps(config), encoding='utf8')
        scope = dict(project='shop', board='demo')
        task = dict(scope, task='t_sample')

        def owner(op, **args):
            result = run(data, dict(scope, op=op, **args))
            expect(result['ok'], str(result))
            return result

        index = owner('index')
        expect((index['indexed'], index['skipped']) == (2, 1), 'secret exclusion')
        decision = owner('save', kind='decision', text='Use integer cents', source='ADR:3')
        checkpoint = dict(task, op='checkpoint', expected=0, text='Fixture passed', phase='review',
                          next_step='Confirm rounding policy', source='tests:sample')
        query = dict(task, op='search', query='round_invoice', budget=900)
        if with_host:
            # Test adapter calls with the installed public SDK, NOT a live session or board.
            os.environ.update(HERMES_HOME=str(profile), TERMINAL_CWD=str(work),
                              HERMES_KANBAN_BOARD='demo', HERMES_KANBAN_TASK='t_sample')
            from hermes_constants import get_hermes_home
            from agent.runtime_cwd import resolve_agent_cwd
            from plugins.plugin_storage import plugin_data_dir as host_data_dir
            expect(host_data_dir('project-context').resolve() == data, 'host storage not isolated')
            expect(resolve_agent_cwd().resolve() == work, 'host cwd not bound')
            tools = {}

            def capture(**spec):
                expect(spec['check_fn'](), 'missing host surface')
                tools[spec['name']] = spec['handler']

            expect(register(SimpleNamespace(register_tool=capture)), 'registration failed')
            read = tools['project_context_read']
            write = tools['project_context_write']
            found = json.loads(read(query))
            saved = json.loads(write(checkpoint))
            expect(not json.loads(read(dict(query, task='t_other')))['ok'], 'task mismatch')
            expect(not json.loads(write(checkpoint))['ok'], 'stale write accepted')
        else:
            found, saved = run(data, query), run(data, checkpoint)
        expect(found['ok'] and saved['ok'], str((found, saved)))
        top = found['items'][0]
        expect(top['path'] == 'pricing.py', 'ranking')
        expect(owner('search', query='integer cents', task='t_sample')['items'][0]['id']
               == decision['id'], 'shared decision')
        expect(owner('resume', task='t_other')['checkpoint'] is None, 'isolation')
        proc = subprocess.run([sys.executable, '-B', '-m', 'project_context', '--data', str(data)],
                              input=json.dumps(dict(task, op='resume')), capture_output=True,
                              cwd=Path(__file__).resolve().parent, check=True, text=True, timeout=15)
        restored = json.loads(proc.stdout)['checkpoint']
        expect(restored['id'] == saved['id'] and restored['phase'] == 'review', 'restart')
        owner('delete', id=decision['id'], revision=1)
        remaining = owner('search', query='integer cents')['items']
        expect(not owner('inspect')['items'] and [r.get('path') for r in remaining] == ['pricing.py'],
               'forget only the decision, not matching code')
        result = dict(python=sys.version.split()[0], sqlite=sqlite3.sqlite_version,
                      schema=owner('status')['schema'], host_helpers=with_host,
                      indexed=index['indexed'], skipped=index['skipped'], engine=found['engine'],
                      top=top['path'], line=top['line'], restored=restored['phase'],
                      actor=restored['actor'], decision_deleted=True, isolated=True)
    result['cleaned'] = not base.exists()
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', action='store_true', help='also require Hermes on Python import path')
    demo(parser.parse_args().host)
