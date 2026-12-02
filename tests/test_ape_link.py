"""The experimental linker must preserve program objects while replacing the CRT."""

import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('ape_link', ROOT / 'scripts/ape_link.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class LinkAdapterTests(unittest.TestCase):
    def test_replaces_musl_crt_and_keeps_rust_entry_and_native_objects(self):
        arguments = ['/rust/self-contained/crt1.o', 'deno.main.rcgu.o', 'deno.alloc.rcgu.o',
                     '-Wl,--as-needed', 'libstd.rlib', 'libquickjs.a', 'libvmlib.a',
                     '/rust/self-contained/libc.a', '-lgcc_eh', '-lpthread', '-lc',
                     '-nodefaultlibs', '-static-pie', '-fuse-ld=lld', '-o', 'deno']
        self.assertEqual(adapter.translate(arguments),
                         ['deno.main.rcgu.o', 'deno.alloc.rcgu.o', '-Wl,--as-needed',
                          'libstd.rlib', 'libquickjs.a', 'libvmlib.a', '-o', 'deno'])

    def test_never_silently_discards_unported_native_libraries(self):
        arguments = ['-lffi', '-luv', '-lssl', '-lwayland-client', '-lunknown']
        self.assertEqual(adapter.translate(arguments), arguments)

    def test_crt_names_outside_rusts_self_contained_directory_are_preserved(self):
        arguments = ['/project/crti.o', '/project/crt1.o', '/project/crtend.o']
        self.assertEqual(adapter.translate(arguments), arguments)


if __name__ == '__main__':
    unittest.main()
