"""Check the offline harness's fresh-copy boundary without importing Hermes."""
from contextlib import chdir
from pathlib import Path
import runpy
import tempfile
import unittest


HOST = Path(__file__).resolve().parents[1] / 'flow/tests/host.py'


class HarnessCopy(unittest.TestCase):
    def setUp(self):
        self.copy = runpy.run_path(str(HOST))['copy_for_verification']
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(chdir(self.cwd))
        self.marker = self.cwd / 'verify/caller-owned'
        self.marker.parent.mkdir()
        self.marker.write_bytes(b'keep')
        for name in ('README.md', 'OPERATIONS.md', 'FLOW-VERIFICATION.md', 'settings.example.json',
                     'example-plan.json', 'check-host.sh', 'run-host.sh', 'codex-check.py',
                     'requirements.txt', 'prompt-examples.txt'):
            (self.cwd / name).touch()
        for name in ('tests', 'project_flow', 'upstream'):
            (self.cwd / name).mkdir()

    def check_marker(self):
        self.assertEqual(list(self.marker.parent.iterdir()), [self.marker])
        self.assertEqual(self.marker.read_bytes(), b'keep')

    def test_success(self):
        with tempfile.TemporaryDirectory(dir=self.cwd) as tmp:
            dest = self.copy(Path(tmp))
            self.assertEqual(dest, Path(tmp) / 'verify')
            self.assertTrue((dest / 'project_flow').is_dir())
        self.assertFalse(dest.exists())
        self.check_marker()

    def test_copy_failure(self):
        (self.cwd / 'upstream').rmdir()
        with tempfile.TemporaryDirectory(dir=self.cwd) as tmp:
            with self.assertRaises(FileNotFoundError):
                self.copy(Path(tmp))
        self.assertFalse(Path(tmp).exists())
        self.check_marker()


if __name__ == '__main__':
    unittest.main()
