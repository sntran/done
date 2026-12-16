"""Exercise the pinned Linux runner's dispatch and evidence boundaries."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from bootstrap import sha256
import node_differential as runner
from node_release import release_pin


CHILD_SOURCE = """
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
console.log(createHash('sha256').update(readFileSync(process.execPath)).digest('hex'));
"""


class NodeDifferentialTests(unittest.TestCase):
    def test_expose_internals_requires_both_real_modes(self):
        for failure in (None, 'hidden', 'exposed', 'changed', 'crash'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                def execute(argv, env, cwd, timeout, output):
                    mode = argv[-1]
                    self.assertEqual('--expose-internals' in argv, mode == 'exposed')
                    if failure == 'changed':
                        (cwd / argv[-2]).write_text('')
                    log = output / 'stdout.log'
                    log.write_text('wrong' if failure == mode else 'node-expose-internals:' + mode)
                    return dict(status='crash' if failure == 'crash' else 'exit-zero',
                                logs={'stdout': {'path': str(log)}})
                with patch.object(runner, 'execute', execute), \
                     patch.object(runner.node_compat, 'child_node_path', return_value={}), \
                     patch.object(runner.node_windows, 'child_node_path', return_value={}), \
                     patch.object(runner, 'environment', return_value={}):
                    probe = runner.probe_candidate_expose_internals(['done', 'node'], base, base, 10)
                self.assertEqual(probe['supported'], failure is None)
                self.assertEqual(set(probe['observations']), {'hidden', 'exposed'})

    def test_upstream_directives_follow_driver_tokenization(self):
        source = '//  Flags: --no-warnings --expose-gc\n//\tEnv: VALUE=real UV_THREADPOOL_SIZE=2\n'
        flags, variables, issues = runner.source_metadata(source)
        self.assertEqual(flags, ['--no-warnings', '--expose-gc'])
        self.assertEqual(variables, {'VALUE': 'real', 'UV_THREADPOOL_SIZE': '2'})
        self.assertEqual(issues, [])
        for directive in ('// RLIMIT_AS: 1024', '// Env: BAD', '// Env: PATH=/tmp',
                          '// Env: VALUE=a=b', '// Flags: --no-warnings\n// Flags: --expose-gc'):
            with self.subTest(directive=directive):
                self.assertTrue(runner.source_metadata(directive)[2])

    def test_class_and_driver_both_gate_case_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'test/parallel').mkdir(parents=True)
            config = root / 'test/parallel/testcfg.py'
            config.write_text('canonical parallel fixture')
            body = root / 'test/parallel/test-sample.js'
            body.write_text('require("../common")')
            release = '26.15.0'
            archive_sha256 = release_pin(release, 'source')['sha256']
            suite = dict(name='parallel', kind='javascript', drivers=['ParallelTestConfiguration'])
            row = dict(path='parallel/test-sample.js', official={
                'sha256': sha256(body), 'class': 'javascript-test', 'test_entry': True,
            })
            inventory = dict(schema_version=1, release=release,
                             inputs={'official': {'archive_sha256': archive_sha256}},
                             suites={'official': [suite]}, files=[row])
            with patch.object(runner, 'PARALLEL_CONFIG_SHA256', sha256(config)):
                self.assertIsNone(runner.case_details(root, inventory, row['path'])['reason'])
                body.write_text('different body')
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    runner.case_details(root, inventory, row['path'])
                body.write_text('require("../common")')
                status = root / 'test/parallel/parallel.status'
                status.write_text('prefix parallel\n[$system==linux]\ntest-sam*: SKIP\n')
                self.assertIn('status rule', runner.case_details(root, inventory, row['path'])['reason'])
                status.unlink()
                root_status = root / 'test/root.status'
                root_status.write_text('[$mode==debug]\nparallel/test-sample: SLOW\n')
                details = runner.case_details(root, inventory, row['path'])
                self.assertIsNone(details['reason'])
                self.assertEqual(details['status_rules'][0]['file'], 'root.status')
                self.assertEqual(details['status_rules'][0]['condition'], '[$mode==debug]')
                root_status.write_text('[$mode==debug]\nparallel/test-sample: SKIP\n')
                self.assertIn('status rule', runner.case_details(root, inventory, row['path'])['reason'])
                root_status.write_text('[true]\nparallel/test-sample: SLOW\n')
                details = runner.case_details(root, inventory, row['path'])
                self.assertIsNone(details['reason'])
                self.assertEqual(details['status_rules'][0]['rule'], 'parallel/test-sample: SLOW')
                root_status.unlink()
                body.write_text("spawn(process.execPath, [], { 'detached': true }).unref()")
                row['official']['sha256'] = sha256(body)
                details = runner.case_details(root, inventory, row['path'])
                self.assertIn('detached', details['reason'])
                body.write_text('require("../common")')
                row['official']['sha256'] = sha256(body)
                config.write_text('canonical driver with extra options')
                self.assertIn('configuration', runner.case_details(root, inventory, row['path'])['reason'])
            for path, classification, driver in (
                ('known_issues/test-case.js', 'javascript-test', 'SimpleTestConfiguration'),
                ('abort/test-case.js', 'javascript-test', 'AbortTestConfiguration'),
                ('pseudo-tty/test-case.js', 'tty-test', 'TTYTestConfiguration'),
                ('wpt/test-case.js', 'wpt-wrapper', 'WPTTestConfiguration'),
                ('addons/fixture/test-case.js', 'native-addon-test', 'AddonTestConfiguration'),
                ('parallel/test-case.js', 'fixture', 'ParallelTestConfiguration'),
            ):
                with self.subTest(path=path):
                    other = root / 'test' / path
                    other.parent.mkdir(parents=True, exist_ok=True)
                    other.write_text('must not execute')
                    inventory['files'] = [dict(path=path, official={
                        'sha256': sha256(other), 'class': classification, 'test_entry': True,
                    })]
                    inventory['suites']['official'] = [
                        dict(name=path.split('/')[0], kind='javascript', drivers=[driver])
                    ]
                    self.assertIsNotNone(runner.case_details(root, inventory, path)['reason'])

    @unittest.skipUnless(sys.platform == 'linux' and os.uname().machine == 'x86_64',
                         'runner only supports Linux x64')
    def test_altered_candidate_prevents_preparation_or_launch(self):
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory)
            artifact = record / 'done.com'
            artifact.write_bytes(b'MZqFpD original')
            (record / 'result.json').write_text(json.dumps(dict(
                passed=True, build_returncode=0, smoke_returncode=0,
                entropy_probe=dict(tested=True, passed=True), engine_distribution='official',
                candidate_sha256=sha256(artifact))))
            (record / 'inputs.json').write_text(json.dumps(dict(
                quickjs=dict(distribution='official'), toolchain=dict(version='unused'))))
            artifact.write_bytes(b'MZqFpD altered')
            with patch.object(runner, 'prepare_release') as prepare, \
                 patch.object(runner, 'official_source') as source, \
                 patch.object(runner.subprocess, 'Popen') as launch:
                with self.assertRaisesRegex(ValueError, 'differs from its recorded manifest'):
                    runner.run_case('26.15.0', record, 'parallel/test-path-join.js', 1)
            prepare.assert_not_called()
            source.assert_not_called()
            launch.assert_not_called()

    @unittest.skipUnless(sys.platform == 'linux', 'observation helper uses Linux process groups')
    def test_observation_records_output_isolation_and_launch_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree = root / 'source'
            tree.mkdir()
            (tree / 'test.js').write_text('original')
            digest = sha256(tree / 'test.js')
            tool = root / 'fixture-executable'
            tool.write_text('#!/bin/sh\nprintf "%s\n" "$VALUE"\nprintf changed > test.js\nexit 17\n')
            tool.chmod(0o755)
            with patch.dict(os.environ, {'RUNNER_SECRET': 'never-inherit-this'}):
                result = runner.observe('fixture', [tool], ['--no-warnings'], {'VALUE': 'upstream'},
                                        tree, 'test.js', digest, root, 2)
            self.assertEqual(result['argv'][1:], ['--no-warnings', './test.js'])
            self.assertEqual(result['status'], 'fail')
            self.assertEqual(result['returncode'], 17)
            self.assertEqual(result['exit_code'], 17)
            self.assertIsNone(result['signal'])
            self.assertEqual(result['file_sha256_before'], digest)
            self.assertNotEqual(result['file_sha256_after'], digest)
            self.assertEqual(sha256(tree / 'test.js'), digest)
            self.assertNotIn('RUNNER_SECRET', result['env_overrides'])
            self.assertEqual(Path(result['logs']['stdout']['path']).read_text(), 'upstream\n')
            blocked = runner.observe('missing', [root / 'missing-binary'], [], {},
                                     tree, 'test.js', digest, root, 2)
            self.assertEqual(blocked['status'], 'blocked-launch')
            self.assertIsNone(blocked['returncode'])

    @unittest.skipUnless(os.getenv('DONE_PARITY_TEST_RECORD'),
                         'set DONE_PARITY_TEST_RECORD to verify real child executable digests')
    def test_real_bare_node_and_execpath_children(self):
        # Deliberately not inventory entries. These trusted local smoke fixtures exercise
        # the same observation path without making synthetic claims about upstream tests.
        release = '26.15.0'
        record = Path(os.environ['DONE_PARITY_TEST_RECORD'])
        artifact, manifest, loader = runner.node_compat.runtime_identity(record=record)
        build = ROOT / 'build/node-parity'
        prep = runner.prepare_release(release, 'linux-x64')
        node = Path(prep['root']) / 'bin/node'
        self.addCleanup(runner.shutil.rmtree, Path(prep['root']).parent)
        with tempfile.TemporaryDirectory(prefix='child-identity-', dir=build) as directory:
            work = Path(directory)
            fixture = work / 'source'
            fixture.mkdir()
            for dispatch in ('bare-node', 'exec-path'):
                path = fixture / (dispatch + '.cjs')
                child_command = "'node'" if dispatch == 'bare-node' else 'process.execPath'
                path.write_text(f"""
                    const {{ spawnSync }} = require('node:child_process');
                    const child = spawnSync({child_command}, ['-e', {json.dumps(CHILD_SOURCE)}],
                                            {{ encoding: 'utf8' }});
                    if (child.error) throw child.error;
                    if (child.status !== 0) throw new Error(child.stderr || String(child.signal));
                    process.stdout.write(child.stdout);
                """)
                for runtime, command, expected in (
                    ('reference', [node], sha256(node)),
                    ('candidate', [loader, '-', artifact, 'node'], manifest['sha256']),
                ):
                    with self.subTest(runtime=runtime, dispatch=dispatch):
                        result = runner.observe(runtime + '-' + dispatch, command, [], {}, fixture,
                                                path.name, sha256(path), work, 30)
                        stdout = Path(result['logs']['stdout']['path']).read_text().strip()
                        stderr = Path(result['logs']['stderr']['path']).read_text()
                        self.assertEqual(result['status'], 'exit-zero', stderr)
                        self.assertEqual(stdout, expected)


if __name__ == '__main__':
    unittest.main()
