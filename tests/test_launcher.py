"""The launcher must bind engine identity to the verified executable bytes."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


class LauncherTests(unittest.TestCase):
    def fixture(self, root):
        scripts = root / 'scripts'
        scripts.mkdir()
        for name in ('run.py', 'bootstrap.py'):
            shutil.copy2(ROOT / 'scripts' / name, scripts / name)
        return scripts / 'run.py'

    def test_missing_export_instructs_building_the_runtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            script = self.fixture(Path(temporary))
            run = subprocess.run([sys.executable, str(script), '--version'], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('make build', run.stderr)
            self.assertNotIn('Traceback', run.stderr)

    def test_changed_binary_cannot_inherit_an_official_engine_label(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = self.fixture(root)
            dist = root / 'dist'
            dist.mkdir()
            (dist / 'done.com').write_bytes(b'changed executable')
            (dist / 'manifest.json').write_text(json.dumps(
                dict(engine_distribution='official', sha256='0' * 64)))
            run = subprocess.run([sys.executable, str(script), '--version'], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('differs from its verified manifest', run.stderr)
            self.assertNotIn('Traceback', run.stderr)
