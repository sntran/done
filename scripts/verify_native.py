#!/usr/bin/env python3
"""Run smoke checks against a recorded native or Linux APE runtime artifact."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bootstrap import ROOT, sha256, private_mount_namespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hide-source', action='store_true',
                        help='copy the binary and hide its source in a private Linux mount namespace')
    parser.add_argument('--ape', action='store_true', help='verify the recorded Cosmopolitan runtime candidate')
    parser.add_argument('--no-export', action='store_true', help='check an APE candidate without replacing dist/done.com')
    options = parser.parse_args()
    work = ROOT / ('build/ape-quickjs' if options.ape else 'build/native-quickjs')
    metadata = json.loads((work / ('result.json' if options.ape else 'build.json')).read_text())
    # Historical QuickJS-ng results must never be exported as official QuickJS.
    if metadata.get('engine_distribution') != 'official':
        raise ValueError('This is a historical QuickJS-ng runtime. Official QuickJS Deno integration is unfinished.')
    if options.ape and not metadata.get('passed'):
        raise ValueError('APE candidate has not passed all build, entropy and runtime checks')
    artifact = Path(metadata['candidate']) if options.ape else work / 'deno'
    source = str(work / 'source') if options.ape else metadata['source']
    hidden_sources = [source, str(work / 'v8x'), str(work / 'quickjs')]
    runtime = []
    if options.ape:
        with artifact.open('rb') as program:
            if program.read(6) != b'MZqFpD':
                raise ValueError('Runtime candidate is not an APE')
        inputs = json.loads((work / 'inputs.json').read_text())
        runtime = [str(ROOT / 'build/toolchains' / ('cosmocc-' + inputs['toolchain']['version']) / 'bin/ape-x86_64.elf')]
    digest = sha256(artifact)
    if digest != metadata['candidate_sha256' if options.ape else 'artifact_sha256']:
        raise ValueError('Runtime binary differs from its build provenance')
    smoke = str(ROOT / 'scripts/smoke.py')
    with tempfile.TemporaryDirectory(prefix='native-validation-', dir=ROOT / 'build') as temporary:
        if options.hide_source:
            if not shutil.which('unshare') or not shutil.which('mount'):
                raise ValueError('Source isolation requires Linux unshare and mount')
            copy = shutil.copy2(artifact, temporary + ('/done.com' if options.ape else '/deno'))
            if sha256(artifact) != sha256(Path(copy)):
                raise ValueError('Relocated binary differs from the original')
            child = (
                'import json,os,subprocess,sys\n'
                'subprocess.run(["mount","--make-rprivate","/"],check=True)\n'
                'for path in json.loads(sys.argv[1]):\n'
                ' subprocess.run(["mount","-t","tmpfs","tmpfs",path],check=True)\n'
                ' if os.listdir(path): raise SystemExit("source was not hidden")\n'
                'raise SystemExit(subprocess.run([sys.executable,sys.argv[2],"--",*sys.argv[3:]]).returncode)\n'
            )
            command = [*private_mount_namespace(), sys.executable,
                       '-c', child, json.dumps(hidden_sources), smoke, *runtime, copy]
        else:
            command = [sys.executable, smoke, '--', *runtime, str(artifact)]
        environment = os.environ.copy()
        if options.hide_source:
            environment['V82JSC_NO_BC_CACHE'] = '1'
        result = subprocess.run(command, text=True, capture_output=True, timeout=600, env=environment)
    unchanged = sha256(artifact) == digest
    checks = [line for line in result.stdout.splitlines() if line.startswith(('ok ', 'not ok '))]
    passed = result.returncode == 0 and unchanged and bool(checks) and all(line.startswith('ok ') for line in checks)
    exported = None
    if options.ape and passed and not options.no_export:
        exported = ROOT / 'dist/done.com'
        exported.parent.mkdir(exist_ok=True)
        pending = exported.with_name('.done.com.partial')
        shutil.copy2(artifact, pending)
        if sha256(pending) != digest:
            pending.unlink()
            raise ValueError('Exported APE differs from its verified candidate')
        pending.replace(exported)
        inputs = json.loads((work / 'inputs.json').read_text())
        manifest = dict(product='done.com', name='dOne', pronunciation='The One',
                        stage='development', engine='quickjs', verified_platforms=['linux-x86_64'],
                        cli_profile=inputs.get('cli_profile', 'full'),
                        engine_distribution='official', quickjs=inputs['quickjs'],
                        sha256=digest, bytes=exported.stat().st_size, source_hidden=options.hide_source,
                        deno=inputs['source_pin'], cosmocc=inputs['toolchain'], smoke_checks=len(checks))
        (exported.parent / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        (exported.parent / 'SHA256SUMS').write_bytes(f'{digest}  done.com\n'.encode('ascii'))
    label = ('ape-relocated' if options.hide_source else 'ape') if options.ape else ('relocated' if options.hide_source else 'native')
    report = dict(kind=label, artifact_sha256=digest, smoke_sha256=sha256(ROOT / 'scripts/smoke.py'),
                  returncode=result.returncode, unchanged=unchanged, passed=passed,
                  checks=len(checks), stdout=result.stdout, stderr=result.stderr,
                  source_hidden=options.hide_source and bool(checks))
    if options.hide_source:
        report['hidden_sources'] = hidden_sources
        report['bytecode_cache_disabled'] = True
    if exported:
        report['artifact'] = str(exported)
    report['exported'] = exported is not None
    suffix = '-candidate-validation.json' if options.no_export else '-validation.json'
    (work / (label + suffix)).write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout, end='')
    print(result.stderr, end='', file=sys.stderr)
    print(json.dumps({k: v for k, v in report.items() if k not in {'stdout', 'stderr'}}, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Native verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
