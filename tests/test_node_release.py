"""Pinned Node release inputs are verified before safe extraction."""
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import node_release as release


class NodeReleaseTests(unittest.TestCase):
    def test_corrupt_cached_archive_rejected_before_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'bad.tar.xz'
            archive.write_bytes(b'corrupt cached bytes')
            pin = dict(sha256='0' * 64, root='node-test')
            with patch.object(release.tarfile, 'open') as extract:
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    release.extract_archive(archive, pin, Path(directory) / 'output')
                extract.assert_not_called()
            self.assertFalse((Path(directory) / 'output').exists())

    def test_frozen_linux_pin_matches_historical_comparator(self):
        historical = json.loads((ROOT / 'tests/node_compat.json').read_text())['node']
        current = release.release_pin(historical['version'], 'linux-x64')
        self.assertEqual(current, {key: historical[key] for key in ('url', 'sha256', 'archive', 'root')})

    def test_pins_have_exact_official_urls_and_roots(self):
        self.assertEqual(set(release.load_releases()), {'26.5.1', '26.15.0'})
        for version, pins in release.load_releases().items():
            self.assertEqual(set(pins), {'source', 'linux-x64', 'win-x64'})
            for kind, pin in pins.items():
                root = f'node-v{version}' + ('' if kind == 'source' else '-' + kind)
                extension = '.zip' if kind == 'win-x64' else '.tar.xz'
                self.assertEqual(pin['root'], root)
                self.assertEqual(pin['archive'], root + extension)
                self.assertEqual(pin['url'], f'https://nodejs.org/dist/v{version}/{root}{extension}')
                self.assertRegex(pin['sha256'], r'^[0-9a-f]{64}$')
        with self.assertRaises(ValueError):
            release.release_pin('latest', 'source')

    def test_tar_traversal_and_symlink_escape_rejected(self):
        for name, link in [('node-test/../../escape', None), ('node-test/link', '../../escape')]:
            with self.subTest(name=name, link=link), tempfile.TemporaryDirectory() as directory:
                archive = Path(directory) / 'bad.tar.xz'
                with tarfile.open(archive, 'w:xz') as source:
                    info = tarfile.TarInfo(name)
                    if link:
                        info.type = tarfile.SYMTYPE
                        info.linkname = link
                    source.addfile(info)
                pin = dict(sha256=release.sha256(archive), root='node-test')
                with self.assertRaises((ValueError, tarfile.TarError)):
                    release.extract_archive(archive, pin, Path(directory) / 'output')
                self.assertFalse((Path(directory) / 'output').exists())

    def test_zip_traversal_and_foreign_root_rejected(self):
        for name in ['node-test/../../escape', 'other/file', 'node-test/..\\escape']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                archive = Path(directory) / 'bad.zip'
                with zipfile.ZipFile(archive, 'w') as source:
                    source.writestr(name, 'bad')
                pin = dict(sha256=release.sha256(archive), root='node-test')
                with self.assertRaises(ValueError):
                    release.extract_archive(archive, pin, Path(directory) / 'output')

    def test_prepare_rechecks_cached_archive_and_reads_npm(self):
        for kind, npm_path in [('linux-x64', 'lib/node_modules/npm/package.json'),
                               ('win-x64', 'node_modules/npm/package.json')]:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                root = 'node-test'
                name = 'fixture.zip'
                archive = base / 'downloads' / name
                archive.parent.mkdir()
                with zipfile.ZipFile(archive, 'w') as source:
                    source.writestr(root + '/' + npm_path, '{"version":"fixture-npm"}')
                pin = dict(url='https://invalid.example/' + name, archive=name, root=root,
                           sha256=release.sha256(archive))
                with patch.object(release, 'release_pin', return_value=pin):
                    result = release.prepare_release('fixture', kind, base)
                    self.assertEqual(result['npm_version'], 'fixture-npm')
                    archive.write_bytes(b'corrupt')
                    with patch.object(release, 'extract_archive') as extract:
                        with self.assertRaisesRegex(ValueError, 'SHA-256'):
                            release.prepare_release('fixture', kind, base)
                        extract.assert_not_called()


if __name__ == '__main__':
    unittest.main()
