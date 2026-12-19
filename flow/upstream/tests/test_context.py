import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import project_context as pc


class ContextTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.data = self.base / 'profile' / 'plugin-data' / 'project-context'
        self.data.mkdir(parents=True)
        self.root = self.base / 'repo'
        self.root.mkdir()
        self.spec = dict(root=str(self.root), board='main', files=['auth.py', 'README.md'])
        self.config = dict(version=1, projects={'pilot': self.spec})
        self.sync()

    def sync(self):
        (self.data / 'settings.json').write_text(json.dumps(self.config), encoding='utf8')

    def call(self, op, project='pilot', board='main', **kw):
        return pc.run(self.data, dict(op=op, project=project, board=board, **kw))

    def test_strict_settings_and_capabilities(self):
        self.assertTrue(hasattr(pc, 'run'), 'missing owner API')
        status = self.call('status')
        self.assertTrue(status['ok'], status)
        self.assertIn('fts5', status)
        self.assertEqual(status['tools'], 'off')
        self.assertEqual(self.call('status', board='other')['error'], 'scope_denied')
        self.assertEqual(self.call('status', project='../pilot')['error'], 'scope_denied')
        self.assertEqual(self.call('status', path='..')['error'], 'invalid_request')
        for change in [dict(version=2), dict(slot='../up'), dict(budget=True),
                       dict(budget=1), dict(typo=1), dict(retention_days=-1)]:
            with self.subTest(change=change), patch.dict(self.config, change):
                self.sync()
                self.assertEqual(self.call('status')['error'], 'invalid_config')
        for root in ['relative', str(self.base / 'profile'), str(self.base), str(Path.home())]:
            with self.subTest(root=root), patch.dict(self.spec, root=root):
                self.sync()
                self.assertEqual(self.call('status')['error'], 'invalid_config')
        (self.data / 'settings.json').write_text('{"version":2,"version":1,"projects":{}}')
        self.assertEqual(self.call('status')['error'], 'invalid_config')
        (self.data / 'settings.json').unlink()
        self.assertEqual(self.call('status')['error'], 'not_configured')

    def save(self, text, kind='decision', **fields):
        return self.call('save', text=text, kind=kind, source='review:17', **fields)

    def test_durable_scoped_journal(self):
        a = self.save('Keep strong typing')
        self.assertTrue(a['ok'], a)
        self.assertEqual(a['revision'], 1)
        self.assertEqual(self.save('bad', 'progress')['error'], 'task_required')
        b = self.save('wrote tests', 'progress', task='t_12')
        self.assertTrue(b['ok'], b)
        self.assertEqual(self.call('inspect', task='t_13')['items'], [])
        self.assertEqual(self.call('inspect', task='t_12')['items'][0]['id'], b['id'])
        one, = self.call('inspect')['items']
        self.assertEqual((one['id'], one['source'], one['actor'], one['text']),
                         (a['id'], 'review:17', 'owner', 'Keep strong typing'))
        self.assertIn('updated', one)
        self.assertEqual(self.call('status')['schema'], 2)
        self.assertEqual(len(list(self.data.glob('ctx.*.sqlite3'))), 1)

    def test_fail_closed_schema_and_expiry(self):
        with patch('time.time', return_value=100):
            self.assertTrue(self.save('old fact', 'memory')['ok'])
        self.assertEqual(self.call('inspect')['items'], [])
        self.assertTrue(self.save('new fact')['ok'])
        self.spec['board'] = 'new'
        self.sync()
        self.assertEqual(self.call('inspect', board='new')['error'], 'identity_mismatch')
        self.spec['board'] = 'main'
        self.sync()
        db = sqlite3.connect(next(self.data.glob('*.sqlite3')))
        try:
            db.execute('pragma user_version=99')
            self.assertEqual(self.save('never write')['error'], 'incompatible_schema')
            self.assertEqual(db.execute('pragma user_version').fetchone()[0], 99)
        finally:
            db.close()

    def test_secrets_refused_before_saving(self):
        for text in ['-----BEGIN PRIVATE KEY-----', 'password = x', 'client_secret: xyz',
                     'https://alice:pwd@site.test', 'Bearer ' + 'a'*24,
                     'ghp_' + 'b'*35, 'a@b.example', 'AKIA' + 'X'*16]:
            self.assertEqual(self.save(text)['error'], 'sensitive_input')
            self.assertEqual(self.call('save', kind='memory', text='ok', source=text)['error'],
                             'sensitive_input')
        self.assertFalse(self.call('inspect')['items'])

    def test_owner_control_with_optimistic_revision(self):
        a = self.save('draft', task='t_one')
        target = dict(id=a['id'], revision=1)
        self.assertFalse(self.call('delete', **target)['ok'])
        target['task'] = 't_one'
        changed = self.call('correct', **target, text='verified', source='issue:21')
        self.assertTrue(changed['ok'], changed)
        self.assertEqual(changed['revision'], 2)
        self.assertEqual(self.call('inspect', task='t_one')['items'][0]['text'], 'verified')
        self.assertEqual(self.call('delete', **target)['error'], 'conflict')
        target['revision'] = 2
        self.assertTrue(self.call('delete', **target)['ok'])
        self.assertFalse(self.call('inspect', task='t_one')['items'])

    def test_upgrade_preserves_v1(self):
        from project_context.store import V1, set_metadata, identity
        from project_context.config import load
        policy = load(self.data, 'pilot', 'main')
        db = sqlite3.connect(policy.db)
        try:
            for sql in V1:
                db.execute(sql)
            set_metadata(db, 'identity', identity(policy))
            db.execute("INSERT INTO journal VALUES (4,'','memory','legacy','doc','owner',1,1)")
            db.commit()
        finally:
            db.close()
        with patch('time.time', return_value=30):
            item, = self.call('inspect')['items']
            self.assertEqual((item['text'], item['revision']), ('legacy', 1))

    def test_separate_process_resume(self):
        args = dict(task='t_one', text='Tests green', source='job:7', next_step='review diff',
                    phase='review', expected=0)
        cp = self.call('checkpoint', **args)
        self.assertTrue(cp['ok'], cp)
        self.assertEqual(self.call('checkpoint', **args)['error'], 'conflict')
        self.assertIsNone(self.call('resume', task='t_two')['checkpoint'])
        req = dict(op='resume', task='t_one', project='pilot', board='main')
        child = subprocess.run([sys.executable, '-B', '-m', 'project_context', '--data',
                                str(self.data)], input=json.dumps(req), capture_output=True,
                               text=True, timeout=15)
        self.assertEqual(child.returncode, 0, child.stderr)
        current = json.loads(child.stdout)['checkpoint']
        self.assertEqual(current['next_step'], args['next_step'])
        self.assertEqual(current['phase'], 'review')
        self.assertEqual(current['id'], cp['id'])
        args.update(text='Review complete', phase='done', expected=cp['id'])
        second = self.call('checkpoint', **args)
        self.assertTrue(second['ok'], second)
        self.assertGreater(second['id'], cp['id'])
        self.assertEqual(self.call('resume', task='t_one')['checkpoint']['phase'], 'done')

    def test_allowlist_and_exclusion(self):
        blocked = ['.env', '.git/notes.md', 'node_modules/a.py', 'id_rsa.txt',
                   'docs/secrets.md', 'pwd.txt', 'auth.json', 'cert.pem', 'backup.db',
                   'config/local.toml', 'foo.txt', 'binary.py', 'large.md', 'hard.py']
        for name in blocked[:-1]:
            file = self.root / name
            file.parent.mkdir(exist_ok=True)
            file.write_text('nonpublic')
        (self.root / 'README.md').write_text('intro')
        (self.root / 'auth.py').write_text('def auth_user(): pass')
        (self.root / 'hidden.py').write_text('unlisted')
        (self.root / 'binary.py').write_bytes(b'a\x00b')
        (self.root / 'large.md').write_bytes(b'a' * 300000)
        (self.root / 'foo.txt').write_text('api_key = canary_leak')
        os.link(self.root / 'hidden.py', self.root / 'hard.py')
        self.spec['files'] += blocked
        self.sync()
        index = self.call('index')
        self.assertTrue(index['ok'], index)
        self.assertEqual(index['indexed'], 2, index)
        self.assertEqual(index['skipped'], len(blocked))
        data = next(self.data.glob('*.sqlite3')).read_bytes()
        for word in [b'canary', b'nonpublic', b'unlisted']:
            self.assertNotIn(word, data)
        self.assertIn(b'auth_user', data)
        self.spec['files'] = ['../other.py']
        self.sync()
        self.assertEqual(self.call('index')['error'], 'invalid_config')

    def test_reindex_prune_and_retention(self):
        path = self.root / 'README.md'
        path.write_text('remote zebra')
        first = self.call('index')
        self.assertTrue(first['ok'], first)
        self.assertEqual(first['indexed'], 1)
        self.assertEqual(self.call('index')['unchanged'], 1)
        path.unlink()
        self.assertEqual(self.call('index')['indexed'], 0)
        self.assertEqual(self.call('status')['files'], 0)
        path.write_text('second')
        with patch('time.time', return_value=10):
            self.assertEqual(self.call('index')['indexed'], 1)
        self.assertEqual(self.call('status')['files'], 0)

    def indexed(self):
        (self.root / 'auth.py').write_text('def refresh_cookie():\n    return True')
        (self.root / 'README.md').write_text('How to refresh the cookie cache.')
        self.assertEqual(self.call('index')['indexed'], 2)

    def test_ranked_retrieval_and_stale_suppression(self):
        self.indexed()
        req = dict(query='refresh_cookie')
        hit = self.call('search', **req)
        self.assertTrue(hit['ok'], hit)
        self.assertTrue(hit['untrusted'])
        self.assertEqual(hit['engine'], 'fts5' if self.call('status')['fts5'] else 'lexical')
        top = hit['items'][0]
        self.assertEqual((top['path'], top['line']), ('auth.py', 1))
        self.assertIn('return True', top['text'])
        self.assertEqual(len(top['digest']), 64)
        self.assertFalse(self.call('search', query='nonexistentXYZ')['items'])
        (self.root / 'auth.py').write_text('def refresh_cookie(): return False')
        result = self.call('search', **req)
        self.assertEqual([x['path'] for x in result['items']], ['README.md'])
        self.assertEqual(result['stale'], 1)
        self.spec['files'] = []
        self.sync()
        self.assertEqual(self.call('search', **req)['items'], [])

    def test_no_fts_fallback(self):
        self.indexed()
        with patch('project_context.core.fts_available', return_value=False):
            result = self.call('search', query='refreshCookie')
            self.assertTrue(result['ok'], result)
            self.assertEqual(result['engine'], 'lexical')
            self.assertEqual(result['items'][0]['path'], 'auth.py')

    def test_task_project_and_storage_isolation(self):
        self.save('orchid shared')
        self.save('orchid specific', task='t_12')
        self.save('orchid forbidden', task='t_13')
        hit = self.call('search', query='orchid', task='t_12')
        self.assertTrue(hit['ok'], hit)
        self.assertEqual([r['text'] for r in hit['items']], ['orchid specific', 'orchid shared'])
        self.assertEqual(len(self.call('search', query='orchid')['items']), 1)
        other = self.base / 'other'
        other.mkdir()
        self.config['projects']['second'] = dict(self.spec, root=str(other))
        self.sync()
        self.assertEqual(self.call('search', project='second', query='orchid', task='t_12')['items'], [])
        self.config['slot'] = 'scratch'
        self.sync()
        self.assertEqual(self.call('search', query='orchid')['items'], [])

    def test_budget_and_metadata(self):
        text = 'prefix kangaroo ' + ('é🥭 ' * 250) + 'end'
        self.assertTrue(self.save(text)['ok'])
        result = self.call('search', query='kangaroo', budget=512)
        self.assertTrue(result['ok'], result)
        self.assertLessEqual(len(json.dumps(result, separators=(',', ':')).encode()), 512)
        excerpt = result['items'][0]['text']
        self.assertIn('omitted', excerpt)
        self.assertTrue(excerpt.endswith('end'))
        self.assertFalse(self.call('search', query='kangaroo', budget=99999)['ok'])
        self.spec['metadata_only'] = True
        self.sync()
        self.indexed()
        self.assertEqual(self.call('search', query='refresh_cookie')['items'], [])
        self.assertNotIn('text', self.call('search', query='auth')['items'][0])
        self.assertNotIn('text', self.call('search', query='kangaroo')['items'][0])

    def test_public_handlers_with_additive_host_arguments(self):
        self.assertTrue(callable(getattr(pc, 'register', None)), 'native entry point')
        from project_context import native
        from types import SimpleNamespace
        tools = {}
        def capture(**kwargs):
            tools[kwargs['name']] = kwargs
        self.assertFalse(pc.register(object()))
        self.assertTrue(pc.register(SimpleNamespace(register_tool=capture)))
        self.assertEqual(set(tools), {'project_context_read', 'project_context_write'})
        read = tools['project_context_read']['handler']
        write = tools['project_context_write']['handler']
        status = dict(project='pilot', board='main', op='status')
        with patch.object(native, 'host', side_effect=ImportError()):
            self.assertEqual(json.loads(read(status))['error'], 'host_unavailable')
        work = self.base / 'work'
        work.mkdir()
        def invoke(fn, args, cwd=None, board='', task=''):
            with patch.object(native, 'host', return_value=(self.data, cwd or self.root, board, task)):
                return json.loads(fn(args, extra='future', task_id='not-a-board-id'))
        self.assertEqual(invoke(read, status)['error'], 'scope_denied')
        self.assertFalse(list(self.data.glob('*.sqlite3')))
        self.spec.update(tools='read', tasks={'t_1': str(work)})
        self.sync()
        self.assertTrue(invoke(read, status)['ok'])
        self.assertFalse(invoke(read, status, board='unrelated')['ok'])
        self.assertFalse(invoke(read, status, cwd=work)['ok'])
        self.assertFalse(invoke(read, dict(status, op='inspect'))['ok'])
        save = dict(status, op='save', kind='progress', text='fixture', task='t_1', source='task:1')
        self.assertFalse(invoke(write, save, work)['ok'])
        self.spec['tools'] = 'append'
        self.sync()
        self.assertFalse(invoke(write, save)['ok'])
        self.assertFalse(invoke(write, save, work, 'main', 't_other')['ok'])
        self.assertFalse(invoke(read, save, work)['ok'])
        self.assertFalse(invoke(write, dict(save, op='delete'), work)['ok'])
        self.assertTrue(invoke(write, save, work, 'main', 't_1')['ok'])
        result = invoke(read, dict(status, op='search', query='fixture', task='t_1'), work)
        self.assertEqual(result['items'][0]['actor'], 'agent')
        self.assertFalse(invoke(write, dict(save, task=''))['ok'])
        self.assertFalse(invoke(read, dict(status, op='search', query='fixture'))['items'])
        self.spec['metadata_only'] = True
        self.sync()
        self.assertFalse(invoke(write, save, work)['ok'])
        self.assertFalse(invoke(read, dict(status, task='t_1', op='resume'), work)['ok'])

    def test_retired_workspace_does_not_lock_owner_out(self):
        work = self.base / 'temp-task'
        work.mkdir()
        self.spec.update(tasks={'t_old': str(work)})
        self.sync()
        self.assertTrue(self.save('completed', task='t_old')['ok'])
        work.rmdir()
        scopes = self.call('scopes')
        self.assertTrue(scopes['ok'], scopes)
        self.assertEqual(scopes['items'], [{'task': 't_old', 'count': 1}])
        self.assertTrue(self.call('inspect', task='t_old')['ok'])

    def test_identifiers_and_config_are_not_a_secret_channel(self):
        fake = 'ghp_' + 'f'*36
        self.assertFalse(self.save('summary', task=fake)['ok'])
        self.spec['board'] = fake
        self.sync()
        self.assertFalse(self.call('status', board=fake)['ok'])

    def test_cross_project_binding_rejected(self):
        other = self.base / 'second'
        other.mkdir()
        sub = other / 'sub'
        sub.mkdir()
        self.spec['tasks'] = {'t1': str(sub)}
        self.config['projects']['second'] = dict(root=str(other), board='main', files=[])
        self.sync()
        self.assertEqual(self.call('status').get('error'), 'invalid_config')

    def test_checkpoint_rollback_on_crash(self):
        args = dict(task='t_1', text='A', phase='working', source='run:1', expected=0,
                    next_step='next')
        saved = self.call('checkpoint', **args)
        code = ("import os,sys,sqlite3; db=sqlite3.connect(sys.argv[1]); "
                "db.execute('BEGIN IMMEDIATE'); db.execute('DELETE FROM journal'); "
                "os._exit(42)")
        proc = subprocess.run([sys.executable, '-B', '-c', code,
                               str(next(self.data.glob('*.sqlite3')))], timeout=10)
        self.assertEqual(proc.returncode, 42)
        self.assertEqual(self.call('resume', task='t_1')['checkpoint']['id'], saved['id'])

    def test_competing_checkpoint_writers(self):
        from concurrent.futures import ThreadPoolExecutor
        def save(i):
            return self.call('checkpoint', task='t_1', text=str(i), phase='working',
                             source='task:1', next_step='test', expected=0)
        with ThreadPoolExecutor(max_workers=3) as pool:
            result = list(pool.map(save, range(3)))
        self.assertEqual(sum(x['ok'] for x in result), 1)
        self.assertEqual([x['error'] for x in result if not x['ok']], ['conflict'] * 2)

    def test_demo_contract(self):
        demo = subprocess.run([sys.executable, '-B', 'demo.py'], text=True,
                              capture_output=True, timeout=20)
        self.assertEqual(demo.returncode, 0, demo.stderr)
        result = json.loads(demo.stdout)
        self.assertEqual(result['top'], 'pricing.py')
        self.assertEqual(result['restored'], 'review')
        self.assertEqual(result['skipped'], 1)
        self.assertTrue(result['cleaned'])

    def test_checkpoint_fits_future_resume(self):
        from project_context import native
        work = self.base / 'task'
        work.mkdir()
        self.spec.update(tools='append', tasks={'t_1': str(work)})
        self.config['budget'] = 512
        self.sync()
        scope = dict(board='main', project='pilot', task='t_1')
        req = dict(scope, op='checkpoint', expected=0, text='pass', next_step='review',
                   source='check:1', phase='review')
        with patch.object(native, 'host', return_value=(self.data, work, 'main', 't_1')):
            head = json.loads(native.invoke(req, True))
            self.assertTrue(head['ok'], head)
            large = dict(req, expected=head['id'], text='猫' * 220)
            result = json.loads(native.invoke(large, True))
            self.assertEqual(result, dict(ok=False, error='budget_exceeded'))
            restored = native.invoke(dict(scope, op='resume'), False)
            self.assertLessEqual(len(restored), 512)
            self.assertEqual(json.loads(restored)['checkpoint']['id'], head['id'])

    def test_checkpoint_revalidates_stored_payload(self):
        saved = self.call('checkpoint', task='t_1', expected=0, phase='review',
                          source='task:1', text='passed', next_step='read')
        self.assertTrue(saved['ok'], saved)
        db = sqlite3.connect(next(self.data.glob('*.sqlite3')))
        self.addCleanup(db.close)
        prior = dict(phase='review', text='passed', next_step='review')
        for payload, error in [(dict(prior, text='password: sample'), 'sensitive_input'),
                               (dict(prior, id=123), 'invalid_request')]:
            with self.subTest(error=error):
                db.execute('UPDATE journal SET text=?', (json.dumps(payload),))
                db.commit()
                self.assertEqual(self.call('resume', task='t_1'), dict(ok=False, error=error))
        # Owner can still remove an unsafe legacy head by its true id and revision.
        self.assertTrue(self.call('delete', task='t_1', id=saved['id'], revision=1)['ok'])

    def test_profile_binding_only_for_matching_kanban_scratch(self):
        profile = self.data.parent.parent
        kanban = profile / 'kanban'
        for board, target in [('default', kanban / 'workspaces' / 't_1'),
                              ('main', kanban / 'boards' / 'main' / 'workspaces' / 't_1')]:
            self.spec['board'] = board
            for wrong in [profile / 'sessions', profile / 'plugins', target.parent / 't_2',
                          kanban / 'boards' / 'sibling' / 'workspaces' / 't_1']:
                with self.subTest(board=board, wrong=wrong):
                    self.spec['tasks'] = {'t_1': str(wrong)}
                    self.sync()
                    self.assertEqual(self.call('status', board=board).get('error'), 'invalid_config')
            self.spec['tasks'] = {'t_1': str(target)}
            self.config['slot'] = board
            self.sync()
            self.assertTrue(self.call('status', board=board)['ok'])

    def test_frequent_symbol_cannot_crowd_out_other_sources(self):
        (self.root / 'auth.py').write_text('def rotate_cache(): pass\n' * (32 * 85))
        (self.root / 'README.md').write_text('When to rotate cache.')
        self.assertEqual(self.call('index')['indexed'], 2)
        for engine in [True, False]:
            with self.subTest(fts=engine), patch('project_context.core.fts_available', return_value=engine):
                result = self.call('search', query='rotate_cache', limit=2)
                self.assertEqual([r['path'] for r in result['items']], ['auth.py', 'README.md'])

    def test_partial_registration_is_inert(self):
        from types import SimpleNamespace
        for failure in (ValueError, RuntimeError):
            with self.subTest(failure=failure):
                tools = []

                def partial(**spec):
                    if tools:
                        raise failure('host refused tool')
                    tools.append(spec)

                self.assertFalse(pc.register(SimpleNamespace(register_tool=partial)))
                answer = tools[0]['handler'](dict(project='pilot', board='main', op='status'))
                self.assertEqual(json.loads(answer), dict(ok=False, error='host_unavailable'))
                self.assertFalse(list(self.data.glob('*.sqlite3')))

    def test_cloud_credentials_excluded_everywhere(self):
        for field in ('AWS_SECRET_ACCESS_KEY', 'AccountKey', 'accessKey', 'SecretAccessKey',
                      'SharedAccessSignature', 'aws_session_token'):
            with self.subTest(field=field):
                example = field + ' = ' + 'sample' * 4
                self.assertEqual(self.save(example), dict(ok=False, error='sensitive_input'))
                (self.root / 'auth.py').write_text(example)
                self.assertEqual(self.call('index')['indexed'], 0)
        self.assertFalse(b'samplesample' in next(self.data.glob('*.sqlite3')).read_bytes())
