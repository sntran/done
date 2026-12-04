"""Adapt decoded Rust TLS memory instructions to Cosmopolitan's GS base.

Cosmopolitan's fixupobj already adapts the indirect FS:0 thread-pointer load
to GS:0x30. LLVM can also fold that pointer into memory operations in optimized
Rust. Those direct accesses need only their segment prefix changed; their
operands, relocations, flags and instruction lengths remain unchanged.
"""

import re
from pathlib import Path
import struct
import subprocess
import tempfile


_MEMBER = re.compile(r'^(.+):\s+file format elf64-x86-64$')
_SECTION = re.compile(r'^Disassembly of section (.+):$')
_INSTRUCTION = re.compile(r'^\s*([0-9a-f]+):\s*((?:[0-9a-f]{2} )+)\s*(.*)$')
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
    data = bytearray(path.read_bytes())
    if len(data) < 64 or data[:7] != b'\x7fELF\x02\x01\x01':
        raise ValueError('TLS bridge requires little-endian ELF64')
    if struct.unpack_from('<HH', data, 16) != (1, 62):  # ET_REL, EM_X86_64
        raise ValueError('TLS bridge requires an x86-64 relocatable object')
    section_offset = struct.unpack_from('<Q', data, 40)[0]
    entry_size, count, names_index = struct.unpack_from('<HHH', data, 58)
    if entry_size < 64 or section_offset < 64 or section_offset + entry_size > len(data):
        raise ValueError('Invalid ELF section header table')
    # Large optimized Rust codegen units can have more than 65,535 sections.
    first = struct.unpack_from('<IIQQQQIIQQ', data, section_offset)
    if count == 0:
        count = first[5]
    if names_index == 0xffff:  # SHN_XINDEX
        names_index = first[6]
    if not count or section_offset + count * entry_size > len(data):
        raise ValueError('ELF section header table exceeds object bounds')
    if not 0 < names_index < count:
        raise ValueError('Invalid ELF section name table index')
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, section_offset + i * entry_size)
                for i in range(count)]
    names_header = sections[names_index]
    if names_header[1] != 3 or names_header[4] + names_header[5] > len(data):
        raise ValueError('Invalid ELF section name string table')
    names = data[names_header[4]:names_header[4] + names_header[5]]
    by_name = {}
    for header in sections:
        if header[0] >= len(names) or (end := names.find(0, header[0])) < 0:
            raise ValueError('Invalid ELF section name offset')
        by_name[bytes(names[header[0]:end]).decode()] = header
    for access in accesses:
        header = by_name[access['section']]
        if not header[2] & 4:  # SHF_EXECINSTR
            raise ValueError('Refusing to adapt TLS outside executable code')
        if header[1] != 1 or header[4] + header[5] > len(data):  # SHT_PROGBITS
            raise ValueError('Executable ELF section exceeds object bounds')
        position = access['address'] - header[3]
        code = access['bytes']
        if position < 0 or position + len(code) > header[5]:
            raise ValueError('Decoded TLS instruction exceeds its ELF section')
        offset = header[4] + position
        if data[offset:offset + len(code)] != code:
            raise ValueError('Decoded TLS bytes differ from original ELF input')
        data[offset + access['prefix']] = 0x65
    path.write_bytes(data)
