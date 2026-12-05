#!/usr/bin/env python3
"""Measure the shipped APE's PE sections without changing its bytes."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct

from bootstrap import ROOT


def measure(path):
    data = path.read_bytes()
    if len(data) < 64 or data[:6] != b'MZqFpD':
        raise ValueError('Expected a Cosmopolitan APE')
    pe = struct.unpack_from('<I', data, 60)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('Missing PE section table')
    count = struct.unpack_from('<H', data, pe + 6)[0]
    optional = struct.unpack_from('<H', data, pe + 20)[0]
    table = pe + 24 + optional
    if table + count * 40 > len(data):
        raise ValueError('PE section table exceeds artifact bounds')
    sections, ranges = [], []
    for index in range(count):
        entry = table + index * 40
        name, virtual, address, size, offset = struct.unpack_from('<8sIIII', data, entry)
        if size and (offset < table + count * 40 or offset + size > len(data)):
            raise ValueError('PE section exceeds artifact bounds')
        if size:
            ranges.append((offset, offset + size))
        sections.append(dict(name=name.rstrip(b'\0').decode('ascii'), bytes=size, mib=size / 2**20))
    ranges.sort()
    if any(left[1] > right[0] for left, right in zip(ranges, ranges[1:])):
        raise ValueError('PE sections overlap')
    return dict(artifact=str(path), sha256=hashlib.sha256(data).hexdigest(),
                bytes=len(data), mib=len(data) / 2**20, sections=sections,
                headers_and_overlay_bytes=len(data) - sum(row['bytes'] for row in sections))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', nargs='?', type=Path, default=ROOT / 'dist/done.com')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--max-mib', type=float, help='fail when the installed executable exceeds this budget')
    options = parser.parse_args()
    if options.max_mib is not None and (not math.isfinite(options.max_mib) or options.max_mib <= 0):
        parser.error('--max-mib must be finite and positive')
    report = measure(options.artifact)
    report['within_budget'] = options.max_mib is None or report['mib'] <= options.max_mib
    if options.max_mib is not None:
        report['budget_mib'] = options.max_mib
    text = json.dumps(report, indent=2) + '\n'
    if options.output:
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(text)
    print(text, end='')
    return 0 if report['within_budget'] else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, struct.error) as error:
        raise SystemExit('Binary size measurement failed: ' + str(error))
