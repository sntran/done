#!/usr/bin/env python3
"""Exercise Rust's actual generated entry and diagnose its libc boundary."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bootstrap import ROOT, compiler_environment, sha256, bootstrap_llvm_tools
from build import build_environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unbridged', action='store_true', help='retain the failing direct-ABI control')
    parser.add_argument('--optimize', action='store_true', help='exercise optimized Rust TLS and ABI calls')
    parser.add_argument('--windows', action='store_true', help='also execute portable cases from Windows native temp')
    options = parser.parse_args()
    pins = json.loads((ROOT / 'upstream.json').read_text())
    toolchain = ROOT / 'build/toolchains' / ('cosmocc-' + pins['cosmocc']['version'])
    if not (toolchain / 'bin/ape-x86_64.elf').exists():
        raise ValueError('Run make probe to prepare the checked toolchain first')
    work = ROOT / 'build/rust-entry-probe'
    work.mkdir(parents=True, exist_ok=True)
    mode = 'direct' if options.unbridged else 'bridge'
    if options.optimize:
        mode += '-optimized'
    artifact = work / ('rust-entry-' + mode + '.com')
    artifact.unlink(missing_ok=True)
    result_path = work / ('result.json' if mode == 'bridge' else mode + '-result.json')
    result_path.unlink(missing_ok=True)
    decoder = bootstrap_llvm_tools(pins['deno']['rust'])
    config = work / 'link-config.json'
    config.write_text(json.dumps(dict(toolchain=str(toolchain), rust_bridge=not options.unbridged, tls_objdump=decoder['path'], tls_objdump_sha256=decoder['sha256'])) + '\n')
    # Cargo does not fingerprint our linker's runtime configuration or C sources.
    # Separate these tiny diagnostic builds by all linker inputs, not just rustc.
    identity = hashlib.sha256((config.read_text() + str(options.optimize) + ''.join(sha256(ROOT / path) for path in
        ['scripts/ape_link.py', 'scripts/rust_bridge.py', 'c_src/rust_abi.c',
         'c_src/linux_runtime.c', 'c_src/rust_socket.c', 'c_src/ape_exec.c', 'scripts/rust_tls.py',
         'scripts/rust_tls_outline.py', 'c_src/portable_poll.c',
         'c_src/portable_poll.h'])).encode()).hexdigest()[:16]
    target = ROOT / 'target/rust-entry-probe' / identity
    environment = compiler_environment(build_environment(os.environ))
    environment['DONE_COM_LINK_CONFIG'] = str(config)
    environment['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'] = str(ROOT / 'scripts/ape_link.py')
    environment['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS'] = '-C relocation-model=static -C no-redzone=yes'
    command = ['cargo', '+' + pins['deno']['rust'], 'build', '--locked', '--offline',
               '--manifest-path', str(ROOT / 'tests/abi/Cargo.toml'), '--bin', 'rust-entry',
               '--target', 'x86_64-unknown-linux-musl', '--target-dir',
               str(target)]
    if not options.unbridged:
        command += ['--features', 'runtime']
    if options.optimize:
        command += ['--config', 'profile.dev.opt-level="z"',
                    '--config', 'profile.dev.codegen-units=1',
                    '--config', 'profile.dev.debug=0']
    with (work / 'build.log').open('w') as output:
        subprocess.run(command, env=environment, stdout=output, stderr=subprocess.STDOUT, check=True)
    shutil.copy2(target / 'x86_64-unknown-linux-musl/debug/rust-entry', artifact)
    with artifact.open('rb') as program:
        if program.read(6) != b'MZqFpD':
            raise ValueError('Rust entry diagnostic is not an APE')
    report = dict(kind='rust-entry-probe', mode=mode, cosmocc=pins['cosmocc'], tls_decoder=decoder,
                  artifact_sha256=sha256(artifact), command=command, runs=[])
    passed = True
    cases = [([], 'answer'), (['--error-string'], 'error_string'), (['--tls'], 'tls'), (['--random'], 'random'), (['--exec-path'], 'executable'), (['--thread'], 'thread'), (['--unwind'], 'unwind'), (['--signal'], 'signal'),
                             (['--signal-delivery'], 'delivery'), (['--signal-mask'], 'mask'),
                             (['--pthread'], 'attributes')]
    if not options.unbridged:
        cases.append((['--self-spawn'], 'self_spawn'))
        cases += [(['--platform-' + case], 'platform') for case in
                  ['reactor', 'watch', 'udp', 'xattr', 'wait', 'contention', 'command']]
    for arguments, field in cases:
        run = [str(toolchain / 'bin/ape-x86_64.elf'), str(artifact), *arguments]
        result = subprocess.run(run, text=True, capture_output=True, timeout=30)
        try:
            data = json.loads(result.stdout)
        except ValueError:
            data = {}
        expected = str(artifact) if field == 'executable' else 42 if field in ('answer', 'thread') else True
        good = result.returncode == 0 and data.get('kind') == 'rust-entry-probe' and data.get(field) == expected
        report['runs'].append(dict(command=run, returncode=result.returncode,
                                  stdout=result.stdout, stderr=result.stderr, passed=good))
        passed = passed and good
    report['linux_passed'] = passed
    if options.windows:
        from verify_windows import run_windows
        windows_temp = subprocess.check_output(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', '$env:TEMP'],
            text=True).strip()
        parent = Path(subprocess.check_output(['wslpath', '-u', windows_temp], text=True).strip())
        windows = []
        with tempfile.TemporaryDirectory(prefix='done-rust-tls-', dir=parent) as temporary:
            copy = Path(temporary) / 'probe.com'
            shutil.copy2(artifact, copy)
            for arguments, field in [([], 'answer'), (['--tls'], 'tls'),
                                      (['--error-string'], 'error_string'),
                                      (['--platform-contention'], 'platform'),
                                      (['--thread'], 'thread'), (['--unwind'], 'unwind'),
                                      (['--random'], 'random')]:
                run = run_windows(copy, arguments)
                try:
                    data = json.loads(run.get('stdout', ''))
                except ValueError:
                    data = {}
                expected = 42 if field in ('answer', 'thread') else True
                run['passed'] = (run.get('started') and not run.get('timed_out') and
                                 run.get('exit') == 0 and data.get(field) == expected and
                                 sha256(copy) == report['artifact_sha256'])
                windows.append(run)
                passed = passed and run['passed']
        report['windows'] = windows
    report['unchanged'] = sha256(artifact) == report['artifact_sha256']
    report['passed'] = passed and report['unchanged']
    result_path.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Rust entry probe failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
