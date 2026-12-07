"""The compatibility harness must distinguish actual passes, skips and failures."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import node_compat as runner


class NodeCompatibilityHarnessTests(unittest.TestCase):
    def test_child_dispatch_quotes_paths_and_preserves_arguments(self):
        with tempfile.TemporaryDirectory(prefix='node dispatch ') as temporary:
            root = Path(temporary)
            executable = root / "measured '$ runtime.py"
            executable.write_text('import json,sys; print(json.dumps(sys.argv[1:]))')
            dispatch = runner.child_node_path(root / 'bin', [sys.executable, executable, 'fixed arg'])
            environment = dict(os.environ, PATH=dispatch['directory'] + os.pathsep + os.environ.get('PATH', ''))
            args = ['two words', '$(must remain literal)', "quote'\"", '']
            for name in ('node', 'nodejs'):
                result = runner.execute([name, *args], environment, root, 2, root, name)
                self.assertEqual(result['status'], 'pass', result)
                self.assertEqual(json.loads(result['stdout']), ['fixed arg', *args])
            self.assertEqual(dispatch['wrapper_sha256'], runner.sha256(root / 'bin/node'))

    def test_candidate_checks_do_not_depend_on_or_replace_the_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'build/ape-quickjs'
            work.mkdir(parents=True)
            binary = work / 'candidate.com'
            binary.write_bytes(b'MZqFpD synthetic candidate identity fixture')
            digest = runner.sha256(binary)
            result = dict(passed=True, build_returncode=0, smoke_returncode=0,
                          entropy_probe={'tested': True, 'passed': True}, engine_distribution='official',
                          candidate=str(binary), candidate_sha256=digest)
            (work / 'inputs.json').write_text(json.dumps(dict(
                quickjs={'distribution': 'official'}, toolchain={'version': 'fixture'}, cli_profile='runtime')))
            (root / 'upstream.json').write_text(json.dumps({'cosmocc': {'version': 'fixture'}}))
            loader = root / 'build/toolchains/cosmocc-fixture/bin/ape-x86_64.elf'
            loader.parent.mkdir(parents=True)
            loader.touch()
            with patch.object(runner, 'ROOT', root):
                (work / 'result.json').write_text(json.dumps(result))
                artifact, manifest, _ = runner.runtime_identity(candidate=True)
                self.assertEqual(artifact, binary)
                self.assertEqual(manifest['sha256'], digest)
                self.assertEqual(manifest['cli_profile'], 'runtime')
                self.assertFalse((root / 'dist').exists())
                result['entropy_probe']['passed'] = False
                (work / 'result.json').write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError, 'requires a successful'):
                    runner.runtime_identity(candidate=True)
                result['entropy_probe']['passed'] = True
                (work / 'result.json').write_text(json.dumps(result))
                binary.write_bytes(binary.read_bytes() + b'changed')
                with self.assertRaisesRegex(ValueError, 'differs from its recorded'):
                    runner.runtime_identity(candidate=True)

    def test_ci_annotations_retain_regressions_and_escape_workflow_commands(self):
        report = dict(baseline_passed=False, runs=[
            dict(test='known-gap.js', baseline_accepted=True, comparable_pass=False,
                 node={'status': 'pass'}, done={'status': 'fail'}),
            dict(test='regression.js', baseline_accepted=False, comparable_pass=False,
                 node={'status': 'pass'}, done={'status': 'timeout', 'stderr': '50%\n::notice::data'}),
        ])
        messages = runner.ci_diagnostics(report, baseline=True)
        self.assertEqual(len(messages), 1)
        self.assertIn('regression.js: done=timeout: 50%25%0A::notice::data', messages[0])
        self.assertNotIn('\n', messages[0])
        report['baseline_passed'] = True
        self.assertEqual(runner.ci_diagnostics(report, baseline=True), [])

    def test_saved_candidate_survives_a_new_build_and_rejects_modified_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = root / 'saved'
            record.mkdir()
            binary = record / 'done.com'
            original = b'MZqFpD saved identity fixture'
            binary.write_bytes(original)
            result = dict(passed=True, build_returncode=0, smoke_returncode=0,
                          entropy_probe={'tested': True, 'passed': True}, engine_distribution='official',
                          candidate=str(root / 'replaced-build-artifact'), candidate_sha256=runner.sha256(binary))
            (record / 'result.json').write_text(json.dumps(result))
            inputs = dict(quickjs={'distribution': 'official'}, toolchain={'version': 'saved'})
            (record / 'inputs.json').write_text(json.dumps(inputs))
            loader = root / 'build/toolchains/cosmocc-saved/bin/ape-x86_64.elf'
            loader.parent.mkdir(parents=True)
            loader.touch()
            with patch.object(runner, 'ROOT', root):
                artifact, manifest, actual_loader = runner.runtime_identity(record=record)
                self.assertEqual(artifact, binary)
                self.assertEqual(actual_loader, loader)
                self.assertEqual(manifest['sha256'], result['candidate_sha256'])
                self.assertFalse((root / 'dist').exists())
                binary.write_bytes(original + b'changed')
                with self.assertRaisesRegex(ValueError, 'differs from its recorded'):
                    runner.runtime_identity(record=record)
                binary.write_bytes(original)
                inputs['quickjs']['distribution'] = 'retired-engine'
                (record / 'inputs.json').write_text(json.dumps(inputs))
                with self.assertRaisesRegex(ValueError, 'requires a successful'):
                    runner.runtime_identity(record=record)

    def test_jsonc_preserves_urls_and_comment_tokens_in_strings(self):
        self.assertEqual(runner.parse_jsonc('''{
          // Test URLs must not lose their double slash.
          "url": "https://example.com/a,}", /* block */
          "quoted": "/* no comment */", "array": [1,2,],
        }'''), {'url': 'https://example.com/a,}', 'quoted': '/* no comment */', 'array': [1, 2]})

    def test_skip_is_never_a_pass_even_when_exit_is_zero(self):
        self.assertEqual(runner.status(0, '1..0 # Skipped: no crypto\n', ''), 'skip')
        self.assertEqual(runner.status(0, 'ok 1 # SKIP platform\n', ''), 'skip')
        self.assertEqual(runner.status(0, 'ok 1\n', ''), 'pass')
        self.assertEqual(runner.status(1, 'ok 1\n', ''), 'fail')
        self.assertEqual(runner.status(0, '', '', timed_out=True), 'timeout')

    def test_multiple_flag_lines_and_quoted_environment(self):
        result = runner.metadata('// Flags: --expose-gc\n// Flags: --no-warnings\n'
                                 '// Env: MESSAGE="two words" ANSWER=42\nrequire("node:test");')
        self.assertEqual(result['flags'], ['--expose-gc', '--no-warnings'])
        self.assertEqual(result['env'], {'MESSAGE': 'two words', 'ANSWER': '42'})
        self.assertTrue(result['uses_node_test'])
        self.assertEqual(runner.deno_flags(result['flags']),
                         (['--no-warnings'], [], ['--expose-gc']))
        with self.assertRaisesRegex(ValueError, 'Invalid upstream Env'):
            runner.metadata('// Env: INVALID')

    def test_upstream_exclusions_can_be_measured_without_enabling_stress(self):
        test = {'test': 'parallel/test-crypto-hash.js'}
        config = {'ignore': True, 'reason': 'Flaky on CI'}
        self.assertEqual(runner.skip_reason(test, config), 'upstream Deno ignore: Flaky on CI')
        self.assertIsNone(runner.skip_reason(test, config, run_ignored=True))
        config = {'linux': False, 'reason': 'unsupported upstream'}
        self.assertIn('Linux disable', runner.skip_reason(test, config))
        self.assertIsNone(runner.skip_reason(test, config, run_ignored=True))
        stress = {'test': 'abort/test-abort.js'}
        self.assertIn('requires --allow-stress', runner.skip_reason(stress, {}, run_ignored=True))

    def test_inventory_filters_never_silently_select_zero_tests(self):
        inventory = [dict(test='parallel/test-a.js', support_directory=False),
                     dict(test='parallel/test-b.js', support_directory=False),
                     dict(test='fixtures/test-fixture.js', support_directory=True)]
        config = {'tests': {'parallel/test-a.js': 'core'}}
        self.assertEqual([r['test'] for r in runner.select_tests(inventory, config)],
                         ['parallel/test-a.js'])
        self.assertEqual([r['test'] for r in runner.select_tests(inventory, config, ['test-b'])],
                         ['parallel/test-b.js'])
        with self.assertRaisesRegex(ValueError, 'No upstream tests selected'):
            runner.select_tests(inventory, config, ['missing'])
        with self.assertRaisesRegex(ValueError, 'missing upstream tests'):
            runner.select_tests(inventory, {'tests': {'missing.js': 'core'}})

    def test_extended_selection_keeps_the_original_baseline_and_known_failures(self):
        inventory = [dict(test='parallel/test-a.js', support_directory=False),
                     dict(test='parallel/test-b.js', support_directory=False)]
        config = {'tests': {'parallel/test-a.js': 'core'},
                  'extended_tests': {'parallel/test-b.js': 'unqualified'}}
        self.assertEqual([row['test'] for row in runner.select_tests(inventory, config)],
                         ['parallel/test-a.js'])
        self.assertEqual([row['test'] for row in runner.select_tests(inventory, config, extended=True)],
                         ['parallel/test-a.js', 'parallel/test-b.js'])
        config['extended_tests']['parallel/missing.js'] = 'unqualified'
        with self.assertRaisesRegex(ValueError, 'missing upstream tests'):
            runner.select_tests(inventory, config, extended=True)

    def test_real_subprocess_exit_and_timeout_are_recorded(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            result = runner.execute([sys.executable, '-c',
                                     'import sys; print("evidence"); sys.exit(7)'],
                                    {}, directory, 2, directory, 'failure')
            self.assertEqual(result['status'], 'fail')
            self.assertEqual(result['returncode'], 7)
            self.assertEqual(result['stdout'], 'evidence\n')
            self.assertEqual(result['stdout_sha256'], runner.sha256(directory / 'failure.stdout'))
            result = runner.execute([sys.executable, '-c', 'import time; time.sleep(30)'],
                                    {}, directory, 0.05, directory, 'timeout')
            self.assertEqual(result['status'], 'timeout')
            self.assertTrue(result['timed_out'])

    def test_official_artifact_mutation_and_retired_engine_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'dist').mkdir()
            artifact = root / 'dist/done.com'
            artifact.write_bytes(b'MZqFpDverified')
            manifest = root / 'dist/manifest.json'
            manifest.write_text(json.dumps({'engine_distribution': 'official', 'engine': 'quickjs',
                                            'sha256': 'wrong'}))
            with patch.object(runner, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'differs from its recorded manifest'):
                    runner.runtime_identity()
                manifest.write_text(json.dumps({'engine_distribution': 'quickjs-ng', 'engine': 'quickjs'}))
                with self.assertRaisesRegex(ValueError, 'official Bellard'):
                    runner.runtime_identity()

    def test_baseline_gaps_require_matching_failure_and_passing_reference(self):
        row = {'test': 'parallel/test-a.js', 'test_unchanged': True,
               'node': {'status': 'pass'}, 'done': {'status': 'fail', 'returncode': 1, 'stderr': 'known mismatch'},
               'comparable_pass': False}
        gaps = {row['test']: {'status': 'fail', 'contains': 'known mismatch'}}
        self.assertTrue(runner.check_baseline([row], gaps))
        self.assertFalse(row['comparable_pass'])
        row['done']['stderr'] = 'new panic'
        self.assertFalse(runner.check_baseline([row], gaps))
        row['done']['stderr'] = 'known mismatch\nDeno has panicked.'
        self.assertFalse(runner.check_baseline([row], gaps))
        row['done']['stderr'] = 'known mismatch'
        row['done']['returncode'] = -11
        self.assertFalse(runner.check_baseline([row], gaps))
        row['done']['returncode'] = 1
        row['node']['status'] = 'fail'
        self.assertFalse(runner.check_baseline([row], gaps))
        row['node']['status'] = 'pass'
        row['test_unchanged'] = False
        self.assertFalse(runner.check_baseline([row], gaps))
        self.assertFalse(runner.check_baseline([], gaps))
