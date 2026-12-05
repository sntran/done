#!/usr/bin/env python3
"""Exercise the Rust socket ABI boundary, including on the Windows host."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from bootstrap import ROOT, compiler_environment, sha256
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--windows', action='store_true')
    options = parser.parse_args()
    work = ROOT / 'build/socket-abi-test'
    work.mkdir(parents=True, exist_ok=True)
    sources = [ROOT / 'c_src/portable_poll.c', ROOT / 'c_src/linux_runtime.c', ROOT / 'c_src/rust_socket.c',
               ROOT / 'tests/socket_abi.c']
    pins = json.loads((ROOT / 'upstream.json').read_text())
    toolchain = ROOT / 'build/toolchains' / ('cosmocc-' + pins['cosmocc']['version'])
    artifact = work / 'socket-abi.com'
    flags = ['-O2', '-Wall', '-Wextra', '-Werror']
    compiler = ['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc')]
    command = [*compiler, *flags, *map(str, sources), '-o', str(artifact)]
    subprocess.run(command, env=compiler_environment(os.environ), check=True)
    digest = sha256(artifact)
    run = [str(toolchain / 'bin/ape-x86_64.elf'), str(artifact)]
    result = subprocess.run(run, capture_output=True, text=True, timeout=30)
    report = dict(artifact_sha256=digest, command=command,
                  sources={str(p.relative_to(ROOT)): sha256(p)
                           for p in [*sources, ROOT / 'c_src/portable_poll.h']},
                  linux=dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr))
    def valid(stdout):
        try:
            data = json.loads(stdout)
            return data.get('passed') is True and data.get('socket_abi_checks', 0) >= 80
        except ValueError:
            return False
    passed = result.returncode == 0 and valid(result.stdout)
    if options.windows:
        from verify_windows import run_windows
        parent = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive',
                                         '-Command', '$env:TEMP'], cwd='/mnt/c/WINDOWS', text=True).strip()
        parent = Path(subprocess.check_output(['wslpath', '-u', parent], text=True).strip())
        with tempfile.TemporaryDirectory(prefix='done-socket-', dir=parent) as temporary:
            copy = Path(temporary) / 'socket-abi.com'
            shutil.copy2(artifact, copy)
            windows = run_windows(copy, [])
            unchanged = sha256(copy) == digest
        report['windows'] = windows
        passed = bool(passed and unchanged and windows.get('exit') == 0 and
                      valid(windows.get('stdout', '')))
    report['passed'] = passed and sha256(artifact) == digest
    (work / 'result.json').write_text(
        json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
