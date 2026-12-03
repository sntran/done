#!/usr/bin/env python3
"""Verify an existing engine probe's identity, operating system, and behavior."""

import argparse
import json
import shutil
import subprocess
import sys

from bootstrap import ROOT, sha256
from quickjs import engine_pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--windows', action='store_true', help='execute through Windows cmd.exe from WSL')
    options = parser.parse_args()
    work = ROOT / 'build/engine-probe'
    artifact = work / 'quickjs-engine-probe.com'
    provenance = json.loads((work / 'probe.json').read_text())
    if provenance.get('engine_pin') != engine_pin():
        raise ValueError('Engine probe was not built with the currently pinned official QuickJS')
    digest = sha256(artifact)
    if digest != provenance['artifact_sha256']:
        raise ValueError('Engine probe differs from its build provenance')
    operating_system = 'windows' if options.windows else 'linux'
    expected = dict(provenance['linux_result'], os=operating_system)
    if options.windows:
        if not shutil.which('cmd.exe') or not shutil.which('wslpath'):
            raise ValueError('Windows verification requires WSL with cmd.exe and wslpath')
        path = subprocess.check_output(['wslpath', '-w', str(artifact)], text=True).strip()
        command = ['cmd.exe', '/d', '/c', path]
        cwd = '/mnt/c/WINDOWS'
    else:
        command = provenance['linux_run_command']
        cwd = None
    result = subprocess.run(command, cwd=cwd, text=True, capture_output=True, timeout=30)
    try:
        actual = json.loads(result.stdout)
    except ValueError:
        actual = None
    unchanged = sha256(artifact) == digest
    passed = result.returncode == 0 and actual == expected and unchanged
    report = dict(platform=operating_system, command=command, artifact_sha256=digest,
                  returncode=result.returncode, stdout=result.stdout, stderr=result.stderr,
                  unchanged=unchanged, passed=passed)
    (work / (operating_system + '-verification.json')).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Probe verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
