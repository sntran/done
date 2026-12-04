#!/usr/bin/env python3
"""Experimental rustc-to-Cosmopolitan link adapter; never replaces Rust's main.

The integration driver writes link-config.json with checked toolchain inputs.
Linux libc ABI compatibility is deliberately not implied by a successful link.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent.parent


def translate(arguments):
    result = []
    # Cosmocc supplies its own CRT, libc, unwinder and OS-dispatch libraries.
    replaced = {'-lc', '-lm', '-lpthread', '-ldl', '-lrt', '-lutil', '-lgcc', '-lgcc_eh', '-lunwind'}
    crt = {'crt1.o', 'Scrt1.o', 'rcrt1.o', 'crti.o', 'crtn.o', 'crtbegin.o', 'crtend.o',
           'crtbeginS.o', 'crtendS.o', 'crtbeginT.o'}
    for argument in arguments:
        if argument.startswith('--done-com-inputs='):
            continue
        if argument in replaced or argument in {'-pie', '-static-pie', '-Wl,-Bstatic', '-Wl,-Bdynamic', '-nodefaultlibs'}:
            continue
        if '/self-contained/' in argument and Path(argument).name in crt:
            continue
        if '/self-contained/' in argument and Path(argument).name in {'libc.a', 'libunwind.a'}:
            continue
        # Rust asks cc to select lld; use the linker shipped with Cosmocc.
        if argument.startswith('-fuse-ld='):
            continue
        result.append(argument)
    return result


def ape_output(arguments):
    """The cross compiler emits APE only for a .com/.exe output name."""
    result = list(arguments)
    index = result.index('-o') + 1
    requested = Path(result[index])
    pending = requested.with_name(requested.name + '.ape.com')
    result[index] = str(pending)
    return result, requested, pending


def main():
    path = Path(os.environ.get('DONE_COM_LINK_CONFIG', ROOT / 'build/ape-quickjs/link-config.json'))
    config = json.loads(path.read_text())
    if config.get('inputs_sha256'):
        from bootstrap import sha256
        marker = '--done-com-inputs=' + config['inputs_sha256']
        if marker not in sys.argv[1:]:
            raise ValueError('Rust link inputs differ from the integration configuration')
        if not config.get('link_input_hashes') or any(
            sha256(Path(name)) != digest for name, digest in config['link_input_hashes'].items()
        ):
            raise ValueError('Link inputs changed during compilation; rerun the integration driver')
    arguments = translate(sys.argv[1:])
    if config.get('rust_bridge'):
        from bootstrap import compiler_environment
        from rust_bridge import prepare
        arguments = prepare(arguments, Path(config['toolchain']), path.parent / 'rust-bridge',
                            compiler_environment(os.environ), objdump=config.get('tls_objdump'))
    arguments, requested, pending = ape_output(arguments)
    requested.unlink(missing_ok=True)
    pending.unlink(missing_ok=True)
    command = ['sh', str(Path(config['toolchain']) / 'bin/x86_64-unknown-cosmo-cc'), *arguments]
    records = path.parent / 'links'
    records.mkdir(parents=True, exist_ok=True)
    record = records / (str(time.time_ns()) + '.json')
    record.write_text(json.dumps(dict(original=sys.argv[1:], translated=command), indent=2) + '\n')
    result = subprocess.run(command)
    if result.returncode:
        pending.unlink(missing_ok=True)
        return result.returncode
    with pending.open('rb') as program:
        if program.read(6) != b'MZqFpD':
            pending.unlink()
            raise ValueError('Cosmopolitan link did not produce the expected APE format')
    pending.replace(requested)
    return 0


if __name__ == '__main__':
    sys.exit(main())
