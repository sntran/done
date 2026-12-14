#!/usr/bin/env python3
"""Compare unmodified, pinned upstream Node tests with Node and official dOne."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

from bootstrap import ROOT, download, sha256

# Mirrors the non-runnable support directories in pinned Deno's mod.rs.
SUPPORT_DIRS = set('addons async-hooks benchmark cctest common doctool embedding fixtures '
                   'fuzzers js-native-api known_issues node-api overlapped-checker report '
                   'testpy tick-processor tools v8-updates wpt'.split())
STRESS_DIRS = {'pummel', 'abort', 'internet'}
EXTENSIONS = {'.js', '.mjs', '.cjs', '.ts'}
NODE_OPTIONS = {'--no-warnings', '--pending-deprecation', '--expose-internals',
                '--tls-min-v1.0', '--tls-min-v1.1', '--tls-min-v1.2', '--tls-min-v1.3',
                '--tls-max-v1.2', '--tls-max-v1.3', '--use-bundled-ca', '--no-use-bundled-ca',
                '--use-openssl-ca', '--no-use-openssl-ca', '--use-system-ca', '--no-use-system-ca'}


def parse_jsonc(source):
    """Strip JSONC comments/trailing commas without touching strings."""
    tokens = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/')
    source = tokens.sub(lambda m: m[0] if m[0].startswith('"') else ' ', source)
    # Preserve quoted commas and brackets.
    trailing = re.compile(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])')
    return json.loads(trailing.sub(lambda m: '' if m[0] == ',' else m[0], source))


def metadata(source):
    flags = [flag for match in re.finditer(r'^// Flags: (.+)$', source, re.M)
             for flag in shlex.split(match[1])]
    variables = {}
    for match in re.finditer(r'^// Env: (.+)$', source, re.M):
        for assignment in shlex.split(match[1]):
            key, separator, value = assignment.partition('=')
            if not separator:
                raise ValueError('Invalid upstream Env directive: ' + assignment)
            variables[key] = value
    return dict(flags=flags, env=variables,
                uses_node_test=bool(re.search(r'''["']node:test["']''', source)))


def deno_flags(flags):
    """Map only flags understood by the upstream Deno integration.

    V8-specific flags are deliberately unsupported for official QuickJS: silently
    dropping them would turn an engine-specific test into a misleading pass.
    """
    options, args, unsupported = [], [], []
    for flag in flags:
        normalized = flag.replace('_', '-') if flag.startswith('--') else flag
        if normalized in NODE_OPTIONS or normalized.startswith(('--dns-result-order=', '--title=')):
            options.append(normalized)
        else:
            unsupported.append(flag)
    return options, args, unsupported


def discover(suite):
    rows = []
    for path in sorted((suite / 'test').rglob('test-*')):
        relative = path.relative_to(suite / 'test')
        if not path.is_file() or path.suffix not in EXTENSIONS or any(p.startswith('.') for p in relative.parts):
            continue
        support = relative.parts[0] in SUPPORT_DIRS
        rows.append(dict(test=relative.as_posix(), sha256=sha256(path),
                         support_directory=support, **metadata(path.read_text(errors='replace'))))
    return rows


def select_tests(inventory, config, filters=(), all_tests=False, limit=None, extended=False):
    available = {row['test']: row for row in inventory if not row['support_directory']}
    configured = dict(config['tests'])
    if extended:
        configured.update(config.get('extended_tests', {}))
    missing = sorted(set(configured) - available.keys())
    if missing:
        raise ValueError('Baseline references missing upstream tests: ' + ', '.join(missing))
    names = sorted(available) if all_tests or filters else list(configured)
    if filters:
        names = [name for name in names if any(f in name for f in filters)]
    if limit is not None:
        names = names[:limit]
    if not names:
        raise ValueError('No upstream tests selected')
    return [available[name] for name in names]


def extract(pin, parent):
    """Always derive a fresh source tree from the verified archive."""
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' / pin['archive'])
    with tarfile.open(archive) as source:
        source.extractall(parent, filter='data')
    return parent / pin['root']


def platform_config(config):
    return config.get('linuxX86_64', config.get('linux'))


def skip_reason(test, upstream, allow_stress=False, run_ignored=False):
    if test['test'].split('/')[0] in STRESS_DIRS and not allow_stress:
        return 'stress/abort/internet category requires --allow-stress'
    if upstream.get('ignore') and not run_ignored:
        return 'upstream Deno ignore: ' + upstream.get('reason', 'unspecified')
    if platform_config(upstream) is False and not run_ignored:
        return 'upstream Deno Linux disable: ' + upstream.get('reason', 'unspecified')
    return None


def status(returncode, stdout, stderr, timed_out=False):
    if timed_out:
        return 'timeout'
    if returncode != 0:
        return 'fail'
    # common.skip exits zero; TAP partial skips must not count as complete passes.
    if re.search(r'#\s*(?:Skipped:|SKIP\b|skip\b)', stdout + '\n' + stderr):
        return 'skip'
    return 'pass'


def execute(command, environment, cwd, timeout, logs, label):
    start = time.monotonic()
    out_path, err_path = logs / (label + '.stdout'), logs / (label + '.stderr')
    timed_out = False
    with out_path.open('wb') as stdout, err_path.open('wb') as stderr:
        child = subprocess.Popen(command, cwd=cwd, env=environment, stdout=stdout, stderr=stderr,
                                 start_new_session=True)
        try:
            code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            code = child.wait()
    result = dict(command=command, env=environment, cwd=str(cwd), timeout_seconds=timeout,
                  returncode=code, timed_out=timed_out, seconds=round(time.monotonic() - start, 3))
    text = []
    for name, path in [('stdout', out_path), ('stderr', err_path)]:
        data = path.read_bytes()
        # Full output remains available in logs, with its digest in the evidence.
        result[name] = data[:131072].decode(errors='replace')
        result[name + '_log'] = str(path)
        result[name + '_bytes'] = len(data)
        result[name + '_sha256'] = sha256(path)
        text.append(data.decode(errors='replace'))
    result['status'] = status(code, *text, timed_out=timed_out)
    return result


def child_node_path(directory, command):
    """Pin bare `node`/shell/shebang children to the measured runtime.

    The APE loader's `- program argv0 ...` form preserves Node arg0 dispatch
    without requiring a system binfmt handler or selecting WSL's MZ handler.
    """
    directory.mkdir(parents=True, exist_ok=True)
    source = '#!/bin/sh\nexec ' + shlex.join([str(arg) for arg in command]) + ' "$@"\n'
    for name in ('node', 'nodejs'):
        path = directory / name
        path.write_text(source)
        path.chmod(0o755)
    return dict(directory=str(directory), command=[str(arg) for arg in command],
                wrapper_sha256=sha256(directory / 'node'))


def runtime_identity(candidate=False, record=None, require_loader=True):
    if candidate or record is not None:
        work = Path(record).resolve() if record is not None else ROOT / 'build/ape-quickjs'
        result = json.loads((work / 'result.json').read_text())
        inputs = json.loads((work / 'inputs.json').read_text())
        if (not result.get('passed') or result.get('build_returncode') != 0
                or result.get('smoke_returncode') != 0 or not result.get('entropy_probe', {}).get('tested')
                or not result.get('entropy_probe', {}).get('passed')
                or result.get('engine_distribution') != 'official'
                or inputs.get('quickjs', {}).get('distribution') != 'official'):
            raise ValueError('Candidate requires a successful official-engine build, crypto probes and runtime checks')
        artifact = work / 'done.com' if record is not None else Path(result['candidate'])
        manifest = dict(engine='quickjs', engine_distribution='official', sha256=result['candidate_sha256'],
                        quickjs=inputs['quickjs'], cosmocc=inputs['toolchain'],
                        cli_profile=inputs.get('cli_profile', 'full'))
    else:
        artifact = ROOT / 'dist/done.com'
        manifest = json.loads((ROOT / 'dist/manifest.json').read_text())
    if manifest.get('engine_distribution') != 'official' or manifest.get('engine') != 'quickjs':
        raise ValueError('Node comparison requires an official Bellard QuickJS runtime')
    if sha256(artifact) != manifest['sha256']:
        raise ValueError('Runtime differs from its recorded manifest')
    with artifact.open('rb') as program:
        magic = program.read(6)
    if magic != b'MZqFpD':
        raise ValueError('Runtime is not a Cosmopolitan APE artifact')
    if not require_loader:
        return artifact, manifest, None
    pin = (manifest['cosmocc'] if record is not None else
           json.loads((ROOT / 'upstream.json').read_text())['cosmocc'])
    loader = ROOT / 'build/toolchains' / ('cosmocc-' + pin['version']) / 'bin/ape-x86_64.elf'
    if not loader.is_file():
        raise ValueError('Missing explicit Linux APE loader: ' + str(loader))
    return artifact, manifest, loader


def check_baseline(rows, gaps):
    """Keep measured gaps visible while rejecting new failures and skips."""
    for row in rows:
        expected = gaps.get(row['test'])
        text = '\n'.join(str(row['done'].get(key, '')) for key in ('stdout', 'stderr', 'reason'))
        row['known_gap'] = bool(expected and row['test_unchanged'] and
                                row['node']['status'] == 'pass' and
                                row['done']['status'] == expected['status'] and
                                expected['contains'] in text and 'Deno has panicked.' not in text and
                                (expected['status'] != 'fail' or row['done'].get('returncode') == 1))
        row['baseline_accepted'] = row['comparable_pass'] or row['known_gap']
    return bool(rows) and all(row['baseline_accepted'] for row in rows)


def ci_diagnostics(report, baseline=False):
    """Keep failing acceptance cases visible in public Actions annotations."""
    if report.get('discovery_only') or report.get('baseline_passed' if baseline else 'passed'):
        return []
    messages = []
    for row in report.get('runs', []):
        if row.get('baseline_accepted' if baseline else 'comparable_pass'):
            continue
        details = []
        for label in ('node', 'done'):
            result = row.get(label, {})
            if result.get('status') != 'pass':
                diagnostic = result.get('stderr') or result.get('reason') or result.get('stdout') or ''
                details.append(f"{label}={result.get('status', 'missing')}: {diagnostic[:1200]}")
        messages.append(row['test'] + ': ' + ('; '.join(details) or 'source hash changed'))
    if not messages:
        messages.append('Runtime, loader or reference identity check failed; inspect the saved report')
    return [message.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
            for message in messages[:10]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=ROOT / 'tests/node_compat.json')
    parser.add_argument('--filter', action='append', default=[], help='substring filter over the complete runnable inventory')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--all', action='store_true', help='select every runnable upstream test, including unlisted failures')
    parser.add_argument('--extended', action='store_true',
                        help='also measure the broader explicit selection, retaining all failures and skips')
    parser.add_argument('--discover', action='store_true', help='write complete inventory without executing runtime tests')
    parser.add_argument('--check-baseline', action='store_true',
                        help='reject regressions while reporting explicitly pinned known gaps as gaps')
    identity = parser.add_mutually_exclusive_group()
    identity.add_argument('--candidate', action='store_true', help='qualify the local candidate before replacing the export')
    identity.add_argument('--candidate-record', type=Path,
                        help='measure saved done.com, inputs.json and result.json independently of a new build')
    parser.add_argument('--allow-stress', action='store_true', help='also run abort, pummel, and internet tests')
    parser.add_argument('--run-ignored', action='store_true',
                        help='execute tests excluded by upstream Deno; retain the original exclusion in evidence')
    parser.add_argument('--timeout', type=float, help='override all per-test timeouts in seconds')
    parser.add_argument('--output', type=Path)
    options = parser.parse_args(argv)
    if options.output is None:
        stem = ('record-' if options.candidate_record is not None else
                'candidate-' if options.candidate else '') + ('extended-results' if options.extended else 'results')
        options.output = ROOT / 'build/node-compat' / (stem + '.json')
    if options.limit is not None and options.limit < 1:
        parser.error('--limit must be positive')
    if options.timeout is not None and options.timeout <= 0:
        parser.error('--timeout must be positive')
    if sys.platform != 'linux' or os.uname().machine != 'x86_64':
        raise ValueError('This runner currently verifies Linux x86_64 only')
    config = json.loads(options.config.read_text())
    upstream_pin = json.loads((ROOT / 'upstream.json').read_text())['deno']
    if upstream_pin != config['deno']:
        raise ValueError('Deno pin changed; update and re-audit the Node integration pin')
    workspace = ROOT / 'build/node-compat'
    workspace.mkdir(parents=True, exist_ok=True)
    options.output = options.output.resolve()
    options.output.parent.mkdir(parents=True, exist_ok=True)
    logs = options.output.parent / (options.output.stem + '-logs')
    logs.mkdir(exist_ok=True)
    report = dict(scope='bounded upstream Node test comparison; not full Node or Deno parity',
                  config_sha256=sha256(options.config), runner_sha256=sha256(Path(__file__)),
                  suite=config['suite'], deno=config['deno'], node_reference_pin=config['node'],
                  selection=dict(filters=options.filter, limit=options.limit, all=options.all, extended=options.extended,
                                 allow_stress=options.allow_stress, run_ignored=options.run_ignored), runs=[])
    with tempfile.TemporaryDirectory(prefix='run-', dir=workspace) as temporary:
        work = Path(temporary)
        suite = extract(config['suite'], work)
        deno_archive = download(upstream_pin['url'], upstream_pin['sha256'], ROOT / 'build/downloads' /
                                ('deno-' + upstream_pin['commit'][:8] + '.tar.gz'))
        config_member = 'deno-' + upstream_pin['commit'] + '/tests/node_compat/config.jsonc'
        with tarfile.open(deno_archive) as source:
            config_source = source.extractfile(config_member).read()
        upstream_tests = parse_jsonc(config_source.decode())['tests']
        import hashlib
        report['upstream_config_sha256'] = hashlib.sha256(config_source).hexdigest()
        inventory = discover(suite)
        report['inventory'] = inventory
        selected = select_tests(inventory, config, options.filter, options.all, options.limit, options.extended)
        report['selected_tests'] = [row['test'] for row in selected]
        report['inventory_counts'] = dict(total=len(inventory), runnable=sum(not r['support_directory'] for r in inventory),
                                         support=sum(r['support_directory'] for r in inventory), selected=len(selected))
        if options.discover:
            report.update(discovery_only=True, passed=False)
        else:
            artifact, manifest, loader = runtime_identity(options.candidate, options.candidate_record)
            # Reference tests may mutate fixtures and helpers. Start dOne from
            # an independent copy rather than inheriting those side effects.
            done_suite = work / ('done-' + suite.name)
            shutil.copytree(suite, done_suite, symlinks=True)
            runtime_suites = {'node': suite, 'done': done_suite}
            report['independent_source_trees'] = True
            node_root = extract(config['node'], work)
            node = node_root / 'bin/node'
            node_digest = sha256(node)
            version = subprocess.run([str(node), '--version'], capture_output=True, text=True, check=True, timeout=10).stdout.strip()
            if version != 'v' + config['node']['version']:
                raise ValueError('Reference Node version differs from its pin')
            report['runtime'] = dict(artifact=str(artifact), sha256=manifest['sha256'], engine='quickjs',
                                     artifact_source='candidate-record' if options.candidate_record is not None else
                                                     'candidate' if options.candidate else 'export',
                                     engine_distribution='official', quickjs=manifest.get('quickjs'),
                                     loader=str(loader), loader_sha256=sha256(loader))
            if options.candidate_record is not None:
                report['runtime']['record_directory'] = str(options.candidate_record.resolve())
            report['reference'] = dict(version=version, sha256=node_digest)
            report['child_dispatch'] = {
                'node': child_node_path(work / 'node-bin', [node]),
                'done': child_node_path(work / 'done-bin', [loader, '-', artifact, 'node']),
            }
            base_env = {k: v for k, v in os.environ.items() if k in
                        {'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TZ'}}
            base_env.update(NO_COLOR='1', DENO_NO_UPDATE_CHECK='1',
                            NODE_TEST_KNOWN_GLOBALS='0', NODE_SKIP_FLAG_CHECK='1')
            for number, test in enumerate(selected):
                name = test['test']
                path = suite / 'test' / name
                upstream = upstream_tests.get(name, {})
                node_options, extra_args, unsupported = deno_flags(test['flags'])
                environment = dict(base_env, TEST_SERIAL_ID=str(number), NODE_OPTIONS='')
                environment.update(test['env'])
                environment.update(upstream.get('env', {}))
                timeout = options.timeout or min(upstream.get('timeoutMs', 10000) / 1000, config['max_timeout_seconds'])
                original_reason = skip_reason(test, upstream, options.allow_stress)
                reason = skip_reason(test, upstream, options.allow_stress, options.run_ignored)
                row = dict(test=name, topic=config['tests'].get(name, config.get('extended_tests', {}).get(name)), sha256_before=sha256(path),
                           metadata=test, upstream_deno_config=upstream, unsupported_deno_flags=unsupported)
                row['test_sha256_before'] = {label: sha256(tree / 'test' / name)
                                              for label, tree in runtime_suites.items()}
                if original_reason and not reason:
                    row['upstream_exclusion_overridden'] = original_reason
                # Each runtime starts with its own fresh Deno cache and test tmpdir serial.
                for label in ['node', 'done']:
                    if ((reason and (label == 'done' or name.split('/')[0] in STRESS_DIRS))
                            or (label == 'done' and unsupported)):
                        row[label] = dict(status='skip', reason=reason or ('unsupported QuickJS/Deno flags: ' + ' '.join(unsupported)))
                        continue
                    env = dict(environment, TEST_SERIAL_ID=str(number * 2 + (label == 'done')))
                    env['PATH'] = report['child_dispatch'][label]['directory'] + os.pathsep + env.get('PATH', '')
                    if label == 'node':
                        command = [str(node), *test['flags'], 'test/' + name]
                    else:
                        env['DENO_DIR'] = str(work / 'cache' / str(number))
                        env['NODE_OPTIONS'] = ' '.join(node_options)
                        mode = 'test' if test['uses_node_test'] else 'run'
                        args = [mode, '-A', '--quiet', '--unsafe-proto']
                        if mode == 'test':
                            args.append('--no-check')
                        command = [str(loader), str(artifact), *args, *extra_args,
                                   *upstream.get('extraDenoArgs', []), 'test/' + name]
                    row[label] = execute(command, env, runtime_suites[label], timeout, logs, f'{number:05}-{label}')
                row['sha256_after'] = sha256(path)
                row['test_sha256_after'] = {label: sha256(tree / 'test' / name)
                                             for label, tree in runtime_suites.items()}
                row['test_unchanged'] = all(digest == test['sha256']
                                            for group in ('test_sha256_before', 'test_sha256_after')
                                            for digest in row[group].values())
                row['comparable_pass'] = row['test_unchanged'] and row['node']['status'] == row['done']['status'] == 'pass'
                report['runs'].append(row)
                print(f"{number + 1}/{len(selected)} {name}: node={row['node']['status']} done={row['done']['status']}", flush=True)
            report['runtime']['unchanged'] = sha256(artifact) == manifest['sha256'] and sha256(loader) == report['runtime']['loader_sha256']
            report['reference']['unchanged'] = sha256(node) == node_digest
            report['counts'] = {label: dict(Counter(row[label]['status'] for row in report['runs'])) for label in ('node', 'done')}
            report['comparable_passes'] = sum(row['comparable_pass'] for row in report['runs'])
            report['passed'] = bool(report['runs']) and all(row['comparable_pass'] for row in report['runs']) and report['runtime']['unchanged'] and report['reference']['unchanged']
            report['baseline_passed'] = (check_baseline(report['runs'], config.get('known_gaps', {}))
                                          and report['runtime']['unchanged'] and report['reference']['unchanged'])
    options.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({key: report[key] for key in ['inventory_counts', 'counts', 'comparable_passes', 'passed', 'baseline_passed'] if key in report}, indent=2))
    print('Evidence: ' + str(options.output))
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        for message in ci_diagnostics(report, options.check_baseline):
            print('::error title=Node compatibility::' + message)
    return 0 if options.discover or report.get('baseline_passed' if options.check_baseline else 'passed') else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        print('Node comparison failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
