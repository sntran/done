"""Translate only Rust object references; never rewrite native archive members."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from bootstrap import ROOT, sha256
from rust_tls import inspect as inspect_tls, rewrite_member as rewrite_tls_member

SYMBOLS = (
    '__xpg_strerror_r',
    'statfs', 'statfs64', 'fstatfs', 'fstatfs64',
    'socket', 'connect', 'bind', 'listen', 'accept', 'accept4', 'getsockname', 'getpeername',
    'getsockopt', 'setsockopt', 'shutdown', 'send', 'recv', 'readv', 'writev',
    'read', 'write', 'close', 'socketpair', 'fcntl',
    'sigaction', 'sigemptyset', 'sigfillset', 'sigaddset', 'sigdelset',
    'sigismember', 'sigprocmask', 'pthread_sigmask', 'sigpending', 'sigsuspend',
    'pthread_attr_init', 'pthread_attr_destroy', 'pthread_attr_setstacksize',
    'pthread_attr_setguardsize', 'pthread_attr_getstack', 'pthread_attr_getstacksize',
    'pthread_attr_getguardsize', 'pthread_attr_setstack', 'pthread_getattr_np',
    'pthread_create',
    'syscall', 'getrandom', '__libc_current_sigrtmax', 'epoll_create1', 'epoll_ctl', 'epoll_wait',
    'eventfd', 'if_nametoindex', 'inotify_add_watch', 'inotify_init1', 'inotify_rm_watch',
    'lsetxattr', 'recvmmsg', 'setxattr', 'waitid',
    'readlink', 'readlinkat', 'utimensat',
    'execve', 'execvp', 'execvpe', 'posix_spawn', 'posix_spawnp',
)


def rewrite(path, cache, ar, objcopy, objdump=None, decoder_sha=None):
    """Copy an object/archive and adapt .rcgu.o members, keeping source immutable."""
    path = Path(path).resolve()
    objdump = Path(objdump) if objdump else Path(ar).with_name(Path(ar).name[:-2] + 'objdump')
    decoder_sha = decoder_sha or sha256(objdump)
    identity = hashlib.sha256((sha256(path) + '\n' + '\n'.join(SYMBOLS) +
                               '\n' + decoder_sha + '\n' + sha256(Path(__file__)) + '\n' +
                               sha256(ROOT / 'scripts/rust_tls.py') + '\n' +
                               sha256(ROOT / 'scripts/rust_tls_outline.py')).encode()).hexdigest()
    destination = cache / identity / path.name
    if destination.exists():
        return destination
    unchanged = destination.with_name(destination.name + '.unchanged')
    if unchanged.exists():
        return path
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = [f'--redefine-sym={name}=done_rs_{name}' for name in SYMBOLS]
    # Scan one archive at a time and stream its symbols. Most Rust dependencies
    # do not call these APIs; copying and rebuilding all their members is costly.
    relevant = set()
    if path.suffix == '.rlib':
        nm = Path(ar).with_name(Path(ar).name[:-2] + 'nm')
        with tempfile.TemporaryFile(mode='w+t') as errors:
            with subprocess.Popen([str(nm), '-A', '--undefined-only', str(path)],
                                  text=True, stdout=subprocess.PIPE, stderr=errors) as process:
                for line in process.stdout:
                    context, separator, symbol_line = line.rpartition(':')
                    if separator and symbol_line.split() and symbol_line.split()[-1] in SYMBOLS:
                        member = context.rsplit(':', 1)[-1]
                        if member.endswith('.rcgu.o'):
                            relevant.add(member)
                if process.wait():
                    errors.seek(0)
                    raise ValueError('Cannot inspect Rust archive: ' + errors.read())
        tls = inspect_tls(path, objdump)
        if not relevant and not tls:
            unchanged.write_text('No Rust libc ABI references or direct TLS operations.\n')
            return path
    else:
        tls = inspect_tls(path, objdump)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        work = Path(temporary)
        output = work / path.name
        if path.suffix == '.rlib':
            members = subprocess.check_output([str(ar), 't', str(path)], text=True).splitlines()
            rust = [name for name in members if name in relevant or name in tls]
            if len(rust) != len(set(rust)):
                raise ValueError('Duplicate Rust archive members: ' + str(path))
            shutil.copyfile(path, output)
            rewritten = []
            for name in rust:
                if Path(name).name != name:
                    raise ValueError('Unsafe Rust archive member: ' + name)
                member = work / name
                with member.open('wb') as stream:
                    subprocess.run([str(ar), 'p', str(path), name], stdout=stream, check=True)
                if name in tls:
                    rewrite_tls_member(member, tls[name])
                subprocess.run([str(objcopy), *flags, str(member)], check=True)
                rewritten.append(str(member))
            # Small batches avoid exceeding the process argument limit for std.
            for start in range(0, len(rewritten), 100):
                subprocess.run([str(ar), 'r', str(output), *rewritten[start:start + 100]],
                               check=True, capture_output=True)
            subprocess.run([str(ar), 's', str(output)], check=True)
        elif path.name.endswith('.rcgu.o'):
            shutil.copyfile(path, output)
            if path.name in tls:
                rewrite_tls_member(output, tls[path.name])
            subprocess.run([str(objcopy), *flags, str(output)], check=True)
        else:
            return path
        output.replace(destination)
    return destination


def prepare(arguments, toolchain, work, environment, objdump=None):
    """Build the bridge and substitute checked copies of Rust linker inputs."""
    work.mkdir(parents=True, exist_ok=True)
    sources = [ROOT / 'c_src/rust_abi.c', ROOT / 'c_src/linux_runtime.c', ROOT / 'c_src/rust_socket.c',
               ROOT / 'c_src/portable_poll.c', ROOT / 'c_src/ape_exec.c']
    bridges = []
    for source in sources:
        bridge = work / (source.stem + '.o')
        subprocess.run(['sh', str(toolchain / 'bin/x86_64-unknown-cosmo-cc'),
                        '-O2', '-Wall', '-Wextra', '-Werror', '-D_COSMO_SOURCE',
                        '-c', str(source), '-o', str(bridge)], check=True, env=environment)
        bridges.append(str(bridge))
    ar = toolchain / 'bin/x86_64-unknown-cosmo-ar'
    objcopy = toolchain / 'bin/x86_64-unknown-cosmo-objcopy'
    objdump = Path(objdump) if objdump else ar.with_name(ar.name[:-2] + 'objdump')
    decoder_sha = sha256(objdump)
    output, records = [], []
    for argument in arguments:
        path = Path(argument)
        if path.is_file() and (path.suffix == '.rlib' or path.name.endswith('.rcgu.o')):
            replacement = rewrite(path, work / 'objects', ar, objcopy, objdump, decoder_sha)
            output.append(str(replacement))
            records.append(dict(source=str(path), source_sha256=sha256(path),
                                translated=str(replacement), translated_sha256=sha256(replacement)))
        else:
            output.append(argument)
    report = dict(sources={str(p.relative_to(ROOT)): sha256(p)
                          for p in [*sources, ROOT / 'c_src/portable_poll.h']},
                  symbols=list(SYMBOLS), inputs=records,
                  tls_decoder=dict(path=str(objdump), sha256=decoder_sha),
                  tls='decoded Rust direct TLS operations use outlined indirect accesses; '
                      'canonical thread-pointer loads use Cosmopolitan TLS morphing')
    (work / 'bridge.json').write_text(json.dumps(report, indent=2) + '\n')
    return [*output, *bridges]
