"""Standalone Windows executable specification; pass a reviewed check_lifecycle.py.

Uses the pinned launcher in isolation for health, archive refusal and uninstall
preview. No launcher mocks, confirmation, manual fixture or test-framework install.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve()
SELECTOR = 'LifecycleLauncher.test_isolated_copy_health'
PROBES = {
    SELECTOR: 'health',
    'LifecycleLauncher.test_uninstall_dry_run_plan': 'uninstall',
    'LifecycleLauncher.test_isolated_full_backup_refused': 'backup --full',
}
SUITE = HERE.with_name('check_lifecycle.py')
PLUGINS = ('project-context', 'project-flow', 'redteam-ops', 'hermes-plus-plus')


def observe(suite, gate, selector):
    """Observe only the child-process boundary. Never replace launcher results."""
    root = gate.parent.resolve()

    def record(event, data):
        if event != 'subprocess.Popen':
            return
        _, command, cwd, env = data
        if not isinstance(command, str) or not command.endswith(r' /d /c .\augmentor.cmd ' + PROBES[selector]):
            raise RuntimeError('Unexpected launcher command for ' + selector)
        home = Path(env['HERMES_HOME']).resolve()
        if (not any(home.is_relative_to(root / d) for d in ('checkout', 'temp'))
                or home.is_relative_to(suite.parent / 'trial-lifecycle')
                or env.get('AUGMENTOR_ISOLATED') != '1'
                or env.get('AUGMENTOR_CONFIRM')
                or Path(env['HERMES_KANBAN_HOME']).resolve() != home):
            raise RuntimeError('Refusing unsafe or caller-owned home')
        if not home.is_dir() or not any(s in home.name.lower() for s in ('trial', 'isolated', 'rehearsal')):
            raise RuntimeError('Missing or unmarked disposable home')
        if not (home / 'config.yaml').is_file() or not all(
                (home / 'plugins' / name / '__init__.py').is_file() for name in PLUGINS):
            raise RuntimeError('Incomplete home at launcher boundary')
        if any((home / f).exists() for f in ('.env', 'auth.json', 'state.db', 'kanban.db', 'plugin-data')):
            raise RuntimeError('Unexpected private profile data')
        if 'EXAMPLE_API_KEY' in env or env.get('HERMES_DISABLE_LAZY_INSTALLS') != '1':
            raise RuntimeError('Inherited credentials or lazy installs enabled')
        for path in (cwd, env['TEMP'], env['TMP'], env['TMPDIR']):
            if not Path(path).resolve().is_relative_to(home.parent) or not Path(path).is_dir():
                raise RuntimeError('Launcher or temporary files outside the private run')
        # Record paths only, never operator configuration or the environment.
        with (gate / 'homes').open('a', encoding='utf-8') as out:
            print(home.relative_to(root), file=out)
        (gate / 'ready').touch()
        deadline = time.monotonic() + 390
        while not (gate / 'go').exists():
            if time.monotonic() >= deadline:
                raise TimeoutError('gate not released')
            time.sleep(.05)

    sys.addaudithook(record)
    sys.argv = [str(suite), selector]
    runpy.run_path(str(suite), run_name='__main__')


def manifest(root):
    """Include empty directories, identities and file mtimes, but not access times."""
    result = {}
    for p in root.rglob('*'):
        if p.is_symlink() or p.is_junction():
            raise AssertionError('Unexpected link in sandbox')
        st = p.stat()
        result[p.relative_to(root)] = ((st.st_ino, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).digest())
                                       if p.is_file() else (st.st_ino,))
    return result


class FixtureInvocations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.name != 'nt':
            raise RuntimeError('Windows cmd.exe and the pinned Hermes runtime are required')
        if SUITE.name != 'check_lifecycle.py' or not SUITE.is_file():
            raise RuntimeError('Pass the path to the reviewed check_lifecycle.py')
        cls.launch = Path(os.environ['LOCALAPPDATA']) / 'HermesAugmentor'
        pins = json.loads((cls.launch / 'versions.json').read_bytes())
        if Path(sys.executable) != Path(os.path.expandvars(pins['launcher']['python'].split(' -I')[0])):
            raise RuntimeError('Use the launcher-pinned Python')
        for name in ('augmentor.cmd', 'augmentor_lifecycle.py'):
            if hashlib.sha256((cls.launch / name).read_bytes()).hexdigest() != pins['launcher_sha256'][name]:
                raise RuntimeError('Launcher pin mismatch: ' + name)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))).resolve()
        for sub in ('checkout', 'foreign cwd', 'temp'):
            (self.root / sub).mkdir()
        self.suite = self.root / 'checkout' / SUITE.name
        shutil.copyfile(SUITE, self.suite)
        self.foreign = self.root / 'foreign cwd'
        self.legacy = self.suite.parent / 'trial-lifecycle'
        self.env = dict(os.environ, AUGMENTOR_CONFIRM='invalid-test-value', AUGMENTOR_ISOLATED='0',
                        EXAMPLE_API_KEY='not-for-child',
                        HERMES_HOME=str(self.foreign), HERMES_KANBAN_HOME=str(self.foreign),
                        **{k: str(self.root / 'temp') for k in ('TMPDIR', 'TEMP', 'TMP')})
        self.env.pop('PYTHONPATH', None)
        self.env.pop('PYTHONHOME', None)

    def start(self, label, foreign=False, hold=False, selector=SELECTOR):
        gate = self.root / label
        gate.mkdir()
        if not hold:
            (gate / 'go').touch()
        p = subprocess.Popen([sys.executable, '-I', '-B', str(HERE), '--observe', str(self.suite), str(gate), selector],
                             cwd=self.foreign if foreign else self.suite.parent, env=self.env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding='utf-8', errors='replace')

        def release():
            if p.poll() is None:
                (gate / 'go').touch()
                p.communicate(timeout=330)
            p.stdout.close()
        self.addCleanup(release)
        return p, gate

    def finish(self, job, error=None, setup=False, selector=SELECTOR):
        p, gate = job
        (gate / 'go').touch()
        text = p.communicate(timeout=330)[0]
        summary = str(re.findall(r'^(?:ERROR|FAIL|Ran |OK|FAILED).*', text, re.M))
        self.assertEqual(p.returncode, 1 if error else 0, 'unexpected unittest exit: ' +
                         summary + '\n' + text[-2500:])
        if error:
            self.assertTrue(error in text, 'did not report the expected fault: ' + error + '\n' + text[-2500:])
        if setup:
            self.assertIn('ERROR', text)
            self.assertFalse((gate / 'homes').exists(), 'launched despite broken input')
        else:
            self.assertIn(selector, text)
            self.assertIn('Ran 1 test ', text)
            self.assertIn('FAILED (failures=1)' if error else '... ok', text)
            for rel in (gate / 'homes').read_text(encoding='utf-8').splitlines():
                self.assertFalse(os.path.lexists(self.root / rel), 'home leaked after child exit')
        for name in ('go', 'ready', 'homes'):
            (gate / name).unlink(missing_ok=True)
        gate.rmdir()  # fail on unexpected contents; never sweep leftover fixtures

    def invoke(self, *, selector=SELECTOR, foreign=False, **kwargs):
        before = manifest(self.root)
        job = self.start('control', foreign=foreign, selector=selector)
        self.finish(job, selector=selector, **kwargs)
        self.assertEqual(manifest(self.root), before, 'changed user files or leaked outputs')

    def test_packaged_probes_each_start_alone(self):
        self.copy_releases()
        for selector in reversed(PROBES):
            with self.subTest(selector=selector):
                self.assertFalse(os.path.lexists(self.legacy))
                self.invoke(selector=selector, foreign=True)

    def test_clean_then_repeat(self):
        self.assertFalse(self.legacy.exists())
        self.invoke()
        self.invoke()  # identical checkout, no reset between processes

    def test_foreign_cwd_and_owned_paths(self):
        (self.foreign / 'trial-lifecycle').write_bytes(b'caller file\x00')
        self.legacy.mkdir()
        (self.legacy / 'owner').write_bytes(b'\xffdo not delete')
        self.invoke(foreign=True)  # partial directory
        self.seed(self.legacy)
        self.invoke(foreign=True)  # plausible manual rehearsal, must not be reused

    def test_regular_file_collision(self):
        self.legacy.write_bytes(b'owner\x00\xff')
        self.invoke()

    @staticmethod
    def seed(home):
        for name in PLUGINS:
            plugin = home / 'plugins' / name
            plugin.mkdir(parents=True)
            (plugin / '__init__.py').write_bytes(b'# test only')
        (home / 'config.yaml').write_bytes(b'plugins: {}')

    def copy_releases(self):
        dist = self.suite.parent / 'dist'
        for rel in ('ctx/project_context', 'flow/project_flow', 'redteam/redteam_ops', 'modes/hermes_plus_plus'):
            shutil.copytree(SUITE.parent / 'dist' / rel, dist / rel,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        return dist

    def synthetic_install(self):
        # Faults are confined to a synthetic installation; do not break the real one.
        local = self.root / 'fake local'
        launcher = local / 'HermesAugmentor'
        launcher.mkdir(parents=True)
        for name in ('augmentor.cmd', 'augmentor_lifecycle.py', 'versions.json'):
            shutil.copyfile(self.launch / name, launcher / name)
        self.env['LOCALAPPDATA'] = str(local)
        # Include release assets but no installed profile (not even config.yaml).
        self.legacy.write_bytes(b'keep on error')
        return self.copy_releases()

    def test_setup_failure(self):
        entry = self.synthetic_install() / 'flow/project_flow/plugin.yaml'
        entry.unlink()
        self.invoke(error=f'project-flow release missing: {entry}', setup=True)

    def test_release_pin_mismatch(self):
        entry = self.synthetic_install() / 'ctx/project_context/__init__.py'
        with entry.open('ab') as file:
            file.write(b'\n# altered release\n')
        self.invoke(error='project-context release pin mismatch', setup=True)

    def test_missing_entrypoint_identifies_release_file(self):
        entry = self.synthetic_install() / 'flow/project_flow/__init__.py'
        entry.unlink()
        self.invoke(error=f'project-flow release missing: {entry}', setup=True)

    def test_incomplete_launcher_manifest(self):
        self.synthetic_install()
        manifest = Path(self.env['LOCALAPPDATA']) / 'HermesAugmentor/versions.json'
        manifest.write_bytes(b'{"launcher_sha256": {}}')
        self.invoke(error=f'Invalid launcher_sha256 in {manifest}', setup=True)

    def test_launcher_pin_mismatch(self):
        self.synthetic_install()
        engine = Path(self.env['LOCALAPPDATA']) / 'HermesAugmentor/augmentor_lifecycle.py'
        with engine.open('ab') as file:
            file.write(b'\n# test copy changed\n')
        self.invoke(error='Launcher pin mismatch: augmentor_lifecycle.py', setup=True)

    def test_partial_kit_does_not_fall_back_to_installation(self):
        (self.suite.parent / 'dist').mkdir()
        self.invoke(error='project-context release missing', setup=True)

    def test_launcher_failure(self):
        self.synthetic_install()
        self.invoke(error='Hermes Python changed')  # launcher exists; its pinned runtime does not

    def test_overlapping_processes(self):
        before = manifest(self.root)
        a, b = self.start('A', hold=True), self.start('B', hold=True)
        homes = []
        for p, gate in (a, b):
            deadline = time.monotonic() + 45
            while not (gate / 'ready').exists():
                self.assertIsNone(p.poll(), 'child exited before overlap')
                self.assertLess(time.monotonic(), deadline, 'no simultaneous launch boundary')
                time.sleep(.05)
            homes.append(self.root / (gate / 'homes').read_text(encoding='utf-8').strip())
        x, y = homes
        self.assertFalse(x.is_relative_to(y) or y.is_relative_to(x))
        for rel in ('config.yaml', 'plugins/project-flow/__init__.py', 'plugins/project-context/__init__.py'):
            self.assertFalse((x / rel).samefile(y / rel))
        self.assertFalse((x / 'peer-marker').exists())
        with (y / 'peer-marker').open('xb') as marker:
            marker.write(b'B')
        self.assertFalse((x / 'peer-marker').exists())
        self.finish(a)
        self.assertEqual((y / 'peer-marker').read_bytes(), b'B')
        self.finish(b)
        self.assertEqual(manifest(self.root), before)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--observe']:
        observe(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        if len(sys.argv) > 1 and sys.argv[1].endswith('.py'):
            SUITE = Path(sys.argv.pop(1)).resolve(strict=True)
        unittest.main(verbosity=2)
