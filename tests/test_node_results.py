"""Classification is replayable evidence, not a runtime execution gate."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import node_results as results


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.serial = 0

    def observation(self, text='', status='exit-zero', code=0):
        self.serial += 1
        logs = {}
        for stream, body in [('stdout', text.encode()), ('stderr', b'')]:
            path = self.root / f'{self.serial}-{stream}'
            path.write_bytes(body)
            logs[stream] = dict(path=str(path), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        return dict(status=status, returncode=code, exit_code=code if code >= 0 else None,
                    signal=-code if code < 0 else None, logs=logs, file_unchanged=True)

    def report(self, *rows):
        return dict(schema_version=1, case={'path': 'parallel/test-a.js'}, observations=[
            dict(row, label=label) for label, row in zip(results.LABELS, rows)])

    def test_silent_pass_has_no_invented_subtests(self):
        row = results.classify_observation(self.observation())
        self.assertEqual(row['status'], 'pass')
        self.assertEqual(row['tap']['subtests'], [])

    def test_nested_skip_and_file_denominator(self):
        tap = ('TAP version 13\n# Subtest: group\n    ok 1 - works\n'
               '    ok 2 - optional # SKIP missing prerequisite\n    1..2\nok 1 - group\n1..1\n')
        obs = self.observation(tap)
        row = results.classify_observation(obs)
        self.assertEqual(row['status'], 'partial-skip')
        self.assertEqual(row['tap']['subtests'][0]['children'][1]['id'], 2)
        self.assertEqual(row['tap']['subtests'][0]['children'][1]['status'], 'skip')
        report = results.classify_report(self.report(obs, obs, obs))
        self.assertEqual(sum(report['file_totals']['candidate'].values()), 1)
        self.assertFalse(report['comparable_pass'])

    def test_nested_zero_plan_is_not_a_pass(self):
        tap = ('TAP version 13\n# Subtest: empty\n'
               '    1..0 # SKIP missing fixture\nok 1 - empty\n1..1\n')
        self.assertEqual(results.classify_observation(self.observation(tap))['status'], 'skip')

    def test_default_node_reporter_summaries_do_not_invent_subtests(self):
        footer = ('ℹ tests 3\nℹ suites 0\nℹ pass 2\nℹ fail 0\n'
                  'ℹ cancelled 0\nℹ skipped 1\nℹ todo 0\nℹ duration_ms 36.5843\n')
        row = results.classify_observation(self.observation('✔ root (5.1573ms)\n' + footer))
        self.assertEqual(row['status'], 'partial-skip')
        self.assertEqual(row['tap']['subtests'], [])
        self.assertEqual(row['spec_summary']['skipped'], 1)
        self.assertEqual(results.classify_observation(
            self.observation(footer.replace('ℹ pass 2', 'ℹ pass 1')))['status'], 'fail')

    def test_nonzero_dominates_passing_subtests(self):
        row = results.classify_observation(self.observation('TAP version 13\nok 1 - fine\n1..1\n', 'fail', 1))
        self.assertEqual(row['status'], 'fail')
        self.assertEqual(row['tap']['subtests'][0]['status'], 'pass')

    def test_disagreeing_references_are_unstable(self):
        report = results.classify_report(self.report(self.observation(), self.observation(status='fail', code=1), self.observation()))
        self.assertTrue(report['reference_unstable'])
        self.assertFalse(report['comparable_pass'])

    def test_same_file_status_but_different_subtests_is_unstable(self):
        report = results.classify_report(self.report(
            self.observation('TAP version 13\nok 1 - a\n1..1\n'),
            self.observation('TAP version 13\nok 1 - b\n1..1\n'), self.observation()))
        self.assertTrue(report['reference_unstable'])

    def test_signatures_ignore_ephemeral_tap_descriptions_not_stable_labels(self):
        def tap(root, pid, duration, label='reads'):
            name = f'{label} "{root}" pid={pid} ({duration}ms)'
            return (f'TAP version 13\n# Subtest: {name}\n'
                    f'    ok 1 - {name}\n    1..1\nok 1 - {name}\n1..1\n')
        texts = [tap('/tmp/reference-one/fixture.js', 123, '1.25'),
                 tap('/tmp/reference-two/fixture.js', 456, '9.75'),
                 tap(r'C:\temp\candidate\fixture.js', 789, '0.01')]
        raw = self.report(*(self.observation(text) for text in texts))
        snapshot = copy.deepcopy(raw)
        classified = results.classify_report(raw)
        self.assertFalse(classified['reference_unstable'])
        self.assertTrue(classified['comparable_pass'])
        self.assertEqual(classified['raw_report'], snapshot)
        for row, text in zip(classified['files'][0]['observations'], texts):
            self.assertEqual(row['tap']['subtests'][0]['id'], 1)
            self.assertIn(row['tap']['subtests'][0]['name'], text)
            self.assertEqual(Path(row['logs']['stdout']['path']).read_text(), text)
        changed_label = results.classify_report(self.report(
            self.observation(texts[0]),
            self.observation(tap('/tmp/other/file.js', 111, '2.0', 'writes')),
            self.observation(texts[2])))
        self.assertTrue(changed_label['reference_unstable'])
        # Bare assertion numbers and relative API names are semantic, not PIDs/paths.
        self.assertNotEqual(results.semantic_label('read/write case 12'),
                            results.semantic_label('read/write case 13'))
        self.assertEqual(results.semantic_label('read/write case 12'), 'read/write case 12')
        self.assertEqual(results.semantic_label('fetch https://example.test/a'),
                         'fetch https://example.test/a')
        self.assertEqual(results.semantic_label('elapsed_ms=12.25 PID: 98'),
                         'elapsed_ms=<duration> PID: <pid>')

    def test_quoted_absolute_paths_with_spaces_are_not_semantic(self):
        paths = ('/tmp/reference one/fixture.js', r'C:\temp\reference two\fixture.js',
                 r'\\host\path\candidate three\fixture.js')
        texts = [f'TAP version 13\nok 1 - reads "{path}" in order\n1..1\n' for path in paths]
        report = self.report(*(self.observation(text) for text in texts))
        classified = results.classify_report(report)
        self.assertFalse(classified['reference_unstable'])
        self.assertTrue(classified['comparable_pass'])
        self.assertEqual(classified['raw_report'], report)
        self.assertEqual(results.semantic_label("reads '/tmp/a b' not 'relative case'"),
                         "reads '<absolute-path>' not 'relative case'")
        self.assertEqual(results.semantic_label('gets "https://example.test/a b"'),
                         'gets "https://example.test/a b"')

    def test_killed_timeout_missing_prerequisite_and_not_run(self):
        for status, code in [('crash', -9), ('timeout', -9), ('blocked-launch', 0), ('not-run', 0)]:
            with self.subTest(status=status):
                obs = self.observation(status=status, code=code)
                self.assertEqual(results.classify_observation(obs)['status'], status)
        row = results.classify_observation(self.observation('1..0 # Skipped: missing openssl\n'))
        self.assertEqual(row['status'], 'skip')

    def test_replay_preserves_raw_and_rejects_tampered_logs(self):
        raw = self.report(*[self.observation() for _ in range(3)])
        snapshot = copy.deepcopy(raw)
        path = self.root / 'result.json'
        path.write_text(json.dumps(raw))
        classified = results.reclassify(path)
        self.assertEqual(classified['raw_report'], snapshot)
        self.assertEqual(raw, snapshot)
        self.assertTrue(classified['comparable_pass'])
        Path(raw['observations'][0]['logs']['stdout']['path']).write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'log'):
            results.reclassify(path)

    def test_malformed_tap_never_passes_and_app_output_is_not_tap(self):
        for text in ['TAP version 13\nok 1 - a\n1..2\n', 'TAP version 13\nweird\n1..0\n',
                     'TAP version 13\nnot ok 1 - broken\n1..1\n']:
            self.assertEqual(results.classify_observation(self.observation(text))['status'], 'fail')
        row = results.classify_observation(self.observation('application says ok 1 - hello\n'))
        self.assertFalse(row['tap']['recognized'])
        self.assertEqual(row['status'], 'pass')

    def test_all_skip_and_zero_tests_are_not_complete_passes(self):
        for text in ['TAP version 13\nok 1 - x # SKIP optional\n1..1\n', 'TAP version 13\n1..0\n']:
            self.assertEqual(results.classify_observation(self.observation(text))['status'], 'skip')


if __name__ == '__main__':
    unittest.main()
