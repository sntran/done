#!/usr/bin/env python3
"""Copy verified Bellard source and apply the narrowly scoped embedder hooks."""
import argparse
from pathlib import Path
import shutil
import subprocess

p = argparse.ArgumentParser()
p.add_argument('--source', required=True, type=Path)
p.add_argument('--destination', required=True, type=Path)
a = p.parse_args()
if a.source.resolve() == a.destination.resolve():
    p.error('destination must differ from pristine source')
shutil.copytree(a.source, a.destination, dirs_exist_ok=True)
patch = Path(__file__).resolve().parents[2] / 'patches/official-quickjs/0001-embedder-hooks.patch'
subprocess.run(['patch', '--batch', '-p1', '-i', str(patch)], cwd=a.destination, check=True)
