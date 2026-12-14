"""Map historical evidence without claiming parity with a different source body."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from node_gap_report import build_queue


class GapQueueTests(unittest.TestCase):
    def row(self, name, node, candidate):
        return dict(test='parallel/test-' + name + '.js', topic='workers', sha256_before='a' * 64,
                    test_unchanged=True, node=dict(status=node, command=['node', name]),
                    done=dict(status=candidate, command=['done.com', name],
                              stderr='Uncaught AssertionError: unexpected globals', stderr_log='stderr.log'))

    def test_queue_keeps_all_status_pairs_and_maps_source_bodies(self):
        rows = [self.row('gap', 'pass', 'fail'), self.row('fixed', 'pass', 'pass'),
                self.row('skip', 'pass', 'skip'), self.row('both', 'skip', 'skip'),
                self.row('other', 'skip', 'pass')]
        historical = dict(reference={'version': 'v26.5.1'}, runtime={'sha256': '0' * 64}, runs=rows)
        inventory = dict(release='26.15.0', files=[{
            'path': rows[0]['test'], 'official': {'sha256': 'b' * 64, 'class': 'javascript-test'},
        }])
        report = build_queue(historical, [inventory])
        self.assertEqual(sum(report['status_pairs'].values()), 5)
        self.assertEqual(report['gap_count'], 2)
        gap, skip = report['gaps']
        self.assertEqual(gap['official'][0]['source_relation'], 'changed')
        self.assertEqual(skip['official'][0]['source_relation'], 'missing')
        self.assertEqual(gap['candidate']['diagnostic'], 'Uncaught AssertionError: unexpected globals')
        self.assertEqual(gap['candidate']['logs']['stderr'], 'stderr.log')
        self.assertFalse(report['official_retested'])

    def test_duplicate_cases_cannot_inflate_the_denominator(self):
        row = self.row('gap', 'pass', 'fail')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            build_queue(dict(reference={'version': 'v26.5.1'},
                             runtime={'sha256': '0' * 64}, runs=[row, row]), [])


class OfficialAttachmentTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        import json
        from node_release import release_pin
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.inventory = dict(schema_version=1, release='26.15.0',
            inputs={'official': {'archive_sha256': release_pin('26.15.0', 'source')['sha256']}},
            suites={'official': [dict(name='parallel', kind='javascript', drivers=['ParallelTestConfiguration'])]},
            files=[dict(path='parallel/test-gap.js', official=dict(sha256='b' * 64,
                        **{'class': 'javascript-test'}, test_entry=True))])
        self.inventory_path = self.base / 'inventory.json'
        self.inventory_path.write_text(json.dumps(self.inventory))
        row = GapQueueTests().row('gap', 'pass', 'fail')
        self.queue = build_queue(dict(reference={'version': 'v26.5.1'},
            runtime={'sha256': 'c' * 64}, runs=[row]), [self.inventory])

    def report(self, name='one'):
        import hashlib
        import json
        import node_shards as shards
        from node_release import release_pin
        folder = self.base / name
        folder.mkdir()
        plan = shards.make_plan(self.inventory_path, 'linux-x64', 1)
        raw = shards.missing_report(plan, plan['shards'][0]['cases'][0])
        raw['candidate'] = dict(executable_sha256='c' * 64, loader_sha256='d' * 64,
                                engine='quickjs', engine_distribution='official')
        raw['reference'] = dict(executable_sha256='e' * 64,
            archive_sha256=release_pin('26.15.0', 'linux-x64')['sha256'])
        for observation in raw['observations']:
            logs = {}
            for stream in ('stdout', 'stderr'):
                path = folder / (observation['label'] + stream)
                body = b'AssertionError: real diagnostic\n' if stream == 'stderr' else b''
                path.write_bytes(body)
                logs[stream] = dict(path=str(path), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
            observation.update(status='fail', returncode=1, command=['runtime', 'test-gap.js'],
                logs=logs, file_sha256_before='b' * 64, file_sha256_after='b' * 64, file_unchanged=True)
        path = folder / 'result.json'
        path.write_text(json.dumps(raw))
        return path

    def attach(self, reports=(), diagnostics=()):
        from node_gap_report import attach_reports
        return attach_reports(self.queue, [self.inventory_path], reports, diagnostics)

    def test_real_retries_preserve_mapping_and_unobserved_windows(self):
        result = self.attach([self.report(), self.report('two')])
        mapping = result['gaps'][0]['official'][0]
        self.assertEqual(mapping['source_relation'], 'changed')
        linux = mapping['platforms']['linux-x64']
        self.assertEqual(len(linux['attempts']), 2)
        self.assertEqual(linux['attempts'][0]['observations'][2]['diagnostic'], 'AssertionError: real diagnostic')
        self.assertEqual(linux['attempts'][0]['observations'][2]['command'], ['runtime', 'test-gap.js'])
        self.assertEqual(mapping['platforms']['win-x64']['status'], 'not-run')
        self.assertFalse(result['official_retested'])
        self.assertEqual(result['pending_official_runs'], 1)

    def test_independent_identity_and_log_validation(self):
        import json
        path = self.report()
        original = json.loads(path.read_text())
        for key, value in (('candidate', {'executable_sha256': 'f' * 64}),
                           ('source', {'inventory_sha256': '0' * 64}),
                           ('reference', {'archive_sha256': '0' * 64}),
                           ('case', {'source_sha256': '0' * 64}),
                           ('case', {'path': 'parallel/not-in-queue.js'})):
            import copy
            raw = copy.deepcopy(original)
            raw[key].update(value)
            path.write_text(json.dumps(raw))
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.attach([path])
        path.write_text(json.dumps(original))
        Path(original['observations'][0]['logs']['stderr']['path']).write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'log bytes'):
            self.attach([path])

    def test_reduced_preflight_is_diagnostic_only_and_duplicate_rejected(self):
        path = self.report()
        (path.parent / 'reduced-fixture-scope.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'reduced'):
            self.attach([path])
        result = self.attach(diagnostics=[path])
        linux = result['gaps'][0]['official'][0]['platforms']['linux-x64']
        self.assertEqual(linux['attempts'], [])
        self.assertEqual(len(linux['diagnostics']), 1)
        self.assertFalse(linux['diagnostics'][0]['official_lane_qualified'])
        self.assertEqual(result['pending_official_runs'], 2)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.attach(diagnostics=[path, path])

    def test_unobserved_and_unsupported_rows_stay_not_run(self):
        import json
        self.inventory['suites']['official'][0]['drivers'] = ['UnsupportedConfiguration']
        self.inventory_path.write_text(json.dumps(self.inventory))
        result = self.attach()
        linux = result['gaps'][0]['official'][0]['platforms']['linux-x64']
        self.assertEqual(linux['status'], 'not-run')
        self.assertIn('Unsupported', linux['reason'])
        self.assertEqual(result['pending_official_runs'], 2)
        with self.assertRaisesRegex(ValueError, 'Unsupported driver'):
            self.attach([self.report()])

    def test_inline_unqualified_markers_cannot_promote_reports(self):
        import json
        path = self.report()
        raw = json.loads(path.read_text())
        raw['qualification'] = {'qualified': False, 'reason': 'reduced fixture preflight'}
        path.write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError, 'Unqualified'):
            self.attach([path])
        result = self.attach(diagnostics=[path])
        self.assertEqual(result['pending_official_runs'], 2)

    def test_partial_observation_does_not_complete_retest(self):
        import json
        path = self.report()
        raw = json.loads(path.read_text())
        raw['observations'][2].update(status='not-run', reason='Unsupported prerequisite')
        path.write_text(json.dumps(raw))
        result = self.attach([path])
        linux = result['gaps'][0]['official'][0]['platforms']['linux-x64']
        self.assertEqual(linux['status'], 'not-run')
        self.assertEqual(linux['attempts'][0]['observations'][2]['reason'], 'Unsupported prerequisite')
        self.assertEqual(result['pending_official_runs'], 2)

    def test_blocked_launch_remains_pending_for_each_required_observer(self):
        import json
        from node_release import release_pin
        windows = self.report('windows')
        raw = json.loads(windows.read_text())
        raw['platform'] = 'win-x64'
        raw['candidate']['loader_sha256'] = None
        raw['reference']['archive_sha256'] = release_pin('26.15.0', 'win-x64')['sha256']
        windows.write_text(json.dumps(raw))
        for label in ('reference-1', 'reference-2', 'candidate'):
            path = self.report('blocked-' + label)
            raw = json.loads(path.read_text())
            blocked = next(row for row in raw['observations'] if row['label'] == label)
            blocked.update(status='blocked-launch', returncode=None, reason='Process start denied')
            path.write_text(json.dumps(raw))
            with self.subTest(label=label):
                result = self.attach([path, windows])
                platforms = result['gaps'][0]['official'][0]['platforms']
                self.assertEqual(platforms['linux-x64']['status'], 'not-run')
                self.assertEqual(platforms['win-x64']['status'], 'observed')
                attempt = platforms['linux-x64']['attempts'][0]
                preserved = next(row for row in attempt['observations'] if row['label'] == label)
                self.assertEqual(preserved['status'], 'blocked-launch')
                self.assertEqual(preserved['reason'], 'Process start denied')
                self.assertEqual(result['pending_official_runs'], 1)
                self.assertFalse(result['official_retested'])
