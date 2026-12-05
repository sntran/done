"""Prepare the pinned Deno facade with official QuickJS, without Cargo cache edits."""

import json
import re
import subprocess
import sys
import tarfile
import tomllib

from bootstrap import ROOT, download, sha256
from build import prepare_source
from quickjs import engine_source


def prepare_backend(work):
    from compressed_sources import prepare as prepare_compressed_sources
    compressed_sources = prepare_compressed_sources(work / 'source', work / 'extension-sources.json')
    adapter = ROOT / 'c_src/official_quickjs/adapter.c'
    preparation = adapter.parent / 'prepare.py'
    patches = sorted((ROOT / 'patches/official-quickjs').glob('v8x-*.patch'))
    if not adapter.is_file() or not preparation.is_file() or not patches:
        raise ValueError('The official QuickJS facade is not prepared yet; QuickJS-ng will not be used')
    deno = json.loads((ROOT / 'upstream.json').read_text())['deno']
    archive = download(deno['url'], deno['sha256'], ROOT / 'build/downloads' /
                       ('deno-' + deno['commit'][:8] + '.tar.gz'))
    with tarfile.open(archive) as upstream:
        lock = tomllib.loads(upstream.extractfile('deno-' + deno['commit'] + '/Cargo.lock').read().decode())
        version_source = upstream.extractfile('deno-' + deno['commit'] + '/cli/snapshot/shared.rs').read().decode()
        typescript_version = re.search(r'pub static TS_VERSION: &str = "([^"]+)";', version_source).group(1)
    facade = next(p for p in lock['package'] if p['name'] == 'v8x')
    name = 'v8x-' + facade['version']
    archive = download('https://static.crates.io/crates/v8x/' + name + '.crate', facade['checksum'],
                       ROOT / 'build/downloads' / (name + '.crate'))
    prepare_source(archive, {'sha256': facade['checksum']}, work / 'v8x', patches, archive_root=name)
    pristine, pin = engine_source()
    source = work / 'quickjs'
    subprocess.run([sys.executable, str(preparation), '--source', str(pristine),
                    '--destination', str(source)], check=True)
    environment = {'DONE_QUICKJS_SOURCE_DIR': str(source), 'DONE_QUICKJS_ADAPTER_SOURCE': str(adapter),
                   'DENO_TYPESCRIPT_VERSION': typescript_version, 'DENO_QUICKJS_VERSION': pin['version']}
    # These values select checked C source, never a prebuilt engine library.
    provenance = dict(distribution='official', quickjs=pin,
                      facade={k: facade[k] for k in ('name', 'version', 'checksum')},
                      patches={str(p.relative_to(ROOT)): sha256(p) for p in patches},
                      engine_patches={str(p.relative_to(ROOT)): sha256(p)
                                      for p in (ROOT / 'patches/official-quickjs').glob('*.patch')},
                      adapter={str(p.relative_to(ROOT)): sha256(p)
                               for p in [adapter, adapter.parent / 'hooks.h', preparation]},
                      bootstrap='embedded-sources', snapshot=False, typescript_version=typescript_version,
                      embedded_extensions=compressed_sources)
    return environment, provenance


def verify_backend_inputs(provenance):
    """Reject an output whose adapter or patches changed during compilation."""
    for group in ('patches', 'engine_patches', 'adapter'):
        for name, digest in provenance[group].items():
            if sha256(ROOT / name) != digest:
                raise ValueError('Official engine inputs changed during compilation; rebuild: ' + name)
    if provenance.get('embedded_extensions'):
        from compressed_sources import verify as verify_compressed_sources
        verify_compressed_sources(provenance['embedded_extensions'])
