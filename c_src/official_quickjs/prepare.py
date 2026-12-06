#!/usr/bin/env python3
"""Derive patched Bellard sources, restoring changes without touching equal inputs."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import source_inventory, sync_source

p = argparse.ArgumentParser()
p.add_argument('--source', required=True, type=Path)
p.add_argument('--destination', required=True, type=Path)
a = p.parse_args()
if a.destination.is_symlink():
    p.error('destination must not be a symlink')
source, destination = a.source.resolve(), a.destination.resolve()
if source == destination or source.is_relative_to(destination) or destination.is_relative_to(source):
    p.error('source and destination trees must not overlap')
if not source.is_dir():
    p.error('source must be a directory')
destination.parent.mkdir(parents=True, exist_ok=True)
patches = sorted(patch for patch in (ROOT / 'patches/official-quickjs').glob('*.patch')
                 if not patch.name.startswith('v8x-'))
with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
    fresh = Path(temporary) / 'source'
    shutil.copytree(source, fresh, symlinks=True)
    for patch in patches:
        subprocess.run(['patch', '--batch', '--fuzz=0', '-p1', '-i', str(patch)], cwd=fresh, check=True)
    if destination.exists():
        expected, existing = source_inventory(fresh), source_inventory(destination)
        if expected != existing:
            sync_source(fresh, destination, expected, existing)
    else:
        fresh.rename(destination)
