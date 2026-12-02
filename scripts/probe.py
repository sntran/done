#!/usr/bin/env python3
"""Build and run an engine-only x86_64 APE using Deno's locked v8x QuickJS sources."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib

from bootstrap import ROOT, bootstrap_cosmocc, compiler_environment, download, sha256


def engine_source():
    pin = json.loads((ROOT / 'upstream.json').read_text())['deno']
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' / f"deno-{pin['commit'][:8]}.tar.gz")
    with tarfile.open(archive) as upstream:
        lock = upstream.extractfile(f"deno-{pin['commit']}/Cargo.lock").read().decode()
    crate = next(p for p in tomllib.loads(lock)['package'] if p['name'] == 'v8x')
    version, checksum = crate['version'], crate['checksum']
    package = download(f'https://static.crates.io/crates/v8x/v8x-{version}.crate', checksum,
                       ROOT / 'build/downloads' / f'v8x-{version}.crate')
    destination = ROOT / 'build/engine-probe/source'
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        with tarfile.open(package) as source:
            source.extractall(temporary, filter='data')
        if destination.exists():
            shutil.rmtree(destination)
        (Path(temporary) / f'v8x-{version}').rename(destination)
    return destination, {'package': 'v8x', 'version': version, 'sha256': checksum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    options = parser.parse_args()
    artifact = ROOT / 'build/engine-probe/quickjs-engine-probe.com'
    plan = {'kind': 'engine-probe', 'engine': 'quickjs-ng', 'architecture': 'x86_64',
            'artifact': str(artifact)}
    if options.dry_run:
        print(json.dumps(plan, indent=2))
        return 0
    work = artifact.parent
    work.mkdir(parents=True, exist_ok=True)
    artifact.unlink(missing_ok=True)
    (work / 'probe.json').unlink(missing_ok=True)
    source, engine_pin = engine_source()
    cosmocc = bootstrap_cosmocc()
    qjs = source / 'vendor/quickjs-ng'
    command = ['sh', str(cosmocc / 'bin/x86_64-unknown-cosmo-cc'), '-O2', '-fwrapv',
               '-D_GNU_SOURCE', '-DNDEBUG', '-I' + str(qjs), str(ROOT / 'c_src/quickjs_probe.c'),
               str(ROOT / 'c_src/quickjs_probe_hooks.c')]
    command += [str(qjs / (name + '.c')) for name in ['quickjs', 'libregexp', 'libunicode', 'cutils', 'dtoa']
                if (qjs / (name + '.c')).exists()]
    pending = artifact.with_suffix('.partial.com')
    command += ['-o', str(pending), '-lm', '-lpthread']
    log = work / 'build.log'
    print('Building engine-only probe; log: ' + str(log), flush=True)
    try:
        environment = compiler_environment(os.environ)
        with log.open('w') as output:
            subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, check=True, env=environment)
        # Force Linux loading under WSL without changing system-wide binfmt.
        linux_command = [str(cosmocc / 'bin/ape-x86_64.elf'), str(pending)]
        result = subprocess.run(linux_command, text=True, capture_output=True, check=True, env=environment)
        expected = {'kind': 'engine-probe', 'engine': 'quickjs-ng', 'evaluation': 42,
                    'exceptions': True, 'gc': True, 'os': 'linux'}
        if json.loads(result.stdout) != expected:
            raise ValueError('Engine probe returned an unexpected result')
        boundary = subprocess.run(linux_command + ['--test-unsupported-hook'], text=True,
                                  capture_output=True, env=environment)
        if boundary.returncode != 70 or 'unavailable v8x host integration' not in boundary.stderr:
            raise ValueError('Engine probe host-hook boundary did not fail closed')
        metadata = dict(plan, engine_pin=engine_pin, cosmocc=json.loads((ROOT / 'upstream.json').read_text())['cosmocc'],
                        command=command, artifact_sha256=sha256(pending), linux_result=expected,
                        linux_execution_command=linux_command,
                        linux_run_command=[str(cosmocc / 'bin/ape-x86_64.elf'), str(artifact)],
                        host_tool_format='ELF x86_64 via bundled assimilate -e -x -c',
                        host_hooks='unavailable: exit70 if called; self-test passed',
                        hooks_source_sha256=sha256(ROOT / 'c_src/quickjs_probe_hooks.c'),
                        probe_source_sha256=sha256(ROOT / 'c_src/quickjs_probe.c'))
        (work / 'probe.json.partial').write_text(json.dumps(metadata, indent=2) + '\n')
        pending.replace(artifact)
        (work / 'probe.json.partial').replace(work / 'probe.json')
    except BaseException:
        artifact.unlink(missing_ok=True)
        (work / 'probe.json').unlink(missing_ok=True)
        raise
    finally:
        pending.unlink(missing_ok=True)
        (work / 'probe.json.partial').unlink(missing_ok=True)
    print(json.dumps(expected))
    print('SHA-256: ' + metadata['artifact_sha256'])
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('Engine probe failed: ' + str(error), file=sys.stderr)
        if getattr(error, 'stderr', None):
            print(error.stderr, file=sys.stderr)
        sys.exit(1)
