#!/usr/bin/env python3
"""Observe one unchanged, pinned Node test on Linux or native Windows x64 (two Node runs, one dOne run)."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import signal
import subprocess
import tempfile
import time

from bootstrap import ROOT, sha256
import node_compat
import node_results
import node_windows
from node_inventory import official_source
from node_release import load_releases, prepare_release, release_pin

BUILD = ROOT / 'build/node-parity'
PLATFORM = 'win-x64' if os.name == 'nt' else 'linux-x64'
RUNNER_SHA256 = sha256(Path(__file__))
BACKEND_SHA256 = sha256(Path(node_windows.__file__))
LABELS = ('reference-1', 'reference-2', 'candidate')
# Both pinned releases have this same, option-free ParallelTestConfiguration.
PARALLEL_CONFIG_SHA256 = '9b96860e5710c0dfa1d8f2603a364d4687af9b7a592025a38f7d7d34e0082660'
# Initial subset passed literally to the Node-mode CLI, not translated by the runner.
CANDIDATE_FLAGS = {'--no-warnings', '--pending-deprecation'}
DIRECTIVES = re.compile(r'//\s+(Flags|Env|RLIMIT_AS):([^\n]*)')
# Catch the direct literal used by the pinned suite. This is not process-tree
# containment: it cannot see computed options or detachment in dependencies.
DETACHED_OPTION = re.compile(r"""(?:\bdetached|'detached'|"detached")\s*:\s*true\b""")
SCOPED_ENV = {'PATH', 'HOME', 'TMPDIR', 'TMP', 'TEMP', 'DENO_DIR', 'NODE_TEST_DIR',
              'XDG_CACHE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME',
              'TEST_SERIAL_ID', 'TEST_THREAD_ID', 'TEST_PARALLEL', 'GITHUB_STEP_SUMMARY',
              'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOMEDRIVE', 'HOMEPATH'}


def source_metadata(source):
    """Read the whitespace-delimited directives used by Node's SimpleTestCase."""
    flags, variables, unsupported = [], {}, []
    seen = set()
    for key, value in DIRECTIVES.findall(source):
        if key in seen:
            unsupported.append(f'repeated {key} directive: {value.strip()}')
            continue
        seen.add(key)
        if key == 'Flags':
            flags.extend(value.split())
        elif key == 'RLIMIT_AS':
            unsupported.append('unsupported RLIMIT_AS directive: ' + value.strip())
        else:
            for assignment in value.split():
                name, _, val = assignment.partition('=')
                if assignment.count('=') != 1 or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name):
                    unsupported.append('unsupported Env assignment: ' + assignment)
                    continue
                variables[name] = val
                protected = SCOPED_ENV | ({'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT'} if os.name == 'nt' else set())
                if (name.upper() if os.name == 'nt' else name) in protected:
                    unsupported.append('Env conflicts with isolated runner: ' + name)
    return flags, variables, unsupported


def status_rules(path, case):
    """Conservatively retain matching rules without pretending to evaluate conditions."""
    if not path.is_file():
        return []
    matches = []
    parts = PurePosixPath(case).with_suffix('').parts
    prefix, condition = (), '[true]'
    for raw in path.read_text().splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        if line.startswith('['):
            condition = line
        elif line.startswith('prefix '):
            prefix = tuple(line.split()[1].split('/'))
        elif ':' in line:
            pattern = prefix + tuple(line.split(':', 1)[0].strip().split('/'))
            if len(pattern) <= len(parts) and all(
                re.fullmatch(component.replace('*', '.*'), part)
                for component, part in zip(pattern, parts)
            ):
                matches.append(dict(file=path.name, condition=condition, rule=line))
        elif not line.startswith('def '):
            raise ValueError(f'Unrecognized Node status syntax in {path}: {line}')
    return matches


