#!/usr/bin/env python3
"""Observe one unchanged, pinned Node test on Linux x64 (two Node runs, one dOne run)."""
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
from node_inventory import official_source
from node_release import load_releases, prepare_release, release_pin

BUILD = ROOT / 'build/node-parity'
PLATFORM = 'linux-x64'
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
              'TEST_SERIAL_ID', 'TEST_THREAD_ID', 'TEST_PARALLEL', 'GITHUB_STEP_SUMMARY'}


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
                if name in SCOPED_ENV:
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
    elif rules:
        result['reason'] = 'Matching upstream status rule requires suite-driver evaluation'
    elif unsupported:
        result['reason'] = 'Unsupported upstream test metadata'
    return result


def environment(work, dispatch, variables):
    home, temp, cache = [work / name for name in ('home', 'tmp', 'cache')]
    for path in (home, temp, cache):
        path.mkdir()
    return dict(PATH=dispatch['directory'] + os.pathsep + os.defpath,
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
    with tempfile.TemporaryDirectory(prefix='isolated-', dir=output) as temporary:
        work = Path(temporary)
        cwd = work / 'source'
        shutil.copytree(source, cwd, symlinks=True)
        case = cwd / relative
        before = sha256(case)
        if before != digest:
            raise ValueError('Isolated test copy has unexpected SHA-256: ' + str(case))
        dispatch = node_compat.child_node_path(work / 'bin', command)
        # Only runner literals and verified upstream directives enter the environment.
        env = environment(work, dispatch, variables)
        argv = [*map(str, command), *flags, './' + relative]
        result = execute(argv, env, cwd, timeout, output)
        after = sha256(case) if case.is_file() else None
    return dict(label=label, argv=argv, cwd=str(cwd), env_overrides=env,
                child_dispatch=dispatch, timeout_seconds=timeout,
                file_sha256_before=before, file_sha256_after=after, file_unchanged=before == after,
                **result)


def run_case(release, record, case, timeout):
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise ValueError('This runner only supports Linux x64')
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Timeout must be a finite positive number of seconds')

    # Validate and snapshot the saved bytes before invoking either reference.
    artifact, manifest, loader = node_compat.runtime_identity(record=record)
    source_pin = release_pin(release, 'source')
    inventory_path = BUILD / release / 'inventory.json'
    inventory_bytes = inventory_path.read_bytes()
    inventory = json.loads(inventory_bytes)
    if (inventory['release'] != release or inventory['schema_version'] != 1
            or inventory['inputs']['official']['archive_sha256'] != source_pin['sha256']):
        raise ValueError('Inventory does not match the pinned official source release')
    destination = BUILD / release / PLATFORM / manifest['sha256']
    destination.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix='run-', dir=destination))

    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix='inputs-', dir=run)))
        image = Path(shutil.copy2(artifact, work / artifact.name))
        ape = Path(shutil.copy2(loader, work / loader.name))
        image_digest, loader_digest = sha256(image), sha256(ape)
        if image_digest != manifest['sha256'] or loader_digest != sha256(loader):
            raise ValueError('Candidate or loader changed while preparing the run')
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()

        source = cleanup.enter_context(official_source(release))
        binary = prepare_release(release, PLATFORM)
        binary_root = Path(binary['root'])
        cleanup.callback(shutil.rmtree, binary_root.parent)
        node = binary_root / 'bin/node'
        node_digest = sha256(node)

        tree = Path(source['root'])
        details = case_details(tree, inventory, case)
        report = dict(schema_version=1, release=release, platform=PLATFORM, run_id=run.name,
                      runner_revision=revision, runner_sha256=sha256(Path(__file__)),
                      source=dict(archive=source['archive'], archive_sha256=source['archive_sha256'],
                                  inventory_sha256=hashlib.sha256(inventory_bytes).hexdigest()),
                      reference=dict(archive=binary['archive'], archive_sha256=binary['archive_sha256'],
                                     executable=str(node), executable_sha256=node_digest),
                      candidate=dict(record=str(Path(record).resolve()), artifact=str(artifact),
                                     executable=str(image), executable_sha256=image_digest,
                                     loader=str(ape), saved_loader=str(loader), loader_sha256=loader_digest,
                                     engine=manifest['engine'], engine_distribution=manifest['engine_distribution']),
                      case=details, timeout_seconds=timeout,
                      workspace_retained=False,
                      status_scope='Preliminary process status; exit-zero is not a parity result.',
                      observations=[])
        unsupported = [flag for flag in details['flags'] if flag not in CANDIDATE_FLAGS]
        if details['env'].get('NODE_OPTIONS'):
            unsupported.append('Env: NODE_OPTIONS=' + details['env']['NODE_OPTIONS'])
        for label in LABELS:
            candidate = label == 'candidate'
            if details['reason']:
                row = not_run(label, timeout, details['reason'])
            elif candidate and unsupported:
                row = not_run(label, timeout, 'Unsupported candidate flags', unsupported)
            else:
                command = [ape, '-', image, 'node'] if candidate else [node]
                row = observe(label, command, details['flags'], details['env'], tree,
                              'test/' + case, details['source_sha256'], run, timeout)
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
    parser.add_argument('--timeout', type=float, default=30, help='per-process timeout in seconds')
    args = parser.parse_args(argv)
    try:
        output, report = run_case(args.release, args.candidate_record, args.case, args.timeout)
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
