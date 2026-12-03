#!/usr/bin/env python3
"""Verify version and evaluation of the recorded runtime candidate on Windows."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bootstrap import ROOT, sha256


def run_windows(artifact, arguments):
    path = subprocess.check_output(['wslpath', '-w', str(artifact)], text=True).strip()
    quote = lambda text: "'" + text.replace("'", "''") + "'"
    script = (
        "$ErrorActionPreference='Stop'; try {"
        "$s=New-Object System.Diagnostics.ProcessStartInfo;"
        "$s.FileName=" + quote(path) + ";"
        "$s.Arguments=" + quote(subprocess.list2cmdline(arguments)) + ";"
        "$s.UseShellExecute=$false; $s.RedirectStandardOutput=$true; $s.RedirectStandardError=$true;"
        "$p=New-Object System.Diagnostics.Process; $p.StartInfo=$s; [void]$p.Start();"
        "$o=$p.StandardOutput.ReadToEndAsync(); $e=$p.StandardError.ReadToEndAsync();"
        "$done=$p.WaitForExit(15000); if (-not $done) {$p.Kill();$p.WaitForExit()};"
        "@{started=$true;exit=$p.ExitCode;timed_out=(-not $done);stdout=$o.Result;stderr=$e.Result}"
        "| ConvertTo-Json -Compress"
        "} catch {@{started=$false;error=$_.Exception.Message} | ConvertTo-Json -Compress;exit 1}"
    )
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                            cwd='/mnt/c/WINDOWS', capture_output=True, text=True, timeout=30)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = dict(started=False, error='Windows runner returned invalid JSON', stdout=result.stdout)
    report.update(arguments=arguments, runner_returncode=result.returncode, runner_stderr=result.stderr)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wsl-share', action='store_true', help='also reproduce execution from the WSL network share')
    options = parser.parse_args()
    work = ROOT / 'build/ape-quickjs'
    metadata = json.loads((work / 'result.json').read_text())
    artifact = Path(metadata['candidate'])
    digest = sha256(artifact)
    if metadata['build_returncode'] or digest != metadata['candidate_sha256']:
        raise ValueError('Runtime candidate differs from a successful build')
    with artifact.open('rb') as program:
        if program.read(6) != b'MZqFpD':
            raise ValueError('Runtime candidate is not an APE')
    if not shutil.which('powershell.exe') or not shutil.which('wslpath'):
        raise ValueError('Windows verification currently requires WSL and PowerShell')
    if options.wsl_share:
        parent = work
    else:
        windows_temp = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive',
            '-Command', '$env:TEMP'], cwd='/mnt/c/WINDOWS', text=True).strip()
        parent = Path(subprocess.check_output(['wslpath', '-u', windows_temp], text=True).strip())
    with tempfile.TemporaryDirectory(prefix='done-com-check-', dir=parent) as temporary:
        copy = Path(temporary) / 'done.com'
        shutil.copy2(artifact, copy)
        runs = []
        for arguments, expected in [(['--version'], metadata['runtime_version']['stdout']),
                                    (['eval', 'console.log(6 * 7)'], '42\n')]:
            run = run_windows(copy, arguments)
            stdout = (run.get('stdout') or '').replace('\r\n', '\n')
            run['passed'] = bool(run.get('started') and not run.get('timed_out') and
                                 run['runner_returncode'] == 0 and run.get('exit') == 0 and stdout == expected)
            runs.append(run)
            if not run['passed']:
                break
        unchanged = sha256(artifact) == digest and sha256(copy) == digest
    report = dict(platform='windows', artifact_sha256=digest, unchanged=unchanged,
                  location='wsl-share' if options.wsl_share else 'windows-local',
                  runs=runs, passed=unchanged and len(runs) == 2 and all(x['passed'] for x in runs))
    name = 'windows-share-validation.json' if options.wsl_share else 'windows-validation.json'
    (work / name).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Windows runtime verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
