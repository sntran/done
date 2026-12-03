"""A mixed archive must retain native C ABI calls while adapting Rust calls."""

import subprocess
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
from rust_bridge import rewrite


class RustBridgeTests(unittest.TestCase):
    def test_native_calls_alone_do_not_trigger_archive_translation(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            for member, body in [('rust.rcgu.o', 'int rust_entry(void) { return 42; }'),
                                 ('native.o', 'extern int sigaction(int,void*,void*); int native_entry(void) {return sigaction(1,0,0);}')]:
                subprocess.run(['cc', '-x', 'c', '-c', '-o', str(work / member), '-'],
                               input=body, text=True, check=True)
            archive = work / 'native-calls.rlib'
            subprocess.run(['ar', 'crs', str(archive), str(work / 'rust.rcgu.o'), str(work / 'native.o')], check=True)
            original = archive.read_bytes()
            self.assertEqual(rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy')), archive)
            self.assertEqual(archive.read_bytes(), original)

    def test_mixed_archive_adapts_only_rust_members_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            for member, function in [('rust.rcgu.o', 'rust_entry'), ('native.o', 'native_entry')]:
                subprocess.run(['cc', '-x', 'c', '-c', '-o', str(work / member), '-'],
                    input=f'extern int sigaction(int,void*,void*); int {function}(void) {{return sigaction(1,0,0);}}',
                    text=True, check=True)
            archive = work / 'mixed.rlib'
            subprocess.run(['ar', 'crs', str(archive), str(work / 'rust.rcgu.o'), str(work / 'native.o')], check=True)
            before = archive.read_bytes()
            translated = rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy'))
            for member, expected in [('rust.rcgu.o', 'deno_rs_sigaction'), ('native.o', 'sigaction')]:
                content = subprocess.check_output(['ar', 'p', str(translated), member])
                obj = work / ('check-' + member)
                obj.write_bytes(content)
                symbols = subprocess.check_output(['nm', '-u', str(obj)], text=True).split()
                self.assertIn(expected, symbols)
                self.assertNotIn('sigaction' if expected.startswith('deno_') else 'deno_rs_sigaction', symbols)
            self.assertEqual(archive.read_bytes(), before)
            self.assertEqual(rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy')), translated)


if __name__ == '__main__':
    unittest.main()
