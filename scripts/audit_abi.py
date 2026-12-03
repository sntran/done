#!/usr/bin/env python3
"""Measure Rust-musl and Cosmopolitan ABI layouts without calling across them."""

import json
import os
import struct
import subprocess

from bootstrap import ROOT, compiler_environment, sha256


def main():
    pins = json.loads((ROOT / 'upstream.json').read_text())
    toolchain = ROOT / 'build/toolchains' / ('cosmocc-' + pins['cosmocc']['version'])
    if not (toolchain / 'bin/ape-x86_64.elf').exists():
        raise SystemExit('Run make probe to prepare the checked Cosmopolitan toolchain first')
    work = ROOT / 'build/abi-probe'
    work.mkdir(parents=True, exist_ok=True)
    environment = compiler_environment(os.environ)
    subprocess.run(['cargo', '+' + pins['deno']['rust'], 'rustc', '--locked', '--offline',
                    '--manifest-path', str(ROOT / 'tests/abi/Cargo.toml'), '--lib',
                    '--target', 'x86_64-unknown-linux-musl', '--target-dir', str(work / 'target'),
                    '--', '--emit=obj'], check=True, env=environment)
    objects = list((work / 'target/x86_64-unknown-linux-musl/debug/deps').glob('done_com_abi_probe-*.o'))
    if len(objects) != 1:
        raise ValueError('Expected exactly one Rust ABI probe object')
    subprocess.run([str(toolchain / 'bin/x86_64-unknown-cosmo-objcopy'),
                    '-O', 'binary', '--only-section=.done_com_abi', str(objects[0]),
                    str(work / 'rust-layout.bin')], check=True, env=environment)
    rust = struct.unpack('<8Q', (work / 'rust-layout.bin').read_bytes())
    executable = work / 'cosmo-layout.com'
    subprocess.run(['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc'),
                    str(ROOT / 'c_src/abi_probe.c'), '-o', str(executable)], check=True, env=environment)
    result = subprocess.check_output([str(toolchain / 'bin/ape-x86_64.elf'), str(executable)],
                                     text=True, env=environment)
    cosmo = json.loads(result)
    cosmo = [None if value == -1 else value for value in cosmo]
    names = ['sigaction_size', 'sigset_size', 'pthread_attr_size', 'sigaction_mask_offset',
             'sigaction_flags_offset', 'sigaction_restorer_offset', 'stat_size', 'epoll_event_size']
    layouts = {key: dict(rust_musl=left, cosmopolitan=right, matches=left == right)
               for key, left, right in zip(names, rust, cosmo)}
    report = dict(target='x86_64-unknown-linux-musl', cosmocc=pins['cosmocc']['version'],
                  directly_compatible=all(left == right for left, right in zip(rust, cosmo)),
                  layouts=layouts, rust_object_sha256=sha256(objects[0]),
                  c_executable_sha256=sha256(executable))
    (work / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
