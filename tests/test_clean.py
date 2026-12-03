"""Cleanup must retain live bridge inputs and never traverse directory links."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from clean import clean


class CleanTests(unittest.TestCase):
    def test_refuses_to_traverse_a_symlinked_cache_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'upstream.json').write_text(json.dumps({'cosmocc': {'version': 'current'}}))
            (root / 'build').mkdir()
            outside = root / 'unrelated'
            (outside / 'cosmocc-old').mkdir(parents=True)
            (root / 'build/toolchains').symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'outside build'):
                clean(root, True)
            self.assertTrue((outside / 'cosmocc-old').is_dir())

    def test_retains_live_inputs_and_current_toolchain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'upstream.json').write_text(json.dumps({'cosmocc': {'version': 'current'}}))
            for name in ['build/toolchains/cosmocc-current', 'build/toolchains/cosmocc-old',
                         'build/ape-quickjs/rust-bridge/objects/live', 'build/ape-quickjs/rust-bridge/objects/stale']:
                (root / name).mkdir(parents=True)
            work = root / 'build/ape-quickjs/rust-bridge'
            (work / 'bridge.json').write_text(json.dumps({'inputs': [{'translated': str(work / 'objects/live/code.o')}]}))
            planned = clean(root)
            self.assertTrue((work / 'objects/stale').exists())
            self.assertIn(work / 'objects/stale', planned)
            clean(root, True)
            self.assertTrue((work / 'objects/live').exists())
            self.assertTrue((root / 'build/toolchains/cosmocc-current').exists())
            self.assertFalse((root / 'build/toolchains/cosmocc-old').exists())

    def test_unlinks_scratch_symlink_without_deleting_its_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'upstream.json').write_text(json.dumps({'cosmocc': {'version': 'current'}}))
            (root / 'build').mkdir()
            outside = root / 'unrelated'
            outside.mkdir()
            (outside / 'keep').write_text('keep')
            (root / 'build/fork-audit').symlink_to(outside, target_is_directory=True)
            clean(root, True)
            self.assertEqual((outside / 'keep').read_text(), 'keep')


if __name__ == '__main__':
    unittest.main()
