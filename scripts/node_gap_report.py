#!/usr/bin/env python3
"""Freeze historical Node gaps and map their source bodies to official releases."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
DIAGNOSTIC = re.compile(r'\b(?:[a-z]*error|exception|expected|skipped|panic|mismatch(?:ed)?)\b|#\s*skip', re.I)


def observation_summary(observation):
    summary = {key: observation[key] for key in ('status', 'command', 'returncode', 'reason')
               if key in observation}
    summary['logs'] = {stream: observation[stream + '_log'] for stream in ('stdout', 'stderr')
                       if stream + '_log' in observation}
    # Preserve the first available diagnostic, not a guess about the root cause.
    for key in ('stderr', 'stdout'):
        for line in ANSI.sub('', observation.get(key, '')).splitlines():
            if DIAGNOSTIC.search(line):
                summary['diagnostic'] = line.strip()[:500]
                return summary
    summary['diagnostic'] = observation.get('reason')
    return summary


def build_queue(historical, inventories):
    by_release = {}
    for inventory in inventories:
        release = inventory['release']
        if release in by_release:
            raise ValueError(f'Duplicate inventory release: {release}')
        by_path = {row['path']: row['official'] for row in inventory['files']}
        if len(by_path) != len(inventory['files']):
            raise ValueError(f'Duplicate file in official inventory: {release}')
        by_release[release] = by_path

    counts = Counter()
    seen = set()
    gaps = []
    for row in historical['runs']:
        path = row['test']
        if path in seen:
            raise ValueError(f'Duplicate historical test: {path}')
        seen.add(path)
        reference, candidate = row['node'], row['done']
        counts[f"{reference['status']}/{candidate['status']}"] += 1
        if reference['status'] != 'pass' or candidate['status'] == 'pass':
            continue
        source_sha = row['sha256_before']
        mappings = []
        for release, inventory in sorted(by_release.items()):
            official = inventory.get(path)
            relation = ('missing' if official is None else
                        'identical' if official['sha256'] == source_sha else 'changed')
            mappings.append(dict(release=release, path=path, source_relation=relation,
                                 official_source=official, status='not-run'))
        gaps.append(dict(path=path, owner=row.get('topic') or 'unassigned',
                         source_sha256=source_sha,
                         historical_source_unchanged=row.get('test_unchanged'),
                         reference=observation_summary(reference),
                         candidate=observation_summary(candidate), official=mappings))
    return dict(schema_version=1, scope='Frozen historical Linux selection; official source mappings only',
                reference_version=historical['reference']['version'],
                candidate_sha256=historical['runtime']['sha256'],
                selected_count=len(seen), status_pairs=dict(sorted(counts.items())),
                gap_count=len(gaps), gaps=sorted(gaps, key=lambda row: row['path']),
                official_retested=False)


def read_evidence(path):
    body = path.read_bytes()
    return json.loads(body), dict(path=str(path.resolve()), sha256=hashlib.sha256(body).hexdigest())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--historical', required=True, type=Path)
    parser.add_argument('--inventory', required=True, type=Path, action='append')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        historical, historical_proof = read_evidence(args.historical)
        inventories, inventory_proofs = zip(*(read_evidence(path) for path in args.inventory))
        result = build_queue(historical, inventories)
        result['inputs'] = dict(historical=historical_proof, inventories=list(inventory_proofs))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as target:
            target.write(json.dumps(result, indent=2, sort_keys=True) + '\n')
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(dict(output=str(args.output), gaps=result['gap_count'],
                          status_pairs=result['status_pairs'])))


if __name__ == '__main__':
    main()
