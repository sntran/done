#!/usr/bin/env python3
"""Compare offline npm installation with the pinned Node reference and exact dOne image."""
import argparse
import gzip
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

from bootstrap import ROOT, sha256
from node_compat import child_node_path, execute, extract, runtime_identity


def local_package(archive):
    files = {
        'package/package.json': json.dumps({
            'name': 'done-offline-fixture', 'version': '1.0.0', 'main': 'index.cjs',
            'scripts': {'install': 'node install.cjs'},
            'bin': {'done-offline-bin': 'bin.cjs'},
        }).encode(),
        'package/bin.cjs': (ROOT / 'tests/node_npm/bin.cjs').read_bytes(),
        'package/install.cjs': (ROOT / 'tests/node_npm/install.cjs').read_bytes(),
        'package/index.cjs': b'module.exports = value => value + 2;\n',
    }
    with archive.open('wb') as target, gzip.GzipFile(filename='', fileobj=target, mode='wb', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w|') as output:
            for name, data in files.items():
                entry = tarfile.TarInfo(name)
                entry.size, entry.mtime = len(data), 0
                entry.mode = 0o755 if name == 'package/bin.cjs' else 0o644
                output.addfile(entry, io.BytesIO(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', action='store_true')
    parser.add_argument('--output', type=Path)
    options = parser.parse_args()
    output = (options.output or ROOT / 'build/node-npm' / ('candidate-results.json' if options.candidate else 'results.json')).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    logs = output.parent / (output.stem + '-logs')
    logs.mkdir(exist_ok=True)
    artifact, manifest, loader = runtime_identity(options.candidate)
    pin = json.loads((ROOT / 'tests/node_compat.json').read_text())['node']
    report = dict(artifact_sha256=manifest['sha256'],
                  artifact_source='candidate' if options.candidate else 'export', node_reference_pin=pin,
                  runner_sha256=sha256(Path(__file__)), loader_sha256=sha256(loader),
                  scope='offline install and ci with scripts disabled, explicit dependency rebuild and npm run package bin',
                  runs=[], passed=False)
    with tempfile.TemporaryDirectory(prefix='run-', dir=output.parent) as temporary:
        work = Path(temporary)
        reference = extract(pin, work)
        node = reference / 'bin/node'
        npm = reference / 'lib/node_modules/npm/bin/npm-cli.js'
        package_json = npm.parent.parent / 'package.json'
        version = json.loads(package_json.read_text())['version']
        report.update(reference_sha256=sha256(node), npm_version=version,
                      npm_metadata_sha256=sha256(package_json))
        package = work / 'fixture.tgz'
        local_package(package)
        report['fixture_archive_sha256'] = sha256(package)
        for label, prefix in [('node', [str(node)]), ('done', [str(loader), str(artifact), 'node'])]:
            app = work / label / 'offline package app'
            app.mkdir(parents=True)
            shutil.copy2(package, app / 'fixture.tgz')
            (app / 'package.json').write_text(json.dumps({
                'name': 'done-offline-app', 'version': '1.0.0', 'private': True,
                'scripts': {'check-bin': 'done-offline-bin'},
                'dependencies': {'done-offline-fixture': 'file:fixture.tgz'},
            }))
            (app / 'probe.cjs').write_text("require('node:assert/strict').equal(require('done-offline-fixture')(40),42);console.log('OFFLINE_NPM_PACKAGE_PASS');\n")
            for name in ['user.npmrc', 'global.npmrc']:
                (app / name).write_text('')
            home = app / 'home'
            home.mkdir()
            dispatch = child_node_path(app / 'node-bin', [node] if label == 'node' else [loader, '-', artifact, 'node'])
            environment = {k:v for k,v in os.environ.items() if k in {'PATH', 'TMPDIR', 'LANG', 'LC_ALL', 'TZ'}}
            environment.update(HOME=str(home), NO_COLOR='1', DENO_NO_UPDATE_CHECK='1',
                               DENO_DIR=str(app / 'deno-cache'), NPM_CONFIG_CACHE=str(app / 'npm-cache'),
                               NPM_CONFIG_USERCONFIG=str(app / 'user.npmrc'), NPM_CONFIG_GLOBALCONFIG=str(app / 'global.npmrc'),
                               NPM_CONFIG_UPDATE_NOTIFIER='false', NO_UPDATE_NOTIFIER='1')
            environment['PATH'] = dispatch['directory'] + os.pathsep + environment.get('PATH', '')
            report.setdefault('child_dispatch', {})[label] = dispatch
            commands = [
                ('version', [str(npm), '--version']),
                ('install', [str(npm), 'install', '--offline', '--ignore-scripts', '--no-audit', '--no-fund']),
                ('run-installed', [str(app / 'probe.cjs')]),
                ('ci', [str(npm), 'ci', '--offline', '--ignore-scripts', '--no-audit', '--no-fund']),
                ('run-clean-installed', [str(app / 'probe.cjs')]),
                ('approve', [str(npm), 'approve-scripts', 'done-offline-fixture', '--offline']),
                ('rebuild', [str(npm), 'rebuild', 'done-offline-fixture', '--strict-allow-scripts', '--offline', '--no-audit', '--no-fund']),
                ('bin', [str(npm), 'run', '--offline', '--silent', 'check-bin', '--', 'two words', '--flag']),
            ]
            marker = app / 'node_modules/done-offline-fixture/installed-by.txt'
            runtime_hash = report['reference_sha256'] if label == 'node' else manifest['sha256']
            for name, args in commands:
                if name == 'ci':
                    # A clean second install must reconstruct the dependency
                    # from the lockfile and checked local archive.
                    shutil.rmtree(app / 'node_modules')
                result = execute(prefix + args, environment, app, 60, logs, label + '-' + name)
                result.update(runtime=label, case=name)
                result['passed'] = result['status'] == 'pass'
                if name == 'version': result['passed'] &= result['stdout'] == version + '\n'
                if name.startswith('run-'): result['passed'] &= result['stdout'] == 'OFFLINE_NPM_PACKAGE_PASS\n'
                if name in {'install', 'ci'}:
                    result['passed'] &= not marker.exists()
                if name == 'rebuild':
                    result['passed'] &= marker.is_file() and marker.read_text() == runtime_hash + '\n'
                if name == 'bin':
                    result['passed'] &= result['stdout'] == 'OFFLINE_NPM_BIN_PASS ' + runtime_hash + '\n'
                report['runs'].append(result)
                print(label, name, 'pass' if result['passed'] else 'fail', flush=True)
                if not result['passed']: break
            report.setdefault('fixture_unchanged', {})[label] = (
                sha256(app / 'fixture.tgz') == report['fixture_archive_sha256'])
        report['unchanged'] = sha256(artifact) == manifest['sha256'] and sha256(node) == report['reference_sha256'] and sha256(loader) == report['loader_sha256']
        report['passed'] = (len(report['runs']) == len(commands) * 2 and all(r['passed'] for r in report['runs'])
                            and report['unchanged'] and all(report['fixture_unchanged'].values()))
    output.write_text(json.dumps(report, indent=2) + '\n')
    print('Evidence: ' + str(output))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try: sys.exit(main())
    except (OSError, ValueError, RuntimeError) as error:
        print('Offline npm verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
