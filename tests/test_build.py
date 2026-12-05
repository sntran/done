"""Contracts for explicit engine selection and reproducible host builds."""

import hashlib
import importlib.util
import io
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent.parent


class BuildCommandTests(unittest.TestCase):
    def invoke(self, *arguments):
        return subprocess.run([sys.executable, str(ROOT / 'scripts/build.py'), *arguments],
                              text=True, capture_output=True, cwd=ROOT)

    def test_default_build_disables_v8_and_locks_dependencies(self):
        result = self.invoke('--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertEqual(plan['engine'], 'quickjs')
        command = plan['command']
        self.assertEqual(command[:3], ['cargo', '+1.95.0', 'build'])
        self.assertIn('--locked', command)
        self.assertIn('--no-default-features', command)
        self.assertEqual(command[command.index('--features') + 1], 'quickjs')
        self.assertEqual(command[command.index('-p') + 1], 'deno')
        self.assertEqual(plan['artifact'], str(ROOT / 'build/native-quickjs/deno'))

    def test_pinned_host_prerequisites_are_explicit_in_the_plan(self):
        result = self.invoke('--host-tools', 'pinned', '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['host_tools'], 'pinned')

    def test_full_build_refuses_the_locked_quickjs_ng_backend(self):
        # The source-based build is allowed only after official preparation;
        # the guard itself must reject an unqualified Cargo feature selection.
        runner = ('import runpy; m=runpy.run_path(' + repr(str(ROOT / 'scripts/build.py')) + '); '
                  'm["require_official_deno"]()')
        result = subprocess.run([sys.executable, '-c', runner], text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Full Deno builds are disabled', result.stderr)
        self.assertIn('QuickJS-ng', result.stderr)

    def test_v8_is_reserved_and_fails_before_a_build(self):
        result = self.invoke('--engine', 'v8', '--dry-run')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('v8 is not implemented', result.stderr)
        self.assertEqual(result.stdout, '')

    def check_failed_build_removes_previous_output(self, failure):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'scripts').mkdir()
            shutil.copy2(ROOT / 'scripts/build.py', root / 'scripts/build.py')
            (root / 'scripts/fetch.py').write_text('')
            downloads = root / 'build/downloads'
            downloads.mkdir(parents=True)
            archive = downloads / 'deno-test.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                content = b'locked\n'
                entry = tarfile.TarInfo('deno-test/Cargo.lock')
                entry.size = len(content)
                tar.addfile(entry, io.BytesIO(content))
            (root / 'upstream.json').write_text(json.dumps({'deno': {
                'version': '2.9.8', 'rust': '1.95.0', 'commit': 'test',
                'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
            }}))
            work = root / 'build/native-quickjs'
            work.mkdir()
            (work / 'deno').write_text('stale binary')
            (work / 'build.json').write_text('stale provenance')
            bindir = root / 'bin'
            bindir.mkdir()
            cargo = bindir / 'cargo'
            cargo.write_text(textwrap.dedent('''\
                #!/usr/bin/env python3
                import os, pathlib, sys
                if 'tree' in sys.argv:
                    print('deno_v8 v0.5.0 [quickjs]\\nv8x v149.4.0-rc.4 [engine_quickjs,link_quickjs,quickjs]')
                elif os.environ['FAIL_AT'] == 'compiler':
                    print('intentional compiler failure')
                    sys.exit(9)
                else:
                    target = pathlib.Path(sys.argv[sys.argv.index('--target-dir') + 1]) / 'debug/deno'
                    target.parent.mkdir(parents=True)
                    target.write_text('#!/usr/bin/env python3\\nprint("deno 2.9.8")\\n')
                    target.chmod(0o755)
                '''))
            cargo.chmod(0o755)
            rustc = bindir / 'rustc'
            rustc.write_text('#!/bin/sh\necho intentional metadata failure >&2\nexit 9\n')
            rustc.chmod(0o755)
            # Exercise failure/publication handling independently of the
            # official-engine migration gate, with synthetic Cargo outputs.
            runner = ('import runpy; m=runpy.run_path(' + repr(str(root / 'scripts/build.py')) + '); '
                      'm["main"].__globals__["prepare_official_backend"]=lambda work: ({}, {"distribution":"official"}); '
                      'm["main"].__globals__["verify_official_inputs"]=lambda provenance:None; '
                      'm["main"]()')
            result = subprocess.run([sys.executable, '-c', runner],
                                    text=True, capture_output=True,
                                    env=dict(os.environ, FAIL_AT=failure, PATH=str(bindir) + os.pathsep + os.environ['PATH']))
            self.assertNotEqual(result.returncode, 0)
            if failure == 'compiler':
                self.assertIn('intentional compiler failure', (work / 'build.log').read_text())
            else:
                self.assertIn('intentional metadata failure', result.stderr)
            self.assertFalse((work / 'deno').exists())
            self.assertFalse((work / 'build.json').exists())

    def test_compiler_failure_removes_previous_output(self):
        self.check_failed_build_removes_previous_output('compiler')

    def test_metadata_failure_does_not_publish_artifact(self):
        self.check_failed_build_removes_previous_output('metadata')

    def test_unknown_engine_fails_before_a_build(self):
        result = self.invoke('--engine', 'unknown', '--dry-run')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid choice', result.stderr)
        self.assertEqual(result.stdout, '')

    def test_failed_entropy_or_runtime_checks_cannot_export_an_ape(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'scripts').mkdir()
            for name in ('verify_native.py', 'bootstrap.py'):
                shutil.copy2(ROOT / 'scripts' / name, root / 'scripts' / name)
            work = root / 'build/ape-quickjs'
            work.mkdir(parents=True)
            # A link and smoke success cannot override a failed entropy probe.
            # Failed builds may also have no candidate path at all.
            (work / 'result.json').write_text(json.dumps(dict(
                engine_distribution='official', build_returncode=0,
                smoke_returncode=0, entropy_probe={'passed': False}, passed=False)))
            result = subprocess.run([sys.executable, str(root / 'scripts/verify_native.py'), '--ape'],
                                    text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('has not passed all build, entropy and runtime checks', result.stderr)
            self.assertNotIn('Traceback', result.stderr)
            self.assertFalse((root / 'dist').exists())

    def test_check_only_ape_keeps_the_existing_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            for name in ('verify_native.py', 'bootstrap.py'):
                shutil.copy2(ROOT / 'scripts' / name, root / 'scripts' / name)
            (root / 'scripts/smoke.py').write_text('print("ok synthetic verification fixture")\n')
            (root / 'upstream.json').write_text(json.dumps({'cosmocc': {'version': 'fixture'}}))
            work = root / 'build/ape-quickjs'
            work.mkdir(parents=True)
            candidate = work / 'candidate.com'
            candidate.write_bytes(b'MZqFpD synthetic verification fixture')
            (work / 'result.json').write_text(json.dumps(dict(
                engine_distribution='official', passed=True, candidate=str(candidate),
                candidate_sha256=hashlib.sha256(candidate.read_bytes()).hexdigest())))
            (work / 'inputs.json').write_text(json.dumps({'toolchain': {'version': 'fixture'}}))
            export = root / 'dist/done.com'
            export.parent.mkdir()
            export.write_bytes(b'previously qualified executable')
            (export.parent / 'manifest.json').write_text('previously qualified manifest')
            run = subprocess.run([sys.executable, str(root / 'scripts/verify_native.py'),
                                  '--ape', '--no-export'], text=True, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertEqual(export.read_bytes(), b'previously qualified executable')
            self.assertEqual((export.parent / 'manifest.json').read_text(), 'previously qualified manifest')
            proof = json.loads((work / 'ape-candidate-validation.json').read_text())
            self.assertTrue(proof['passed'])
            self.assertFalse(proof['exported'])


class BuildSafetyTests(unittest.TestCase):
    def setUp(self):
        path = ROOT / 'scripts/build.py'
        self.assertTrue(path.exists(), 'build implementation missing')
        spec = importlib.util.spec_from_file_location('build', path)
        self.build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.build)

    def test_cached_crypto_proof_is_bound_to_binary_and_library_bytes(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        try:
            import ape
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / 'done.com'
            library = Path(temporary) / 'libcrypto.a'
            candidate.write_bytes(b'verified runtime')
            library.write_bytes(b'verified crypto')
            previous = dict(passed=True, build_returncode=0, candidate_sha256=ape.sha256(candidate),
                            entropy_probe={'tested': True, 'passed': True, 'results': [dict(passed=True, library=str(library),
                                                           library_sha256=ape.sha256(library))]})
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), {library})
            candidate.write_bytes(b'different runtime')
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), set())
            candidate.write_bytes(b'verified runtime')
            library.write_bytes(b'different crypto')
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), set())
            library.write_bytes(b'verified crypto')
            # Behavioral retries must still identify and retest the same
            # actual crypto libraries after an unrelated smoke failure.
            previous['passed'] = False
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), {library})
            previous['build_returncode'] = 1
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), set())
            previous['build_returncode'] = 0
            previous['entropy_probe']['passed'] = False
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), set())
            previous['entropy_probe']['passed'] = True
            previous['entropy_probe']['tested'] = False
            self.assertEqual(ape.cached_entropy_libraries(previous, candidate), set())

    def test_backend_graph_requires_quickjs_and_rejects_rusty_v8(self):
        tree = 'deno v2.9.8 [quickjs]\ndeno_v8 v0.5.0 [quickjs,simdutf]\nv8x v149.4.0-rc.4 [engine_quickjs,link_quickjs,quickjs,simdutf]\n'
        self.build.verify_backend(tree)
        for bad in [tree + 'v8 v150.4.0 [default]\n', tree.replace('quickjs,simdutf', 'v8,quickjs,simdutf'),
                    tree.replace('engine_quickjs,link_quickjs,', ''), tree.replace('quickjs,simdutf', 'simdutf'), '']:
            with self.subTest(tree=bad), self.assertRaises(ValueError):
                self.build.verify_backend(bad)

    def test_environment_cannot_inject_prebuilt_engines(self):
        self.assertTrue(hasattr(self.build, 'build_environment'), 'environment policy missing')
        overrides = ['QUICKJS_NG_LIB_DIR', 'WAMR_LIB_DIR', 'V82JSC_BC_BLOB',
                     'RUSTFLAGS', 'CARGO_ENCODED_RUSTFLAGS', 'RUSTC_WRAPPER', 'CARGO_BUILD_TARGET']
        inherited = dict.fromkeys(overrides, 'untrusted')
        inherited['CARGO_HOME'] = '/cache'
        clean = self.build.build_environment(inherited)
        for key in overrides:
            self.assertNotIn(key, clean)
        self.assertEqual(clean['CARGO_HOME'], '/cache')
        self.assertEqual(inherited['QUICKJS_NG_LIB_DIR'], 'untrusted')

    def test_source_is_reextracted_and_bad_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            archive = work / 'source.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                content = b'pristine\n'
                entry = tarfile.TarInfo('deno-test/Cargo.lock')
                entry.size = len(content)
                tar.addfile(entry, io.BytesIO(content))
            pin = {'commit': 'test', 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            source = work / 'source'
            source.mkdir()
            (source / 'Cargo.lock').write_text('tampered')
            self.build.prepare_source(archive, pin, source, [])
            self.assertEqual((source / 'Cargo.lock').read_text(), 'pristine\n')
            pin['sha256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                self.build.prepare_source(archive, pin, source, [])

    def test_patch_is_applied_inside_the_repository_build_directory(self):
        (ROOT / 'build').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / 'build') as temporary:
            work = Path(temporary)
            archive = work / 'source.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                content = b'pristine\n'
                entry = tarfile.TarInfo('deno-test/Cargo.lock')
                entry.size = len(content)
                tar.addfile(entry, io.BytesIO(content))
            pin = {'commit': 'test', 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            patch = work / 'change.patch'
            patch.write_text('diff --git a/Cargo.lock b/Cargo.lock\n'
                             '--- a/Cargo.lock\n+++ b/Cargo.lock\n'
                             '@@ -1 +1 @@\n-pristine\n+patched\n')
            source = work / 'source'
            self.build.prepare_source(archive, pin, source, [patch])
            self.assertEqual((source / 'Cargo.lock').read_text(), 'patched\n')

    def test_unchanged_verified_source_preserves_mtimes_but_rejects_extra_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            archive = work / 'source.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                entry = tarfile.TarInfo('deno-test/Cargo.lock')
                entry.size = 7
                tar.addfile(entry, io.BytesIO(b'locked\n'))
            pin = {'commit': 'test', 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            source = work / 'source'
            self.build.prepare_source(archive, pin, source, [])
            original = (source / 'Cargo.lock').stat().st_mtime_ns
            self.build.prepare_source(archive, pin, source, [])
            self.assertEqual((source / 'Cargo.lock').stat().st_mtime_ns, original)
            (source / 'unexpected.rs').write_text('unverified input')
            self.build.prepare_source(archive, pin, source, [])
            self.assertFalse((source / 'unexpected.rs').exists())

    def test_patch_failure_is_fatal(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            archive = work / 'source.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                content = b'pristine\n'
                entry = tarfile.TarInfo('deno-test/Cargo.lock')
                entry.size = len(content)
                tar.addfile(entry, io.BytesIO(content))
            pin = {'commit': 'test', 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
            patch = work / 'bad.patch'
            patch.write_text('this is not a patch\n')
            with self.assertRaises(subprocess.CalledProcessError):
                self.build.prepare_source(archive, pin, work / 'source', [patch])

    def test_sync_preserves_only_identical_files_and_invalidates_backdated_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            fresh, existing = work / 'fresh', work / 'existing'
            fresh.mkdir()
            existing.mkdir()
            for directory in [fresh, existing]:
                (directory / 'unchanged.rs').write_text('same')
            (fresh / 'changed.rs').write_text('verified')
            os.utime(fresh / 'changed.rs', (1, 1))
            (existing / 'changed.rs').write_text('unverified')
            (existing / 'extra.rs').write_text('remove')
            original = (existing / 'unchanged.rs').stat().st_mtime_ns
            self.build.sync_source(fresh, existing, self.build.source_inventory(fresh),
                                   self.build.source_inventory(existing))
            self.assertEqual((existing / 'unchanged.rs').stat().st_mtime_ns, original)
            self.assertEqual((existing / 'changed.rs').read_text(), 'verified')
            self.assertGreater((existing / 'changed.rs').stat().st_mtime, 1)
            self.assertFalse((existing / 'extra.rs').exists())

    def test_sync_replaces_a_directory_symlink_without_touching_its_target(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            fresh, existing, outside = work / 'fresh', work / 'existing', work / 'outside'
            for directory in [fresh, existing, outside]:
                directory.mkdir()
            (outside / 'keep').write_text('untouched')
            (existing / 'module').symlink_to(outside, target_is_directory=True)
            (fresh / 'module').mkdir()
            (fresh / 'module/verified.rs').write_text('verified')
            self.build.sync_source(fresh, existing, self.build.source_inventory(fresh),
                                   self.build.source_inventory(existing))
            self.assertFalse((existing / 'module').is_symlink())
            self.assertEqual((existing / 'module/verified.rs').read_text(), 'verified')
            self.assertEqual((outside / 'keep').read_text(), 'untouched')
            self.assertFalse((outside / 'verified.rs').exists())


if __name__ == '__main__':
    unittest.main()
