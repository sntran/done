#!/usr/bin/env python3
"""Fetch and safely extract exact, checksum-verified official Node releases."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile
import tempfile
import zipfile

from bootstrap import download, sha256

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests/node_releases.json'
DEFAULT_BUILD = ROOT / 'build/node-parity/releases'


def load_releases(path=MANIFEST):
    """Return the version-keyed immutable release inputs (never resolve latest)."""
    return json.loads(Path(path).read_text())['releases']


def release_pin(version, kind):
    try:
        return load_releases()[version][kind].copy()
    except KeyError as error:
        raise ValueError(f'Unpinned Node release or archive kind: {version}/{kind}') from error


def _member_path(name, root):
    path = PurePosixPath(name)
    if (path.is_absolute() or not path.parts or path.parts[0] != root
            or '..' in path.parts or '\\' in name or ':' in name):
        raise ValueError(f'Unsafe Node archive path: {name}')
    return path


def extract_archive(archive, pin, destination):
    """Verify again, extract into a fresh sibling, and publish only on success."""
    archive, destination = Path(archive), Path(destination)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'Node extraction destination already exists: {destination}')
    if sha256(archive) != pin['sha256']:
        raise ValueError('Node archive SHA-256 mismatch: ' + str(archive))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        fresh = Path(temporary).resolve()
        if archive.suffix == '.zip':
            with zipfile.ZipFile(archive) as source:
                for info in source.infolist():
                    path = _member_path(info.filename, pin['root'])
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        raise ValueError('Node zip symlinks are unsupported')
                    output = fresh.joinpath(*path.parts)
                    if info.is_dir():
                        output.mkdir(parents=True, exist_ok=True)
                    else:
                        output.parent.mkdir(parents=True, exist_ok=True)
                        with source.open(info) as content, output.open('wb') as out:
                            shutil.copyfileobj(content, out)
                        output.chmod(stat.S_IMODE(mode) or 0o644)
        else:
            with tarfile.open(archive) as source:
                for member in source.getmembers():
                    _member_path(member.name, pin['root'])
                    if member.issym() or member.islnk():
                        target = (fresh / member.name).parent / member.linkname if member.issym() else fresh / member.linkname
                        if not target.resolve().is_relative_to(fresh / pin['root']):
                            raise ValueError('Node archive link escapes release root')
                if os.name == 'nt':
                    # Extended Windows paths reject forward separators preserved
                    # by tarfile's deferred directory chmod. Build each native
                    # destination from validated PurePosixPath components instead.
                    # Do not let tarfile silently replace unsupported links with
                    # copied targets: that changes fixture semantics.
                    members = source.getmembers()
                    if any(not (member.isdir() or member.isfile()) for member in members):
                        raise ValueError('Windows Node source links/special members are unsupported')
                    for member in members:
                        relative = _member_path(member.name, pin['root'])
                        output = fresh.joinpath(*relative.parts)
                        if member.isdir():
                            output.mkdir(parents=True, exist_ok=True)
                        else:
                            output.parent.mkdir(parents=True, exist_ok=True)
                            with source.extractfile(member) as content, output.open('wb') as target:
                                shutil.copyfileobj(content, target)
                else:
                    source.extractall(fresh, filter='data')
        extracted = fresh / pin['root']
        if not extracted.is_dir() or extracted.is_symlink():
            raise ValueError('Node archive missing expected root')
        extracted.rename(destination)
    return destination


def prepare_release(version, kind, build_dir=None):
    """Return verified archive/extraction identities and bundled npm metadata.

    Output keys: version, kind, archive, archive_sha256, root, npm_version.
    npm_version is null for source archives; it is read from the freshly extracted
    verified binary distribution for Linux and Windows (no host npm invocation).
    Each successful call owns an independent root, retained for its caller. A
    failed call removes only its own staging tree, never another caller's root.
    """
    pin = release_pin(version, kind)
    base = Path(build_dir) if build_dir is not None else DEFAULT_BUILD
    archive = download(pin['url'], pin['sha256'], base / 'downloads' / pin['archive'])
    extracted = base / 'extracted'
    extracted.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=pin['root'] + '-', dir=extracted)).resolve()
    try:
        root = extract_archive(archive, pin, staging / pin['root'])
        npm_version = None
        if kind != 'source':
            npm = root / ('lib/node_modules/npm/package.json' if kind == 'linux-x64'
                          else 'node_modules/npm/package.json')
            npm_version = json.loads(npm.read_text())['version']
            if not isinstance(npm_version, str) or not npm_version:
                raise ValueError('Invalid bundled npm version')
    except BaseException:
        shutil.rmtree(staging)
        raise
    return dict(version=version, kind=kind, archive=str(archive.resolve()),
                archive_sha256=pin['sha256'], root=str(root.resolve()), npm_version=npm_version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True, choices=tuple(load_releases()))
    parser.add_argument('--kind', default='all', choices=('source', 'linux-x64', 'win-x64', 'all'))
    parser.add_argument('--build-dir', type=Path, default=DEFAULT_BUILD)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    kinds = ('source', 'linux-x64', 'win-x64') if args.kind == 'all' else (args.kind,)
    result = dict(releases=[prepare_release(args.version, kind, args.build_dir) for kind in kinds])
    rendered = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered)
    print(rendered, end='')


if __name__ == '__main__':
    main()
