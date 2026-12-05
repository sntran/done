#!/usr/bin/env python3
"""Remove obsolete generated files while retaining current builds and inputs."""

import argparse
import json
from pathlib import Path
import shutil

from bootstrap import ROOT


def obsolete(root):
    build = root / 'build'
    pin = json.loads((root / 'upstream.json').read_text())['cosmocc']['version']
    paths = [build / name for name in ['fork-audit', 'auditor', 'native-relocation', 'upstream']]
    paths.append(build / 'engine-probe/source')
    # Old experimental exports predate the single deliverable under dist/.
    paths += [build / 'ape-quickjs' / name for name in
              ['deno.com', 'done.com', 'deno-linux-bringup.com', 'windows-candidate.com']]
    paths += [p for p in (build / 'toolchains').glob('cosmocc-*') if p.name != 'cosmocc-' + pin]
    paths += [p for p in (build / 'downloads').glob('cosmocc-*.zip') if p.name != 'cosmocc-' + pin + '.zip']
    for profile in ['ape-quickjs', 'rust-entry-probe']:
        work = build / profile / 'rust-bridge'
        manifest = work / 'bridge.json'
        cache = work / 'objects'
        # Without a current manifest there is no safe basis for pruning.
        if not manifest.exists() or not cache.is_dir() or cache.is_symlink():
            continue
        live = set()
        for entry in json.loads(manifest.read_text())['inputs']:
            path = Path(entry['translated']).resolve()
            if path.is_relative_to(cache.resolve()):
                live.add(path.relative_to(cache.resolve()).parts[0])
        paths += [p for p in cache.iterdir() if p.name not in live]
    return [p for p in paths if p.exists() or p.is_symlink()]


def clean(root, apply=False):
    paths = obsolete(root)
    build = (root / 'build').absolute()
    if build.is_symlink():
        raise ValueError('Refusing a symlink as build/')
    for path in paths:
        # Never follow a generated symlink to a directory outside the project.
        if not path.absolute().is_relative_to(build) or not path.parent.resolve().is_relative_to(build):
            raise ValueError('Cleanup path is outside build/')
    for path in paths:
        print(('Removing ' if apply else 'Would remove ') + str(path.relative_to(root)))
        if apply:
            if path.is_symlink() or not path.is_dir():
                path.unlink()
            else:
                shutil.rmtree(path)
    return paths


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='perform the cleanup; default is a preview')
    options = parser.parse_args()
    clean(ROOT, options.apply)
