import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('binary_size', ROOT / 'scripts/binary_size.py')
sizes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sizes)


class BinarySizeTests(unittest.TestCase):
    def test_disk_bytes_exclude_bss_and_include_overlay(self):
        data = bytearray(1024)
        data[:6] = b'MZqFpD'
        struct.pack_into('<I', data, 60, 128)
        data[128:132] = b'PE\0\0'
        struct.pack_into('<H', data, 134, 2)
        struct.pack_into('<H', data, 148, 0)
        struct.pack_into('<8sIIII', data, 152, b'.text', 256, 4096, 256, 512)
        struct.pack_into('<8sIIII', data, 192, b'.bss', 1024 * 1024, 8192, 0, 0)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.com'
            path.write_bytes(data)
            report = sizes.measure(path)
            self.assertEqual(report['bytes'], 1024)
            self.assertEqual([row['bytes'] for row in report['sections']], [256, 0])
            self.assertEqual(report['headers_and_overlay_bytes'], 768)
            self.assertEqual(path.read_bytes(), data)
            struct.pack_into('<I', data, 152 + 20, 900)
            path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'exceeds artifact bounds'):
                sizes.measure(path)


if __name__ == '__main__':
    unittest.main()
