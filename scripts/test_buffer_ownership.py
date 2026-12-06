#!/usr/bin/env python3
"""Exercise the facade's actual backing-store release code across Rust threads.

QuickJS/allocator calls are recording stubs; the production registry, last-drop,
release queue and teardown implementations are compiled unchanged. The public
Node crypto fixture separately verifies the real engine and allocator.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tomllib

from bootstrap import ROOT, download, sha256
from build import prepare_source


def main():
    pins = json.loads((ROOT / 'upstream.json').read_text())
    deno = pins['deno']
    archive = download(deno['url'], deno['sha256'], ROOT / 'build/downloads' /
                       ('deno-' + deno['commit'][:8] + '.tar.gz'))
    with tarfile.open(archive) as source:
        lock = tomllib.loads(source.extractfile('deno-' + deno['commit'] + '/Cargo.lock').read().decode())
    facade = next(package for package in lock['package'] if package['name'] == 'v8x')
    name = 'v8x-' + facade['version']
    archive = download('https://static.crates.io/crates/v8x/' + name + '.crate', facade['checksum'],
                       ROOT / 'build/downloads' / (name + '.crate'))
    work = ROOT / 'build/buffer-ownership-test'
    work.mkdir(exist_ok=True)
    patches = sorted((ROOT / 'patches/official-quickjs').glob('v8x-*.patch'))
    fixture = ROOT / 'tests/buffer_ownership.rs'
    inputs = {str(path.relative_to(ROOT)): sha256(path) for path in [Path(__file__), fixture, *patches]}
    prepare_source(archive, {'sha256': facade['checksum']}, work / 'v8x', patches, archive_root=name)
    source = (work / 'v8x/src/quickjs/arraybuffer.rs').read_text()
    ranges = [('''#[derive(Default)]\nstruct BackingRegistry''', '#[allow(non_camel_case_types)]'),
              ('struct BsInner {', 'struct AllocatorBuffer {'),
              ('impl BsInner {', '#[inline]\nfn bs_inner'),
              ('pub(crate) unsafe fn release_backing_stores_for_runtime(', 'unsafe fn is_resizable_by_user_javascript(')]
    snippets = []
    for start, end in ranges:
        begin = source.index(start)
        snippets.append(source[begin:source.index(end, begin)])
    production = work / 'arraybuffer-production.rs'
    production.write_text('\n'.join(snippets))
    binary = work / 'ownership-tests'
    command = ['rustc', '+' + deno['rust'], '--edition=2024', '--test', str(fixture), '-o', str(binary)]
    subprocess.run(command, env={**os.environ, 'OUT_DIR': str(work)}, check=True)
    result = subprocess.run([str(binary), '--nocapture'], capture_output=True, text=True, timeout=60)
    unchanged = all(sha256(ROOT / name) == digest for name, digest in inputs.items())
    passed = unchanged and result.returncode == 0 and 'test result: ok.' in result.stdout
    report = dict(passed=passed, scope='production ownership code with recording FFI stubs',
                  inputs=inputs, facade_checksum=facade['checksum'], source_sha256=sha256(production),
                  binary_sha256=sha256(binary), command=command, unchanged=unchanged,
                  stdout=result.stdout, stderr=result.stderr, returncode=result.returncode)
    (work / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result.stdout, end='')
    print(result.stderr, end='', file=sys.stderr)
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
