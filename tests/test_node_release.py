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

    def test_tar_relative_link_under_symlinked_destination_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            real_parent = base / 'real'
            real_parent.mkdir()
            linked_parent = base / 'linked'
            try:
                linked_parent.symlink_to(real_parent, target_is_directory=True)
            except (OSError, NotImplementedError) as error:
                self.skipTest(f'Directory symlinks unavailable: {error}')
            archive = base / 'fixture.tar.xz'
            with tarfile.open(archive, 'w:xz') as source:
                source.addfile(tarfile.TarInfo('node-test/lib/target'))
                link = tarfile.TarInfo('node-test/bin/link')
                link.type = tarfile.SYMTYPE
                link.linkname = '../lib/target'
                source.addfile(link)
            pin = dict(sha256=release.sha256(archive), root='node-test')
            destination = linked_parent / 'output'
            self.assertEqual(release.extract_archive(archive, pin, destination), destination)
            link = destination / 'bin/link'
            self.assertTrue(link.is_symlink())
            self.assertEqual(link.resolve(), (real_parent / 'output/lib/target').resolve())
            self.assertEqual(link.read_bytes(), b'')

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

    def test_extract_refuses_existing_destination_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            archive = base / 'fixture.zip'
            with zipfile.ZipFile(archive, 'w') as source:
                source.writestr('node-test/file', 'verified')
            pin = dict(sha256=release.sha256(archive), root='node-test')
            for name in ('directory', 'file', 'symlink'):
                with self.subTest(destination=name):
                    destination = base / name
                    if name == 'directory':
                        destination.mkdir()
                        (destination / 'marker').write_text('keep')
                    elif name == 'file':
                        destination.write_text('keep')
                    else:
                        try:
                            destination.symlink_to(base / 'missing')
                        except (OSError, NotImplementedError) as error:
                            self.skipTest(f'Symlinks unavailable: {error}')
                    with self.assertRaises(FileExistsError):
                        release.extract_archive(archive, pin, destination)
                    if name == 'directory':
                        self.assertEqual((destination / 'marker').read_text(), 'keep')
                    elif name == 'file':
                        self.assertEqual(destination.read_text(), 'keep')
                    else:
                        self.assertTrue(destination.is_symlink())

    def test_prepare_independent_roots_and_failure_cleanup(self):
        for kind, npm_path in [('linux-x64', 'lib/node_modules/npm/package.json'),
                               ('win-x64', 'node_modules/npm/package.json')]:
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                archive = base / 'downloads/fixture.zip'
                archive.parent.mkdir()
                with zipfile.ZipFile(archive, 'w') as source:
                    source.writestr('node-test/' + npm_path, '{"version":"fixture-npm"}')
                pin = dict(url='https://invalid.example/fixture.zip', archive=archive.name,
                           root='node-test', sha256=release.sha256(archive))
                with patch.object(release, 'release_pin', return_value=pin):
                    first = release.prepare_release('fixture', kind, base)
                    first_npm = Path(first['root']) / npm_path
                    first_npm.write_text('{"version":"caller-modified"}')
                    second = release.prepare_release('fixture', kind, base)
                    self.assertNotEqual(first['root'], second['root'])
                    self.assertEqual(second['npm_version'], 'fixture-npm')
                    self.assertEqual(json.loads(first_npm.read_text())['version'], 'caller-modified')
                    retained = set((base / 'extracted').iterdir())
                    # Fail after extraction, while validating bundled npm metadata.
                    with patch.object(release.json, 'loads', return_value={'version': ''}):
                        with self.assertRaisesRegex(ValueError, 'Invalid bundled npm'):
                            release.prepare_release('fixture', kind, base)
                    self.assertEqual(set((base / 'extracted').iterdir()), retained)
                    # A partially extracted archive must also leave no staging behind.
                    with zipfile.ZipFile(archive, 'w') as source:
                        source.writestr('node-test/partial', 'partial')
                        source.writestr('outside-root/file', 'unsafe')
                    pin['sha256'] = release.sha256(archive)
                    with self.assertRaisesRegex(ValueError, 'Unsafe Node archive path'):
                        release.prepare_release('fixture', kind, base)
                    self.assertEqual(set((base / 'extracted').iterdir()), retained)
                    self.assertTrue(first_npm.is_file())
                    self.assertEqual((Path(second['root']) / npm_path).read_text(),
                                     '{"version":"fixture-npm"}')


if __name__ == '__main__':
    unittest.main()
