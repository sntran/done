import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
import zlib


ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('compressed_sources', ROOT / 'scripts/compressed_sources.py')
compression = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compression)


class CompressedSourcesTests(unittest.TestCase):
    def test_lossless_deterministic_assets_and_stale_proof_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / 'source'
            path = source / 'ext/node/module.ts'
            path.parent.mkdir(parents=True)
            original = b'// preserve line numbers\nexport const x: number = 42;\n' * 30
            path.write_bytes(original)
            manifest = work / 'assets.json'
            record = compression.prepare(source, manifest)
            asset = path.with_name(path.name + '.done-deflate')
            first, modified = asset.read_bytes(), asset.stat().st_mtime_ns
            self.assertEqual(struct.unpack('<I', first[:4])[0], len(original))
            self.assertEqual(zlib.decompress(first[4:], wbits=-15), original)
            self.assertEqual(compression.prepare(source, manifest), record)
            self.assertEqual(asset.stat().st_mtime_ns, modified)
            asset.unlink()
            self.assertEqual(compression.prepare(source, manifest), record)
            self.assertEqual(asset.stat().st_mtime_ns, modified)
            self.assertLess(record['compressed_bytes'], record['source_bytes'])
            compression.verify(record)
            asset.write_bytes(first[:-1])
            with self.assertRaisesRegex(ValueError, 'Embedded source changed'):
                compression.verify(record)
            compression.prepare(source, manifest)
            path.write_bytes(b'changed after preparation')
            with self.assertRaisesRegex(ValueError, 'Embedded source changed'):
                compression.verify(record)

    def test_non_ascii_fixtures_are_preserved_and_not_embedded(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / 'ext').mkdir()
            source = work / 'ext/fixture.js'
            source.write_text('export default "\u00e9";\n')
            manifest = work / 'assets.json'
            record = compression.prepare(work, manifest)
            self.assertEqual(record['files'], 0)
            self.assertEqual(source.read_text(), 'export default "\u00e9";\n')
            self.assertFalse(source.with_name(source.name + '.done-deflate').exists())
            manifest.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'manifest changed'):
                compression.verify(record)


if __name__ == '__main__':
    unittest.main()
