"""Focused harness checks, not part of the 21 launcher acceptance tests."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import check_lifecycle as suite


class FixtureContract(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        # A decoy default home. No settings, private data or secrets may be copied.
        self.source = self.root / 'hermes'
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.root),
                                    HERMES_HOME=str(self.source),
                                    AUGMENTOR_ISOLATED='1',
                                    AUGMENTOR_CONFIRM='inherited-test-value'))
        self.work = self.root / 'workspace'
        self.work.mkdir()
        self.source.mkdir()
        (self.source / 'config.yaml').write_text('plugins: {}')
        for name in suite.AUGMENTOR_PLUGINS:
            for sub in ('plugins', 'plugin-data'):
                d = self.source / sub / name
                d.mkdir(parents=True)
                (d / ('__init__.py' if sub == 'plugins' else 'settings.json')).write_bytes(b'{}')
                (d / '__pycache__').mkdir()
        (self.source / '.env').touch()
        (self.source / 'sessions').mkdir()
        (self.source / 'sessions' / 'ignore').touch()
        self.enterContext(patch.object(suite, 'WORKSPACE', self.work))
        self.enterContext(patch.object(suite, 'LIVE_HOME', self.source))
        self.enterContext(patch.object(tempfile, 'tempdir', str(self.root)))
        self.addCleanup(unittest.doModuleCleanups)

    def test_clean_start_and_end(self):
        suite.setUpModule()
        home = suite.ISOLATED
        self.assertIn('trial', home.name)
        self.assertNotEqual(home.resolve(), self.source)
        self.assertTrue(suite.trial_home_usable(home))
        self.assertEqual({p.name for p in home.iterdir()}, {'config.yaml', 'plugins'})
        self.assertEqual(json.loads((home / 'config.yaml').read_bytes()), {
            '_config_version': 58,
            'plugins': {'enabled': ['project-context', 'project-flow', 'redteam-ops', 'hermes-plus-plus']},
            'platform_toolsets': {'cli': ['project_flow', 'project_context', 'redteam_ops', 'hermes_plus_plus', 'kanban', 'delegation']},
        })
        self.assertFalse((home / 'plugin-data').exists())
        self.assertFalse((home / '.env').exists())
        self.assertFalse((home / 'sessions/ignore').exists())
        self.assertFalse(list(home.rglob('__pycache__')))
        unittest.doModuleCleanups()
        self.assertFalse(home.exists(), 'suite left its trial home behind')
        self.assertEqual(list(self.work.iterdir()), [])

    def test_no_default_home_required(self):
        missing = self.root / 'absent'
        with patch.object(suite, 'LIVE_HOME', missing):
            suite.setUpModule()
            self.assertTrue(suite.trial_home_usable(suite.ISOLATED))
        self.assertFalse(missing.exists())

    def test_partial_preexisting_home_preserved(self):
        legacy = self.work / 'trial-lifecycle'
        legacy.mkdir()
        marker = legacy / 'owner'
        marker.touch()
        suite.setUpModule()
        self.assertTrue(marker.exists(), 'suite deleted an unowned directory')
        self.assertNotEqual(suite.ISOLATED, legacy)
        unittest.doModuleCleanups()
        self.assertEqual(list(legacy.iterdir()), [marker])

    def test_tamper_never_writes_source_even_on_failure(self):
        suite.setUpModule()
        rel = 'plugins/project-flow/__init__.py'
        original = (suite.ISOLATED / rel).read_bytes()
        def stop_at_launch(*args, **kwargs):
            self.assertEqual((self.source / rel).read_bytes(), b'{}')
            self.assertEqual((suite.ISOLATED / rel).read_bytes(), original + b'\n# tamper probe\n')
            self.assertEqual(kwargs['env']['HERMES_HOME'], str(suite.ISOLATED))
            self.assertEqual(kwargs['env']['AUGMENTOR_ISOLATED'], '1')
            raise InterruptedError
        with patch.object(suite.subprocess, 'run', side_effect=stop_at_launch):
            with self.assertRaises(InterruptedError):
                suite.LifecycleLauncher('test_pin_tamper_detected').test_pin_tamper_detected()
        self.assertEqual((suite.ISOLATED / rel).read_bytes(), original)

    def test_refusal_probes_cannot_inherit_confirmation_or_live_home(self):
        suite.setUpModule()
        for check in ('test_execute_without_confirmation_refused',
                      'test_execute_without_confirmation_uninstall_refused',
                      'test_home_without_isolation_flag_refused'):
            with self.subTest(check=check), patch.object(suite.subprocess, 'run', side_effect=InterruptedError) as run:
                with self.assertRaises(InterruptedError):
                    getattr(suite.LifecycleLauncher(check), check)()
                env = run.call_args.kwargs['env']
                self.assertFalse('AUGMENTOR_CONFIRM' in env, 'inherited confirmation')
                self.assertEqual(env['HERMES_HOME'], str(suite.ISOLATED))
                self.assertEqual(env.get('AUGMENTOR_ISOLATED'), None if 'flag' in check else '1')

    def test_outputs_are_private(self):
        suite.setUpModule()
        for args in [('diagnose',), ('backup',), ('backup', '--full'), ('restore', '--source', 'not-a-snapshot')]:
            with self.subTest(args=args), patch.object(suite.subprocess, 'run', side_effect=InterruptedError) as run:
                with self.assertRaises(InterruptedError):
                    suite.invoke(*args)
                cmd = Path(run.call_args.kwargs['cwd']) / run.call_args.args[0][3]
                self.assertTrue(cmd.is_relative_to(suite.ISOLATED.parent))
                self.assertEqual(cmd.read_bytes(), suite.LAUNCHER.read_bytes())

    def test_child_scratch_and_codex_home_are_private(self):
        suite.setUpModule()
        with patch.dict(os.environ, CODEX_HOME=str(self.source), EXAMPLE_API_KEY='not-for-child'), \
                patch.object(suite.subprocess, 'run', side_effect=InterruptedError) as run:
            with self.assertRaises(InterruptedError):
                suite.invoke('codex-check')
        env = run.call_args.kwargs['env']
        self.assertNotIn('EXAMPLE_API_KEY', env)
        for key in ('CODEX_HOME', 'TMP', 'TEMP', 'TMPDIR'):
            path = Path(env[key])
            self.assertTrue(path.is_dir() and path.resolve().is_relative_to(suite.ISOLATED.parent), key)
        unittest.doModuleCleanups()
        self.assertFalse(suite.ISOLATED.parent.exists())

    def test_doctor_has_keyless_private_home(self):
        suite.setUpModule()
        original = (suite.ISOLATED / 'config.yaml').read_bytes()
        with patch.dict(os.environ, EXAMPLE_API_KEY='not-for-child'), \
                patch.object(suite.subprocess, 'run', side_effect=InterruptedError) as run:
            with self.assertRaises(InterruptedError):
                suite.invoke('diagnose')
        env = run.call_args.kwargs['env']
        home = Path(env['HERMES_HOME'])
        self.assertNotEqual(home, suite.ISOLATED)
        self.assertTrue(home.is_relative_to(suite.ISOLATED.parent))
        self.assertEqual(env['HERMES_KANBAN_HOME'], str(home))
        self.assertEqual(env['AUGMENTOR_ISOLATED'], '1')
        self.assertNotIn('EXAMPLE_API_KEY', env)
        self.assertEqual((home / '.env').read_bytes(), b'')
        self.assertIn('127.0.0.1', (home / 'config.yaml').read_text())
        self.assertFalse((home / 'plugin-data').exists())
        self.assertFalse((suite.ISOLATED / '.env').exists())
        self.assertEqual((suite.ISOLATED / 'config.yaml').read_bytes(), original)
        for name in suite.AUGMENTOR_PLUGINS:
            self.assertTrue((home / 'plugins' / name / '__init__.py').is_file())
        unittest.doModuleCleanups()
        self.assertFalse(home.exists())

    def test_setup_failure_cleanup(self):
        with patch.dict(suite.RELEASES, {'project-flow': self.source / 'plugins/project-flow'}), \
                self.assertRaisesRegex(RuntimeError, 'project-flow.*release'):
            suite.setUpModule()
        unittest.doModuleCleanups()
        self.assertEqual(list(self.work.iterdir()), [])
        self.assertEqual(set(self.root.iterdir()), {self.work, self.source})

    def test_workspace_fallback_cleanup(self):
        self.work.rmdir()
        self.work.touch()  # cannot create a directory beneath this path
        suite.setUpModule()
        self.assertTrue(suite.trial_home_usable(suite.ISOLATED))
        self.assertTrue(suite.ISOLATED.is_relative_to(self.root))
        self.assertFalse(suite.ISOLATED.is_relative_to(self.work))
        unittest.doModuleCleanups()
        self.assertEqual(set(self.root.iterdir()), {self.work, self.source})


if __name__ == '__main__':
    unittest.main(verbosity=2)
