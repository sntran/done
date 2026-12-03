#!/usr/bin/env python3
"""Launch dOne with the appropriate interpreter, forwarding upstream Deno args."""

import json
import os
import sys

from bootstrap import ROOT


def main():
    artifact = ROOT / 'dist/done.com'
    if not artifact.exists():
        raise SystemExit('The official QuickJS Deno runtime is not available yet. '
                         'Use make probe verify-probe to test the official engine.')
    manifest = json.loads((artifact.parent / 'manifest.json').read_text())
    if manifest.get('engine_distribution') != 'official':
        raise SystemExit('Refusing to run the retired QuickJS-ng artifact as official QuickJS.')
    if sys.platform.startswith('linux'):
        pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
        loader = ROOT / 'build/toolchains' / ('cosmocc-' + pin['version']) / 'bin/ape-x86_64.elf'
        os.execv(str(loader), [str(loader), str(artifact), *sys.argv[1:]])
    os.execv(str(artifact), [str(artifact), *sys.argv[1:]])


if __name__ == '__main__':
    main()
