"""Windows launcher acceptance. Run with the pinned Python -B check_lifecycle.py.

Each run owns its trial-lifecycle, launcher copy, snapshots and logs. Use the
kit's dist packages, or the same pinned code from the installation when run
as a standalone script. Never clone operator configuration or plugin data.
"""
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

LAUNCHER = Path(os.environ['LOCALAPPDATA']) / 'HermesAugmentor/augmentor.cmd'
WORKSPACE = Path(__file__).resolve().parent
ISOLATED: Path  # assigned by setUpModule, never an existing rehearsal
LIVE_HOME = Path(os.environ['LOCALAPPDATA']) / 'hermes'
RELEASES = {
    'project-context': WORKSPACE / 'dist/ctx/project_context',
    'project-flow': WORKSPACE / 'dist/flow/project_flow',
    'redteam-ops': WORKSPACE / 'dist/redteam/redteam_ops',
    'hermes-plus-plus': WORKSPACE / 'dist/modes/hermes_plus_plus',
}
# A partial or broken kit must fail, not silently substitute a different source.
if not os.path.lexists(WORKSPACE / 'dist'):
    RELEASES = {name: LIVE_HOME / 'plugins' / name for name in RELEASES}
AUGMENTOR_PLUGINS = tuple(RELEASES)
EMPTY_PROFILE_DIRS = ('cron', 'hooks', 'logs', 'memories', 'sessions', 'skills',
                      'cache', 'backups', 'audio_cache', 'image_cache')


