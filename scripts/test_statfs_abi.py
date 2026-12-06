#!/usr/bin/env python3
"""Check the musl statfs buffer boundary against the active Cosmopolitan SDK."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from bootstrap import ROOT, compiler_environment, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--windows', action='store_true')
    options = parser.parse_args()
    pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
    toolchain = ROOT / 'build/toolchains' / ('cosmocc-' + pin['version'])
    work = ROOT / 'build/statfs-abi-test'
    work.mkdir(parents=True, exist_ok=True)
    artifact = work / 'statfs-abi.com'
    sources = [ROOT / name for name in ['tests/statfs_abi.c', 'c_src/rust_abi.c',
               'c_src/portable_poll.c', 'c_src/rust_socket.c', 'c_src/linux_runtime.c', 'c_src/ape_exec.c']]
    inputs = {str(p.relative_to(ROOT)): sha256(p) for p in [*sources, ROOT / 'c_src/portable_poll.h']}
    command = ['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc'), '-O2', '-Wall', '-Wextra', '-Werror',
               *map(str, sources), '-o', str(artifact)]
    subprocess.run(command, env=compiler_environment(os.environ), check=True)
    digest = sha256(artifact)
    result = subprocess.run([str(toolchain / 'bin/ape-x86_64.elf'), str(artifact)],
                            capture_output=True, text=True, timeout=30)
    def valid(row):
        try:
            return row.get('exit') == 0 and json.loads(row.get('stdout', '')) == dict(statfs_abi_checks=36, passed=True)
        except ValueError:
            return False
    report = dict(artifact=str(artifact), artifact_sha256=digest, command=command, sources=inputs,
                  linux=dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr))
    passed = valid(report['linux'])
    if options.windows:
        from verify_windows import run_windows
        parent = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', '$env:TEMP'],
                                         cwd='/mnt/c/WINDOWS', text=True).strip()
        parent = Path(subprocess.check_output(['wslpath', '-u', parent], text=True).strip())
        with tempfile.TemporaryDirectory(prefix='done-statfs-', dir=parent) as temporary:
            copy = Path(temporary) / 'statfs-abi.com'
            shutil.copy2(artifact, copy)
            report['windows'] = run_windows(copy, [])
            passed = passed and sha256(copy) == digest and valid(report['windows'])
    report['passed'] = bool(passed and sha256(artifact) == digest and
                            all(sha256(ROOT / name) == value for name, value in inputs.items()))
    (work / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