def case_details(source, inventory, case):
    relative = PurePosixPath(case)
    if (relative.is_absolute() or '..' in relative.parts or len(relative.parts) < 2
            or relative.as_posix() != case or '\\' in case):
        raise ValueError('Use an exact inventory path relative to test/: ' + case)
    rows = [row['official'] for row in inventory['files'] if row['path'] == case]
    if len(rows) != 1 or rows[0] is None:
        raise ValueError('Case is not in the pinned official inventory: ' + case)
    entry = rows[0]
    path = source / 'test' / case
    if not path.is_file() or sha256(path) != entry['sha256']:
        raise ValueError('Inventory SHA-256 does not match verified source: ' + case)
    suite_name = relative.parts[0]
    suite = next((suite for suite in inventory['suites']['official']
                  if suite['name'] == suite_name), {})
    result = dict(path=case, source_sha256=entry['sha256'], inventory_class=entry['class'],
                  suite=suite, flags=[], env={}, unsupported_metadata=[], status_rules=[], reason=None)
    if entry['class'] != 'javascript-test' or entry['test_entry'] is not True:
        result['reason'] = 'Not an ordinary JavaScript test entry: ' + entry['class']
        return result
    if (suite_name != 'parallel' or len(relative.parts) != 2
            or suite.get('kind') != 'javascript'
            or suite.get('drivers') != ['ParallelTestConfiguration']):
        result['reason'] = 'Unsupported suite driver for ' + suite_name
        return result
    config = source / 'test/parallel/testcfg.py'
    if not config.is_file() or sha256(config) != PARALLEL_CONFIG_SHA256:
        result['reason'] = 'Unsupported parallel driver configuration'
        return result
    body = path.read_text(encoding='utf-8')
    flags, variables, unsupported = source_metadata(body)
    rules = (status_rules(source / 'test/root.status', case)
             + status_rules(source / 'test/parallel/parallel.status', case))
    result.update(flags=flags, env=variables, unsupported_metadata=unsupported, status_rules=rules)
    if DETACHED_OPTION.search(body):
        result['reason'] = 'Explicitly detached children are outside process-group cleanup'
    # The pinned driver runs SLOW cases by default, whether or not their
    # condition matches. Keep the rule in evidence without blocking launch.
    elif any(rule['rule'].split(':', 1)[1].strip() != 'SLOW' for rule in rules):
        result['reason'] = 'Matching upstream status rule requires suite-driver evaluation'
    elif unsupported:
        result['reason'] = 'Unsupported upstream test metadata'
    return result


def environment(work, dispatch, variables):
    home, temp, cache = [work / name for name in ('home', 'tmp', 'cache')]
    for path in (home, temp, cache):
        path.mkdir()
    system = {key: os.environ[key] for key in ('SystemRoot', 'WINDIR', 'COMSPEC', 'PATHEXT')
              if os.name == 'nt' and key in os.environ}
    if os.name == 'nt':
        roaming, local = home / 'AppData/Roaming', cache / 'Local'
        roaming.mkdir(parents=True)
        local.mkdir(parents=True)
        system.update(USERPROFILE=str(home), APPDATA=str(roaming), LOCALAPPDATA=str(local),
                      HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
    search = str(Path(system['SystemRoot']) / 'System32') if system.get('SystemRoot') else os.defpath
    return dict(**system, PATH=dispatch['directory'] + os.pathsep + search,
                HOME=str(home), TMPDIR=str(temp), TMP=str(temp), TEMP=str(temp),
                DENO_DIR=str(cache / 'deno'), XDG_CACHE_HOME=str(cache / 'xdg'),
                XDG_CONFIG_HOME=str(home / '.config'), XDG_DATA_HOME=str(home / '.local/share'),
                XDG_STATE_HOME=str(home / '.local/state'), NODE_TEST_DIR=str(temp),
                TEST_SERIAL_ID='0', TEST_THREAD_ID='0', TEST_PARALLEL='1',
                GITHUB_STEP_SUMMARY='', **variables)


def not_run(label, timeout, reason, unsupported_flags=()):
    return dict(label=label, status='not-run', reason=reason,
                unsupported_flags=list(unsupported_flags), timeout_seconds=timeout,
                returncode=None, exit_code=None, signal=None, logs={})


def kill_process_group(child):
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def execute(argv, env, cwd, timeout, output):
    if os.name == 'nt':
        return node_windows.execute(argv, env, cwd, timeout, output)
    started = time.monotonic()
    code, reason = None, None
    out, err = [output / (stream + '.log') for stream in ('stdout', 'stderr')]
    with out.open('wb') as stdout, err.open('wb') as stderr:
        try:
            child = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                     stdout=stdout, stderr=stderr, start_new_session=True)
        except OSError as error:
            status, reason = 'blocked-launch', str(error)
        else:
            try:
                code = child.wait(timeout=timeout)
                status = 'crash' if code < 0 else 'fail' if code else 'exit-zero'
            except subprocess.TimeoutExpired:
                kill_process_group(child)
                code = child.wait()
                status, reason = 'timeout', 'Process exceeded the observation budget'
            finally:
                # A test can exit before its descendants; stop any remaining group members.
                kill_process_group(child)
                child.wait()
    logs = {path.stem: dict(path=str(path), bytes=path.stat().st_size, sha256=sha256(path))
            for path in (out, err)}
    return dict(status=status, reason=reason, returncode=code,
                exit_code=code if code is not None and code >= 0 else None,
                signal=-code if code is not None and code < 0 else None,
                seconds=round(time.monotonic() - started, 3), logs=logs)


