#!/usr/bin/env python3
"""Package the same runtime bytes that passed the Linux and Windows gates."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def summarize(artifact, linux, windows):
    checksum = digest(artifact)
    with artifact.open('rb') as source:
        require(source.read(6) == b'MZqFpD', 'Expected an APE runtime')
    build = read(linux / 'ape-quickjs/result.json')
    inputs = read(linux / 'ape-quickjs/inputs.json')
    require(build['passed'] and build['candidate_sha256'] == checksum
            and build['engine_distribution'] == inputs['quickjs']['distribution'] == 'official'
            and build['build_returncode'] == build['smoke_returncode'] == 0
            and build['crypto_probe']['passed'] and build['entropy_probe']['passed'],
            'Runtime differs from the qualified official-engine build')

    def checked(path):
        report = read(path)
        require(report['artifact_sha256'] == checksum and report['unchanged'] and report['passed'],
                f'Failed or mismatched runtime evidence: {path}')
        return report

    smoke = checked(linux / 'ape-quickjs/ape-relocated-candidate-validation.json')
    caps = checked(linux / 'candidate-source-hidden-capabilities.json')
    require(all(report['source_hidden'] and report['bytecode_cache_disabled'] for report in (smoke, caps)),
            'Expected source-hidden Linux qualification')
    baseline = read(linux / 'node-compat/candidate-results.json')
    require(baseline['runtime']['sha256'] == checksum and baseline['runtime']['unchanged']
            and baseline['baseline_passed'] and baseline['runs']
            and all(row['baseline_accepted'] for row in baseline['runs']), 'Node baseline did not qualify')
    features = checked(linux / 'node-features/candidate-results.json')
    npm = checked(linux / 'node-npm/candidate-results.json')
    apps = checked(linux / 'node-apps/candidate-results.json')
    win = checked(windows)
    require(win['platform'] in ('windows', 'windows-x86_64') and features['node_cli'],
            'Expected Windows runtime and Node CLI qualification')
    for report in (features, npm, apps, win):
        require(report['runs'] and all(row['passed'] for row in report['runs']), 'Incomplete runtime gate')
    require(artifact.stat().st_size <= 64 * 1024 * 1024, 'Runtime exceeds 64 MiB size budget')
    return dict(product='done.com', name='dOne', pronunciation='The One', stage='development',
                engine='quickjs', engine_distribution='official', quickjs=inputs['quickjs'],
                deno=inputs['source_pin'], cosmocc=inputs['toolchain'], cli_profile=inputs['cli_profile'],
                verified_platforms=['linux-x86_64', 'windows-x86_64'], sha256=checksum,
                bytes=artifact.stat().st_size, source_hidden=True, smoke_checks=smoke['checks'],
                build_profile={key: inputs[key] for key in ('optimization', 'rust_lto', 'rust_panic',
                                                            'crypto_backend', 'crypto_small', 'cli_profile')},
                windows_validation=dict(locations={win.get('location', 'windows-local'): dict(
                    artifact_sha256=checksum, checks=len(win['runs']), passed=True)}),
                node_compatibility=dict(reference=baseline['reference']['version'], platform='linux-x86_64',
                                        selected_files=len(baseline['runs']), counts=baseline['counts']['done'],
                                        baseline_passed=True, full_selected_parity=baseline['passed']),
                node_features=dict(runs=len(features['runs']), passed=True, entry_points=['run', 'node']),
                offline_npm=dict(version=npm['npm_version'], runs=len(npm['runs']), passed=True),
                linux_workloads=dict(source_hidden=True, passed=caps['workloads_passed'],
                                     omission_contracts_passed=caps['omission_contracts_passed'],
                                     express_http_checks=len(next(row for row in apps['runs']
                                                                 if row['runtime'] == 'done')['checks'])))


def package(artifact, linux, windows, output):
    manifest = summarize(artifact, linux, windows)
    output.mkdir(parents=True, exist_ok=True)
    # Stage on the same filesystem. Nothing replaces the previous export until
    # the copied binary and all evidence have been checked.
    with tempfile.TemporaryDirectory(dir=output) as directory:
        stage = Path(directory)
        target = stage / 'done.com'
        shutil.copyfile(artifact, target)
        target.chmod(0o755)
        require(digest(target) == manifest['sha256'], 'Runtime changed during packaging')
        (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        (stage / 'SHA256SUMS').write_bytes((manifest['sha256'] + '  done.com\n').encode('ascii'))
        for name in ('done.com', 'manifest.json', 'SHA256SUMS'):
            os.replace(stage / name, output / name)
    return manifest['sha256']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('artifact', 'linux-evidence', 'windows-report', 'output'):
        parser.add_argument('--' + option, type=Path, required=True)
    args = parser.parse_args()
    print(package(args.artifact, args.linux_evidence, args.windows_report, args.output))
