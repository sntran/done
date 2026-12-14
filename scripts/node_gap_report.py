#!/usr/bin/env python3
"""Freeze historical Node gaps and map their source bodies to official releases."""

import argparse
import copy
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import node_results
import node_shards

ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
DIAGNOSTIC = re.compile(r'\b(?:[a-z]*error|exception|expected|skipped|panic|mismatch(?:ed)?)\b|#\s*skip', re.I)


def observation_summary(observation):
    summary = {key: observation[key] for key in ('status', 'command', 'returncode', 'reason')
               if key in observation}
    if 'argv' in observation:
        summary['command'] = observation['argv']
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


def attach_reports(queue, inventory_paths, reports=(), diagnostics=()):
    """Replay independent observations; retries never replace earlier measurements.

    Reduced fixture reports are useful diagnostics, never official gate evidence.
    Archive checks validate pinned provenance, not an unrecorded execution claim.
    """
    result = copy.deepcopy(queue)
    plans = {}
    mappings = {}
    for path in inventory_paths:
        for platform in node_shards.PLATFORMS:
            plan = node_shards.make_plan(path, platform, 1)
            key = (plan['release'], platform)
            if key in plans:
                raise ValueError('Duplicate inventory release: ' + plan['release'])
            plans[key] = plan
    for gap in result['gaps']:
        for mapping in gap['official']:
            mapping['platforms'] = {}
            for platform in node_shards.PLATFORMS:
                plan = plans[(mapping['release'], platform)]
                case = next((row for row in plan['shards'][0]['cases']
                             if row['path'] == mapping['path']), None)
                reason = ('Official source path missing or not an executable entry' if case is None
                          else case['reason'] or 'No full-scope official observation supplied')
                mapping['platforms'][platform] = dict(status='not-run', reason=reason,
                                                       attempts=[], diagnostics=[])
                mappings[(mapping['release'], platform, mapping['path'])] = (mapping, case)
    seen = set()
    for diagnostic, paths in ((False, reports), (True, diagnostics)):
        for path in paths:
            path = Path(path)
            report, proof = read_evidence(path)
            if proof['path'] in seen or proof['sha256'] in seen:
                raise ValueError('Duplicate observation report: ' + str(path))
            seen.update((proof['path'], proof['sha256']))
            raw = report.get('raw_report', report)
            key = (raw['release'], raw['platform'], raw['case']['path'])
            if key not in mappings or mappings[key][1] is None:
                raise ValueError('Observation is not an executable mapped gap: ' + str(key))
            mapping, case = mappings[key]
            plan = plans[key[:2]]
            if not diagnostic:
                node_shards.read_report(path)  # Reject adjacent reduced-fixture sidecars.
            validation = copy.deepcopy(raw)
            if diagnostic:
                # Strip only scope disqualifiers for identity/log verification. The
                # original report and scope proof stay attached and unqualified.
                validation.pop('qualification', None)
                validation.pop('official_lane_qualified', None)
                validation.get('source', {}).pop('fixture_scope', None)
            file = node_shards.validate_raw(plan, case, validation)
            measured = any(row['status'] != 'not-run' for row in raw['observations'])
            if measured:
                node_shards.candidate_identity([dict(raw_report=validation)])
                if raw['candidate']['executable_sha256'] != result['candidate_sha256']:
                    raise ValueError('Observation candidate differs from frozen candidate')
            observations = []
            for observation in raw['observations']:
                classified = next(row for row in file['observations'] if row['label'] == observation['label'])
                logs = node_results.verified_logs(observation)
                summary = observation_summary(dict(observation, **logs))
                summary.update(label=observation['label'], status=classified['status'],
                               raw_status=observation['status'], classified_reason=classified['reason'],
                               logs=observation.get('logs', {}))
                observations.append(summary)
            attempt = dict(input_report=proof, observations=observations,
                           comparable_pass=file['comparable_pass'] if not diagnostic else False,
                           reference_unstable=file['reference_unstable'],
                           official_lane_qualified=not diagnostic,
                           candidate=raw.get('candidate'), reference=raw.get('reference'),
                           source=raw['source'], case=raw['case'])
            reference, _, candidate = file['observations']
            divergent = node_results.signature(reference) != node_results.signature(candidate)
            candidate_summary = next(row for row in observations if row['label'] == 'candidate')
            attempt['first_divergent_behavior'] = (
                candidate_summary['diagnostic'] or candidate_summary['classified_reason']
                or f"Reference {reference['status']}; candidate {candidate['status']}"
                if divergent and not file['reference_unstable'] else None)
            sidecar = path.parent / 'reduced-fixture-scope.json'
            if sidecar.exists():
                attempt['fixture_scope'], attempt['fixture_scope_proof'] = read_evidence(sidecar)
            target = mapping['platforms'][key[1]]
            target['diagnostics' if diagnostic else 'attempts'].append(attempt)
            complete = all(row['status'] not in {'not-run', 'blocked-launch'}
                           for row in raw['observations'])
            if not diagnostic and complete:
                target.update(status='observed', reason=None)
    targets = [target for gap in result['gaps'] for mapping in gap['official']
               for target in mapping['platforms'].values()]
    result['pending_official_runs'] = sum(target['status'] != 'observed' for target in targets)
    result['official_retested'] = bool(targets) and result['pending_official_runs'] == 0
    result['scope'] = 'Frozen historical Linux selection; replayed official observations and separate diagnostics'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--historical', required=True, type=Path)
    parser.add_argument('--inventory', required=True, type=Path, action='append')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--official-report', type=Path, action='append', default=[])
    parser.add_argument('--diagnostic-report', type=Path, action='append', default=[])
    args = parser.parse_args(argv)
    try:
        historical, historical_proof = read_evidence(args.historical)
        inventories, inventory_proofs = zip(*(read_evidence(path) for path in args.inventory))
        result = build_queue(historical, inventories)
        result = attach_reports(result, args.inventory, args.official_report, args.diagnostic_report)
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
