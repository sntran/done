"""A failed or stale Windows measurement must not qualify another artifact."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from verify_windows import record_manifest


class WindowsProofTests(unittest.TestCase):
    def test_failed_stale_and_retired_engine_proofs_do_not_promote(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'manifest.json'
            original = dict(engine_distribution='official', sha256='exported',
                            verified_platforms=['linux-x86_64'])
            report = dict(passed=False, artifact_sha256='exported', location='windows-local', runs=[])
            for engine, passed, digest in [('official', False, 'exported'),
                                          ('official', True, 'stale'),
                                          ('quickjs-ng', True, 'exported')]:
                before = {**original, 'engine_distribution': engine}
                path.write_text(json.dumps(before))
                record_manifest({**report, 'passed': passed, 'artifact_sha256': digest}, path)
                self.assertEqual(json.loads(path.read_text()), before)

    def test_matching_proofs_preserve_linux_and_record_each_windows_location(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'manifest.json'
            path.write_text(json.dumps(dict(engine_distribution='official', sha256='exported',
                                            verified_platforms=['linux-x86_64'])))
            for location in ['windows-local', 'wsl-share', 'windows-local']:
                record_manifest(dict(passed=True, artifact_sha256='exported', location=location,
                                     runs=[{}] * 10), path)
            result = json.loads(path.read_text())
            self.assertEqual(result['verified_platforms'], ['linux-x86_64', 'windows-x86_64'])
            self.assertIn('full Deno', result['windows_validation']['scope'])
            locations = result['windows_validation']['locations']
            self.assertEqual(set(locations), {'windows-local', 'wsl-share'})
            self.assertTrue(all(r['checks'] == 10 and r['artifact_sha256'] == 'exported'
                                for r in locations.values()))
