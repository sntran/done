#!/usr/bin/env python3
"""Run the official-engine adapter's behavioral checks independently of Cargo."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from bootstrap import ROOT, compiler_environment, sha256
from quickjs import engine_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--asan', action='store_true', help='enable AddressSanitizer and leak detection')
    options = parser.parse_args()
    pristine, pin = engine_source()
    work = ROOT / 'build/official-adapter-test'
    work.mkdir(parents=True, exist_ok=True)
    source = work / 'source'
    adapter = ROOT / 'c_src/official_quickjs'
    inputs = [*sorted(adapter.glob('*.c')), *sorted(adapter.glob('*.h')),
              adapter / 'prepare.py', ROOT / 'tests/node_async_iterator_close.cjs',
              ROOT / 'tests/node_array_from_async.cjs',
              *sorted(p for p in (ROOT / 'patches/official-quickjs').glob('*.patch')
                                             if not p.name.startswith('v8x-'))]
    hashes = {str(p.relative_to(ROOT)): sha256(p) for p in inputs}
    environment = compiler_environment(os.environ)
    subprocess.run([sys.executable, str(adapter / 'prepare.py'), '--source', str(pristine),
                    '--destination', str(source)], check=True, env=environment)
    binary = work / ('test-adapter-asan' if options.asan else 'test-adapter')
    command = ['cc', '-O1', '-g', '-fwrapv', '-D_GNU_SOURCE', '-DCONFIG_VERSION="' + pin['version'] + '"',
               '-I' + str(source), str(adapter / 'test_adapter.c'),
               *[str(source / (name + '.c')) for name in ('libregexp', 'libunicode', 'cutils', 'dtoa')],
               '-lm', '-lpthread', '-o', str(binary)]
    if options.asan:
        command.insert(1, '-fsanitize=address')
        environment['ASAN_OPTIONS'] = 'detect_leaks=1:abort_on_error=1'
    subprocess.run(command, check=True, env=environment)
    result = subprocess.run([str(binary)], capture_output=True, text=True, env=environment,
                            cwd=ROOT, timeout=120)
    unchanged = all(sha256(ROOT / name) == digest for name, digest in hashes.items())
    checks = [line for line in result.stdout.splitlines() if line.startswith(('PASS ', 'FAIL '))]
    passed = (unchanged and result.returncode == 0 and bool(checks)
              and all(line.startswith('PASS ') for line in checks))
    report = dict(passed=passed, checks=len(checks), asan=options.asan, unchanged=unchanged,
                  engine=pin, inputs=hashes, command=command, binary_sha256=sha256(binary),
                  returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
    (work / ('asan-result.json' if options.asan else 'result.json')).write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout, end='')
    print(result.stderr, end='', file=sys.stderr)
    if not unchanged:
        print('Adapter inputs changed during verification; rerun the checks', file=sys.stderr)
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Official adapter verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
