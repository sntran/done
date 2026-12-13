#!/usr/bin/env python3
"""Statically inventory verified Node sources; never import upstream drivers.

Every file under test/ participates in the byte comparison, not just runnable JS.
Test entries describe source entry points, not expanded native or WPT subcases.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import re
import shutil
import tempfile

from bootstrap import ROOT, sha256
import node_compat
from node_release import load_releases, prepare_release

RELATIONS = ('identical', 'changed', 'official-only', 'vendored-only')
LS_RE = re.compile(r'^test-.*\.m?js$')
SHARED = {'SimpleTestConfiguration', 'ParallelTestConfiguration', 'AbortTestConfiguration'}
SUPPORT = {'common', 'fixtures', 'testpy', 'tools', 'nop', 'overlapped-checker'}


def describe_suite(test_root, name):
    directory = test_root / name
    configs = [p for p in sorted(directory.iterdir())
               if p.is_file() and p.name in {'testcfg.py', 'test.cfg.py'}]
    evidence = ['test/' + p.relative_to(test_root).as_posix() for p in configs]
    source = '\n'.join(p.read_text(errors='replace') for p in configs)
    drivers = sorted(set(re.findall(r'testpy\.([A-Za-z]+TestConfiguration)\s*\(', source)))
    uncertainty = None
    if name in SUPPORT:
        kind = 'support'
    elif name in {'cctest', 'fuzzers'}:
        kind = 'native' if name == 'cctest' else 'native-fuzzer'
        evidence += ['node.gyp', 'node.gypi']
    elif configs and not any(p.name == 'testcfg.py' for p in configs):
        kind = 'manual-suite'
        evidence += ['tools/test.py']
        uncertainty = ('Upstream suite discovery recognizes only testcfg.py; this alternate '
                       'configuration is manual, not an automatically discovered test suite.')
    elif name == 'wpt' and configs:
        kind = 'wpt-custom' if 'class WPTTestConfiguration' in source else 'wpt-wrapper'
        uncertainty = 'Wrapper sources only; WPT groups, variants and runtime manifest are not expanded.'
    elif drivers == ['AddonTestConfiguration'] and 'class ' not in source:
        kind = 'native-addon'
    elif drivers and set(drivers) <= SHARED and 'class ' not in source:
        kind = 'javascript'
    elif name == 'message' and 'class MessageTestConfiguration' in source:
        kind = 'message-custom'
    elif name == 'pseudo-tty' and 'class TTYTestConfiguration' in source:
        kind = 'tty-custom'
    else:
        kind = 'unknown'
        uncertainty = 'No recognized static driver; files are retained, not asserted executable.'
    if drivers:
        evidence += ['test/testpy/__init__.py']
    return dict(name=name, kind=kind, drivers=drivers, evidence=sorted(set(evidence)),
                configs=['test/' + p.relative_to(test_root).as_posix() for p in configs],
                uncertainty=uncertainty)


def classify(relative, suite):
    """Mirror only known driver filename rules, never a vendored runnable filter."""
    if len(relative.parts) == 1:
        return 'root-metadata', False
    name = relative.name
    kind = suite['kind']
    if name in {'testcfg.py', 'test.cfg.py'} or name.endswith('.status'):
        return 'suite-config', False
    if relative.parts[0] == 'fixtures':
        return 'fixture', False
    if kind == 'support':
        return 'support', False
    immediate = len(relative.parts) == 2
    if kind == 'manual-suite' and immediate and LS_RE.fullmatch(name):
        return 'manual-test-source', False
    if kind == 'javascript' and immediate and LS_RE.fullmatch(name):
        return 'javascript-test', True
    if kind == 'native-addon':
        if len(relative.parts) == 3 and name.endswith('.js'):
            return 'native-addon-test', True
        return 'native-addon-support', False
    if kind == 'native' and name.startswith('test_') and name.endswith('.cc'):
        return 'native-test', True
    if kind == 'native-fuzzer' and name.startswith('fuzz_') and name.endswith('.cc'):
        return 'native-fuzzer', True
    if kind.startswith('wpt') and immediate and LS_RE.fullmatch(name):
        return 'wpt-wrapper', True
    if kind == 'message-custom' and immediate and name.endswith(('.js', '.mjs')):
        return 'message-test', True
    if kind == 'tty-custom' and immediate and name.endswith('.js'):
        return 'tty-test', True
    if kind == 'unknown':
        return 'unclassified', False
    return 'support', False


def inventory_tree(root):
    test_root = Path(root) / 'test'
    if not test_root.is_dir():
        raise ValueError('Missing test/ tree: ' + str(root))
    suites = [describe_suite(test_root, path.name) for path in sorted(test_root.iterdir())
              if path.is_dir()]
    by_name = {suite['name']: suite for suite in suites}
    rows = []
    for path in sorted(test_root.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(test_root)
        classification, entry = classify(relative, by_name.get(relative.parts[0]))
        rows.append(dict(path=relative.as_posix(), sha256=sha256(path),
                         **{'class': classification}, test_entry=entry))
    for suite in suites:
        members = [row for row in rows if row['path'].split('/')[0] == suite['name']]
        suite['files'] = len(members)
        suite['test_entries'] = sum(row['test_entry'] for row in members)
    return suites, rows


def compare_trees(official, vendored):
    official_suites, official_rows = inventory_tree(official)
    vendored_suites, vendored_rows = inventory_tree(vendored)
    left, right = [{row['path']: row for row in rows}
                   for rows in (official_rows, vendored_rows)]
    files = []
    for path in sorted(left.keys() | right.keys()):
        a, b = left.get(path), right.get(path)
        relation = ('vendored-only' if a is None else 'official-only' if b is None
                    else 'identical' if a['sha256'] == b['sha256'] else 'changed')
        files.append(dict(path=path, relation=relation,
                          official={k: v for k, v in a.items() if k != 'path'} if a else None,
                          vendored={k: v for k, v in b.items() if k != 'path'} if b else None))
    counts = Counter(row['relation'] for row in files)
    totals = dict(union_files=len(files), official_files=len(left), vendored_files=len(right),
                  relations={key: counts[key] for key in RELATIONS})
    for label, rows in [('official', official_rows), ('vendored', vendored_rows)]:
        totals[label + '_classes'] = dict(sorted(Counter(row['class'] for row in rows).items()))
        totals[label + '_test_entries'] = sum(row['test_entry'] for row in rows)
    assert totals['official_files'] == counts['identical'] + counts['changed'] + counts['official-only']
    assert totals['vendored_files'] == counts['identical'] + counts['changed'] + counts['vendored-only']
    return dict(schema_version=1, scope='all files relative to test/; source entry points, not expanded cases',
                upstream_executed=False, totals=totals,
                suites=dict(official=official_suites, vendored=vendored_suites), files=files)


@contextmanager
def official_source(version):
    """Release API gives each call a private parent; retain only its shared cache."""
    official = prepare_release(version, 'source')
    try:
        yield official
    finally:
        # prepare_release owns cleanup if preparation itself fails. Once it
        # returns, this exact private staging parent belongs to this caller.
        shutil.rmtree(Path(official['root']).parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', required=True, choices=tuple(load_releases()))
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    # Temporary extraction identities are deliberately excluded from reports so
    # repeated independently verified runs produce exactly the same bytes.
    pin = json.loads((ROOT / 'tests/node_compat.json').read_text())['suite']
    work = ROOT / 'build/node-parity/vendored'
    work.mkdir(parents=True, exist_ok=True)
    with official_source(args.release) as official:
        with tempfile.TemporaryDirectory(dir=work) as temporary:
            vendored = node_compat.extract(pin, Path(temporary))
            result = compare_trees(official['root'], vendored)
    result['release'] = args.release
    result['inputs'] = dict(official=dict(archive_sha256=official['archive_sha256'],
                                           **load_releases()[args.release]['source']), vendored=pin)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(dict(output=str(args.output), totals=result['totals']), sort_keys=True))


if __name__ == '__main__':
    main()
