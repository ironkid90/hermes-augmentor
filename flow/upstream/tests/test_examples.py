"""Keep the packaged examples executable against a real isolated database."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class Examples(unittest.TestCase):
    def test_templates_and_owner_walkthrough(self):
        distribution = Path(__file__).resolve().parents[1]
        guide = (distribution / 'API.md').read_text(encoding='utf8')
        commands = guide.split('```jsonl\n', 1)[1].split('```', 1)[0].splitlines()
        self.assertTrue(commands)
        with tempfile.TemporaryDirectory(dir=distribution) as tmp:
            base = Path(tmp).resolve()
            root = base / 'shop'
            data = base / 'profile' / 'plugin-data' / 'project-context'
            data.mkdir(parents=True)
            (root / 'src').mkdir(parents=True)
            (root / 'README.md').write_text('Sample project')
            (root / 'src' / 'pricing.py').write_text('def round_invoice(): pass')
            for template in ['settings.example.json', 'settings.worker.example.json']:
                with self.subTest(template=template):
                    raw = (distribution / template).read_text(encoding='utf8')
                    config = json.loads(raw.replace('C:/Work/shop', root.as_posix()))
                    (data / 'settings.json').write_text(json.dumps(config), encoding='utf8')
                    results = []
                    for line in commands:
                        process = subprocess.run(
                            [sys.executable, '-B', '-m', 'project_context', '--data', str(data)],
                            input=line, cwd=distribution, capture_output=True, text=True, timeout=15)
                        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
                        answer = json.loads(process.stdout)
                        self.assertTrue(answer['ok'], answer)
                        results.append(answer)
                    self.assertEqual(results[0]['tools'], config['projects']['shop']['tools'])
                    self.assertEqual(results[1]['indexed'], 2)
                    self.assertEqual(results[3]['items'][0]['id'], results[2]['id'])
                    self.assertEqual(results[6]['checkpoint']['id'], results[5]['id'])
                    self.assertEqual(results[9]['revision'], 2)
                    self.assertEqual(results[10]['deleted'], results[2]['id'])
                    self.assertEqual(results[-1]['items'], [])
