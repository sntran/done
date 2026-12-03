"""The official Bellard QuickJS source is the only supported engine input."""

import json

from bootstrap import ROOT, download
from build import prepare_source


def engine_pin():
    pin = json.loads((ROOT / 'upstream.json').read_text())['quickjs']
    if pin['distribution'] != 'official':
        raise ValueError('Only official QuickJS is supported; QuickJS-ng is not permitted')
    return pin


def engine_source():
    pin = engine_pin()
    archive = download(pin['url'], pin['sha256'], ROOT / 'build/downloads' /
                       ('quickjs-' + pin['version'] + '.tar.xz'))
    destination = ROOT / 'build/official-quickjs/source'
    prepare_source(archive, pin, destination, [], archive_root='quickjs-' + pin['version'])
    return destination, pin
