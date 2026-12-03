"""Toolchain provenance and honest engine-probe naming contracts."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent.parent


class ProbeTests(unittest.TestCase):
    def test_plan_names_an_engine_probe_not_a_deno_runtime(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/probe.py'), '--dry-run'],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan['kind'], 'engine-probe')
        self.assertEqual(Path(plan['artifact']).name, 'quickjs-engine-probe.com')
        self.assertEqual(plan['architecture'], 'x86_64')
        self.assertEqual(plan['engine'], 'quickjs')
        self.assertEqual(plan['engine_pin']['distribution'], 'official')
        self.assertEqual(plan['engine_pin']['url'],
                         'https://bellard.org/quickjs/quickjs-2026-06-04.tar.xz')

    def test_compiler_environment_cannot_select_external_cosmopolitan_inputs(self):
        path = ROOT / 'scripts/bootstrap.py'
        spec = importlib.util.spec_from_file_location('bootstrap', path)
        bootstrap = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bootstrap)
        self.assertTrue(hasattr(bootstrap, 'compiler_environment'), 'compiler environment policy missing')
        overrides = ['COSMOS', 'CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH',
                     'LIBRARY_PATH', 'GCC_EXEC_PREFIX', 'COMPILER_PATH']
        inherited = dict.fromkeys(overrides, 'external')
        inherited['PATH'] = '/bin'
        clean = bootstrap.compiler_environment(inherited)
        for key in overrides:
            self.assertNotIn(key, clean)
        self.assertEqual(clean['PATH'], '/bin')

    def test_toolchain_extraction_checks_digest_and_preserves_links_and_modes(self):
        path = ROOT / 'scripts/bootstrap.py'
        self.assertTrue(path.exists(), 'bootstrap implementation missing')
        spec = importlib.util.spec_from_file_location('bootstrap', path)
        bootstrap = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bootstrap)
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            archive = work / 'toolchain.zip'
            with zipfile.ZipFile(archive, 'w') as output:
                compiler = zipfile.ZipInfo('bin/compiler')
                compiler.external_attr = (stat.S_IFREG | 0o755) << 16
                output.writestr(compiler, '#!/bin/sh\nexit 0\n')
                link = zipfile.ZipInfo('bin/cc')
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                output.writestr(link, 'compiler')
            pin = {'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            destination = work / 'toolchain'
            bootstrap.extract_cosmocc(archive, pin, destination)
            self.assertTrue((destination / 'bin/cc').is_symlink())
            self.assertTrue(os.access(destination / 'bin/cc', os.X_OK))
            (destination / 'bin/compiler').write_text('tampered')
            bootstrap.extract_cosmocc(archive, pin, destination)
            self.assertIn('#!/bin/sh', (destination / 'bin/compiler').read_text())
            pin['sha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                bootstrap.extract_cosmocc(archive, pin, destination)


if __name__ == '__main__':
    unittest.main()