def observe(label, command, flags, variables, source, relative, digest, run, timeout):
    output = run / label
    output.mkdir()
    private = node_windows.private_directory if os.name == 'nt' else tempfile.TemporaryDirectory
    with private(prefix='dOne parity isolated ', **({} if os.name == 'nt' else {'dir': output})) as temporary:
        work = Path(temporary)
        cwd = work / 'source'
        if os.name == 'nt':
            shutil.copytree(node_windows.extended_path(source), node_windows.extended_path(cwd), symlinks=True)
        else:
            shutil.copytree(source, cwd, symlinks=True)
        case = cwd / relative
        before = sha256(case)
        if before != digest:
            raise ValueError('Isolated test copy has unexpected SHA-256: ' + str(case))
        dispatch_helper = node_windows.child_node_path if os.name == 'nt' else node_compat.child_node_path
        dispatch = dispatch_helper(work / 'bin', command)
        # Only runner literals and verified upstream directives enter the environment.
        env = environment(work, dispatch, variables)
        argv = [*map(str, command), *flags, './' + relative]
        result = execute(argv, env, cwd, timeout, output)
        after = sha256(case) if case.is_file() else None
    return dict(label=label, argv=argv, cwd=str(cwd), env_overrides=env,
                child_dispatch=dispatch, timeout_seconds=timeout,
                file_sha256_before=before, file_sha256_after=after, file_unchanged=before == after,
                **result)


def runner_revision():
    """Read checkout identity without requiring a host Git on native Windows."""
    git = ROOT / '.git'
    head = (git / 'HEAD').read_text().strip()
    if head.startswith('ref: '):
        ref = head[5:]
        direct = git / ref
        if direct.is_file():
            head = direct.read_text().strip()
        else:
            entries = (git / 'packed-refs').read_text().splitlines()
            head = next(line.split()[0] for line in entries if line.endswith(' ' + ref))
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', head):
        raise ValueError('Invalid checkout revision')
    return head


def stage_release_cache(release, kind, build, release_base):
    """Seed private native preparation only from the explicitly selected cache."""
    pin = release_pin(release, kind)
    cached = Path(build) / 'releases/downloads' / pin['archive']
    if not cached.is_file():
        return None
    if sha256(cached) != pin['sha256']:
        raise ValueError('Cached input has the wrong SHA-256: ' + str(cached))
    destination = Path(release_base) / 'downloads' / pin['archive']
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cached, destination)
    return destination


def windows_dispatch_checks(node, image, work, run, timeout):
    """Measure both direct CreateProcess child modes; never substitute host Node."""
    tree = work / 'child fixtures with spaces'
    tree.mkdir()
    child = ('const {createHash}=require("node:crypto");'
             'const {readFileSync}=require("node:fs");'
             'console.log(createHash("sha256").update(readFileSync(process.execPath)).digest("hex"));')
    (tree / 'child identity.cjs').write_text(child)
    checks = []
    for mode, target in [('bare-node', '"node"'), ('exec-path', 'process.execPath')]:
        path = tree / (mode + '.cjs')
        # Keep the executable-identity probe independent of inline -e quoting.
        # The script path still exercises spaces and real CreateProcess argv.
        path.write_text('const {spawnSync}=require("node:child_process");'
                        'const {join}=require("node:path");'
                        f'const child=spawnSync({target},[join(__dirname,"child identity.cjs")],'
                        f'{{encoding:"utf8",timeout:{max(1, int(timeout * 800))}}});'
                        'if(child.error) throw child.error;'
                        'if(child.status!==0) throw Error(child.stderr||String(child.signal));'
                        'process.stdout.write(child.stdout);')
        for label in LABELS:
            candidate = label == 'candidate'
            command = [image, 'node'] if candidate else [node]
            row = observe('dispatch-' + label + '-' + mode, command, [], {}, tree,
                          path.name, sha256(path), run, timeout)
            expected = sha256(image if candidate else node)
            body = Path(row['logs']['stdout']['path']).read_text().strip()
            row.update(runtime_label=label, mode=mode, expected_executable_sha256=expected,
                       child_hash_verified=row['status'] == 'exit-zero' and body == expected)
            checks.append(row)
    return checks


