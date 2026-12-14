"""Official denominator partitioning and fail-closed evidence merging."""
import copy
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import node_shards as shards
from node_release import release_pin


class NodeShardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'inventory.json'
        self.inventory = dict(schema_version=1, release='26.15.0',
            inputs={'official': {'archive_sha256': release_pin('26.15.0', 'source')['sha256']}},
            suites={'official': [dict(name='parallel', kind='javascript',
                                      drivers=['ParallelTestConfiguration'])]}, files=[])
        for name, classification, entry, official in (
                ('parallel/test-b.js', 'javascript-test', True, True),
                ('parallel/test-a.js', 'javascript-test', True, True),
                ('addons/test-native.js', 'native-addon-test', True, True),
                ('common/support.js', 'fixture', False, True),
                ('parallel/vendored-only.js', 'javascript-test', True, False)):
            self.inventory['files'].append(dict(path=name, relation='official-only',
                official=dict(sha256='a' * 64, **{'class': classification}, test_entry=entry) if official else None))
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.inventory))

    def plan(self, count=2):
        return shards.make_plan(self.path, 'linux-x64', count)

    def test_partition_uses_all_official_entries_not_support_or_vendored(self):
        plan = self.plan()
        self.assertEqual(plan, self.plan())
        names = [row['path'] for group in plan['shards'] for row in group['cases']]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {'parallel/test-a.js', 'parallel/test-b.js', 'addons/test-native.js'})
        self.assertEqual(plan['selected_count'], 3)
        self.assertEqual(shards.merge(plan, [shards.collect(plan, i) for i in (1, 0)])['selected_count'], 3)

    def test_explicit_not_run_rows_and_no_false_pass(self):
        plan = self.plan(1)
        result = shards.collect(plan, 0)
        native = result['rows'][0]
        self.assertIn('Unsupported', native['raw_report']['observations'][0]['reason'])
        for row in result['rows']:
            self.assertEqual([obs['status'] for obs in row['file']['observations']], ['not-run'] * 3)
            self.assertFalse(row['file']['comparable_pass'])
        merged = shards.merge(plan, [result])
        self.assertEqual(merged['comparable_pass_count'], 0)

    def test_missing_duplicate_and_mismatched_evidence_rejected(self):
        plan = self.plan()
        pair = [shards.collect(plan, i) for i in range(2)]
        for broken in ([pair[0]], [pair[0], pair[0]], pair + [pair[0]]):
            with self.subTest(broken=len(broken)), self.assertRaises(ValueError):
                shards.merge(plan, broken)
        for mutate in (
            lambda value: value[0].update(platform='win-x64'),
            lambda value: value[0].update(plan_sha256='0' * 64),
            lambda value: value[0]['inventory'].update(sha256='0' * 64),
            lambda value: value[0]['rows'].pop(),
            lambda value: value[0]['rows'].append(value[0]['rows'][0]),
            lambda value: value[0]['rows'][0]['raw_report'].update(release='26.5.1'),
            lambda value: value[0]['rows'][0]['raw_report']['case'].update(source_sha256='b' * 64),
            lambda value: value[0]['rows'][0]['raw_report']['observations'].pop(),
            lambda value: value[0]['rows'][0]['file'].update(comparable_pass=True),
        ):
            broken = copy.deepcopy(pair)
            mutate(broken)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                shards.merge(plan, broken)

    def test_invalid_or_altered_inventory_and_plan_rejected(self):
        plan = self.plan()
        self.inventory['files'].append(self.inventory['files'][0])
        self.save()
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            self.plan()
        self.inventory['files'].pop()
        self.inventory['files'][0]['official']['sha256'] = 'b' * 64
        self.save()
        with self.assertRaises(ValueError):
            shards.collect(plan, 0)
        for count in (0, -1, True):
            with self.assertRaises(ValueError):
                self.plan(count)
        self.assertEqual(shards.merge(self.plan(5), [shards.collect(self.plan(5), i) for i in range(5)])['selected_count'], 3)

    def measured(self, plan, case, candidate='c' * 64):
        raw = shards.missing_report(plan, case)
        raw['candidate'] = dict(executable_sha256=candidate, loader_sha256='d' * 64,
                               engine='quickjs', engine_distribution='official')
        raw['reference'] = dict(executable_sha256='e' * 64,
                                archive_sha256=release_pin(plan['release'], plan['platform'])['sha256'])
        raw['observations'] = []
        for label in ('reference-1', 'reference-2', 'candidate'):
            logs = {}
            for stream in ('stdout', 'stderr'):
                path = Path(self.temp.name) / (case['path'].replace('/', '-') + label + stream)
                path.write_bytes(b'')
                logs[stream] = dict(path=str(path), bytes=0, sha256=shards.hashlib.sha256(b'').hexdigest())
            raw['observations'].append(dict(label=label, status='exit-zero', returncode=0,
                                           file_sha256_before=case['source_sha256'],
                                           file_sha256_after=case['source_sha256'],
                                           file_unchanged=True, logs=logs))
        return raw

    def test_raw_reports_replayed_and_candidate_identity_preserved(self):
        plan = self.plan(1)
        cases = plan['shards'][0]['cases'][1:]
        raw = self.measured(plan, cases[0])
        result = shards.collect(plan, 0, [raw])
        merged = shards.merge(plan, [result])
        self.assertEqual(merged['comparable_pass_count'], 1)
        self.assertEqual(merged['candidate_identity'][0], 'c' * 64)
        for reports in ([raw, raw], [raw, self.measured(plan, cases[1], 'f' * 64)]):
            with self.assertRaises(ValueError):
                shards.collect(plan, 0, reports)
        wrong_reference = copy.deepcopy(raw)
        wrong_reference['reference']['archive_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'reference archive'):
            shards.collect(plan, 0, [wrong_reference])
        changed = copy.deepcopy(raw)
        changed['source']['inventory_sha256'] = '0' * 64
        with self.assertRaises(ValueError):
            shards.collect(plan, 0, [changed])
        Path(raw['observations'][0]['logs']['stdout']['path']).write_text('changed')
        with self.assertRaisesRegex(ValueError, 'log bytes'):
            shards.merge(plan, [result])

    def test_measured_source_identity_and_mutation_evidence(self):
        plan = self.plan(1)
        case = plan['shards'][0]['cases'][1]
        raw = self.measured(plan, case)
        for changes in ({'file_sha256_before': 'b' * 64},
                        {'file_sha256_after': 'b' * 64},
                        {'file_sha256_before': None},
                        {'file_sha256_after': 'invalid', 'file_unchanged': False},
                        {'file_unchanged': False}):
            altered = copy.deepcopy(raw)
            altered['observations'][0].update(changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, 'source'):
                shards.collect(plan, 0, [altered])
        valid = shards.collect(plan, 0, [raw])
        forged = copy.deepcopy(valid)
        forged['rows'][1]['raw_report']['observations'][0]['file_sha256_before'] = 'b' * 64
        with self.assertRaisesRegex(ValueError, 'source'):
            shards.merge(plan, [forged])
        for after in ('b' * 64, None):
            mutated = copy.deepcopy(raw)
            mutated['observations'][2].update(file_sha256_after=after, file_unchanged=False)
            result = shards.merge(plan, [shards.collect(plan, 0, [mutated])])
            self.assertEqual(result['comparable_pass_count'], 0)
            self.assertEqual(result['files'][1]['observations'][2]['status'], 'fail')

    def test_platform_loader_identity(self):
        for platform in shards.PLATFORMS:
            plan = shards.make_plan(self.path, platform, 1)
            case = plan['shards'][0]['cases'][1]
            for loader in (None, '', 'invalid', 'd' * 64):
                raw = self.measured(plan, case)
                raw['candidate']['loader_sha256'] = loader
                valid = loader == 'd' * 64 if platform == 'linux-x64' else loader is None
                with self.subTest(platform=platform, loader=loader):
                    if valid:
                        shards.collect(plan, 0, [raw])
                    else:
                        with self.assertRaisesRegex(ValueError, 'loader'):
                            shards.collect(plan, 0, [raw])

            raw = self.measured(plan, case)
            del raw['candidate']['loader_sha256']
            with self.assertRaisesRegex(ValueError, 'loader'):
                shards.collect(plan, 0, [raw])

    def test_reduced_fixture_evidence_cannot_count_as_production(self):
        plan = self.plan(1)
        case = plan['shards'][0]['cases'][1]
        raw = self.measured(plan, case)
        raw['qualification'] = {'qualified': False, 'reason': 'reduced-fixture preflight'}
        with self.assertRaisesRegex(ValueError, 'qualif'):
            shards.collect(plan, 0, [raw])
        del raw['qualification']
        raw['official_lane_qualified'] = False
        with self.assertRaisesRegex(ValueError, 'qualif'):
            shards.collect(plan, 0, [raw])
        del raw['official_lane_qualified']
        raw['source']['fixture_scope'] = 'reduced'
        with self.assertRaisesRegex(ValueError, 'qualif'):
            shards.collect(plan, 0, [raw])
        del raw['source']['fixture_scope']
        report_path = Path(self.temp.name) / 'result.json'
        report_path.write_text(json.dumps(raw))
        (report_path.parent / 'reduced-fixture-scope.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'reduced-fixture'):
            shards.read_report(report_path)
        plan_path = Path(self.temp.name) / 'plan.json'
        plan_path.write_text(json.dumps(plan))
        output_path = Path(self.temp.name) / 'shard.json'
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            shards.main(['collect', '--plan', str(plan_path), '--index', '0',
                         '--result', str(report_path), '--output', str(output_path)])
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(output_path.exists())

    @unittest.skipUnless(all((ROOT / 'build/node-parity' / release / 'inventory.json').exists()
                             for release in ('26.5.1', '26.15.0')),
                         'generate both pinned official inventories first')
    def test_actual_pinned_inventory_partition_reconciliation(self):
        for release, expected in (('26.5.1', 5901), ('26.15.0', 6583)):
            path = ROOT / 'build/node-parity' / release / 'inventory.json'
            for platform in shards.PLATFORMS:
                with self.subTest(release=release, platform=platform):
                    plan = shards.make_plan(path, platform, 17)
                    groups = [set(row['path'] for row in group['cases']) for group in plan['shards']]
                    self.assertEqual(len(set.union(*groups)), expected)
                    self.assertEqual(sum(map(len, groups)), expected)
                    for index, group in enumerate(groups):
                        self.assertTrue(all(not group.intersection(other) for other in groups[index + 1:]))
                    merged = shards.merge(plan, [shards.collect(plan, i) for i in range(17)])
                    self.assertEqual(merged['selected_count'], expected)
                    self.assertEqual(merged['comparable_pass_count'], 0)


if __name__ == '__main__':
    unittest.main()
