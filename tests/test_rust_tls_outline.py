"""Execute outlined instructions against real host TLS, preserving machine state."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import rust_tls
import rust_tls_outline


class TLSOutlineTests(unittest.TestCase):
    def test_rejects_short_stack_and_control_operands(self):
        for code in ('64488b03', '644889242500000000', '64488b442410',
                     '6448ff142500000000', '64488b0500000000'):
            with self.subTest(code=code), self.assertRaises(ValueError):
                rust_tls_outline.lower_instruction(bytes.fromhex(code))

    @unittest.skipUnless(shutil.which('cc') and shutil.which('objdump'), 'requires host C tools')
    def test_executes_tls_load_store_flags_atomics_and_preserves_red_zone(self):
        assembly = r'''
.text
.globl load_tls
.type load_tls,@function
load_tls:
  movabs $0x123456789abcdef,%r11
  mov %r11,-8(%rsp)
  stc
  mov %fs:value@TPOFF,%rax
  setc %dl
  cmp %r11,-8(%rsp)
  jne failure
  movabs $0x123456789abcdef,%rcx
  cmp %r11,%rcx
  jne failure
  cmp $1,%dl
  jne failure
  ret
failure:
  mov $-1,%rax
  ret
.size load_tls,.-load_tls
.globl compare_tls
.type compare_tls,@function
compare_tls:
  cmpq $17,%fs:value@TPOFF
  sete %al
  movzbl %al,%eax
  ret
.size compare_tls,.-compare_tls
.globl increment_tls
.type increment_tls,@function
increment_tls:
  lock incl %fs:counter@TPOFF
  mov %fs:counter@TPOFF,%eax
  ret
.size increment_tls,.-increment_tls
.globl indexed_tls
.type indexed_tls,@function
indexed_tls:
  mov %rdi,%r11
  mov %fs:0x10(%r11),%r11
  mov %r11,%rax
  ret
.size indexed_tls,.-indexed_tls
.globl store_high_byte
.type store_high_byte,@function
store_high_byte:
  mov $0x5a00,%eax
  mov %ah,%fs:value@TPOFF
  ret
.size store_high_byte,.-store_high_byte
.globl carry_tls
.type carry_tls,@function
carry_tls:
  stc
  adcq $0,%fs:value@TPOFF
  mov %fs:value@TPOFF,%rax
  ret
.size carry_tls,.-carry_tls
.globl exchange_high_byte
.type exchange_high_byte,@function
exchange_high_byte:
  mov $0x0300,%eax
  lock xaddb %ah,%fs:counter@TPOFF
  movzbl %ah,%eax
  ret
.size exchange_high_byte,.-exchange_high_byte
.globl compare_exchange_high_byte
.type compare_exchange_high_byte,@function
compare_exchange_high_byte:
  mov $0x0708,%eax
  lock cmpxchgb %ah,%fs:counter@TPOFF
  sete %al
  movzbl %al,%eax
  ret
.size compare_exchange_high_byte,.-compare_exchange_high_byte
.globl convert_tls
.type convert_tls,@function
convert_tls:
  cvttsd2si %fs:float_value@TPOFF,%r11
  mov %r11,%rax
  ret
.size convert_tls,.-convert_tls
.section .note.GNU-stack,"",@progbits
'''
        harness = r'''
#define _GNU_SOURCE
#include <asm/prctl.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <unistd.h>
__thread long value = 17;
__thread int counter = 4;
__thread double float_value = 31.25;
extern long load_tls(void), compare_tls(void), increment_tls(void);
extern long indexed_tls(intptr_t);
extern void store_high_byte(void);
extern long carry_tls(void), exchange_high_byte(void), compare_exchange_high_byte(void);
extern long convert_tls(void);
int main(void) {
  uintptr_t fs = 0, oldgs = 0;
  uintptr_t tib[7] = {0};
  if (syscall(SYS_arch_prctl, ARCH_GET_FS, &fs) ||
      syscall(SYS_arch_prctl, ARCH_GET_GS, &oldgs)) return 10;
  tib[6] = fs;
  if (syscall(SYS_arch_prctl, ARCH_SET_GS, tib)) return 11;
  int bad = load_tls() != 17 || compare_tls() != 1 || increment_tls() != 5 ||
            carry_tls() != 18 || indexed_tls((intptr_t)&value - fs - 16) != 18 ||
            exchange_high_byte() != 5 || counter != 8 ||
            compare_exchange_high_byte() != 1 || counter != 7 || convert_tls() != 31;
  store_high_byte();
  bad |= value != 0x5a;
  if (syscall(SYS_arch_prctl, ARCH_SET_GS, oldgs)) return 12;
  if (bad) return 13;
  puts("TLS state, relocation, atomics and red zone preserved");
  return 0;
}
'''
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source, obj = work / 'tls.S', work / 'tls.rcgu.o'
            source.write_text(assembly)
            subprocess.run(['cc', '-c', str(source), '-o', str(obj)], check=True)
            original = obj.read_bytes()
            accesses = rust_tls.inspect(obj, Path(shutil.which('objdump')))[obj.name]
            self.assertEqual(len(accesses), 11)
            rust_tls_outline.rewrite_member(obj, accesses)
            self.assertNotEqual(original, obj.read_bytes())
            decoded = subprocess.check_output(['objdump', '-dr', str(obj)], text=True)
            self.assertNotIn('%fs:', decoded)
            self.assertEqual(decoded.count('%gs:0x30'), 11)
            c = work / 'harness.c'
            c.write_text(harness)
            executable = work / 'test'
            subprocess.run(['cc', '-no-pie', str(c), str(obj), '-o', str(executable)], check=True)
            result = subprocess.run([str(executable)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('red zone preserved', result.stdout)

    @unittest.skipUnless(shutil.which('cc') and shutil.which('objdump'), 'requires host C tools')
    def test_rejects_relocation_outside_address_without_modifying_object(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source, obj = work / 'bad.S', work / 'bad.rcgu.o'
            source.write_text('.text\n.globl f\nf: movq $other,%fs:0x10(%rcx)\n')
            subprocess.run(['cc', '-c', str(source), '-o', str(obj)], check=True)
            original = obj.read_bytes()
            accesses = rust_tls.inspect(obj, Path(shutil.which('objdump')))[obj.name]
            with self.assertRaisesRegex(ValueError, 'Unsupported relocation'):
                rust_tls_outline.rewrite_member(obj, accesses)
            self.assertEqual(obj.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