def invoke(*args, live=False, home=None, isolated=True, worker=False):
    """Default to the disposable copy. Never inherit consent or isolation flags."""
    env = os.environ.copy()
    env.pop('AUGMENTOR_CONFIRM', None)
    env.pop('AUGMENTOR_ISOLATED', None)
    if live:
        if args not in [('health',), ('status',), ('stop',), ('compat',)]:
            raise ValueError('Only read-only checks are allowed live')
        env['HERMES_HOME'] = str(LIVE_HOME)
    else:
        if home is not None and args != ('health',):
            raise ValueError('Only health may probe other home paths')
        if not trial_home_usable(ISOLATED):
            raise RuntimeError('Lost disposable home')
        # No caller credentials, profile overrides or worker state in a trial.
        windows = ('LOCALAPPDATA APPDATA USERPROFILE HOMEDRIVE HOMEPATH USERNAME '
                   'WINDIR SYSTEMROOT SYSTEMDRIVE PATH PATHEXT COMSPEC PROGRAMFILES '
                   'PROGRAMDATA PUBLIC OS PROCESSOR_ARCHITECTURE '
                   'NUMBER_OF_PROCESSORS PYTHONUTF8 PYTHONIOENCODING').split()
        env = {k: env[k] for k in windows if k in env}
        env.update(dict.fromkeys(('TMP', 'TEMP', 'TMPDIR'), str(ISOLATED.parent / 'tmp')))
        if args == ('codex-check',):
            # Test the signed-out path without using the caller's login store.
            env['CODEX_HOME'] = tempfile.mkdtemp(prefix='codex-', dir=ISOLATED.parent)
        if args == ('diagnose',):
            home = diagnostic_home()
        env['HERMES_HOME'] = str(home or ISOLATED)
        env['HERMES_KANBAN_HOME'] = env['HERMES_HOME']
        env['HERMES_DISABLE_LAZY_INSTALLS'] = '1'  # no late catalog write after cleanup
        if isolated:
            env['AUGMENTOR_ISOLATED'] = '1'
    if worker:
        env['HERMES_KANBAN_TASK'] = 't_selftest'
        env['HERMES_KANBAN_WORKSPACE'] = str(WORKSPACE)
    # Keep script-relative backups, logs and restore sources out of the install.
    folder = LAUNCHER.parent if live else ISOLATED.parent
    p = subprocess.run([os.environ['COMSPEC'], '/d', '/c', r'.\augmentor.cmd', *args],
                       cwd=folder, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=300, encoding='utf-8', errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


# ----------------------------------------------------- trial fixture (isolated)
def build_trial_copy(target: Path) -> Path:
    """Seed a new leaf with just the enabled releases and required CLI toolsets."""
    target.mkdir()
    config = {
        '_config_version': 58,
        'plugins': {'enabled': list(AUGMENTOR_PLUGINS)},
        'platform_toolsets': {'cli': ['project_flow', 'project_context', 'redteam_ops', 'hermes_plus_plus', 'kanban', 'delegation']},
    }
    (target / 'config.yaml').write_text(json.dumps(config), encoding='utf-8')
    for name, src in RELEASES.items():
        if not src.is_dir() or src.resolve() != src:
            raise RuntimeError(f'{name} release missing or redirected: {src}')
        dst = target / 'plugins' / name
        dst.mkdir(parents=True)
        # Both pinned packages are flat. Never follow links or copy runtime caches.
        for file in src.iterdir():
            if file.name == '__pycache__' or file.suffix == '.pyc':
                continue
            if not file.is_file() or file.resolve() != file:
                raise RuntimeError(f'Unexpected {name} release entry: {file}')
            shutil.copyfile(file, dst / file.name)
        for required in ('__init__.py', 'plugin.yaml'):
            if not (dst / required).is_file():
                raise RuntimeError(f'{name} release missing: {src / required}. '
                                   'Restore the complete pinned package before retrying.')
    return target


def trial_home_usable(path: Path) -> bool:
    return (path.name == 'trial-lifecycle' and path.resolve() == path
            and path != LIVE_HOME.resolve() and (path / 'config.yaml').is_file()
            and all((path / 'plugins' / name / '__init__.py').is_file()
                    for name in AUGMENTOR_PLUGINS))


def provision_trial_home() -> Path:
    """Register cleanup before copying, including on partial setup or test failure."""
    try:
        temp = tempfile.TemporaryDirectory(prefix='.lifecycle-', dir=WORKSPACE)
    except OSError:  # read-only checkout; don't mask copy failures as permissions
        temp = tempfile.TemporaryDirectory(prefix='.lifecycle-')
    root = Path(unittest.enterModuleContext(temp)).resolve()
    home = build_trial_copy(root / 'trial-lifecycle')
    if not trial_home_usable(home):
        raise RuntimeError('Incomplete or redirected trial home')
    return home


def diagnostic_home() -> Path:
    """Give doctor a keyless test config, never the operator's .env or auth store.

    Doctor also requires provider configuration, so only its probe uses a
    local-only model setting and an empty .env.
    No server or model is started. Module cleanup owns this sibling too.
    """
    target = Path(tempfile.mkdtemp(prefix='trial-diagnostics-', dir=ISOLATED.parent))
    for sub in EMPTY_PROFILE_DIRS:
        (target / sub).mkdir()
    shutil.copytree(ISOLATED / 'plugins', target / 'plugins',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    (target / '.env').touch(exist_ok=False)
    config = {
        '_config_version': 58,  # schema of this minimal test config
        'model': {'provider': 'custom', 'base_url': 'http://127.0.0.1:11434/v1',
                  'default': 'fixture'},
        'plugins': {'enabled': list(AUGMENTOR_PLUGINS)},
    }
    (target / 'config.yaml').write_text(json.dumps(config), encoding='utf-8')
    return target


def setUpModule():
    global ISOLATED
    ISOLATED = provision_trial_home()
    (ISOLATED.parent / 'tmp').mkdir()
    manifest = LAUNCHER.with_name('versions.json')
    sources = (LAUNCHER, LAUNCHER.with_name('augmentor_lifecycle.py'))
    try:
        pins = json.loads(manifest.read_bytes())['launcher_sha256']
        expected = {src: pins[src.name] for src in sources}
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f'Invalid launcher_sha256 in {manifest}. '
                           'Check the reviewed launcher installation.') from exc
    for src, pin in expected.items():
        dest = ISOLATED.parent / src.name
        shutil.copyfile(src, dest)
        if hashlib.sha256(dest.read_bytes()).hexdigest() != pin:
            raise RuntimeError(f'Launcher pin mismatch: {src.name}')
    # Reuse the verified launcher's digest rules without running its CLI. Even
    # a single doctor or confirmation probe must never load an unverified plugin.
    engine = runpy.run_path(str(ISOLATED.parent / 'augmentor_lifecycle.py'))
    for name in AUGMENTOR_PLUGINS:
        digest, count = engine['tree_digest'](ISOLATED / 'plugins' / name, name)
        if digest != engine['PINS'][name]:
            raise RuntimeError(f'{name} release pin mismatch ({count} files): {RELEASES[name]}')


class LifecycleLauncher(unittest.TestCase):

    def test_health_live(self):
        code, out = invoke('health', live=True)
        self.assertEqual(code, 0, out)
        for key in ['Hermes Agent v1.0.8 - stable', 'project-flow 1.0.0 enabled',
                    'project-context 1.0.0 enabled', 'redteam-ops 1.0.0 enabled',
                    'hermes-plus-plus 1.0.0 enabled', 'CLI toolsets OK',
                    'ACP check OK', 'approvals.mode: manual (shell confirmation required)']:
            self.assertIn(key, out)

    def test_status_live(self):
        code, out = invoke('status', live=True)
        self.assertEqual(code, 0, out)
        data = json.loads(out[out.index('{'):])
        self.assertEqual(data['mode'], 'live')
        self.assertTrue(all(v['status'] == 'enabled' for v in data['augmentor_plugins'].values()))

    def test_diagnose_isolated_redacted(self):
        code, out = invoke('diagnose')
        self.assertEqual(code, 0, out)
        self.assertIn('ISOLATED COPY', out)
        self.assertIn('checks OK; no warnings', out)
        self.assertIn('runtime discovery, manifest parsing, import, and registration passed', out)
        self.assertNotIn('api_key', out)
        logs = sorted((ISOLATED.parent / 'diagnostics').glob('*.log'))
        self.assertTrue(logs, 'redacted diagnostics log must be written')
        self.assertIn('Diagnostics', out)

    def test_compat_live(self):
        code, out = invoke('compat', live=True)
        self.assertEqual(code, 0, out)
        self.assertIn('no update installed', out)

    def test_update_readonly(self):
        code, out = invoke('update')
        self.assertEqual(code, 0, out)
        self.assertIn('check-updates', out)
        self.assertIn('Dry run: nothing was installed', out)

    def test_codex_check_reports_not_signed_in(self):
        code, out = invoke('codex-check')
        self.assertEqual(code, 3, out)          # login not verified = actionable, not fatal
        self.assertIn('Codex login NOT verified', out)
        self.assertIn('login', out)             # the exact remediation is printed

    def test_stop_dry_run_live(self):
        code, out = invoke('stop', live=True)
        self.assertEqual(code, 0, out)
        self.assertIn('Dry run: nothing changed', out)
        self.assertIn('gateway status', out)

    def test_backup_isolated_writes_snapshot(self):
        backups = ISOLATED.parent / 'backups'
        before = set(backups.glob('augmentor-snapshot-*'))
        code, out = invoke('backup')
        self.assertEqual(code, 0, out)
        self.assertIn('Snapshot written', out)
        snap, = set(backups.glob('augmentor-snapshot-*')) - before
        self.assertTrue((snap / 'data' / 'MANIFEST.txt').is_file())
        state = json.loads((snap / 'state.json').read_bytes())
        self.assertEqual(state['mode'], 'isolated-copy')

    # ---- guards: worker sessions, wrong profile, missing confirmation

    def test_worker_cannot_state_change(self):
        for verb in ('disable', 'enable', 'uninstall', 'update', 'restore'):
            with self.subTest(verb=verb):
                code, out = invoke(verb, worker=True)
                self.assertEqual(code, 2, out)
                self.assertIn('dispatched worker', out)

    def test_worker_cannot_start(self):
        code, out = invoke('start', worker=True)
        self.assertEqual(code, 2, out)
        self.assertIn('dispatched worker', out)

    def test_unknown_verb(self):
        code, out = invoke('approve')
        self.assertEqual(code, 2, out)
        self.assertIn('Usage: augmentor.cmd', out)

    def test_execute_without_confirmation_refused(self):
        code, out = invoke('disable', '--execute')
        self.assertEqual(code, 2, out)
        self.assertIn('Refusing to disable without confirmation', out)
        self.assertIn('AUGMENTOR_CONFIRM=REMOVE-AUGMENTOR', out)

    def test_execute_without_confirmation_uninstall_refused(self):
        code, out = invoke('uninstall', '--execute')
        self.assertEqual(code, 2, out)
        self.assertIn('Refusing to uninstall without confirmation', out)

    def test_wrong_profile_refused(self):
        code, out = invoke('health', home=ISOLATED / 'no-such-profile', isolated=False)
        self.assertEqual(code, 2, out)
        self.assertIn('AUGMENTOR_ISOLATED', out)   # off-default HERMES_HOME needs the flag

    def test_home_without_isolation_flag_refused(self):
        code, out = invoke('health', isolated=False)
        self.assertEqual(code, 2, out)
        self.assertIn('AUGMENTOR_ISOLATED=1', out)

    def test_isolation_flag_requires_disposable_name(self):
        ordinary = ISOLATED.parent / 'live-ish'
        ordinary.mkdir()
        for home in (ordinary, ISOLATED.parent / 'missing-trial'):
            with self.subTest(home=home.name):
                code, out = invoke('health', home=home)
                self.assertEqual(code, 2, out)
                self.assertIn('disposable copy directory', out)

    def test_pin_tamper_detected(self):
        """Change and restore only the private copy, never the installed plugin."""
        target = ISOLATED / 'plugins/project-flow/__init__.py'
        self.assertTrue(trial_home_usable(ISOLATED))
        self.assertEqual(target.resolve(), target)
        self.assertEqual(target.stat().st_nlink, 1)
        original = target.read_bytes()
        try:
            with target.open('ab') as fh:
                fh.write(b'\n# tamper probe\n')
            code, out = invoke('health')
            self.assertEqual(code, 2, out)
            self.assertIn('project-flow was changed on disk', out)
        finally:
            target.write_bytes(original)
        code, out = invoke('health')
        self.assertEqual(code, 0, out)

    def test_isolated_copy_health(self):
        code, out = invoke('health')
        self.assertEqual(code, 0, out)
        self.assertIn('files match release', out)

    def test_isolated_full_backup_refused(self):
        code, out = invoke('backup', '--full')
        self.assertEqual(code, 2, out)
        self.assertIn('full-archive flag is refused in isolated-copy mode', out)

    def test_uninstall_dry_run_plan(self):
        code, out = invoke('uninstall')
        self.assertEqual(code, 0, out)
        self.assertIn('KEPT: plugin-data', out)
        self.assertIn('Dry run: nothing removed', out)

    def test_restore_dry_run_plan(self):
        code, out = invoke('restore', '--source', 'not-a-snapshot')
        self.assertEqual(code, 2, out)
        self.assertIn('Not a launcher snapshot', out)


if __name__ == '__main__':
    unittest.main(verbosity=2)