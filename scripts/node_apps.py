#!/usr/bin/env python3
"""Run an unchanged npm Express application under pinned Node and dOne."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

from bootstrap import ROOT, sha256
from node_compat import extract, runtime_identity


def exercise(command, work, environment, name):
    output, errors = work / (name + '.stdout'), work / (name + '.stderr')
    report = dict(command=command, checks=[])
    with output.open('wb') as stdout, errors.open('wb') as stderr:
        child = subprocess.Popen(command, cwd=work, env=environment, stdout=stdout,
                                 stderr=stderr, start_new_session=True)
        try:
            deadline = time.monotonic() + 30
            port = None
            while time.monotonic() < deadline and child.poll() is None:
                for line in output.read_text().splitlines():
                    try:
                        port = json.loads(line)['port']
                    except (ValueError, KeyError, TypeError):
                        continue
                if port:
                    break
                time.sleep(0.05)
            if not port:
                raise ValueError('Application did not report a listening port')

            def request(path, expected, body=None):
                url = 'http://127.0.0.1:' + str(port) + path
                data = json.dumps(body).encode() if body is not None else None
                req = urllib.request.Request(url, data=data,
                                             headers={'Content-Type': 'application/json'} if data else {})
                with urllib.request.urlopen(req, timeout=10) as response:
                    actual = response.read().decode()
                    if isinstance(expected, dict):
                        actual = json.loads(actual)
                    good = response.status == 200 and actual == expected
                report['checks'].append(dict(path=path, passed=good, response=actual))
                if not good:
                    raise ValueError('Unexpected application response: ' + path)

            request('/hello/reader', {'greeting': 'Hello, reader!', 'runtime': 'node-compatible'})
            request('/digest', {'sha256': 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'}, {'text': 'abc'})
            request('/file', {'text': 'file-handle-ok'}, {'text': 'file-handle-ok'})
            request('/stream', 'one\ntwo\nthree\n')
            request('/shutdown', 'bye', {})
            child.wait(timeout=10)
            report['passed'] = child.returncode == 0 and 'closed' in output.read_text().splitlines()
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            report.update(passed=False, error=str(error))
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
    report.update(returncode=child.returncode, stdout=output.read_text(), stderr=errors.read_text())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', action='store_true', help='qualify the local candidate before replacing the export')
    parser.add_argument('--output', type=Path, help='save a separate application qualification record')
    options = parser.parse_args()
    config = json.loads((ROOT / 'tests/node_compat.json').read_text())
    artifact, manifest, loader = runtime_identity(options.candidate)
    root = ROOT / 'build/node-apps'
    root.mkdir(exist_ok=True)
    source = ROOT / 'tests/node_apps'
    report = dict(artifact_sha256=manifest['sha256'], engine_distribution='official',
                  artifact_source='candidate' if options.candidate else 'export',
                  node_reference_pin=config['node'],
                  fixture_hashes={p.name: sha256(p) for p in source.iterdir() if p.is_file()})
    with tempfile.TemporaryDirectory(prefix='run-', dir=root) as temporary:
        work = Path(temporary)
        node_root = extract(config['node'], work)
        node = node_root / 'bin/node'
        version = subprocess.check_output([str(node), '--version'], text=True).strip()
        if version != 'v' + config['node']['version']:
            raise ValueError('Reference Node version differs from pin')
        node_digest = sha256(node)
        app = work / 'application with spaces'
        shutil.copytree(source, app)
        environment = {k: v for k, v in os.environ.items() if k in {'PATH', 'HOME', 'TMPDIR', 'LANG', 'TZ'}}
        environment.update(DENO_DIR=str(work / 'cache'), NO_COLOR='1', DENO_NO_UPDATE_CHECK='1')
        npm = [str(node), str(node_root / 'lib/node_modules/npm/bin/npm-cli.js'), 'ci',
               '--ignore-scripts', '--no-audit', '--no-fund', '--cache', str(root / 'npm-cache')]
        installed = subprocess.run(npm, cwd=app, env=environment, capture_output=True, text=True, timeout=120)
        report['dependency_install'] = dict(command=npm, returncode=installed.returncode,
                                            stdout=installed.stdout, stderr=installed.stderr)
        report['runs'] = []
        if installed.returncode == 0:
            for name, command in [('node', [str(node), 'server.cjs']),
                                  ('done', [str(loader), str(artifact), 'run', '-A', '--quiet', 'server.cjs'])]:
                report['runs'].append(dict(runtime=name, **exercise(command, app, environment, name)))
        report['unchanged'] = (sha256(artifact) == manifest['sha256'] and sha256(node) == node_digest
                               and all(sha256(app / name) == digest for name, digest in report['fixture_hashes'].items()))
        report['passed'] = (report['unchanged'] and len(report['runs']) == 2
                            and all(row['passed'] for row in report['runs']))
    output = options.output or root / ('candidate-results.json' if options.candidate else 'results.json')
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Node application verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
