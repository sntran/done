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


def main():
    path = Path(os.environ.get('DENO_COM_LINK_CONFIG', ROOT / 'build/ape-quickjs/link-config.json'))
    config = json.loads(path.read_text())
    arguments = translate(sys.argv[1:])
    if config.get('rust_bridge'):
        from bootstrap import compiler_environment
        from rust_bridge import prepare
        arguments = prepare(arguments, Path(config['toolchain']), path.parent / 'rust-bridge',
                            compiler_environment(os.environ))
    command = ['sh', str(Path(config['toolchain']) / 'bin/x86_64-unknown-cosmo-cc'), *arguments]
    records = path.parent / 'links'
    records.mkdir(parents=True, exist_ok=True)
    record = records / (str(time.time_ns()) + '.json')
    record.write_text(json.dumps(dict(original=sys.argv[1:], translated=command), indent=2) + '\n')
    return subprocess.run(command).returncode


if __name__ == '__main__':
    sys.exit(main())
