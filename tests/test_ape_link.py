"""The experimental linker must preserve program objects while replacing the CRT."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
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

    def test_external_input_marker_is_not_forwarded_to_cosmocc(self):
        self.assertEqual(adapter.translate(['main.rcgu.o', '--deno-com-inputs=abc']), ['main.rcgu.o'])

    def test_extensionless_rust_output_uses_ape_emitting_compiler_suffix(self):
        arguments, requested, pending = adapter.ape_output(['main.rcgu.o', '-o', '/target/deno'])
        self.assertEqual(requested, Path('/target/deno'))
        self.assertEqual(pending.suffix, '.com')
        self.assertEqual(arguments, ['main.rcgu.o', '-o', str(pending)])

    def test_link_rejects_sources_changed_after_driver_preflight(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            source = work / 'bridge.c'
            source.write_text('changed after preflight')
            config = work / 'config.json'
            config.write_text(json.dumps(dict(toolchain=str(work / 'missing'),
                inputs_sha256='expected', link_input_hashes={str(source): '0' * 64})))
            environment = dict(os.environ, DENO_COM_LINK_CONFIG=str(config))
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/ape_link.py'),
                '--deno-com-inputs=expected'], env=environment, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Link inputs changed during compilation', result.stderr)


if __name__ == '__main__':
    unittest.main()
