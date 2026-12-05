"""Derive lossless extension assets from the checked, patched Deno sources."""

import hashlib
import json
from pathlib import Path
import shutil
import struct
import zlib


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare(source, manifest):
    cache = manifest.parent / 'extension-assets'
    cache.mkdir(exist_ok=True)
    files = []
    for directory in ('ext', 'runtime', 'libs', 'cli'):
        for path in sorted((source / directory).rglob('*')):
            if not path.is_file() or path.suffix not in ('.js', '.ts', '.mjs'):
                continue
            raw = path.read_bytes()
            # Some test fixtures are intentionally non-ASCII. They are not
            # ExtensionFileSources and must retain their original contents.
            if not raw.isascii():
                continue
            if len(raw) > 32 * 1024 * 1024:
                raise ValueError('Extension source exceeds decoder limit: ' + str(path))
            encoder = zlib.compressobj(level=9, wbits=-15)
            compressed = struct.pack('<I', len(raw)) + encoder.compress(raw) + encoder.flush()
            cached = cache / (hashlib.sha256(compressed).hexdigest() + '.deflate')
            if not cached.exists() or cached.read_bytes() != compressed:
                cached.write_bytes(compressed)
            asset = path.with_name(path.name + '.done-deflate')
            if not asset.exists() or asset.read_bytes() != compressed:
                # Restoring the checked source tree removes derived sidecars.
                # Preserve their cached mtimes so repeated builds remain warm.
                shutil.copy2(cached, asset)
            files.append(dict(source=str(path), source_sha256=digest(path), source_bytes=len(raw),
                              asset=str(asset), asset_sha256=digest(asset), asset_bytes=len(compressed)))
    report = dict(codec='raw-deflate', files=files,
                  source_bytes=sum(row['source_bytes'] for row in files),
                  compressed_bytes=sum(row['asset_bytes'] for row in files))
    manifest.write_text(json.dumps(report, indent=2) + '\n')
    return dict(manifest=str(manifest), sha256=digest(manifest), codec=report['codec'],
                files=len(files), source_bytes=report['source_bytes'], compressed_bytes=report['compressed_bytes'])


def verify(record):
    manifest = Path(record['manifest'])
    if digest(manifest) != record['sha256']:
        raise ValueError('Embedded source manifest changed during compilation')
    for row in json.loads(manifest.read_text())['files']:
        if digest(Path(row['source'])) != row['source_sha256'] or digest(Path(row['asset'])) != row['asset_sha256']:
            raise ValueError('Embedded source changed during compilation: ' + row['source'])
