#!/usr/bin/env python3
"""Run the smoke suite against the exact native artifact in its provenance."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bootstrap import ROOT, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hide-source', action='store_true',
                        help='copy the binary and hide its source in a private Linux mount namespace')
    options = parser.parse_args()
    work = ROOT / 'build/native-quickjs'
    metadata = json.loads((work / 'build.json').read_text())
    artifact = work / 'deno'
    digest = sha256(artifact)
    if digest != metadata['artifact_sha256']:
        raise ValueError('Native binary differs from its build provenance')
    smoke = str(ROOT / 'scripts/smoke.py')
    with tempfile.TemporaryDirectory(prefix='native-validation-', dir=ROOT / 'build') as temporary:
        if options.hide_source:
            if not shutil.which('unshare') or not shutil.which('mount'):
                raise ValueError('Source isolation requires Linux unshare and mount')
            copy = shutil.copy2(artifact, temporary + '/deno')
            if sha256(artifact) != sha256(Path(copy)):
                raise ValueError('Relocated binary differs from the original')
            child = (
                'import os,subprocess,sys\n'
                'subprocess.run(["mount","--make-rprivate","/"],check=True)\n'
                'subprocess.run(["mount","-t","tmpfs","tmpfs",sys.argv[1]],check=True)\n'
                'if os.listdir(sys.argv[1]): raise SystemExit("source was not hidden")\n'
                'raise SystemExit(subprocess.run([sys.executable,sys.argv[2],"--",sys.argv[3]]).returncode)\n'
            )
            command = ['unshare', '--user', '--map-root-user', '--mount', sys.executable,
                       '-c', child, metadata['source'], smoke, copy]
        else:
            command = [sys.executable, smoke, '--', str(artifact)]
        result = subprocess.run(command, text=True, capture_output=True, timeout=600)
    unchanged = sha256(artifact) == digest
    checks = [line for line in result.stdout.splitlines() if line.startswith(('ok ', 'not ok '))]
    passed = result.returncode == 0 and unchanged and bool(checks) and all(line.startswith('ok ') for line in checks)
    label = 'relocated' if options.hide_source else 'native'
    report = dict(kind=label, artifact_sha256=digest, smoke_sha256=sha256(ROOT / 'scripts/smoke.py'),
                  returncode=result.returncode, unchanged=unchanged, passed=passed,
                  checks=len(checks), stdout=result.stdout, stderr=result.stderr,
                  source_hidden=options.hide_source and bool(checks))
    (work / (label + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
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
