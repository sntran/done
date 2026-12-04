"""Checked source derivation restores mutations and preserves unchanged inputs."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which('patch'), 'GNU patch required')
class AdapterPreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.project = base / 'project'
        self.source = base / 'upstream'
        self.source.mkdir()
        (self.source / 'core.c').write_text('original\n')
        (self.source / 'header.h').write_text('stable\n')
        self.helper = self.project / 'c_src/official_quickjs/prepare.py'
        self.helper.parent.mkdir(parents=True)
        shutil.copy2(ROOT / 'c_src/official_quickjs/prepare.py', self.helper)
        scripts = self.project / 'scripts'
        scripts.mkdir()
        shutil.copy2(ROOT / 'scripts/build.py', scripts / 'build.py')
        patches = self.project / 'patches/official-quickjs'
        patches.mkdir(parents=True)
        (patches / '0001-embedder-hooks.patch').write_text(
            '--- a/core.c\n+++ b/core.c\n@@ -1 +1 @@\n-original\n+patched\n')
        self.destination = self.project / 'work/quickjs'

    def prepare(self, destination=None):
        return subprocess.run([sys.executable, str(self.helper), '--source', str(self.source),
                               '--destination', str(destination or self.destination)],
                              capture_output=True, text=True, timeout=30)

    def test_restores_changed_files_and_removes_extra_headers(self):
        self.assertEqual(self.prepare().returncode, 0)
        (self.destination / 'core.c').write_text('corrupt\n')
        (self.destination / 'stdlib.h').write_text('unexpected compiler input\n')
        extra = self.destination / 'extra'
        extra.mkdir()
        (extra / 'header.h').write_text('unexpected\n')
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.destination / 'core.c').read_text(), 'patched\n')
        self.assertFalse((self.destination / 'stdlib.h').exists())
        self.assertFalse(extra.exists())
        self.assertEqual((self.source / 'core.c').read_text(), 'original\n')

    def test_unchanged_files_keep_their_mtimes_and_inodes(self):
        self.assertEqual(self.prepare().returncode, 0)
        before = {p.name: (p.stat().st_mtime_ns, p.stat().st_ino)
                  for p in self.destination.iterdir()}
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        after = {p.name: (p.stat().st_mtime_ns, p.stat().st_ino)
                 for p in self.destination.iterdir()}
        self.assertEqual(before, after)

    def test_overlapping_trees_are_rejected_before_modification(self):
        for destination in [self.source, self.source / 'child', self.source.parent]:
            with self.subTest(destination=destination):
                result = self.prepare(destination)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('must not overlap', result.stderr)
                self.assertEqual((self.source / 'core.c').read_text(), 'original\n')

    def test_source_file_symlink_does_not_overwrite_an_unrelated_file(self):
        self.assertEqual(self.prepare().returncode, 0)
        outside = Path(self.temporary.name) / 'unrelated.txt'
        outside.write_text('keep\n')
        target = self.destination / 'core.c'
        target.unlink()
        target.symlink_to(outside)
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(target.is_symlink())
        self.assertEqual(target.read_text(), 'patched\n')
        self.assertEqual(outside.read_text(), 'keep\n')

    def test_destination_symlink_cannot_overwrite_another_tree(self):
        outside = Path(self.temporary.name) / 'outside'
        outside.mkdir()
        marker = outside / 'marker'
        marker.write_text('keep\n')
        self.destination.parent.mkdir(parents=True)
        self.destination.symlink_to(outside, target_is_directory=True)
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('must not be a symlink', result.stderr)
        self.assertEqual(list(outside.iterdir()), [marker])
        self.assertEqual(marker.read_text(), 'keep\n')
