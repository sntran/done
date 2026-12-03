#!/usr/bin/env python3
"""Build the pinned upstream Deno CLI with the QuickJS backend on this host.

The output is a host-native binary, not an Actually Portable Executable.
No installed Deno binary is used to stand in for a build result.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent.parent

OFFICIAL_RUNTIME_BLOCKER = (
    'The pinned Deno/v8x backend embeds QuickJS-ng. Full Deno builds are disabled '
    'until its FFI and snapshots are ported to official QuickJS. '
    'Use make probe verify-probe for the official engine, or make audit-engine '
    'for the integration gaps.'
)


def require_official_deno(backend=None):
    """A Cargo feature named quickjs alone is not evidence of the engine input."""
    if not backend or backend.get('distribution') != 'official':
        raise ValueError(OFFICIAL_RUNTIME_BLOCKER)


def prepare_official_backend(work):
    from official_runtime import prepare_backend
    return prepare_backend(work)


def verify_official_inputs(provenance):
    from official_runtime import verify_backend_inputs
    verify_backend_inputs(provenance)


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def source_inventory(root):
    """Include every file, directory, link target and permission, ignoring mtimes."""
    inventory = {}
    for path in root.rglob('*'):
        key = str(path.relative_to(root))
        mode = path.lstat().st_mode
        if path.is_symlink():
            inventory[key] = (mode, os.readlink(path))
        elif path.is_file():
            inventory[key] = (mode, sha256(path))
        else:
            inventory[key] = (mode,)
    return inventory


def sync_source(fresh, destination, expected, existing):
    """Keep verified unchanged files while replacing/removing all other inputs."""
    for name in sorted(existing, key=lambda value: len(Path(value).parts), reverse=True):
        if name in expected and stat.S_IFMT(existing[name][0]) == stat.S_IFMT(expected[name][0]):
            continue
        path = destination / name
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    for name in sorted(expected, key=lambda value: len(Path(value).parts)):
        mode = expected[name][0]
        path = destination / name
        if stat.S_ISDIR(mode):
            path.mkdir(exist_ok=True)
            path.chmod(stat.S_IMODE(mode))
        elif expected[name] != existing.get(name):
            if path.is_symlink():
                path.unlink()
            if stat.S_ISLNK(mode):
                path.symlink_to(expected[name][1])
            else:
                shutil.copy2(fresh / name, path)
                # A restored archive timestamp may predate Cargo's last build.
                # Changed bytes must invalidate that build even when backdated.
                os.utime(path, None)
    if source_inventory(destination) != expected:
        raise ValueError('Prepared source differs from verified archive and patches')


def prepare_source(archive, pin, destination, patches, archive_root=None):
    """Always derive the working tree from verified bytes and explicit patches."""
    if sha256(archive) != pin['sha256']:
        raise ValueError('Deno source SHA-256 mismatch')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        with tarfile.open(archive) as source:
            source.extractall(temporary, filter='data')
        fresh = Path(temporary) / (archive_root or f"deno-{pin['commit']}")
        # Prevent Git from discovering the enclosing port repository and
        # silently filtering every upstream patch as outside the subdirectory.
        patch_environment = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        patch_environment['GIT_CEILING_DIRECTORIES'] = str(fresh.parent)
        for patch in patches:
            subprocess.run(['git', 'apply', '--check', str(patch)], cwd=fresh,
                           env=patch_environment, check=True, capture_output=True)
            subprocess.run(['git', 'apply', str(patch)], cwd=fresh,
                           env=patch_environment, check=True, capture_output=True)
        # Preserve mtimes only after comparing the complete existing tree with
        # freshly derived, checked input. Existence alone is never sufficient.
        if destination.is_symlink():
            raise ValueError('Refusing a symlink as the generated source root')
        if destination.exists():
            expected, existing = source_inventory(fresh), source_inventory(destination)
            if expected != existing:
                sync_source(fresh, destination, expected, existing)
            return
        fresh.rename(destination)


def verify_backend(tree):
    """Reject a resolved graph that lacks QuickJS or contains rusty_v8."""
    if re.search(r'^v8 v', tree, re.MULTILINE):
        raise ValueError('QuickJS build unexpectedly includes rusty_v8')
    required = {'deno_v8': {'quickjs'}, 'v8x': {'quickjs', 'engine_quickjs', 'link_quickjs'}}
    for package, expected in required.items():
        lines = [line for line in tree.splitlines() if line.startswith(package + ' v')]
        if not lines:
            raise ValueError(f'{package} is missing from the dependency graph')
        for line in lines:
            match = re.search(r'\[([^]]*)\](?: \(\*\))?$', line)
            features = set(match[1].split(',')) if match else set()
            if not expected.issubset(features) or 'v8' in features:
                raise ValueError(f'{package} does not exclusively select the quickjs backend')


def build_environment(inherited):
    environment = inherited.copy()
    # These compiler/engine overrides can change code outside the pinned lock.
    for key in ['RUSTFLAGS', 'CARGO_ENCODED_RUSTFLAGS', 'CARGO_BUILD_RUSTFLAGS',
                'RUSTC', 'RUSTDOC', 'RUSTC_WRAPPER', 'RUSTC_WORKSPACE_WRAPPER', 'CARGO_BUILD_TARGET',
                'QUICKJS_NG_LIB_DIR', 'WAMR_LIB_DIR', 'V82JSC_BC_BLOB']:
        environment.pop(key, None)
    return environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=['quickjs', 'v8'], default='quickjs')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--optimize', action='store_true', help='optimize Rust code for size')
    parser.add_argument('--host-tools', choices=['system', 'pinned'], default='system',
                        help='optionally bootstrap pinned Debian libclang and resource headers')
    parser.add_argument('--dry-run', action='store_true', help='print the build plan without fetching or compiling')
    options = parser.parse_args()
    if options.engine != 'quickjs':
        parser.error('v8 is not implemented; this port currently builds QuickJS only')
    if options.jobs < 1:
        parser.error('--jobs must be positive')
    pin = json.loads((ROOT / 'upstream.json').read_text())['deno']
    work = ROOT / 'build/native-quickjs'
    source = work / 'source'
    target = ROOT / 'target/native-quickjs'
    artifact = work / ('deno.exe' if os.name == 'nt' else 'deno')
    cargo = ['cargo', '+' + pin['rust']]
    selection = ['--locked', '-p', 'deno', '--no-default-features', '--features', 'quickjs']
    command = cargo + ['build', *selection, '--jobs', str(options.jobs), '--target-dir', str(target),
                       '--config', 'profile.dev.debug=0', '--config', 'profile.dev.incremental=false']
    if options.optimize:
        command += ['--config', 'profile.dev.opt-level="z"', '--config', 'profile.dev.codegen-units=1',
                    '--config', 'profile.dev.debug-assertions=false']
    plan = {'engine': 'quickjs', 'kind': 'host-native', 'command': command,
            'source': str(source), 'artifact': str(artifact), 'host_tools': options.host_tools,
            'engine_distribution': 'official', 'bootstrap': 'embedded-sources',
            'optimization': 'size' if options.optimize else 'development'}
    if options.dry_run:
        print(json.dumps(plan, indent=2))
        return 0

    work.mkdir(parents=True, exist_ok=True)
    # A failed attempt must not leave a previous output looking like this result.
    artifact.unlink(missing_ok=True)
    (work / 'build.json').unlink(missing_ok=True)
    subprocess.run([sys.executable, str(ROOT / 'scripts/fetch.py')], check=True)
    patches = [*sorted((ROOT / 'patches/quickjs').glob('*.patch')),
               *sorted((ROOT / 'patches/official-deno').glob('*.patch'))]
    archive = ROOT / 'build/downloads' / f"deno-{pin['commit'][:8]}.tar.gz"
    prepare_source(archive, pin, source, patches)
    engine_environment, engine_provenance = prepare_official_backend(work)
    require_official_deno(engine_provenance)
    environment = build_environment(os.environ)
    environment.update(engine_environment)
    host_tool_pin = None
    if options.host_tools == 'pinned':
        from bootstrap import bootstrap_libclang
        host_environment, host_tool_pin = bootstrap_libclang()
        environment.update(host_environment)
    tree_command = cargo + ['tree', *selection, '--edges', 'normal,build',
                            '--prefix', 'none', '--format', '{p} [{f}]']
    tree = subprocess.run(tree_command, cwd=source, env=environment, text=True,
                          capture_output=True)
    (work / 'dependencies.log').write_text(tree.stderr)
    tree.check_returncode()
    (work / 'dependencies.txt').write_text(tree.stdout)
    verify_backend(tree.stdout)
    lock_hash = sha256(source / 'Cargo.lock')
    log = work / 'build.log'
    print('Building host-native QuickJS Deno; log: ' + str(log), flush=True)
    with log.open('w') as output:
        subprocess.run(command, cwd=source, env=environment, stdout=output,
                       stderr=subprocess.STDOUT, check=True)
    verify_official_inputs(engine_provenance)
    if sha256(source / 'Cargo.lock') != lock_hash:
        raise ValueError('Cargo.lock changed during locked build')
    candidate = target / 'debug' / artifact.name
    version = subprocess.run([str(candidate), '--version'], text=True, capture_output=True, check=True)
    if not version.stdout.startswith('deno ' + pin['version']):
        raise ValueError('Built artifact has an unexpected Deno version')
    # Prepare all provenance before publishing an output. In particular, a
    # failed rustc query must not leave a binary that appears to be a success.
    rustc = subprocess.check_output(['rustc', '+' + pin['rust'], '-vV'], text=True, env=environment)
    metadata = dict(plan, source_pin=pin, patches={str(p.relative_to(ROOT)): sha256(p) for p in patches},
                    official_engine=engine_provenance,
                    lock_sha256=lock_hash, dependencies_sha256=sha256(work / 'dependencies.txt'),
                    artifact_sha256=sha256(candidate), rustc=rustc, version=version.stdout,
                    host_tool_pin=host_tool_pin, build_environment={key: environment[key]
                        for key in ['LIBCLANG_PATH', 'BINDGEN_EXTRA_CLANG_ARGS'] if key in environment})
    temporary_artifact = artifact.with_suffix('.partial')
    metadata_path = work / 'build.json'
    temporary_metadata = work / 'build.json.partial'
    try:
        temporary_metadata.write_text(json.dumps(metadata, indent=2) + '\n')
        shutil.copy2(candidate, temporary_artifact)
        temporary_artifact.replace(artifact)
        temporary_metadata.replace(metadata_path)
    except BaseException:
        artifact.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise
    finally:
        temporary_artifact.unlink(missing_ok=True)
        temporary_metadata.unlink(missing_ok=True)
    print(str(artifact))
    print('SHA-256: ' + metadata['artifact_sha256'])
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('Build failed: ' + str(error), file=sys.stderr)
        if getattr(error, 'stderr', None):
            details = error.stderr
            print(details.decode(errors='replace') if isinstance(details, bytes) else details, file=sys.stderr)
        sys.exit(1)
