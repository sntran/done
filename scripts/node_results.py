#!/usr/bin/env python3
"""Classify hash-verified Node differential evidence without executing tests.

Public API: classify_observation, classify_report, summarize, reclassify.
A classified envelope embeds the untouched A3 report; file totals count files,
never TAP assertions. Only three unchanged, complete matching passes compare.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re

LABELS = ('reference-1', 'reference-2', 'candidate')
STATUSES = ('pass', 'fail', 'skip', 'partial-skip', 'timeout', 'crash', 'blocked-launch', 'not-run')
CLASSIFIER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
RESULT = re.compile(r'(not ok|ok)\s+(\d+)(?:\s+-?\s*(.*))?$')
PLAN = re.compile(r'1\.\.(\d+)(?:\s+#\s*(.*))?$', re.I)
DIRECTIVE = re.compile(r'\s+#\s*(SKIP\w*|TODO)\b\s*:?[ \t]*(.*)', re.I)
SPEC_FIELDS = ('tests', 'suites', 'pass', 'fail', 'cancelled', 'skipped', 'todo')
SPEC_DURATION = re.compile(r'ℹ duration_ms \d+(?:\.\d+)?')


def parse_tap(text):
    """Accept a bounded TAP13 subset, not arbitrary application output.

    A version header, or the entire Node common.skip plan, is required. Unknown
    syntax inside an announced TAP stream is invalid rather than silently pass.
    Diagnostic YAML and comments are retained in the original log, not semantics.
    """
    lines = text.splitlines()
    result = dict(recognized=False, valid=True, subtests=[], plan=None, error=None)
    if not lines:
        return result
    if lines[0] != 'TAP version 13':
        if len(lines) == 1 and re.fullmatch(r'1\.\.0\s+#\s*skip\w*\b.*', lines[0], re.I):
            result.update(recognized=True, plan=0)
        return result
    result['recognized'] = True

    def block(index, indent):
        if indent > 256:
            raise ValueError('TAP nesting exceeds supported depth')
        nodes, plan, pending = [], None, None
        while index < len(lines):
            raw = lines[index]
            if not raw.strip():
                index += 1
                continue
            depth = len(raw) - len(raw.lstrip(' '))
            if depth < indent:
                break
            if depth != indent:
                raise ValueError('Unexpected TAP indentation')
            line = raw[indent:]
            if line.startswith('# Subtest:'):
                if pending is not None:
                    raise ValueError('Unclosed TAP subtest')
                name = line.partition(':')[2].strip()
                child, child_plan, index = block(index + 1, indent + 4)
                pending = (name, child, child_plan)
                continue
            match = RESULT.fullmatch(line)
            if match:
                number, name = int(match[2]), match[3] or ''
                if number != len(nodes) + 1:
                    raise ValueError('Nonsequential TAP IDs')
                directive = DIRECTIVE.search(' ' + name)
                state = 'pass' if match[1] == 'ok' else 'fail'
                reason = None
                if directive:
                    name = (' ' + name)[:directive.start()].strip()
                    reason = directive[2]
                    # TODO is not a complete pass, even if the assertion succeeds.
                    state = 'skip'
                node = dict(id=number, name=name, status=state, reason=reason, children=[])
                if pending:
                    node.update(subtest_name=pending[0], children=pending[1], plan=pending[2])
                    pending = None
                nodes.append(node)
            elif (match := PLAN.fullmatch(line)):
                if plan is not None:
                    raise ValueError('Repeated TAP plan')
                plan = int(match[1])
            elif line == '---':
                # A YAML diagnostic is normally more indented than the assertion.
                raise ValueError('Unexpected TAP diagnostic')
            elif line.startswith('#'):
                pass
            elif line.startswith('Bail out!'):
                raise ValueError('TAP bailout: ' + line)
            else:
                raise ValueError('Unrecognized TAP syntax: ' + line)
            index += 1
            if index < len(lines) and lines[index].strip() == '---':
                diagnostic_indent = len(lines[index]) - len(lines[index].lstrip(' '))
                if not match or diagnostic_indent <= indent:
                    raise ValueError('Unexpected TAP diagnostic')
                index += 1
                while index < len(lines) and lines[index].strip() != '...':
                    if lines[index].strip() and len(lines[index]) - len(lines[index].lstrip(' ')) < diagnostic_indent:
                        raise ValueError('Unclosed TAP diagnostic')
                    index += 1
                if index == len(lines):
                    raise ValueError('Unclosed TAP diagnostic')
                index += 1
        if pending or plan is None or plan != len(nodes):
            raise ValueError('Incomplete or inconsistent TAP plan')
        return nodes, plan, index

    try:
        result['subtests'], result['plan'], end = block(1, 0)
        if end != len(lines):
            raise ValueError('Trailing TAP content')
    except ValueError as error:
        result.update(valid=False, error=str(error))
    return result


def verified_logs(observation):
    logs = {}
    metadata = observation.get('logs', {})
    if observation['status'] != 'not-run' and set(metadata) != {'stdout', 'stderr'}:
        raise ValueError('Missing observation log provenance')
    for stream, entry in metadata.items():
        body = Path(entry['path']).read_bytes()
        if len(body) != entry['bytes'] or hashlib.sha256(body).hexdigest() != entry['sha256']:
            raise ValueError('Saved log bytes disagree with provenance: ' + entry['path'])
        logs[stream] = body.decode('utf-8', errors='replace')
    return logs


def parse_spec_summary(text):
    """Recognize the complete pinned Node spec reporter footer, not its prose."""
    lines = text.rstrip().splitlines()
    if len(lines) < len(SPEC_FIELDS) + 1 or not SPEC_DURATION.fullmatch(lines[-1]):
        return None
    counts = {}
    for field, line in zip(SPEC_FIELDS, lines[-len(SPEC_FIELDS) - 1:-1]):
        match = re.fullmatch(rf'ℹ {field} (\d+)', line)
        if not match:
            return None
        counts[field] = int(match[1])
    return counts


def classify_observation(observation):
    logs = verified_logs(observation)
    stdout = logs.get('stdout', '')
    tap = parse_tap(stdout)
    summary = None if tap['recognized'] else parse_spec_summary(stdout)
    raw = observation['status']
    code = observation.get('returncode')
    reason = observation.get('reason')
    if raw not in {'exit-zero', 'fail', 'timeout', 'crash', 'blocked-launch', 'not-run'}:
        raise ValueError(f'Unknown raw process status: {raw}')
    if raw in ('timeout', 'crash', 'blocked-launch', 'not-run'):
        status = raw
    elif code is not None and code < 0:
        status = 'crash'
    elif code != 0 or raw == 'fail' or observation.get('file_unchanged') is False:
        status = 'fail'
    elif tap['recognized'] and not tap['valid']:
        status, reason = 'fail', tap['error']
    elif summary is not None:
        if summary['tests'] != sum(summary[key] for key in SPEC_FIELDS[2:]):
            status, reason = 'fail', 'Inconsistent Node spec reporter totals'
        elif summary['fail'] or summary['cancelled']:
            status = 'fail'
        elif not summary['tests'] or summary['skipped'] or summary['todo']:
            status = 'partial-skip' if summary['pass'] else 'skip'
        else:
            status = 'pass'
    else:
        def leaves(nodes):
            for node in nodes:
                if node['status'] == 'fail':
                    yield 'fail'
                elif node.get('plan') == 0:
                    yield 'skip'
                elif node['status'] == 'skip' or not node['children']:
                    yield node['status']
                else:
                    yield from leaves(node['children'])
        states = list(leaves(tap['subtests']))
        if 'fail' in states:
            status = 'fail'
        elif 'skip' in states:
            status = 'partial-skip' if 'pass' in states else 'skip'
        elif tap['recognized'] and tap['plan'] == 0:
            status = 'skip'
        else:
            status = 'pass'
    return dict(label=observation.get('label'), status=status, reason=reason, tap=tap,
                spec_summary=summary, raw_status=raw, logs=copy.deepcopy(observation.get('logs', {})))


def semantic_label(text):
    """Mask explicitly ephemeral label fields, never IDs or arbitrary numbers.

    Absolute path tokens (POSIX, drive-letter or UNC), labeled PIDs and explicit
    timing fields are observation details. Relative paths, assertion numbers and
    other description prose remain semantic. This is a comparison-only view;
    parsed descriptions and hash-verified logs are never rewritten.
    """
    if text is None:
        return None
    text = re.sub(r"""(?P<quote>["'])(?:[A-Za-z]:[\\/]|/|\\\\)[^\r\n]*?(?P=quote)""",
                  r'\g<quote><absolute-path>\g<quote>', text)
    text = re.sub(r"(?<![\w/\\:])(?:[A-Za-z]:[\\/]|/|\\\\)[^\s\"'<>),;]*",
                  '<absolute-path>', text)
    text = re.sub(r'\b(pid\s*[:=]?\s*)\d+\b', r'\1<pid>', text, flags=re.I)
    text = re.sub(r'\b((?:duration(?:_ms)?|elapsed(?:_ms)?)\s*[:=]\s*)'
                  r'\d+(?:\.\d+)?(?:\s*(?:ms|s|us|ns))?\b',
                  r'\1<duration>', text, flags=re.I)
    return re.sub(r'\(\d+(?:\.\d+)?\s*(?:ms|s|us|ns)\)', '(<duration>)', text)


def signature(row):
    def node_signature(node):
        return (node['id'], node['status'], semantic_label(node['name']),
                semantic_label(node['reason']), semantic_label(node.get('subtest_name')),
                node.get('plan'), tuple(node_signature(child) for child in node['children']))

    return (row['status'], row['tap']['recognized'], row['tap']['valid'], row['tap']['plan'],
            tuple(node_signature(node) for node in row['tap']['subtests']), row['spec_summary'])


def summarize(files):
    totals = {label: dict.fromkeys(STATUSES, 0) for label in LABELS}
    for file in files:
        for row in file['observations']:
            totals[row['label']][row['status']] += 1
    if any(sum(counts.values()) != len(files) for counts in totals.values()):
        raise ValueError('Per-file totals disagree with selected file count')
    return totals


def classify_report(report):
    """Return a new envelope; never mutate or replace raw A3 observations."""
    raw = report['raw_report'] if 'raw_report' in report else report
    observations = raw['observations']
    if len(observations) != 3 or {row['label'] for row in observations} != set(LABELS):
        raise ValueError('Expected two labeled references and one candidate')
    rows = [classify_observation(next(row for row in observations if row['label'] == label))
            for label in LABELS]
    unstable = signature(rows[0]) != signature(rows[1])
    unchanged = all(row.get('file_unchanged') is True for row in observations)
    dispatch_supported = all(row.get('child_dispatch', {}).get('supported', True) is True
                             for row in observations)
    comparable = (not unstable and unchanged and dispatch_supported and all(row['status'] == 'pass' for row in rows)
                  and signature(rows[0]) == signature(rows[2]))
    file = dict(path=raw['case']['path'], observations=rows,
                reference_unstable=unstable, comparable_pass=comparable)
    return dict(schema_version=1, classifier_sha256=CLASSIFIER_SHA256,
                raw_report=copy.deepcopy(raw), selected_count=1, files=[file],
                file_totals=summarize([file]), reference_unstable=unstable,
                comparable_pass=comparable)


def reclassify(path):
    """Replay a raw or classified saved report after validating every log byte."""
    path = Path(path)
    body = path.read_bytes()
    report = classify_report(json.loads(body))
    report['input_report'] = dict(path=str(path.resolve()), bytes=len(body),
                                sha256=hashlib.sha256(body).hexdigest())
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--output', type=Path, help='write a new file without replacing existing evidence')
    args = parser.parse_args(argv)
    try:
        report = reclassify(args.report)
        text = json.dumps(report, indent=2, sort_keys=True) + '\n'
        if args.output:
            with args.output.open('x', encoding='utf-8') as target:
                target.write(text)
        else:
            print(text, end='')
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
