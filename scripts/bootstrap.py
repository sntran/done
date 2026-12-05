#!/usr/bin/env python3
"""Fetch checksummed build inputs and freshly extract the Cosmopolitan toolchain."""

import argparse
import hashlib
import json
import os
import platform
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent


def private_mount_namespace():
    """Keep root's existing mount privilege; map unprivileged users in a user namespace."""
    return ['unshare', *([] if os.geteuid() == 0 else ['--user', '--map-root-user']), '--mount']


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def download(url, checksum, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
            partial = Path(output.name)
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    shutil.copyfileobj(response, output)
            except BaseException:
                partial.unlink(missing_ok=True)
                raise
        if sha256(partial) != checksum:
            partial.unlink()
            raise ValueError('Downloaded input has the wrong SHA-256: ' + url)
        partial.replace(destination)
    if sha256(destination) != checksum:
        raise ValueError('Cached input has the wrong SHA-256: ' + str(destination))
    return destination


def extract_cosmocc(archive, pin, destination):
    if sha256(archive) != pin['sha256']:
        raise ValueError('Cosmocc archive SHA-256 mismatch')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        fresh = Path(temporary)
        with zipfile.ZipFile(archive) as source:
            for info in source.infolist():
                name = PurePosixPath(info.filename)
                if name.is_absolute() or '..' in name.parts:
                    raise ValueError('Unsafe toolchain archive path')
                output = fresh / info.filename
                if not output.resolve().is_relative_to(fresh):
                    raise ValueError('Toolchain archive path escapes extraction root')
                mode = info.external_attr >> 16
                if info.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                else:
                    output.parent.mkdir(parents=True, exist_ok=True)
                    if stat.S_ISLNK(mode):
                        target = source.read(info).decode()
                        if Path(target).is_absolute() or not (output.parent / target).resolve().is_relative_to(fresh):
                            raise ValueError('Unsafe toolchain archive symlink')
                        output.symlink_to(target)
                    else:
                        with source.open(info) as content, output.open('wb') as out:
                            shutil.copyfileobj(content, out)
                        output.chmod(stat.S_IMODE(mode) or 0o644)
        if destination.exists():
            shutil.rmtree(destination)
        fresh.rename(destination)
        # TemporaryDirectory tolerates that its original pathname was renamed.
    return destination


def compiler_environment(inherited):
    environment = inherited.copy()
    for key in ['COSMOS', 'CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'OBJC_INCLUDE_PATH',
                'LIBRARY_PATH', 'GCC_EXEC_PREFIX', 'COMPILER_PATH', 'CC', 'CXX',
                'CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS']:
        environment.pop(key, None)
    environment['LC_ALL'] = 'C'
    return environment


def native_host_tools(toolchain):
    """Adapt only extracted compiler executables for Linux without global binfmt changes."""
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise ValueError('This probe build currently requires a Linux x86_64 build host')
    programs = []
    for directory in ['bin', 'libexec']:
        for candidate in sorted((toolchain / directory).rglob('*')):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            with candidate.open('rb') as content:
                if content.read(8).startswith((b'MZqFpD', b'jartsr')):
                    programs.append(str(candidate))
    if programs:
        subprocess.run([str(toolchain / 'bin/ape-x86_64.elf'), str(toolchain / 'bin/assimilate'),
                        '-e', '-x', '-c', *programs], check=True,
                       env=compiler_environment(os.environ))
    return programs


def bootstrap_llvm_tools(rust):
    """Use LLVM tools from the same checksum-verified Rustup toolchain as rustc."""
    command = ['rustc', '+' + rust]
    sysroot = Path(subprocess.check_output(command + ['--print', 'sysroot'], text=True).strip())
    info = subprocess.check_output(command + ['-vV'], text=True)
    host = next(line.split(': ', 1)[1] for line in info.splitlines() if line.startswith('host: '))
    decoder = sysroot / 'lib/rustlib' / host / 'bin/llvm-objdump'
    if not decoder.is_file():
        subprocess.run(['rustup', 'component', 'add', '--toolchain', rust, 'llvm-tools-preview'], check=True)
    version = subprocess.check_output([str(decoder), '--version'], text=True).splitlines()[:3]
    return dict(kind='llvm', rust=rust, path=str(decoder), sha256=sha256(decoder), version=version)


def bootstrap_libclang():
    """Extract pinned Debian libclang and its resource headers; never install system packages."""
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise ValueError('Pinned libclang bootstrap requires a Linux x86_64 host')
    pin = json.loads((ROOT / 'upstream.json').read_text())['host_tools']['libclang19']
    destination = ROOT / 'build/host-tools/pinned-libclang19'
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        for package in pin['packages']:
            archive = download(package['url'], package['sha256'], ROOT / 'build/downloads' / package['file'])
            subprocess.run(['dpkg-deb', '-x', str(archive), temporary], check=True)
        if destination.exists():
            shutil.rmtree(destination)
        Path(temporary).rename(destination)
    library = destination / 'usr/lib/x86_64-linux-gnu'
    resources = destination / 'usr/lib/llvm-19/lib/clang/19'
    return {'LIBCLANG_PATH': str(library), 'BINDGEN_EXTRA_CLANG_ARGS': '-resource-dir=' + str(resources)}, pin


def bootstrap_cosmocc():
    pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' / f"cosmocc-{pin['version']}.zip")
    destination = ROOT / 'build/toolchains' / ('cosmocc-' + pin['version'])
    print('Extracting verified Cosmocc ' + pin['version'], flush=True)
    extract_cosmocc(archive, pin, destination)
    native_host_tools(destination)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--libclang', action='store_true')
    options = parser.parse_args()
    if options.libclang:
        environment, _ = bootstrap_libclang()
        print(json.dumps(environment, indent=2))
    else:
        print(bootstrap_cosmocc())
