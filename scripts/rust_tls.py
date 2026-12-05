"""Decode Rust's native TLS accesses for portable indirect lowering.

Cosmopolitan fixes canonical thread-pointer loads at link/startup. Optimized
LLVM can fold that load into memory instructions; the outliner restores an
indirect access without assuming that an OS segment base is the thread data.
"""

import re
from pathlib import Path
import subprocess
import tempfile


_MEMBER = re.compile(r'^(.+):\s+file format elf64-x86-64$')
_SECTION = re.compile(r'^Disassembly of section (.+):$')
_INSTRUCTION = re.compile(r'^\s*([0-9a-f]+):\s*((?:[0-9a-f]{2}[ \t]+)+)(.*)$')
_RELOCATION = re.compile(r'^\s*([0-9a-f]+):\s+R_X86_64_(\w+)\s')
_LEGACY_PREFIXES = {0xf0, 0xf2, 0xf3, 0x2e, 0x36, 0x3e, 0x26,
                    0x64, 0x65, 0x66, 0x67}


def segment_prefix(instruction):
    """Locate FS in decoded instruction prefixes, never in data or operands."""
    found = []
    for index, byte in enumerate(instruction):
        if byte in _LEGACY_PREFIXES or 0x40 <= byte <= 0x4f:
            if byte == 0x64:
                found.append(index)
        else:
            break
    if len(found) != 1:
        raise ValueError('Unsupported FS instruction prefix: ' + instruction.hex())
    return found[0]


def thread_pointer_load(instruction, relocations):
    # A TPOFF relocation makes even an apparent FS:0 a variable access.
    if relocations:
        return False
    return (len(instruction) == 9 and instruction[0] == 0x64
            and instruction[1] in (0x48, 0x4c)
            and instruction[2] == 0x8b
            and instruction[3] & 0xc7 == 0x04
            and instruction[4:] == b'\x25\0\0\0\0')


def decoded_accesses(lines, standalone=None):
    """Return direct TLS operations, grouped by Rust archive member."""
    result = {}
    member, section, pending = standalone, None, None

    def finish():
        nonlocal pending
        if pending is not None:
            code, relocations = pending['bytes'], pending.pop('relocations')
            if not thread_pointer_load(code, relocations):
                pending['prefix'] = segment_prefix(code)
                result.setdefault(member, []).append(pending)
            pending = None

    for line in lines:
        match = _MEMBER.match(line.strip())
        if match:
            finish()
            name = match[1]
            # LLVM prints archive(member), GNU prints only the member name.
            if name.endswith(')') and '(' in name:
                name = name.rsplit('(', 1)[1][:-1]
            member = standalone or name
            section = None
            continue
        match = _SECTION.match(line.strip())
        if match:
            finish()
            section = match[1]
            continue
        if not member or not member.endswith('.rcgu.o'):
            continue
        match = _RELOCATION.match(line)
        if match:
            if pending is not None:
                pending['relocations'].append(match[2])
            continue
        match = _INSTRUCTION.match(line)
        if match:
            finish()
            if '%fs:' in match[3]:
                if not section:
                    raise ValueError('TLS instruction outside a decoded section')
                pending = dict(section=section, address=int(match[1], 16),
                               bytes=bytes.fromhex(match[2]), relocations=[])
    finish()
    return result


def inspect(path, objdump):
    standalone = path.name if path.name.endswith('.rcgu.o') else None
    with tempfile.TemporaryFile(mode='w+t') as errors:
        arguments = [str(objdump), '-dr']
        if not Path(str(objdump)).name.startswith('llvm-objdump'):
            arguments.append('--insn-width=16')
        with subprocess.Popen([*arguments, str(path)],
                              text=True, stdout=subprocess.PIPE, stderr=errors) as process:
            result = decoded_accesses(process.stdout, standalone)
            if process.wait():
                errors.seek(0)
                raise ValueError('Cannot decode Rust TLS instructions: ' + errors.read())
    return result


def rewrite_member(path, accesses):
    from rust_tls_outline import rewrite_member as outline
    outline(path, accesses)
