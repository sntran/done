#!/usr/bin/env python3
"""Verify practical dOne workloads against the exact recorded official runtime."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

from bootstrap import ROOT, sha256, private_mount_namespace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true', help='use the recorded host-native build')
    parser.add_argument('--candidate', action='store_true', help='qualify the local APE without replacing the export')
    parser.add_argument('--hide-source', action='store_true', help='hide all upstream source directories in a private Linux namespace')
    options = parser.parse_args()
    if options.native and options.candidate:
        parser.error('--native and --candidate cannot be combined')
    if options.native:
        artifact = ROOT / 'build/native-quickjs/deno'
        metadata = json.loads((artifact.parent / 'build.json').read_text())
        digest = metadata['artifact_sha256']
        command = [str(artifact)]
        runtime_work = artifact.parent
    else:
        from node_compat import runtime_identity
        artifact, metadata, _ = runtime_identity(options.candidate)
        digest = metadata['sha256']
        pin = json.loads((ROOT / 'upstream.json').read_text())['cosmocc']
        command = [str(ROOT / 'build/toolchains' / ('cosmocc-' + pin['version']) / 'bin/ape-x86_64.elf'), str(artifact)]
        runtime_work = ROOT / 'build/ape-quickjs'
    if metadata.get('engine_distribution') != 'official' or sha256(artifact) != digest:
        raise ValueError('Capabilities require the recorded, unchanged official QuickJS artifact')
    hidden_sources = [runtime_work / name for name in ('source', 'v8x', 'quickjs')]
    if options.hide_source:
        child = (
            'import json,os,subprocess,sys\n'
            'subprocess.run(["mount","--make-rprivate","/"],check=True)\n'
            'for path in json.loads(sys.argv[1]):\n'
            ' subprocess.run(["mount","-t","tmpfs","tmpfs",path],check=True)\n'
            ' if os.listdir(path): raise SystemExit("source was not hidden")\n'
            'os.execv(sys.executable,[sys.executable,sys.argv[2],*sys.argv[3:]])\n'
        )
        isolated = os.environ.copy()
        isolated.update(DONE_CAPABILITIES_SOURCES_HIDDEN='1', V82JSC_NO_BC_CACHE='1')
        return subprocess.run([*private_mount_namespace(), sys.executable,
                               '-c', child, json.dumps([str(p) for p in hidden_sources]), str(Path(__file__).resolve()),
                               *(['--native'] if options.native else []),
                               *(['--candidate'] if options.candidate else [])], env=isolated).returncode
    source_hidden = os.environ.get('DONE_CAPABILITIES_SOURCES_HIDDEN') == '1'
    if source_hidden and (os.environ.get('V82JSC_NO_BC_CACHE') != '1'
                          or any(not path.is_dir() or any(path.iterdir()) for path in hidden_sources)):
        raise ValueError('Source-hidden capabilities require empty upstream mounts and a disabled bytecode cache')
    results = []
    with tempfile.TemporaryDirectory(prefix='capabilities-', dir=ROOT / 'build') as temporary:
        work = Path(temporary)
        environment = {k: v for k, v in os.environ.items() if not k.startswith('DENO_')}
        environment.update(DENO_DIR=str(work / 'cache'), DENO_NO_UPDATE_CHECK='1', NO_COLOR='1')

        def execute(case, arguments, expected=None, cwd=ROOT, status=0, stderr_contains=None, kind='workload'):
            try:
                run = subprocess.run(command + arguments, cwd=cwd, env=environment,
                                     capture_output=True, text=True, timeout=120)
                passed = (run.returncode == status and (expected is None or run.stdout.strip() == expected)
                          and (stderr_contains is None or stderr_contains in run.stderr))
                result = dict(case=case, kind=kind, arguments=arguments, returncode=run.returncode,
                              stdout=run.stdout, stderr=run.stderr, passed=passed)
            except subprocess.TimeoutExpired:
                result = dict(case=case, kind=kind, arguments=arguments, passed=False, timed_out=True)
            results.append(result)
            print(('ok ' if result['passed'] else 'not ok ') + case, flush=True)

        execute('typescript', ['run', 'examples/hello.ts', 'reader'], 'Hello, reader! — dOne')
        execute('node_crypto', ['run', 'examples/node-crypto.ts'],
                '38fa7ff355fc2820bb81facfa039787b420978047866df2b973259ac00532e1d')
        execute('tests', ['test', '--no-check', 'examples/hello_test.ts'])
        execute('typed_tests', ['test', 'examples/hello_test.ts'])
        execute('type_check', ['check', '--no-remote', 'examples/hello.ts'])
        invalid = work / 'invalid.ts'
        invalid.write_text('const value: string = 42; console.log(value);\n')
        execute('type_error', ['check', '--no-remote', str(invalid)], status=1, stderr_contains='TS2322')
        if metadata.get('cli_profile', 'full') == 'runtime':
            execute('format_explicitly_excluded', ['fmt', '--check', 'examples'], status=1,
                    stderr_contains='not included in the dOne runtime build', kind='omission-contract')
            execute('lint_explicitly_excluded', ['lint', 'examples'], status=1,
                    stderr_contains='not included in the dOne runtime build', kind='omission-contract')
        else:
            execute('format_check', ['fmt', '--check', 'examples'])
            execute('lint', ['lint', 'examples'])
        execute('https_fetch', ['eval', 'const r=await fetch("https://example.com"); console.log(r.status); await r.body?.cancel();'], '200')
        execute('npm_import', ['eval', 'import pc from "npm:picocolors@1.1.1"; console.log(pc.createColors(false).green("dOne"));'], 'dOne')
        execute('jsr_import', ['eval', 'import {assertEquals} from "jsr:@std/assert@1.0.14"; assertEquals(6*7,42); console.log("jsr-ok");'], 'jsr-ok')
        (work / 'deno.json').write_text(json.dumps({'tasks': {'identity': "deno eval 'console.log(Deno.execPath())'"}}))
        execute('task_self_executable', ['task', 'identity'], str(artifact), cwd=work)
        execute('signal_listener', ['eval', '''
          let finish; const signal = new Promise(r => finish = r);
          const handler = () => finish(); Deno.addSignalListener("SIGUSR1", handler);
          const timer = setTimeout(() => Deno.exit(1), 5000);
          Deno.kill(Deno.pid, "SIGUSR1"); await signal; clearTimeout(timer);
          Deno.removeSignalListener("SIGUSR1", handler); console.log("signal-listener-ok");
        '''], 'signal-listener-ok')
        execute('filesystem_watcher', ['eval', '''
          const dir = await Deno.makeTempDir({prefix:"done-watch-"});
          const watcher = Deno.watchFs(dir);
          const timer = setTimeout(() => Deno.exit(1), 5000);
          try {
            const file = dir + "/created.txt";
            const next = watcher[Symbol.asyncIterator]().next();
            await Deno.writeTextFile(file, "created"); const event = await next;
            if (event.done || !event.value.paths.includes(file)) throw Error("missing create event");
            console.log("filesystem-watcher-ok");
          } finally { clearTimeout(timer); watcher.close(); await Deno.remove(dir, {recursive:true}); }
        '''], 'filesystem-watcher-ok')

        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        arguments = ['run', '--allow-net=127.0.0.1:' + str(port), 'examples/server.ts', str(port)]
        server = subprocess.Popen(command + arguments, cwd=ROOT, env=environment,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        response, error = None, None
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and server.poll() is None:
                try:
                    with urllib.request.urlopen('http://127.0.0.1:' + str(port) + '/hello', timeout=1) as request:
                        response = json.load(request)
                    break
                except OSError as exception:
                    error = str(exception)
                    time.sleep(0.1)
        finally:
            if server.poll() is None:
                server.terminate()
            try:
                stdout, stderr = server.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                stdout, stderr = server.communicate()
        passed = response == {'runtime': 'dOne', 'path': '/hello'}
        results.append(dict(case='http_example', kind='workload', arguments=arguments, passed=passed,
                            response=response, stdout=stdout, stderr=stderr,
                            error=error if not passed else None))
        print(('ok ' if passed else 'not ok ') + 'http_example', flush=True)
    unchanged = sha256(artifact) == digest
    report = dict(artifact_sha256=digest, engine_distribution='official', fresh_cache=True,
                  cli_profile=metadata.get('cli_profile', 'full'),
                  artifact_source='candidate' if options.candidate else ('native' if options.native else 'export'),
                  workloads_passed=sum(row['passed'] and row['kind'] == 'workload' for row in results),
                  omission_contracts_passed=sum(row['passed'] and row['kind'] == 'omission-contract' for row in results),
                  native=options.native, runs=results, unchanged=unchanged,
                  source_hidden=source_hidden, bytecode_cache_disabled=source_hidden,
                  passed=unchanged and all(row['passed'] for row in results))
    name = ('candidate-' if options.candidate else ('native-' if options.native else '')) + ('source-hidden-' if source_hidden else '') + 'capabilities.json'
    (ROOT / 'build' / name).write_text(json.dumps(report, indent=2) + '\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Capability verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
