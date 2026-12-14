"""Native Job containment, Windows dispatch boundaries and offline classifier gate."""
import json
import io
import hashlib
import tarfile
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import node_windows
import node_results
import node_differential
import node_release


class WindowsBackendTests(unittest.TestCase):
    def test_real_executable_dispatch_never_creates_cmd(self):
        with tempfile.TemporaryDirectory(prefix='dispatch spaces ') as directory:
            root = Path(directory)
            image = root / 'done.com'
            image.write_bytes(b'candidate exact bytes')
            result = node_windows.child_node_path(root / 'child bin', [image, 'node'])
            self.assertEqual((root / 'child bin/node.exe').read_bytes(), image.read_bytes())
            self.assertEqual(list((root / 'child bin').iterdir()), [root / 'child bin/node.exe'])
            self.assertIsNone(result['supported'])

    def test_unknown_or_unsupported_dispatch_cannot_compare(self):
        for supported in (None, False):
            report = dict(case={'path': 'test.js'}, observations=[
                dict(label=label, status='exit-zero', returncode=0, file_unchanged=True,
                     logs={}, child_dispatch={'supported': supported if label == 'candidate' else True})
                for label in node_results.LABELS])
            with patch.object(node_results, 'verified_logs', return_value={}):
                classified = node_results.classify_report(report)
            self.assertFalse(classified['comparable_pass'])
            self.assertEqual(classified['file_totals']['candidate']['pass'], 1)

    def test_explicit_build_cache_is_verified_without_using_default_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / 'selected/releases/downloads/source.tar.xz'
            cache.parent.mkdir(parents=True)
            cache.write_bytes(b'verified pinned archive')
            pin = dict(archive=cache.name, sha256=hashlib.sha256(cache.read_bytes()).hexdigest())
            with patch.object(node_differential, 'release_pin', return_value=pin), \
                 patch.object(node_differential, 'BUILD', root / 'unrelated-default'):
                output = node_differential.stage_release_cache('26.15.0', 'source',
                    root / 'selected', root / 'private')
                self.assertEqual(output.read_bytes(), cache.read_bytes())
                cache.write_bytes(b'altered')
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    node_differential.stage_release_cache('26.15.0', 'source',
                        root / 'selected', root / 'second-private')
                self.assertFalse((root / 'second-private').exists())

    @unittest.skipUnless(os.name == 'nt', 'requires native Windows archive paths')
    def test_native_source_tar_extended_paths_and_unsupported_members(self):
        with node_windows.private_directory(prefix='dOne source archive ') as directory:
            root = node_windows.extended_path(directory)
            archive = root / 'source.tar.xz'
            relative = 'node-vfixture/' + 'deep/' * 60 + 'source.js'
            with tarfile.open(archive, 'w:xz') as source:
                parent = tarfile.TarInfo('node-vfixture/deep')
                parent.type = tarfile.DIRTYPE
                source.addfile(parent)
                entry = tarfile.TarInfo(relative)
                body = b'unchanged source'
                entry.size = len(body)
                source.addfile(entry, io.BytesIO(body))
            pin = dict(root='node-vfixture', sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
            extracted = node_release.extract_archive(archive, pin, root / 'extracted')
            self.assertEqual((extracted / relative.removeprefix('node-vfixture/')).read_bytes(), body)
            for kind in (tarfile.SYMTYPE, tarfile.FIFOTYPE):
                with tarfile.open(archive, 'w:xz') as source:
                    entry = tarfile.TarInfo('node-vfixture/link')
                    entry.type, entry.linkname = kind, 'target'
                    source.addfile(entry)
                pin['sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, 'unsupported'):
                    node_release.extract_archive(archive, pin, root / 'blocked')
                self.assertFalse((root / 'blocked').exists())

    @unittest.skipUnless(os.name == 'nt', 'requires native Windows Job APIs')
    def test_native_jobs_kill_detached_descendants_on_timeout_and_root_exit(self):
        for timeout in (True, False):
            with self.subTest(timeout=timeout), node_windows.private_directory(prefix='dOne job spaces ') as directory:
                root = Path(directory)
                source = ('import subprocess,sys,time; '
                          'child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"],'
                          'creationflags=0x208); print(child.pid,flush=True); ' +
                          ('time.sleep(60)' if timeout else 'time.sleep(.2)'))
                result = node_windows.execute([sys.executable, '-c', source], dict(os.environ), root, 2, root)
                self.assertEqual(result['status'], 'timeout' if timeout else 'exit-zero', result)
                self.assertEqual(result['cleanup']['active_processes'], 0)
                self.assertGreaterEqual(result['cleanup']['total_processes'], 2)
                self.assertTrue((root / 'stdout.log').read_text().strip().isdigit())
                self.assertIsNotNone(result['returncode'])

    def test_invalid_windows_timeout_prevents_launch(self):
        for timeout in (0, float('inf'), 0xffffffff / 1000):
            with self.subTest(timeout=timeout), patch.object(node_windows, 'WindowsJob') as launch:
                with self.assertRaises(ValueError):
                    node_windows.execute([], {}, '.', timeout, '.')
                launch.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'requires native Windows filesystem paths')
    def test_extended_archive_paths_do_not_change_native_process_cwd(self):
        with node_windows.private_directory(prefix='dOne long path ') as directory:
            root = Path(directory)
            deep = node_windows.extended_path(root / ('deep/' * 60) / 'fixture.js')
            deep.parent.mkdir(parents=True)
            deep.write_text('unchanged source')
            self.assertEqual(deep.read_text(), 'unchanged source')
            self.assertTrue(str(deep).startswith('\\\\?\\'))
            self.assertFalse(str(root).startswith('\\\\?\\'))

    @unittest.skipUnless(os.name == 'nt', 'requires native Windows Job APIs')
    def test_native_missing_executable_and_ntstatus_crash(self):
        with tempfile.TemporaryDirectory(prefix='dOne launch spaces ') as directory:
            root = Path(directory)
            blocked = node_windows.execute([str(root / 'missing.exe')], dict(os.environ), root, 2, root)
            self.assertEqual(blocked['status'], 'blocked-launch')
            self.assertIsNone(blocked['returncode'])
            self.assertEqual(blocked['winerror'], 2)
            crashed = node_windows.execute([sys.executable, '-c',
                'import ctypes;ctypes.windll.kernel32.ExitProcess(0xc0000005)'], dict(os.environ), root, 2, root)
            self.assertEqual(crashed['status'], 'crash')
            self.assertEqual(crashed['returncode'], 0xc0000005)
            self.assertIsNone(crashed['signal'])


if __name__ == '__main__':
    unittest.main()
