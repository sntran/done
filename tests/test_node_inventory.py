"""Inventory relations and driver boundaries without executing upstream code."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import node_inventory as inventory


class NodeInventoryTests(unittest.TestCase):
    def write(self, root, name, data):
        path = root / 'test' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

    def test_four_path_union_relations(self):
        with tempfile.TemporaryDirectory() as directory:
            official, vendored = [Path(directory) / name for name in ('official', 'vendored')]
            for root in (official, vendored):
                self.write(root, 'fixtures/test-identical.js', 'same bytes')
            self.write(official, 'parallel/test-changed.js', 'official')
            self.write(vendored, 'parallel/test-changed.js', 'vendored')
            self.write(official, 'parallel/test-new.js', 'new')
            self.write(vendored, 'parallel/test-old.js', 'old')
            result = inventory.compare_trees(official, vendored)
            self.assertEqual(result['totals']['relations'], dict(identical=1, changed=1,
                             **{'official-only': 1, 'vendored-only': 1}))
            self.assertEqual(result['totals']['official_files'], 3)
            self.assertEqual(result['totals']['vendored_files'], 3)
            fixture = result['files'][0]
            self.assertEqual(fixture['path'], 'fixtures/test-identical.js')
            self.assertEqual(fixture['official']['class'], 'fixture')
            self.assertFalse(fixture['official']['test_entry'])
            self.assertEqual([row['path'] for row in result['files']],
                             sorted(row['path'] for row in result['files']))
            for side in ('official', 'vendored'):
                self.assertEqual(sum(result['totals'][side + '_classes'].values()),
                                 result['totals'][side + '_files'])
            self.assertEqual(result, inventory.compare_trees(official, vendored))

    def test_static_driver_boundaries_and_non_js_suites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for suite, driver in [('parallel', 'Parallel'), ('addons', 'Addon'),
                                  ('trace_events', 'Parallel')]:
                self.write(root, suite + '/testcfg.py',
                           f'return testpy.{driver}TestConfiguration(context, root, "{suite}")')
            for name in ['parallel/test-real.mjs', 'parallel/test-not.cjs',
                         'parallel/nested/test-helper.js', 'addons/one/test.js',
                         'addons/one/native.cc', 'cctest/test_native.cc',
                         'cctest/node_test_fixture.cc', 'fuzzers/fuzz_env.cc',
                         'README.md', 'unknown/test-uncertain.js',
                         'trace_events/test-trace.js']:
                self.write(root, name, 'throw new Error("must not run")')
            self.write(root, 'wpt/testcfg.py', 'class WPTTestConfiguration: pass\nraise Exception("must not import")')
            self.write(root, 'wpt/test-url.js', 'must not run')
            self.write(root, 'system-ca/test.cfg.py',
                       'return testpy.ParallelTestConfiguration(context, root, "system-ca")')
            self.write(root, 'system-ca/test-ca.js', 'test')
            suites, rows = inventory.inventory_tree(root)
            by_path = {row['path']: row for row in rows}
            for name in ['parallel/test-real.mjs', 'addons/one/test.js',
                         'cctest/test_native.cc', 'fuzzers/fuzz_env.cc',
                         'trace_events/test-trace.js']:
                self.assertTrue(by_path[name]['test_entry'], name)
            for name in ['parallel/test-not.cjs', 'parallel/nested/test-helper.js',
                         'addons/one/native.cc', 'cctest/node_test_fixture.cc', 'README.md',
                         'unknown/test-uncertain.js', 'wpt/testcfg.py', 'system-ca/test-ca.js']:
                self.assertFalse(by_path[name]['test_entry'], name)
            self.assertEqual(by_path['wpt/test-url.js']['class'], 'wpt-wrapper')
            self.assertEqual(by_path['cctest/test_native.cc']['class'], 'native-test')
            self.assertEqual(by_path['README.md']['class'], 'root-metadata')
            suite_map = {suite['name']: suite for suite in suites}
            self.assertEqual(suite_map['addons']['kind'], 'native-addon')
            self.assertEqual(suite_map['wpt']['kind'], 'wpt-custom')
            self.assertTrue(suite_map['wpt']['uncertainty'])
            self.assertTrue(suite_map['unknown']['uncertainty'])
            self.assertIn('test/system-ca/test.cfg.py', suite_map['system-ca']['evidence'])
            self.assertEqual(suite_map['system-ca']['kind'], 'manual-suite')
            self.assertIn('only testcfg.py', suite_map['system-ca']['uncertainty'])
            self.assertEqual(by_path['system-ca/test-ca.js']['class'], 'manual-test-source')

    def test_cli_cleans_owned_official_tree_on_success_and_failure(self):
        for fails in (False, True):
            with self.subTest(failure=fails), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                config = base / 'tests/node_compat.json'
                config.parent.mkdir()
                config.write_text(json.dumps({'suite': {'sha256': 'fixture'}}))
                staging = base / 'build/releases/extracted/private-call'
                official = staging / 'node-fixture'
                official.mkdir(parents=True)
                unrelated = staging.parent / 'other-call/node-fixture'
                unrelated.mkdir(parents=True)
                marker = unrelated / 'preserve'
                marker.write_text('unrelated')
                cache = base / 'build/releases/downloads/archive'
                cache.parent.mkdir(parents=True)
                cache.write_text('verified cache')
                output = base / 'build/report.json'
                result = {'totals': {}}
                argv = ['node_inventory.py', '--release', '26.5.1', '--output', str(output)]
                with patch.object(inventory, 'ROOT', base), \
                     patch.object(inventory, 'prepare_release', return_value={
                         'root': str(official), 'archive_sha256': 'fixture'}), \
                     patch.object(inventory.node_compat, 'extract', return_value=base), \
                     patch.object(inventory, 'compare_trees', return_value=result,
                                  side_effect=RuntimeError('fixture failure') if fails else None), \
                     patch.object(sys, 'argv', argv), patch('builtins.print'):
                    if fails:
                        with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
                            inventory.main()
                    else:
                        inventory.main()
                        self.assertTrue(output.is_file())
                self.assertFalse(staging.exists())
                self.assertEqual(marker.read_text(), 'unrelated')
                self.assertEqual(cache.read_text(), 'verified cache')


if __name__ == '__main__':
    unittest.main()
