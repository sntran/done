#!/usr/bin/env python3
"""Compare Deno's locked QuickJS FFI with the pinned official engine header.

This reports integration gaps, not an estimate of the work or a compatibility
pass. A declaration with a matching name can still have an incompatible ABI.
"""

import json
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib

from bootstrap import ROOT, download
from quickjs import engine_source


def audit():
    source, quickjs = engine_source()
    pin = json.loads((ROOT / 'upstream.json').read_text())['deno']
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' /
                       ('deno-' + pin['commit'][:8] + '.tar.gz'))
    with tarfile.open(archive) as upstream:
        lock = tomllib.loads(upstream.extractfile('deno-' + pin['commit'] + '/Cargo.lock').read().decode())
    facade = next(p for p in lock['package'] if p['name'] == 'v8x')
    name = 'v8x-' + facade['version']
    archive = download('https://static.crates.io/crates/v8x/' + name + '.crate',
                       facade['checksum'], ROOT / 'build/downloads' / (name + '.crate'))
    with tarfile.open(archive) as package:
        ffi = package.extractfile(name + '/src/quickjs/quickjs_sys.rs').read().decode()
        build = package.extractfile(name + '/build.rs').read().decode()
    # Indented declarations are the extern block. Unindented Rust helpers are
    # intentionally excluded: they are not symbols the engine must export.
    required = sorted(set(re.findall(r'^  pub fn (\w+)\(', ffi, re.MULTILINE)))
    header = (source / 'quickjs.h').read_text()
    missing = [name for name in required if not re.search(r'\b' + name + r'\s*\(', header)]
    signatures = {
        'JS_NewClassID': 'JSClassID (*expected)(JSRuntime *, JSClassID *) = JS_NewClassID;',
        'JS_IsArray': 'bool (*expected)(JSValue) = JS_IsArray;',
        'JS_SetOpaque': 'int (*expected)(JSValue, void *) = JS_SetOpaque;',
    }
    checks = []
    with tempfile.TemporaryDirectory(prefix='quickjs-abi-') as temporary:
        from pathlib import Path
        for name, declaration in signatures.items():
            probe = Path(temporary) / (name + '.c')
            probe.write_text('#include <stdbool.h>\n#include "quickjs.h"\n' + declaration + '\n')
            command = ['cc', '-fsyntax-only', '-Werror=incompatible-pointer-types', '-I' + str(source), str(probe)]
            result = subprocess.run(command, text=True, capture_output=True, timeout=30)
            checks.append(dict(symbol=name, compatible=result.returncode == 0, diagnostic=result.stderr))
    report = dict(quickjs=quickjs, facade={k: facade[k] for k in ('name', 'version', 'checksum')},
                  facade_build_uses_quickjs_ng='vendor/quickjs-ng' in build,
                  ffi_symbols=len(required), missing_symbols=missing, signature_checks=checks,
                  compatible=False,
                  remaining=['port FFI signatures and runtime hooks',
                             'port closure and host-object snapshot support',
                             'rebuild host snapshot generator and target with the same official engine',
                             'repeat runtime, source-hidden and capability suites'])
    output = ROOT / 'build/official-quickjs/integration-audit.json'
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 1 if missing or any(not check['compatible'] for check in checks) else 0


if __name__ == '__main__':
    try:
        sys.exit(audit())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Engine audit failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
