#!/usr/bin/env python3
"""Partition official test entries and merge exact, replayable shard evidence.

This is an evidence collector, not a broad-execution qualifier. Supply individual
node_differential result.json files; omitted cases remain explicitly not-run.
No upstream tests or subprocesses are launched by this module.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

import node_differential as runner
import node_results
from node_release import release_pin

PLATFORMS = ('linux-x64', 'win-x64')
SCOPE = 'Official test-entry coverage only; not broad execution qualification.'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def read_report(path):
    """Import A3 evidence without silently promoting known reduced preflights.

    Historical unmarked reports remain accepted. A copied raw report without its
    sidecar cannot independently certify fixture-tree provenance.
    """
    path = Path(path)
    if (path.parent / 'reduced-fixture-scope.json').exists():
        raise ValueError('Unqualified reduced-fixture observation: ' + str(path))
    return read(path)


def valid_sha256(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def make_plan(inventory_path, platform, count):
    if platform not in PLATFORMS:
        raise ValueError('Unsupported platform')
    if type(count) is not int or count < 1:
        raise ValueError('Shard count must be a positive integer')
    path = Path(inventory_path).resolve()
    body = path.read_bytes()
    inventory = json.loads(body)
    release = inventory['release']
    archive = release_pin(release, 'source')['sha256']
    if (inventory['schema_version'] != 1
            or inventory['inputs']['official']['archive_sha256'] != archive):
        raise ValueError('Inventory does not match pinned source')
    suites = {row['name']: row for row in inventory['suites']['official']}
    cases, seen = [], set()
    for row in inventory['files']:
        name = row['path']
        if name in seen:
            raise ValueError('Duplicate inventory path: ' + name)
        seen.add(name)
        entry = row.get('official')
        if entry is None or entry['test_entry'] is not True:
            continue
        relative = PurePosixPath(name)
        if (relative.is_absolute() or '..' in relative.parts or len(relative.parts) < 2
                or relative.as_posix() != name or '\\' in name):
            raise ValueError('Invalid official case path: ' + name)
        suite = suites.get(relative.parts[0], {})
        supported = (entry['class'] == 'javascript-test' and relative.parts[0] == 'parallel'
                     and len(relative.parts) == 2 and suite.get('kind') == 'javascript'
                     and suite.get('drivers') == ['ParallelTestConfiguration'])
        cases.append(dict(path=name, source_sha256=entry['sha256'], inventory_class=entry['class'],
                          reason=None if supported else 'Unsupported suite driver or test-entry class',
                          suite=suite))
    cases.sort(key=lambda row: row['path'])
    plan = dict(schema_version=1, release=release, platform=platform,
                inventory=dict(path=str(path), sha256=hashlib.sha256(body).hexdigest(),
                               archive_sha256=archive), shard_count=count,
                selected_count=len(cases), scope=SCOPE,
                shards=[dict(index=index, cases=cases[index::count]) for index in range(count)])
    plan['plan_sha256'] = digest(plan)
    return plan


def validate_plan(plan):
    expected = make_plan(plan['inventory']['path'], plan['platform'], plan['shard_count'])
    if plan != expected:
        raise ValueError('Plan does not match inventory or partition identity')


def identity(plan):
    return {key: plan[key] for key in ('schema_version', 'release', 'platform',
                                      'inventory', 'shard_count', 'plan_sha256')}


def validate_raw(plan, case, raw):
    qualification = raw.get('qualification')
    if (raw.get('official_lane_qualified') is False
            or (isinstance(qualification, dict) and qualification.get('qualified') is False)
            or 'fixture_scope' in raw.get('source', {})):
        raise ValueError('Unqualified fixture-scope observation cannot count in the official lane')
    if (raw['schema_version'] != 1 or raw['release'] != plan['release']
            or raw['platform'] != plan['platform']
            or raw['source']['inventory_sha256'] != plan['inventory']['sha256']
            or raw['source']['archive_sha256'] != plan['inventory']['archive_sha256']
            or any(raw['case'][key] != case[key]
                   for key in ('path', 'source_sha256', 'inventory_class'))):
        raise ValueError('Mismatched case observation identity: ' + case['path'])
    if case['reason'] and any(row['status'] != 'not-run' for row in raw['observations']):
        raise ValueError('Unsupported driver must remain not-run: ' + case['path'])
    if any(row['status'] == 'not-run' and not row.get('reason') for row in raw['observations']):
        raise ValueError('Not-run observation requires an explicit reason')
    if any(row['status'] != 'not-run' for row in raw['observations']):
        if raw.get('reference', {}).get('archive_sha256') != release_pin(plan['release'], plan['platform'])['sha256']:
            raise ValueError('Mismatched pinned reference archive identity')
    for row in raw['observations']:
        if row['status'] == 'not-run':
            continue
        before, after = row.get('file_sha256_before'), row.get('file_sha256_after')
        if (before != case['source_sha256'] or not valid_sha256(before)
                or 'file_sha256_after' not in row
                or (after is not None and not valid_sha256(after))
                or row.get('file_unchanged') is not (before == after)):
            raise ValueError('Inconsistent observed source identity or mutation evidence: ' + case['path'])
    classified = node_results.classify_report(raw)
    return classified['files'][0]


def missing_report(plan, case):
    reason = case['reason'] or 'No observation supplied; broad execution not qualified'
    return dict(schema_version=1, release=plan['release'], platform=plan['platform'],
                source=dict(inventory_sha256=plan['inventory']['sha256'],
                            archive_sha256=plan['inventory']['archive_sha256']),
                case=case, observations=[runner.not_run(label, None, reason) for label in runner.LABELS])


def collect(plan, index, reports=()):
    validate_plan(plan)
    if type(index) is not int or not 0 <= index < plan['shard_count']:
        raise ValueError('Invalid shard index')
    cases = plan['shards'][index]['cases']
    by_path = {case['path']: case for case in cases}
    supplied = {}
    for raw in reports:
        name = raw['case']['path']
        if name not in by_path or name in supplied:
            raise ValueError('Unexpected or duplicate case observation: ' + name)
        validate_raw(plan, by_path[name], raw)
        supplied[name] = raw
    rows = []
    for case in cases:
        raw = supplied.get(case['path']) or missing_report(plan, case)
        rows.append(dict(raw_report=raw, file=validate_raw(plan, case, raw)))
    result = dict(**identity(plan), index=index, selected_count=len(rows), rows=rows, scope=SCOPE)
    # Validate candidate identity within a shard as well as across the merge.
    candidate_identity(rows)
    return result


def candidate_identity(rows):
    identities = set()
    for row in rows:
        raw = row['raw_report']
        if any(obs['status'] != 'not-run' for obs in raw['observations']):
            candidate = raw.get('candidate', {})
            value = tuple(candidate.get(key) for key in
                          ('executable_sha256', 'loader_sha256', 'engine', 'engine_distribution'))
            value += (raw.get('reference', {}).get('executable_sha256'),)
            if (not isinstance(value[0], str) or not re.fullmatch('[0-9a-f]{64}', value[0])
                    or value[2] != 'quickjs' or value[3] != 'official'
                    or not isinstance(value[4], str) or not re.fullmatch('[0-9a-f]{64}', value[4])):
                raise ValueError('Missing measured candidate identity')
            loader = value[1]
            if ('loader_sha256' not in candidate
                    or (raw['platform'] == 'linux-x64' and not valid_sha256(loader))
                    or (raw['platform'] == 'win-x64' and loader is not None)):
                raise ValueError('Invalid platform loader identity')
            identities.add(value)
    if len(identities) > 1:
        raise ValueError('Mismatched candidate identities')
    return next(iter(identities), None)


def merge(plan, shards):
    validate_plan(plan)
    by_index = {}
    for shard in shards:
        if any(shard.get(key) != value for key, value in identity(plan).items()):
            raise ValueError('Mismatched shard identity')
        index = shard['index']
        if type(index) is not int or index in by_index or not 0 <= index < plan['shard_count']:
            raise ValueError('Duplicate or invalid shard index')
        expected = plan['shards'][index]['cases']
        rows = shard['rows']
        if (shard['selected_count'] != len(expected) or len(rows) != len(expected)
                or [row['raw_report']['case']['path'] for row in rows]
                != [case['path'] for case in expected]):
            raise ValueError('Missing, duplicate or mismatched shard case observations')
        for case, row in zip(expected, rows):
            if validate_raw(plan, case, row['raw_report']) != row['file']:
                raise ValueError('Classification differs from replayed observation')
        by_index[index] = rows
    if set(by_index) != set(range(plan['shard_count'])):
        raise ValueError('Missing shard observations')
    rows = sorted((row for group in by_index.values() for row in group),
                  key=lambda row: row['file']['path'])
    candidate = candidate_identity(rows)
    files = [row['file'] for row in rows]
    return dict(**identity(plan), selected_count=len(files), scope=SCOPE, files=files,
                raw_reports=[row['raw_report'] for row in rows
                             if any(obs['status'] != 'not-run' for obs in row['raw_report']['observations'])],
                candidate_identity=candidate, comparable_pass_count=sum(file['comparable_pass'] for file in files),
                file_totals=node_results.summarize(files))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    plan_parser = commands.add_parser('plan')
    plan_parser.add_argument('--inventory', required=True, type=Path)
    plan_parser.add_argument('--platform', required=True, choices=PLATFORMS)
    plan_parser.add_argument('--count', required=True, type=int)
    for name in ('collect', 'merge'):
        child = commands.add_parser(name)
        child.add_argument('--plan', required=True, type=Path)
        if name == 'collect':
            child.add_argument('--index', required=True, type=int)
            child.add_argument('--result', action='append', default=[], type=Path)
        else:
            child.add_argument('--shard', action='append', required=True, type=Path)
    for child in (plan_parser, *[commands.choices[name] for name in ('collect', 'merge')]):
        child.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'plan':
            result = make_plan(args.inventory, args.platform, args.count)
        elif args.command == 'collect':
            result = collect(read(args.plan), args.index, [read_report(path) for path in args.result])
        else:
            result = merge(read(args.plan), [read(path) for path in args.shard])
        with args.output.open('x', encoding='utf-8') as output:
            output.write(json.dumps(result, indent=2, sort_keys=True) + '\n')
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(dict(output=str(args.output), selected_count=result['selected_count'], scope=SCOPE)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
