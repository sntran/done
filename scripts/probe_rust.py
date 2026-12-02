#!/usr/bin/env python3
"""Exercise Rust's actual generated entry and diagnose its libc boundary."""

import json
import os
import shutil
import subprocess
import sys

from bootstrap import ROOT, compiler_environment, sha256
from build import build_environment


def main():
    pins = json.loads((ROOT / 'upstream.json').read_text())
    toolchain = ROOT / 'build/toolchains' / ('cosmocc-' + pins['cosmocc']['version'])
    if not (toolchain / 'bin/ape-x86_64.elf').exists():
        raise ValueError('Run make probe to prepare the checked toolchain first')
    work = ROOT / 'build/rust-entry-probe'
    work.mkdir(parents=True, exist_ok=True)
    artifact = work / 'rust-entry-probe.com'
    artifact.unlink(missing_ok=True)
    (work / 'result.json').unlink(missing_ok=True)
    config = work / 'link-config.json'
    config.write_text(json.dumps(dict(toolchain=str(toolchain))) + '\n')
    environment = compiler_environment(build_environment(os.environ))
    environment['DENO_COM_LINK_CONFIG'] = str(config)
    environment['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'] = str(ROOT / 'scripts/ape_link.py')
    environment['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS'] = '-C relocation-model=static -C no-redzone=yes'
    command = ['cargo', '+' + pins['deno']['rust'], 'build', '--locked', '--offline',
               '--manifest-path', str(ROOT / 'tests/abi/Cargo.toml'), '--bin', 'rust-entry',
               '--target', 'x86_64-unknown-linux-musl', '--target-dir',
               str(work / 'target' / pins['cosmocc']['version'])]
    with (work / 'build.log').open('w') as output:
        subprocess.run(command, env=environment, stdout=output, stderr=subprocess.STDOUT, check=True)
    shutil.copy2(work / 'target' / pins['cosmocc']['version'] /
                 'x86_64-unknown-linux-musl/debug/rust-entry', artifact)
    report = dict(kind='rust-entry-probe', artifact_sha256=sha256(artifact), command=command, runs=[])
    passed = True
    for arguments, field in [([], 'answer'), (['--thread'], 'thread'), (['--signal'], 'signal')]:
        run = [str(toolchain / 'bin/ape-x86_64.elf'), str(artifact), *arguments]
        result = subprocess.run(run, text=True, capture_output=True, timeout=30)
        try:
            data = json.loads(result.stdout)
        except ValueError:
            data = {}
        expected = True if field == 'signal' else 42
        good = result.returncode == 0 and data.get('kind') == 'rust-entry-probe' and data.get(field) == expected
        report['runs'].append(dict(command=run, returncode=result.returncode,
                                  stdout=result.stdout, stderr=result.stderr, passed=good))
        passed = passed and good
    report['passed'] = passed
    (work / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Rust entry probe failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
