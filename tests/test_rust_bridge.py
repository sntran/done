"""Regression for optimized Rust TLS and immutable mixed-language archives."""

from pathlib import Path
import shutil
import subprocess
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import rust_bridge
import rust_tls


@unittest.skipUnless(all(shutil.which(tool) for tool in ('cc', 'ar', 'objcopy', 'objdump', 'nm')),
                     'GNU ELF tools required')
class RustTlsTests(unittest.TestCase):
    def test_statfs_symbols_use_the_bounded_musl_adapter(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'statfs.c'
            source.write_text('''
                extern int statfs(const char *, void *);
                extern int statfs64(const char *, void *);
                extern int fstatfs(int, void *);
                extern int fstatfs64(int, void *);
                int probe(const char *path, int fd, void *out) {
                  return statfs(path,out) + statfs64(path,out)
                    + fstatfs(fd,out) + fstatfs64(fd,out);
                }
            ''')
            member = root / 'statfs.rcgu.o'
            subprocess.run(['cc', '-c', str(source), '-o', str(member)], check=True)
            translated = rust_bridge.rewrite(member, root / 'cache', shutil.which('ar'), shutil.which('objcopy'))
            symbols = subprocess.check_output(['nm', '--undefined-only', str(translated)], text=True).split()
            for name in ('statfs', 'statfs64', 'fstatfs', 'fstatfs64'):
                self.assertIn('done_rs_' + name, symbols)
                self.assertNotIn(name, symbols)

    def fixture(self, root):
        source = root / 'tls.s'
        source.write_text('''\
.text
.globl fixture
fixture:
    mov %fs:0, %rax
    mov %fs:local@tpoff, %rax
    cmpb $1, %fs:0x18(%rcx)
    lock incl %fs:0x18(%rcx)
    andq $0, %fs:local@tpoff
    mov $0x64807918, %eax
    ret
.section .tdata,"awT",@progbits
.type local,@tls_object
local: .quad 42
''')
        member = root / 'tls.fixture.rcgu.o'
        subprocess.run(['cc', '-c', str(source), '-o', str(member)], check=True)
        return member

    def test_decoded_tls_preserves_thread_pointer_and_instruction_operands(self):
        with tempfile.TemporaryDirectory() as temporary:
            member = self.fixture(Path(temporary))
            before = member.read_bytes()
            accesses = rust_tls.inspect(member, shutil.which('objdump'))[member.name]
            self.assertEqual(len(accesses), 4)
            self.assertEqual(len(accesses[-1]['bytes']), 10)
            rust_tls.rewrite_member(member, accesses)
            after = member.read_bytes()
            self.assertGreater(len(after), len(before))
            self.assertEqual(rust_tls.inspect(member, shutil.which('objdump')), {})
            self.assertIn(b'\x64\x48\x8b\x04\x25\0\0\0\0', after)
            self.assertIn(b'\xb8\x18\x79\x80\x64', after)

    def test_archive_rewrites_rust_tls_without_touching_native_members_or_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            member = self.fixture(root)
            native = root / 'native.o'
            shutil.copyfile(member, native)
            archive = root / 'mixed.rlib'
            subprocess.run(['ar', 'rcs', str(archive), str(member), str(native)], check=True)
            before = archive.read_bytes()
            translated = rust_bridge.rewrite(archive, root / 'cache', shutil.which('ar'),
                                             shutil.which('objcopy'))
            self.assertNotEqual(translated, archive)
            self.assertEqual(archive.read_bytes(), before)
            native_after = subprocess.check_output(['ar', 'p', str(translated), native.name])
            self.assertEqual(native_after, native.read_bytes())
            rust_after = subprocess.check_output(['ar', 'p', str(translated), member.name])
            self.assertGreater(len(rust_after), member.stat().st_size)
            checked = root / 'checked.rcgu.o'
            checked.write_bytes(rust_after)
            self.assertEqual(rust_tls.inspect(checked, shutil.which('objdump')), {})
            self.assertEqual(translated, rust_bridge.rewrite(
                archive, root / 'cache', shutil.which('ar'), shutil.which('objcopy')))

    def test_llvm_and_gnu_decoders_preserve_the_same_tls_instructions(self):
        llvm = (Path.home() / '.rustup/toolchains/1.95.0-x86_64-unknown-linux-gnu/'
                'lib/rustlib/x86_64-unknown-linux-gnu/bin/llvm-objdump')
        if not llvm.is_file():
            self.skipTest('pinned Rust LLVM tools are not installed')
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            member = self.fixture(root)
            archive = root / 'tls.rlib'
            subprocess.run(['ar', 'rcs', str(archive), str(member)], check=True)
            gnu = rust_tls.inspect(archive, shutil.which('objdump'))
            actual = rust_tls.inspect(archive, llvm)
            self.assertEqual(actual, gnu)
            self.assertEqual(len(actual[member.name]), 4)
            before = archive.read_bytes()
            translated = rust_bridge.rewrite(archive, root / 'cache', shutil.which('ar'),
                                             shutil.which('objcopy'), llvm)
            self.assertEqual(archive.read_bytes(), before)
            after = subprocess.check_output(['ar', 'p', str(translated), member.name])
            self.assertGreater(len(after), member.stat().st_size)
            checked = root / 'checked.rcgu.o'
            checked.write_bytes(after)
            self.assertEqual(rust_tls.inspect(checked, llvm), {})

    def test_rejects_changed_instruction_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            member = self.fixture(Path(temporary))
            accesses = rust_tls.inspect(member, shutil.which('objdump'))[member.name]
            accesses[0]['bytes'] = b'\x64\x90'
            with self.assertRaisesRegex(ValueError, 'bytes differ'):
                rust_tls.rewrite_member(member, accesses)

    def test_extended_elf_section_count_and_names_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            member = self.fixture(Path(temporary))
            data = bytearray(member.read_bytes())
            offset = struct.unpack_from('<Q', data, 40)[0]
            count, names = struct.unpack_from('<HH', data, 60)
            struct.pack_into('<Q', data, offset + 32, count)  # section zero sh_size
            struct.pack_into('<I', data, offset + 40, names)  # section zero sh_link
            struct.pack_into('<HH', data, 60, 0, 0xffff)
            member.write_bytes(data)
            accesses = rust_tls.inspect(member, shutil.which('objdump'))[member.name]
            rust_tls.rewrite_member(member, accesses)
            self.assertGreater(member.stat().st_size, len(data))
            self.assertEqual(rust_tls.inspect(member, shutil.which('objdump')), {})

    def test_rejects_incompatible_object_and_truncated_section_table(self):
        with tempfile.TemporaryDirectory() as temporary:
            member = self.fixture(Path(temporary))
            original = member.read_bytes()
            for offset, value, message in [(16, 2, 'relocatable object'),
                                           (18, 183, 'relocatable object'),
                                           (62, 0xfffe, 'table')]:
                data = bytearray(original)
                struct.pack_into('<H', data, offset, value)
                member.write_bytes(data)
                with self.assertRaisesRegex(ValueError, message):
                    rust_tls.rewrite_member(member, [])
            member.write_bytes(original[:-64])
            with self.assertRaisesRegex(ValueError, 'table.*exceeds'):
                rust_tls.rewrite_member(member, [])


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
            self.assertEqual(rust_bridge.rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy')), archive)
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
            translated = rust_bridge.rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy'))
            for member, expected in [('rust.rcgu.o', 'done_rs_sigaction'), ('native.o', 'sigaction')]:
                content = subprocess.check_output(['ar', 'p', str(translated), member])
                obj = work / ('check-' + member)
                obj.write_bytes(content)
                symbols = subprocess.check_output(['nm', '-u', str(obj)], text=True).split()
                self.assertIn(expected, symbols)
                self.assertNotIn('sigaction' if expected.startswith('done_') else 'done_rs_sigaction', symbols)
            self.assertEqual(archive.read_bytes(), before)
            self.assertEqual(rust_bridge.rewrite(archive, work / 'cache', Path('/usr/bin/ar'), Path('/usr/bin/objcopy')), translated)


if __name__ == '__main__':
    unittest.main()