def probe_candidate_expose_internals(command, work, run, timeout):
    """Do not replay old artifacts that accepted and discarded this option."""
    source = ROOT / 'tests/node_expose_internals.cjs'
    source_digest = sha256(source)
    results = {}
    for mode, flags in [('hidden', []), ('exposed', ['--expose-internals'])]:
        probe_work = work / ('expose-internals-' + mode)
        probe_work.mkdir()
        output = run / ('probe-expose-internals-' + mode)
        output.mkdir()
        fixture = Path(shutil.copy2(source, probe_work / source.name))
        if sha256(fixture) != source_digest:
            raise ValueError('Flag probe changed while preparing run')
        dispatch_helper = node_windows.child_node_path if os.name == 'nt' else node_compat.child_node_path
        dispatch = dispatch_helper(probe_work / 'bin', command)
        env = environment(probe_work, dispatch, {})
        argv = [*map(str, command), *flags, './' + fixture.name, mode]
        result = execute(argv, env, probe_work, timeout, output)
        body = Path(result['logs']['stdout']['path']).read_bytes().strip()
        unchanged = fixture.is_file() and sha256(fixture) == source_digest
        results[mode] = dict(
            argv=argv,
            file_unchanged=unchanged,
            supported=(unchanged and result['status'] == 'exit-zero'
                       and body == ('node-expose-internals:' + mode).encode()),
            **result,
        )
    return dict(
        supported=all(result['supported'] for result in results.values()),
        fixture_sha256=source_digest,
        observations=results,
    )


