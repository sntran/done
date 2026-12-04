#!/usr/bin/env python3
"""Launch dOne with the appropriate interpreter, forwarding upstream Deno args."""

import json
import os
import sys

from bootstrap import ROOT, sha256


def main():
    artifact = ROOT / 'dist/done.com'
    metadata = artifact.parent / 'manifest.json'
    if not artifact.is_file() or not metadata.is_file():
        raise SystemExit('No verified dOne runtime is present. Run make build first.')
    manifest = json.loads(metadata.read_text())
    if manifest.get('engine_distribution') != 'official':
        raise SystemExit('Refusing to run the retired QuickJS-ng artifact as official QuickJS.')
    if sha256(artifact) != manifest.get('sha256'):
        raise SystemExit('The runtime differs from its verified manifest. Run make build again.')
    if sys.platform.startswith('linux'):
        pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
        loader = ROOT / 'build/toolchains' / ('cosmocc-' + pin['version']) / 'bin/ape-x86_64.elf'
        os.execv(str(loader), [str(loader), str(artifact), *sys.argv[1:]])
    os.execv(str(artifact), [str(artifact), *sys.argv[1:]])


if __name__ == '__main__':
    main()
