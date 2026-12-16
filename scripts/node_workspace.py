#!/usr/bin/env python3
"""Run the offline ESM workspace with pinned Node releases and the same dOne image."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

from bootstrap import ROOT, sha256
from node_compat import runtime_identity
from node_differential import environment, execute
from node_release import prepare_release


def observe(command, env, workspace, output):
    output.mkdir()
    argv = list(map(str, command))
    result = execute(argv, env, workspace, 60, output)
    result['argv'] = argv
    return result


def exercise(directory, reference, candidate=None, loader=None):
    directory.mkdir()
    workspace = directory / 'workspace with spaces'
    fixture = ROOT / 'tests/node_workspace'
    shutil.copytree(fixture, workspace, ignore=shutil.ignore_patterns('node_modules'))
    inputs = {path.relative_to(workspace): sha256(path)
              for path in workspace.rglob('*') if path.is_file()}
    root = Path(reference['root'])
    node = root / ('node.exe' if os.name == 'nt' else 'bin/node')
    npm = (root if os.name == 'nt' else root / 'lib') / 'node_modules/npm/bin/npm-cli.js'
    runtime = directory / 'runtime with spaces'
    runtime.mkdir()
    image = runtime / ('done.com' if candidate else node.name)
    source = candidate or node
    shutil.copy2(source, image)
    digest = sha256(source)
    env = environment(directory, {'directory': str(runtime)}, {
        'NPM_CONFIG_CACHE': str(directory / 'cache/npm'),
        'NPM_CONFIG_USERCONFIG': str(directory / 'home/user.npmrc'),
        'NPM_CONFIG_GLOBALCONFIG': str(directory / 'home/global.npmrc'),
        'NPM_CONFIG_UPDATE_NOTIFIER': 'false',
        'DENO_NO_UPDATE_CHECK': '1',
        'NO_COLOR': '1',
    })
    install = observe([node, npm, 'ci', '--offline', '--ignore-scripts', '--no-audit', '--no-fund'],
                      env, workspace, directory / 'install')
    row = dict(install=install, executable_sha256=digest, passed=False,
               inputs={str(path): value for path, value in inputs.items()})
    if install['status'] != 'exit-zero':
        return row
    prefix = [image]
    if candidate:
        prefix = [loader, '-', image, 'node'] if loader else [image, 'node']
    run = observe([*prefix, workspace / 'workspace app.mjs'], env, workspace, directory / 'app')
    row['app'] = run
    if run['status'] != 'exit-zero':
        return row
    result = json.loads((directory / 'app/stdout.log').read_bytes())
    row['result'] = result
    row['passed'] = (result['marker'] == 'C3_WORKSPACE_PASS' and result['server_closed']
                     and all(sha256(workspace / path) == value == sha256(fixture / path)
                             for path, value in inputs.items())
                     and result['child_sha256'] == digest == sha256(image) == sha256(source))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument('--candidate', action='store_true')
    choice.add_argument('--record', type=Path)
    args = parser.parse_args()
    platform = 'win-x64' if os.name == 'nt' else 'linux-x64'
    artifact, manifest, loader = runtime_identity(args.candidate, args.record, os.name != 'nt')
    base = ROOT / 'build/node-workspace'
    base.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(dir=base))
    runs = {}
    report = dict(platform=platform, artifact_sha256=manifest['sha256'], runs=runs,
                  loader_sha256=sha256(loader) if loader else None, passed=False)
    for version in ('26.5.1', '26.15.0'):
        reference = prepare_release(version, platform)
        pair = dict(reference=reference)
        runs[version] = pair
        for label, image in [('node', None), ('done', artifact)]:
            row = exercise(output / f'{version}-{label}', reference, image, loader)
            pair[label] = row
            print(version, label, row['passed'], flush=True)
            if 'result' in row:
                print(json.dumps(row['result']), flush=True)
            else:
                failed = row.get('app', row['install'])
                print(failed['status'], failed['reason'] or '', flush=True)
                print(Path(failed['logs']['stderr']['path']).read_text(errors='replace')[:1500], flush=True)
        pair['passed'] = (pair['node']['passed'] and pair['done']['passed']
                          and all(pair['node']['result'][key] == pair['done']['result'][key]
                                  for key in ('bytes', 'sha256', 'server_writes')))
    report['passed'] = (all(pair['passed'] for pair in runs.values())
                        and sha256(artifact) == report['artifact_sha256']
                        and (not loader or sha256(loader) == report['loader_sha256']))
    report['child_latency_10s_passed'] = all(
        pair[label].get('result', {}).get('child_within_10s') is True
        for pair in runs.values() for label in ('node', 'done')
    )
    print('All children completed within 10 seconds:', report['child_latency_10s_passed'])
    path = output / 'results.json'
    path.write_text(json.dumps(report, indent=2) + '\n')
    print(path)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