def run_case(release, record, case, timeout, build_dir=None):
    build = Path(build_dir) if build_dir is not None else BUILD
    if (platform.system(), platform.machine().lower()) not in {('Linux', 'x86_64'), ('Windows', 'amd64'), ('Windows', 'x86_64')}:
        raise ValueError('This runner only supports Linux or native Windows x64')
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Timeout must be a finite positive number of seconds')
    if os.name == 'nt' and timeout > 0xfffffffe / 1000:
        raise ValueError('Windows timeout must fit a finite DWORD millisecond budget')

    # Validate and snapshot the saved bytes before invoking either reference.
    artifact, manifest, loader = node_compat.runtime_identity(record=record, require_loader=os.name != 'nt')
    source_pin = release_pin(release, 'source')
    inventory_path = build / release / 'inventory.json'
    inventory_bytes = inventory_path.read_bytes()
    inventory = json.loads(inventory_bytes)
    if (inventory['release'] != release or inventory['schema_version'] != 1
            or inventory['inputs']['official']['archive_sha256'] != source_pin['sha256']):
        raise ValueError('Inventory does not match the pinned official source release')
    destination = build / release / PLATFORM / manifest['sha256']
    destination.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='run-', dir=destination))

    with ExitStack() as cleanup:
        private = node_windows.private_directory if os.name == 'nt' else tempfile.TemporaryDirectory
        work = Path(cleanup.enter_context(private(prefix='dOne parity inputs ', **({} if os.name == 'nt' else {'dir': run}))))
        image = Path(shutil.copy2(artifact, work / artifact.name))
        ape = Path(shutil.copy2(loader, work / loader.name)) if loader else None
        image_digest, loader_digest = sha256(image), sha256(ape) if ape else None
        if image_digest != manifest['sha256'] or (loader and loader_digest != sha256(loader)):
            raise ValueError('Candidate or loader changed while preparing the run')
        revision = runner_revision()

        if os.name == 'nt':
            # Keep extraction and executable working trees native, not UNC/WSL.
            release_base = node_windows.extended_path(work / 'releases')
            for kind in ('source', PLATFORM):
                stage_release_cache(release, kind, build, release_base)
            source = prepare_release(release, 'source', release_base)
            binary = prepare_release(release, PLATFORM, release_base)
        else:
            source = cleanup.enter_context(official_source(release))
            binary = prepare_release(release, PLATFORM)
        binary_root = Path(binary['root'])
        cleanup.callback(shutil.rmtree, binary_root.parent)
        node = binary_root / ('node.exe' if os.name == 'nt' else 'bin/node')
        node_digest = sha256(node)

        tree = Path(source['root'])
        details = case_details(tree, inventory, case)
        report = dict(schema_version=1, release=release, platform=PLATFORM, run_id=run.name,
                      runner_revision=revision, runner_sha256=RUNNER_SHA256,
                      backend_sha256=BACKEND_SHA256 if os.name == 'nt' else None,
                      source=dict(archive=source['archive'], archive_sha256=source['archive_sha256'],
                                  inventory_sha256=hashlib.sha256(inventory_bytes).hexdigest()),
                      reference=dict(archive=binary['archive'], archive_sha256=binary['archive_sha256'],
                                     executable=str(node), executable_sha256=node_digest),
                      candidate=dict(record=str(Path(record).resolve()), artifact=str(artifact),
                                     executable=str(image), executable_sha256=image_digest,
                                     loader=str(ape) if ape else None, saved_loader=str(loader) if loader else None, loader_sha256=loader_digest,
                                     engine=manifest['engine'], engine_distribution=manifest['engine_distribution']),
                      case=details, timeout_seconds=timeout,
                      workspace_retained=False,
                      status_scope='Preliminary process status; exit-zero is not a parity result.',
                      observations=[])
        checks = windows_dispatch_checks(node, image, work, run, timeout) if os.name == 'nt' else []
        report['dispatch_checks'] = checks
        candidate_command = [image, 'node'] if os.name == 'nt' else [ape, '-', image, 'node']
        supported_flags = CANDIDATE_FLAGS
        if '--expose-internals' in details['flags'] and not details['reason']:
            probe = probe_candidate_expose_internals(candidate_command, work, run, timeout)
            report['candidate_flag_probes'] = {'--expose-internals': probe}
            if probe['supported']:
                supported_flags = CANDIDATE_FLAGS | {'--expose-internals'}
        unsupported = [flag for flag in details['flags'] if flag not in supported_flags]
        options = next((value for name, value in details['env'].items()
                        if (name.upper() if os.name == 'nt' else name) == 'NODE_OPTIONS'), None)
        if options:
            unsupported.append('Env: NODE_OPTIONS=' + options)
        for label in LABELS:
            candidate = label == 'candidate'
            if details['reason']:
                row = not_run(label, timeout, details['reason'])
            elif candidate and unsupported:
                row = not_run(label, timeout, 'Unsupported candidate flags', unsupported)
            else:
                command = candidate_command if candidate else [node]
                row = observe(label, command, details['flags'], details['env'], tree,
                              'test/' + case, details['source_sha256'], run, timeout)
            if os.name == 'nt' and row.get('child_dispatch'):
                supported = all(check['child_hash_verified'] for check in checks if check['runtime_label'] == label)
                row['child_dispatch']['supported'] = supported
                row['child_dispatch']['reason'] = None if supported else 'Native child executable hash/Node-mode dispatch not verified; no host Node fallback'
            report['observations'].append(row)

    output = run / 'result.json'
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    # Keep A3 evidence byte-for-byte; A4 produces a separate replayable envelope.
    classified = node_results.reclassify(output)
    (run / 'classified.json').write_text(json.dumps(classified, indent=2, sort_keys=True) + '\n')
    return output, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', required=True, choices=tuple(load_releases()))
    parser.add_argument('--candidate-record', required=True, type=Path)
    parser.add_argument('--case', required=True, help='exact inventory path relative to test/')
    parser.add_argument('--build-dir', type=Path, help='native build/node-parity directory; inventory must be present')
    parser.add_argument('--timeout', type=float, default=30, help='per-process timeout in seconds')
    args = parser.parse_args(argv)
    try:
        output, report = run_case(args.release, args.candidate_record, args.case, args.timeout, args.build_dir)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(dict(output=str(output), observations={
        row['label']: row['status'] for row in report['observations']
    })))
    # This command collects observations, including evidence of failures. A later
    # result gate, not the collector exit code, decides comparability.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
