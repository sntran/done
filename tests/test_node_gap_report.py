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
