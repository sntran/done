#!/usr/bin/env python3
"""Attempt the real upstream Deno CLI with Rust musl objects and Cosmopolitan.

This is a Linux bring-up build with scoped Rust ABI adapters. It does not
publish a release; non-Linux ABI and platform backends remain incomplete.
Host build scripts and snapshot generation retain their native compilers.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

from bootstrap import ROOT, bootstrap_cosmocc, bootstrap_libclang, bootstrap_llvm_tools, compiler_environment, download, sha256
from build import (build_environment, prepare_official_backend, prepare_source,
                   require_official_deno, verify_backend, verify_official_inputs)

TARGET = 'x86_64-unknown-linux-musl'


def dependency_sources(source, work):
    """Only target CMake reads patched dependency copies; Cargo's cache stays intact."""
    packages = {p['name'] + '-' + p['version']: p
                for p in tomllib.loads((source / 'Cargo.lock').read_text())['package']}
    overrides, provenance = {}, {}
    directory = ROOT / 'patches/dependencies'
    if not directory.exists():
        return overrides, provenance
    for patch_directory in sorted(directory.iterdir()):
        if not patch_directory.is_dir():
            continue
        package = packages[patch_directory.name]
        name, version = package['name'], package['version']
        archive = download(f'https://static.crates.io/crates/{name}/{name}-{version}.crate',
                           package['checksum'], ROOT / 'build/downloads' / (patch_directory.name + '.crate'))
        destination = work / 'dependencies' / patch_directory.name
        patches = sorted(patch_directory.glob('*.patch'))
        prepare_source(archive, {'sha256': package['checksum']}, destination, patches,
                       archive_root=patch_directory.name)
        overrides[patch_directory.name] = str(destination)
        provenance[patch_directory.name] = dict(checksum=package['checksum'],
                                               patches={str(p.relative_to(ROOT)): sha256(p) for p in patches})
    return overrides, provenance


def cached_entropy_libraries(previous, candidate):
    """Reuse measured link/entropy identity; always rerun the actual probes.

    A later smoke failure does not invalidate which libraries were linked.
    Requiring overall runtime acceptance would make a cached retry lose that
    identity precisely when it needs to rerun a corrected behavioral test.
    """
    if (not previous or previous.get('build_returncode') != 0 or not candidate.is_file()
            or previous.get('candidate_sha256') != sha256(candidate)):
        return set()
    entropy = previous.get('entropy_probe', {})
    if not entropy.get('tested') or not entropy.get('passed'):
        return set()
    results = entropy.get('results', [])
    if not results or not all(row.get('passed') for row in results):
        return set()
    libraries = set()
    for row in results:
        library = Path(row['library'])
        if not library.is_file() or sha256(library) != row['library_sha256']:
            return set()
        libraries.add(library)
    return libraries


def probe_entropy(work, toolchain, environment, link_records, cached_libraries=()):
    """Test the crypto libraries selected by this link, never stale cache outputs."""
    libraries = set(cached_libraries)
    for record in link_records:
        arguments = json.loads(record.read_text())['translated']
        for argument in arguments:
            directory = Path(argument)
            if 'aws-lc-sys-' in argument and directory.is_dir():
                libraries.update(directory.glob('libaws_lc_*_crypto.a'))
    expected = {'aws_lc_' + package['version'].replace('.', '_')
                for package in tomllib.loads((work / 'source/Cargo.lock').read_text())['package']
                if package['name'] == 'aws-lc-sys'}
    selected = {library.stem.removeprefix('lib').removesuffix('_crypto') for library in libraries}
    if selected != expected:
        return dict(tested=False, passed=False, expected=sorted(expected), selected=sorted(selected),
                    reason='Cannot identify all active crypto libraries from the current link')
    results = []
    for library in sorted(libraries):
        prefix = library.stem.removeprefix('lib').removesuffix('_crypto')
        for failure in [False, True]:
            executable = work / (prefix + ('-entropy-failure.com' if failure else '-entropy-probe.com'))
            command = ['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc'),
                       str(ROOT / 'tests/entropy.c'), str(library), '-o', str(executable),
                       '-DDONE_CRYPTO_SYSRAND=' + prefix + '_CRYPTO_sysrand']
            if failure:
                command.append('-DTEST_ENTROPY_FAILURE')
            compilation = subprocess.run(command, env=environment, capture_output=True, text=True)
            if compilation.returncode != 0:
                return dict(tested=False, passed=False, command=command, error=compilation.stderr)
            run = subprocess.run([str(toolchain / 'bin/ape-x86_64.elf'), str(executable)],
                                 env=environment, text=True, capture_output=True, timeout=30)
            if failure:
                passed = run.returncode != 0 and 'getentropy failed.' in run.stderr and not run.stdout
            else:
                try:
                    passed = run.returncode == 0 and json.loads(run.stdout) == dict(kind='entropy-probe', filled=512, guards=True)
                except ValueError:
                    passed = False
            results.append(dict(library=str(library), library_sha256=sha256(library),
                                failure_injected=failure, command=command,
                                artifact_sha256=sha256(executable), returncode=run.returncode,
                                stdout=run.stdout, stderr=run.stderr, passed=passed))
    return dict(tested=True, passed=all(result['passed'] for result in results), results=results)


