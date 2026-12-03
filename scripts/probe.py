#!/usr/bin/env python3
"""Build and run an engine-only x86_64 APE using unmodified official QuickJS."""

import argparse
import json
import os
import subprocess
import sys

from bootstrap import ROOT, bootstrap_cosmocc, compiler_environment, sha256
from quickjs import engine_pin as quickjs_pin, engine_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    options = parser.parse_args()
    artifact = ROOT / 'build/engine-probe/quickjs-engine-probe.com'
    plan = {'kind': 'engine-probe', 'engine': 'quickjs', 'engine_pin': quickjs_pin(), 'architecture': 'x86_64',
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
    command = ['sh', str(cosmocc / 'bin/x86_64-unknown-cosmo-cc'), '-Os', '-fwrapv',
               '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections', '-s',
               '-D_GNU_SOURCE', '-DNDEBUG', '-DCONFIG_VERSION="' + engine_pin['version'] + '"',
               '-I' + str(source), str(ROOT / 'c_src/quickjs_probe.c')]
    command += [str(source / (name + '.c')) for name in ['quickjs', 'libregexp', 'libunicode', 'cutils', 'dtoa']]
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
        expected = {'kind': 'engine-probe', 'engine': 'quickjs', 'evaluation': 42,
                    'exceptions': True, 'gc': True, 'os': 'linux'}
        if json.loads(result.stdout) != expected:
            raise ValueError('Engine probe returned an unexpected result')
        snapshot = subprocess.run(linux_command + ['--snapshot-closure'], text=True,
                                  capture_output=True, timeout=30, env=environment)
        if snapshot.returncode != 78 or 'unsupported object class' not in snapshot.stderr:
            raise ValueError('Official-engine closure snapshot boundary changed: ' + snapshot.stderr)
        metadata = dict(plan, engine_pin=engine_pin, cosmocc=json.loads((ROOT / 'upstream.json').read_text())['cosmocc'],
                        command=command, artifact_sha256=sha256(pending), linux_result=expected,
                        linux_execution_command=linux_command,
                        linux_run_command=[str(cosmocc / 'bin/ape-x86_64.elf'), str(artifact)],
                        host_tool_format='ELF x86_64 via bundled assimilate -e -x -c',
                        bytes=pending.stat().st_size, official_sources_unmodified=True,
                        closure_snapshot=dict(supported=False, returncode=snapshot.returncode,
                                              stderr=snapshot.stderr),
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
