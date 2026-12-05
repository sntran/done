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

    def test_export_verifier_rejects_retired_and_changed_bytes_before_execution(self):
        from unittest.mock import patch
        import verify_windows
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'dist').mkdir()
            (root / 'dist/done.com').write_bytes(b'MZqFpDtest')
            metadata = root / 'dist/manifest.json'
            with patch.object(verify_windows, 'ROOT', root), patch.object(verify_windows.subprocess, 'check_output') as execute:
                metadata.write_text(json.dumps({'engine_distribution': 'quickjs-ng'}))
                with self.assertRaisesRegex(ValueError, 'official Bellard'):
                    verify_windows.exported_metadata()
                metadata.write_text(json.dumps({'engine_distribution': 'official', 'engine': 'quickjs', 'sha256': 'changed'}))
                with self.assertRaisesRegex(ValueError, 'differs from its manifest'):
                    verify_windows.exported_metadata()
                execute.assert_not_called()

    def test_export_verifier_checks_the_exact_official_engine_version(self):
        from unittest.mock import patch
        import verify_windows
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'dist').mkdir()
            artifact = root / 'dist/done.com'
            artifact.write_bytes(b'MZqFpDtest')
            metadata = dict(engine_distribution='official', engine='quickjs', sha256=verify_windows.sha256(artifact),
                            cosmocc={'version': 'pinned'}, quickjs={'quickjs': {'version': '2026-06-04'}})
            (root / 'dist/manifest.json').write_text(json.dumps(metadata))
            with patch.object(verify_windows, 'ROOT', root), patch.object(verify_windows.subprocess, 'check_output') as execute:
                execute.return_value = 'deno 2.9.8\nquickjs 2026-06-04 (Bellard)\ntypescript 6.0.3\n'
                result = verify_windows.exported_metadata()
                self.assertEqual(result['candidate_sha256'], metadata['sha256'])
                self.assertEqual(result['candidate'], str(artifact))
                execute.return_value = 'deno 2.9.8\nquickjs-ng 0.0.0\n'
                with self.assertRaisesRegex(ValueError, 'version or hash differs'):
                    verify_windows.exported_metadata()