def probe_crypto(work, toolchain, environment, entropy):
    """Check vectors with each exact crypto archive selected by the Rust link."""
    if not entropy.get('tested') or not entropy.get('passed'):
        return dict(tested=False, passed=False, reason='Active entropy libraries were not qualified')
    libraries = {row['library']: row['library_sha256'] for row in entropy['results']}
    results = []
    for name, expected in sorted(libraries.items()):
        library = Path(name)
        if sha256(library) != expected:
            raise ValueError('Crypto archive changed after the entropy probes')
        prefix = library.stem.removeprefix('lib').removesuffix('_crypto')
        version = prefix.removeprefix('aws_lc_').replace('_', '.')
        sdk = work / 'dependencies' / ('aws-lc-sys-' + version)
        artifact = work / (prefix + '-crypto-probe.com')
        command = ['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc'), '-O2',
                   '-Wall', '-Wextra', '-Werror', '-Wno-deprecated-declarations',
                   '-I' + str(sdk / 'generated-include'), '-I' + str(sdk / 'aws-lc/include'),
                   str(ROOT / 'tests/crypto.c'), str(library), '-o', str(artifact)]
        compilation = subprocess.run(command, env=environment, text=True, capture_output=True)
        run = None
        passed = False
        if compilation.returncode == 0:
            run = subprocess.run([str(toolchain / 'bin/ape-x86_64.elf'), str(artifact)],
                                 env=environment, text=True, capture_output=True, timeout=30)
            try:
                passed = (run.returncode == 0 and json.loads(run.stdout) ==
                          dict(kind='crypto-vector-probe', checks=24, passed=True))
            except ValueError:
                pass
        results.append(dict(library=str(library), library_sha256=expected,
                            artifact=str(artifact), artifact_sha256=sha256(artifact) if run else None,
                            command=command, returncode=run.returncode if run else compilation.returncode,
                            stdout=run.stdout if run else compilation.stdout,
                            stderr=run.stderr if run else compilation.stderr, passed=passed))
    return dict(tested=True, passed=bool(results) and all(row['passed'] for row in results),
                source_sha256=sha256(ROOT / 'tests/crypto.c'), results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--optimize', action='store_true', help='optimize Rust code for size')
    parser.add_argument('--lto', choices=('off', 'thin', 'fat'), default='off',
                        help='experimental cross-crate optimization for --optimize (default: off)')
    parser.add_argument('--panic', choices=('abort', 'unwind'), default='abort',
                        help='Rust panic strategy for --optimize (default: abort)')
    parser.add_argument('--full-cli', action='store_true',
                        help='include Deno developer tools instead of the runtime CLI')
    parser.add_argument('--crypto-backend', choices=('assembly', 'portable'), default='assembly',
                        help='AWS-LC implementation (portable retains its supported opt-level zero)')
    options = parser.parse_args()
    if options.jobs < 1:
        parser.error('--jobs must be positive')
    pin = json.loads((ROOT / 'upstream.json').read_text())['deno']
    work = ROOT / 'build/ape-quickjs'
    source = work / 'source'
    target_directory = ROOT / 'target/ape-quickjs'
    # Zstd's supported C backend avoids an empty Linux-assembly object under
    # Cosmopolitan. This selects an existing dependency feature, not a stub.
    features = 'quickjs,zstd/no_asm' + ('' if options.full_cli else ',done-runtime')
    selection = ['--locked', '-p', 'deno', '--no-default-features', '--features', features]
    toolchain_pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
    link_inputs = [ROOT / 'scripts/ape_link.py', ROOT / 'scripts/rust_bridge.py', ROOT / 'scripts/rust_tls.py',
                   ROOT / 'scripts/rust_tls_outline.py',
                   ROOT / 'c_src/portable_poll.h',
                   *sorted((ROOT / 'c_src').glob('*.c'))]
    link_identity = hashlib.sha256((json.dumps(toolchain_pin, sort_keys=True) +
        ''.join(sha256(path) for path in link_inputs)).encode()).hexdigest()
    command = ['cargo', '+' + pin['rust'], 'rustc', *selection, '--bin', 'deno', '--target', TARGET,
               '--target-dir', str(target_directory), '--jobs', str(options.jobs),
               '--config', 'profile.dev.debug=0', '--config', 'profile.dev.incremental=false',
               '--', '-C', 'link-arg=--done-com-inputs=' + link_identity]
    if options.optimize:
        command[command.index('--'):command.index('--')] = [
            '--config', 'profile.dev.opt-level="z"', '--config', 'profile.dev.codegen-units=1',
            '--config', 'profile.dev.debug-assertions=false',
            '--config', 'profile.dev.lto=' + ('false' if options.lto == 'off' else '"' + options.lto + '"'),
            '--config', 'profile.dev.panic="' + options.panic + '"',
            # LLVM emits four-byte direct TLS instructions in this small
            # resource helper. Keep its canonical indirect accesses rather
            # than relocating neighboring instructions in the TLS bridge.
            '--config', 'profile.dev.package.libsui.opt-level=0']
    if options.crypto_backend == 'portable':
        # Upstream permits no-assembly builds only at this optimization level.
        command[command.index('--'):command.index('--')] = [
            '--config', 'profile.dev.package.aws-lc-sys.opt-level=0']
    plan = dict(kind='runtime-integration-experiment', engine='quickjs', target=TARGET, command=command,
                engine_distribution='official', bootstrap='embedded-sources',
                rust_lto=options.lto if options.optimize else 'off',
                rust_panic=options.panic if options.optimize else 'unwind',
                cli_profile='full' if options.full_cli else 'runtime',
                crypto_backend=options.crypto_backend,
                crypto_small=options.optimize and options.crypto_backend == 'assembly',
                optimization='size' if options.optimize else 'development')
    if options.dry_run:
        print(json.dumps(plan, indent=2))
        return 0
    # LLVM decodes very large Rust objects much faster than GNU objdump.
    # Fingerprint the exact tool as well as the transformation code.
    decoder = bootstrap_llvm_tools(pin['rust'])
    link_inputs.append(Path(decoder['path']))
    link_identity = hashlib.sha256((json.dumps(toolchain_pin, sort_keys=True) +
        ''.join(sha256(path) for path in link_inputs)).encode()).hexdigest()
    command[-1] = 'link-arg=--done-com-inputs=' + link_identity
    plan['tls_decoder'] = decoder
    work.mkdir(parents=True, exist_ok=True)
    if (work / 'build.log').exists():
        import time
        (work / 'build.log').rename(work / ('build-' + str(time.time_ns()) + '.log'))
    # The experiment's result file always describes this attempt, never an old one.
    result_path = work / 'result.json'
    previous = json.loads(result_path.read_text()) if result_path.exists() else None
    result_path.unlink(missing_ok=True)
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' / f"deno-{pin['commit'][:8]}.tar.gz")
    patches = (sorted((ROOT / 'patches/quickjs').glob('*.patch'))
               + sorted((ROOT / 'patches/portable').glob('*.patch'))
               + sorted((ROOT / 'patches/official-deno').glob('*.patch')))
    prepare_source(archive, pin, source, patches)
    engine_environment, engine_provenance = prepare_official_backend(work)
    require_official_deno(engine_provenance)
    cmake_sources, dependency_provenance = dependency_sources(source, work)
    toolchain = bootstrap_cosmocc()
    host_environment, host_pin = bootstrap_libclang()
    environment = compiler_environment(build_environment(os.environ))
    environment.update(host_environment)
    environment.update(engine_environment)
    prefix = str(toolchain / 'bin/x86_64-unknown-cosmo-')
    c_flags = '-I' + str(ROOT / 'c_src/compat/include') + ' -D_COSMO_SOURCE'
    # cc-rs target-specific variables leave host build dependencies native.
    environment.update({
        'CC_x86_64_unknown_linux_musl': prefix + 'cc',
        'CXX_x86_64_unknown_linux_musl': prefix + 'c++',
        'AR_x86_64_unknown_linux_musl': prefix + 'ar',
        'CFLAGS_x86_64_unknown_linux_musl': c_flags,
        'CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER': str(ROOT / 'scripts/ape_link.py'),
        'CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS':
            '--cfg tokio_unstable --cfg rustix_use_libc -C relocation-model=static -C no-redzone=yes',
        # Same CPU permits investigating the snapshot, but its actual validity
        # still needs runtime tests; this bypass is recorded, not hidden.
        'DENO_SKIP_CROSS_BUILD_CHECK': '1',
        'DONE_COM_LINK_CONFIG': str(work / 'link-config.json'),
        'AWS_LC_SYS_NO_ASM_x86_64_unknown_linux_musl': '1' if options.crypto_backend == 'portable' else '0',
        'AWS_LC_SYS_SMALL_x86_64_unknown_linux_musl': '1' if plan['crypto_small'] else '0',
        'AWS_LC_SYS_CMAKE_BUILDER_x86_64_unknown_linux_musl': '1',
    })
    wrappers = work / 'wrappers'
    wrappers.mkdir(exist_ok=True)
    cmake = shutil.which('cmake')
    if cmake is None:
        raise ValueError('cmake is required')
    # v8x invokes CMake directly for WAMR and ignores cc-rs target variables.
    # Adapt only its target build, using a static compile test (no APE launch).
    cmake_wrapper = wrappers / 'cmake'
    cmake_wrapper.write_text('#!' + sys.executable + '\n' +
        'import os,sys\n' +
        'args=sys.argv[1:]\n' +
        f'if {TARGET!r} in os.getcwd() and args and not args[0].startswith("--"):\n' +
        f'    overrides={cmake_sources!r}\n' +
        '    redirected=False\n' +
        '    for i,arg in enumerate(args):\n' +
        '        key=os.path.basename(arg)\n' +
        '        if os.path.isabs(arg) and key in overrides:\n' +
        '            args[i]=overrides[key]\n' +
        '            redirected=True\n' +
        # A changed compiler makes CMake discard its cache and rerun configure,
        # losing command-line options such as DISABLE_GO in that second pass.
        # Start each target configure fresh while retaining generated objects.
        '    args=["--fresh"]+args\n' +
        '    args=["-DCMAKE_C_COMPILER=' + prefix + 'cc", "-DCMAKE_ASM_COMPILER=' + prefix + 'cc", '
        '"-DCMAKE_SYSTEM_NAME=Linux", "-DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY", ' +
        repr('-DCMAKE_C_FLAGS=' + c_flags) + ']+args\n' +
        # Both locked releases support this CMake option. The older build
        # script predates the SMALL environment override used by the newer one.
        f'    if redirected and {plan["crypto_small"]!r}: args += ["-DOPENSSL_SMALL=ON"]\n' +
        f'os.execv({cmake!r},[{cmake!r}]+args)\n')
    cmake_wrapper.chmod(0o755)
    environment['PATH'] = str(wrappers) + os.pathsep + environment['PATH']
    # Select libffi's supported dynamic-trampoline path for this target only.
    # Its Linux static-trampoline source assumes __linux__ at compile time.
    site = work / 'config.site'
    site.write_text('case "$host_alias" in\n'
                    '  x86_64-unknown-linux-musl) enable_exec_static_tramp=no ;;\n'
                    'esac\n')
    environment['CONFIG_SITE'] = str(site)
    (work / 'link-config.json').write_text(json.dumps(dict(toolchain=str(toolchain),
        rust_bridge=True, tls_objdump=decoder['path'], inputs_sha256=link_identity,
        link_input_hashes={str(p): sha256(p) for p in link_inputs}), indent=2) + '\n')
    tree_command = ['cargo', '+' + pin['rust'], 'tree', *selection, '--target', TARGET,
                    '--edges', 'normal,build', '--prefix', 'none', '--format', '{p} [{f}]']
    tree = subprocess.run(tree_command, cwd=source, env=environment, capture_output=True, text=True, check=True)
    verify_backend(tree.stdout)
    (work / 'dependencies.txt').write_text(tree.stdout)
    inputs = dict(plan, source_pin=pin, patches={str(p.relative_to(ROOT)): sha256(p) for p in patches},
                  quickjs=engine_provenance,
                  dependency_sources=dependency_provenance,
                  c_compatibility={str(p.relative_to(ROOT)): sha256(p)
                                   for p in (ROOT / 'c_src/compat').rglob('*') if p.is_file()},
                  host_tool_pin=host_pin, toolchain=json.loads((ROOT / 'upstream.json').read_text())['cosmocc'],
                  overrides={k: environment[k] for k in environment if k.startswith(('CC_x86', 'CXX_x86', 'AR_x86', 'CFLAGS_x86', 'CARGO_TARGET_', 'DENO_', 'AWS_LC_', 'CONFIG_SITE', 'LIBCLANG_', 'BINDGEN_'))})
    (work / 'inputs.json').write_text(json.dumps(inputs, indent=2) + '\n')
    print('Attempting full QuickJS Deno integration; log: ' + str(work / 'build.log'), flush=True)
    prior_links = set((work / 'links').glob('*.json'))
    with (work / 'build.log').open('w') as output:
        result = subprocess.run(command, cwd=source, env=environment, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode == 0:
        verify_official_inputs(engine_provenance)
    candidate = target_directory / TARGET / 'debug/deno'
    report = dict(kind=plan['kind'], build_returncode=result.returncode,
                  engine_distribution='official', official_engine=engine_provenance,
                  link_attempts=len(set((work / 'links').glob('*.json')) - prior_links),
                  published=False, reason='Linux bring-up; non-Linux ABI and platform support remains incomplete')
    new_links = set((work / 'links').glob('*.json')) - prior_links
    cached_libraries = cached_entropy_libraries(previous, candidate) if not new_links else set()
    report['entropy_probe'] = (probe_entropy(work, toolchain, environment, new_links, cached_libraries)
                               if result.returncode == 0 else dict(tested=False, passed=False,
                                   reason='Current compilation did not produce a successful link'))
    report['crypto_probe'] = probe_crypto(work, toolchain, environment, report['entropy_probe'])
    status = result.returncode
    if result.returncode == 0:
        with candidate.open('rb') as program:
            if program.read(6) != b'MZqFpD':
                raise ValueError('Runtime candidate is not an APE')
        if not report['entropy_probe'].get('passed') or not report['crypto_probe'].get('passed'):
            status = 1
        report.update(candidate=str(candidate), candidate_sha256=sha256(candidate), artifact_format='ape-x86_64')
        # A successful link is only a candidate. Run the actual CLI before
        # considering any broader claim; the Linux ABI remains an audited gap.
        loader = str(toolchain / 'bin/ape-x86_64.elf')
        try:
            version = subprocess.run([loader, str(candidate), '--version'], text=True,
                                     capture_output=True, timeout=30)
            report['runtime_version'] = dict(returncode=version.returncode,
                                             stdout=version.stdout, stderr=version.stderr)
            if version.returncode != 0 or not version.stdout.startswith('deno ' + pin['version']):
                status = 1
            else:
                smoke = subprocess.run([sys.executable, str(ROOT / 'scripts/smoke.py'), '--',
                                        loader, str(candidate)], text=True, capture_output=True,
                                       timeout=600)
                (work / 'smoke.log').write_text(smoke.stdout + smoke.stderr)
                report['smoke_returncode'] = smoke.returncode
                status = status or smoke.returncode
        except subprocess.TimeoutExpired:
            report['runtime_timeout'] = True
            status = 1
    else:
        report['failure_tail'] = (work / 'build.log').read_text(errors='replace')[-14000:]
    report['passed'] = status == 0
    result_path.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return status


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Runtime integration attempt failed: ' + str(error), file=sys.stderr)
        if getattr(error, 'stderr', None):
            print(error.stderr, file=sys.stderr)
        sys.exit(1)
