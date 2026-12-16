#!/usr/bin/env python3
"""Compare real native addons and debugger semantics on Linux x64."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile

from bootstrap import ROOT, sha256
from node_compat import runtime_identity
from node_differential import environment, execute
from node_release import prepare_release

ADDONS = ('value', 'roundtrip', 'addon')
TOOLING = ('inspector-pause', 'inspector-breakpoint', 'cpu-profile',
           'heap-snapshot', 'coverage', 'vm-context')
TIMEOUT = 60


def run(command, work):
    work.mkdir()
    env = environment(work, {'directory': os.defpath}, {'NO_COLOR': '1', 'DENO_NO_UPDATE_CHECK': '1'})
    argv = list(map(str, command))
    result = execute(argv, env, work, TIMEOUT, work)
    result['argv'] = argv
    return result


def compile_addon(name, root, case):
    cpp = name == 'addon'
    src = ROOT / 'tests/abi/node' / (name + ('.cc' if cpp else '.c'))
    output = case / (name + '.node')
    compiler = ['g++', '-std=c++20'] if cpp else ['gcc']
    command = compiler + ['-shared', '-fPIC', '-I', root / 'include/node', src, '-o', output]
    source_digest = sha256(src)
    build = run(command, case / 'compile')
    if sha256(src) != source_digest:
        raise ValueError('Addon source changed during compilation')
    build['source_sha256'] = source_digest
    if build['status'] == 'exit-zero':
        build['addon_sha256'] = sha256(output)
    return build


def compare(name, case, node, candidate):
    case.mkdir()
    row = dict(name=name, passed=False, observations=[])
    addon = name in ADDONS
    if addon:
        row['build'] = compile_addon(name, node.parent.parent, case)
        if row['build']['status'] != 'exit-zero':
            return row
        script = ROOT / 'tests/abi/node/check.cjs'
    else:
        script = ROOT / 'tests/node_tooling' / (name + '.cjs')
    row['fixture_sha256'] = sha256(script)
    for label, prefix in [('reference-1', [node]), ('reference-2', [node]), ('candidate', candidate)]:
        directory = case / label
        directory.mkdir()
        local = directory / script.name
        shutil.copy2(script, local)
        command = [*prefix, local]
        if addon:
            binary = name + '.node'
            shutil.copy2(case / binary, directory / binary)
            command.append(name)
        if name.startswith('inspector-'):
            helper = ROOT / 'tests/node_tooling/debugger-session.cjs'
            shutil.copy2(helper, directory / helper.name)
            row['controller_sha256'] = sha256(helper)
            command = [node, local, *prefix]
        inputs = {local: row['fixture_sha256']}
        if addon:
            inputs[directory / binary] = row['build']['addon_sha256']
        if name.startswith('inspector-'):
            inputs[directory / helper.name] = row['controller_sha256']
        if any(sha256(path) != digest for path, digest in inputs.items()):
            raise ValueError('Staged backend inputs differ from their recorded hashes')
        work = directory / 'run'
        obs = run(command, work)
        obs.update(label=label, passed=False)
        unchanged = all(sha256(path) == digest for path, digest in inputs.items())
        obs['unchanged'] = unchanged
        if addon:
            stderr = (work / 'stderr.log').read_text(errors='replace')
            obs['loader_unavailable'] = "dlopen() isn't supported" in stderr
        if obs['status'] == 'exit-zero' and unchanged:
            stdout = (work / 'stdout.log').read_text().strip()
            if addon:
                obs['passed'] = stdout == 'ADDON_PASS ' + name
            else:
                try:
                    proof = json.loads(stdout)
                except ValueError:
                    proof = None
                obs['passed'] = isinstance(proof, dict) and bool(proof)
                obs['proof'] = proof
        row['observations'].append(obs)
    row['passed'] = all(obs['passed'] for obs in row['observations'])
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', type=Path, required=True)
    parser.add_argument('--case', action='append', choices=ADDONS + TOOLING)
    args = parser.parse_args()
    if (platform.system(), platform.machine()) != ('Linux', 'x86_64'):
        parser.error('Linux x64 only: native builds use the Linux addon toolchain')
    image, manifest, loader = runtime_identity(record=args.record)
    base = ROOT / 'build/node-backend'
    base.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(dir=base))
    report = dict(artifact_sha256=manifest['sha256'], loader_sha256=sha256(loader),
                  runner_sha256=sha256(Path(__file__)), releases={}, passed=False)
    path = output / 'results.json'
    print(path, flush=True)
    report.update(platform='linux-x64', timeout_seconds=TIMEOUT, complete=False)
    for version in ('26.5.1', '26.15.0'):
        reference = prepare_release(version, 'linux-x64')
        node = Path(reference['root']) / 'bin/node'
        reference.update(executable_sha256=sha256(node), cases=[])
        report['releases'][version] = reference
        directory = output / version
        directory.mkdir()
        for name in dict.fromkeys(args.case or ADDONS + TOOLING):
            row = compare(name, directory / name, node, [loader, '-', image, 'node'])
            reference['cases'].append(row)
            print(version, name, [obs['status'] for obs in row['observations']], flush=True)
            path.write_text(json.dumps(report, indent=2) + '\n')
        if sha256(node) != reference['executable_sha256']:
            raise ValueError('Reference changed during qualification')
    if sha256(image) != manifest['sha256'] or sha256(loader) != report['loader_sha256']:
        raise ValueError('Candidate changed during qualification')
    report['passed'] = all(row['passed'] for ref in report['releases'].values() for row in ref['cases'])
    report['complete'] = True
    path.write_text(json.dumps(report, indent=2) + '\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
