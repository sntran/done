"""Lower direct Rust TLS operations to Cosmopolitan's portable pointer form.

GS directly addresses the NT TEB on Windows, so changing FS to GS is unsafe.
Each replaced instruction jumps to an appended stub in its original section.
The stub uses the canonical GS:0x30 ADD recognized by Cosmopolitan's Windows
TLS morphing, preserves scratch registers, flags and the SysV red zone, and
returns after performing the original operation through an ordinary pointer.

The brief appended stubs have no DWARF unwind descriptions. They make no calls
and cannot throw language exceptions; asynchronous stack walkers can encounter
a PC without unwind information. Unsupported encodings fail closed.
"""

import struct


_LEGACY = {0xf0, 0xf2, 0xf3, 0x2e, 0x36, 0x3e, 0x26, 0x64, 0x65, 0x66, 0x67}
# ModRM integer operations that do not implicitly use/modify the stack.
_ONE = set(range(0x00, 0x04)) | set(range(0x08, 0x0c)) | set(range(0x10, 0x14))
_ONE |= set(range(0x18, 0x1c)) | set(range(0x20, 0x24)) | set(range(0x28, 0x2c))
_ONE |= set(range(0x30, 0x34)) | set(range(0x38, 0x3c))
_ONE |= {0x63, 0x69, 0x6b, 0x80, 0x81, 0x83, 0x84, 0x85, 0x86, 0x87,
         0x88, 0x89, 0x8a, 0x8b, 0xc0, 0xc1, 0xc6, 0xc7,
         0xd0, 0xd1, 0xd2, 0xd3, 0xf6, 0xf7, 0xfe, 0xff}
_TWO = {0x10, 0x11, 0x12, 0x13, 0x16, 0x17, 0x28, 0x29, 0x2a, 0x2c, 0x2d,
        0x2e, 0x2f, 0x6e, 0x6f, 0x7e, 0x7f, 0xaf, 0xb0, 0xb1, 0xb6, 0xb7,
        0xbe, 0xbf, 0xc0, 0xc1, 0xe7} | set(range(0x40, 0x50))
_BYTE = {0x00, 0x02, 0x08, 0x0a, 0x10, 0x12, 0x18, 0x1a, 0x20, 0x22,
         0x28, 0x2a, 0x30, 0x32, 0x38, 0x3a, 0x84, 0x86, 0x88, 0x8a}


def _signed32(number):
    return struct.pack('<i', number)


def lower_instruction(code):
    """Return (stub_without_return_jump, displacement_map) for one instruction."""
    if len(code) < 5:
        raise ValueError('Direct TLS instruction is too short for a jump: ' + code.hex())
    i, rex, legacy = 0, 0, []
    while i < len(code) and (code[i] in _LEGACY or 0x40 <= code[i] <= 0x4f):
        byte = code[i]
        if 0x40 <= byte <= 0x4f:
            if rex:
                raise ValueError('Multiple REX prefixes in TLS instruction')
            rex = byte
        else:
            legacy.append(byte)
        i += 1
    if legacy.count(0x64) != 1 or any(p in legacy for p in (0x65, 0x67)):
        raise ValueError('Unsupported TLS segment/address-size prefixes: ' + code.hex())
    opcode_start = i
    opcode = code[i]
    i += 1
    if opcode == 0x0f:
        opcode2 = code[i]
        i += 1
        if opcode2 not in _TWO:
            raise ValueError('Unsupported two-byte TLS opcode: ' + code.hex())
    elif opcode not in _ONE:
        raise ValueError('Unsupported TLS opcode: ' + code.hex())
    modrm_at, modrm = i, code[i]
    i += 1
    mod, register, rm = modrm >> 6, (modrm >> 3) & 7, modrm & 7
    if mod == 3 or (opcode == 0xff and register not in (0, 1)):
        raise ValueError('Unsupported TLS memory/control operand: ' + code.hex())
    operand_register = register + (8 if rex & 4 else 0)
    high_byte = (not rex and register >= 4 and
                 (opcode in _BYTE or (opcode == 0x0f and opcode2 in (0xb0, 0xc0))))
    groups = {0x80, 0x81, 0x83, 0xc0, 0xc1, 0xc6, 0xc7,
              0xd0, 0xd1, 0xd2, 0xd3, 0xf6, 0xf7, 0xfe, 0xff}
    gpr_operand = (opcode != 0x0f and opcode not in groups) or (
        opcode == 0x0f and (0x40 <= opcode2 <= 0x4f or opcode2 in
                           (0xaf, 0xb0, 0xb1, 0xb6, 0xb7, 0xbe, 0xbf, 0xc0, 0xc1)))
    gpr_operand |= opcode == 0x0f and opcode2 in (0x2c, 0x2d) and any(
        prefix in legacy for prefix in (0xf2, 0xf3))
    if gpr_operand and operand_register == 4 and not high_byte:
        raise ValueError('TLS instruction has an explicit stack-pointer operand')
    used = {register - 4 if high_byte else operand_register} if gpr_operand else set()
    # CMPXCHG implicitly reads and writes the accumulator.
    if opcode == 0x0f and opcode2 in (0xb0, 0xb1):
        used.add(0)
    if rm == 4:
        sib = code[i]
        i += 1
        base, index = sib & 7, (sib >> 3) & 7
        if not (mod == 0 and base == 5):
            used.add(base + (8 if rex & 1 else 0))
        if index != 4 or rex & 2:
            used.add(index + (8 if rex & 2 else 0))
        absolute = mod == 0 and base == 5
    else:
        absolute = False
        if mod == 0 and rm == 5:
            raise ValueError('RIP-relative TLS operand is unsupported')
        used.add(rm + (8 if rex & 1 else 0))
    if 4 in used:
        raise ValueError('TLS instruction uses the stack pointer')
    disp_size = 4 if (mod == 2 or absolute) else (1 if mod == 1 else 0)
    disp_at = i
    i += disp_size
    if i > len(code):
        raise ValueError('Truncated TLS addressing operand')
    immediate = 0
    if opcode in (0x6b, 0x80, 0x83, 0xc0, 0xc1, 0xc6):
        immediate = 1
    elif opcode in (0x69, 0x81, 0xc7):
        immediate = 2 if 0x66 in legacy and not rex & 8 else 4
    elif opcode in (0xf6, 0xf7) and register <= 1:
        immediate = 1 if opcode == 0xf6 else (2 if 0x66 in legacy and not rex & 8 else 4)
    if len(code) != i + immediate:
        raise ValueError('Truncated or unexpected TLS instruction operands: ' + code.hex())
    # Introducing REX would turn AH/CH/DH/BH operands into SPL/BPL/SIL/DIL.
    candidates = (0, 1, 2, 3) if high_byte else (11, 10, 9, 8)
    scratch = next((reg for reg in candidates if reg not in used), None)
    if scratch is None:
        raise ValueError('No safe scratch register for TLS instruction')
    push = bytes([0x41, 0x50 + (scratch & 7)]) if scratch >= 8 else bytes([0x50 + scratch])
    pop = bytes([0x41, 0x58 + (scratch & 7)]) if scratch >= 8 else bytes([0x58 + scratch])
    # LEA has no flags effects. Reserve the entire red zone before saving state.
    stub = bytearray(b'\x48\x8d\xa4\x24\x80\xff\xff\xff' + push + b'\x9c')
    lea_rex = 0x48 | (rex & 3) | (4 if scratch >= 8 else 0)
    lea_modrm = (modrm & 0xc7) | ((scratch & 7) << 3)
    lea_start = len(stub)
    stub.extend(bytes([lea_rex, 0x8d, lea_modrm]) + code[modrm_at + 1:i])
    displacement_map = {old: lea_start + 3 + old - modrm_at - 1
                        for old in range(disp_at, disp_at + disp_size)}
    # Exactly the 9-byte absolute-SIB ADD form recognized by _morph_tls().
    add_rex = 0x48 | (4 if scratch >= 8 else 0)
    stub.extend(bytes([0x65, add_rex, 0x03, 0x04 | ((scratch & 7) << 3),
                       0x25, 0x30, 0, 0, 0]))
    stub.append(0x9d)  # restore original input flags before the actual operation
    operation_rex = 0x40 | (rex & ~3) | (1 if scratch >= 8 else 0)
    operation_prefix = bytes(p for p in legacy if p != 0x64)
    if rex or scratch >= 8:
        operation_prefix += bytes([operation_rex or 0x40])
    stub.extend(operation_prefix + code[opcode_start:modrm_at] +
                bytes([(modrm & 0x38) | (scratch & 7)]) + code[i:])
    stub.extend(pop + b'\x48\x8d\xa4\x24\x80\x00\x00\x00')
    return bytes(stub), displacement_map


def rewrite_member(path, accesses):
    """Rewrite a decoded ET_REL member; do not alter the file on any rejection."""
    data = bytearray(path.read_bytes())
    if len(data) < 64 or data[:7] != b'\x7fELF\x02\x01\x01':
        raise ValueError('TLS outliner requires little-endian ELF64')
    if struct.unpack_from('<HH', data, 16) != (1, 62):
        raise ValueError('TLS outliner requires an x86-64 relocatable object')
    table = struct.unpack_from('<Q', data, 40)[0]
    stride, count, names_index = struct.unpack_from('<HHH', data, 58)
    if stride < 64 or table < 64 or table + stride > len(data):
        raise ValueError('Invalid ELF section header table')
    first = struct.unpack_from('<IIQQQQIIQQ', data, table)
    count = count or first[5]
    names_index = first[6] if names_index == 0xffff else names_index
    if not count or table + count * stride > len(data) or not 0 < names_index < count:
        raise ValueError('ELF section table exceeds object bounds')
    sections = [list(struct.unpack_from('<IIQQQQIIQQ', data, table + i * stride))
                for i in range(count)]

    def contents(header):
        start, length = header[4:6]
        if start + length > len(data):
            raise ValueError('ELF section exceeds object bounds')
        return bytearray(data[start:start + length])

    names = contents(sections[names_index])
    by_name = {}
    for index, header in enumerate(sections):
        if header[0] >= len(names) or (end := names.find(0, header[0])) < 0:
            raise ValueError('Invalid ELF section name')
        by_name[bytes(names[header[0]:end]).decode()] = index
    changed, moves = {}, {}
    for access in accesses:
        section_index = by_name[access['section']]
        header = sections[section_index]
        if header[1] != 1 or not header[2] & 4:
            raise ValueError('TLS outliner requires executable PROGBITS')
        body = changed.setdefault(section_index, contents(header))
        original, position = access['bytes'], access['address'] - header[3]
        if position < 0 or position + len(original) > header[5]:
            raise ValueError('TLS instruction exceeds original section bounds')
        if body[position:position + len(original)] != original:
            raise ValueError('Decoded TLS bytes differ from original object')
        stub, displacement_map = lower_instruction(original)
        start = len(body)
        body.extend(stub)
        body.extend(b'\xe9' + _signed32(position + len(original) - len(body) - 5))
        body[position:position + len(original)] = b'\xe9' + _signed32(start - position - 5) + b'\x90' * (len(original) - 5)
        moves.setdefault(section_index, []).append((position, len(original),
            {position + old: start + new for old, new in displacement_map.items()}))
    for index, header in enumerate(sections):
        if header[1] not in (4, 9) or header[7] not in moves:
            continue
        if header[1] != 4 or header[9] != 24:
            raise ValueError('TLS outliner supports ELF64 RELA relocations only')
        relocations = contents(header)
        if len(relocations) % 24:
            raise ValueError('Truncated ELF64 relocation table')
        edited = False
        for offset in range(0, len(relocations), 24):
            target, info, addend = struct.unpack_from('<QQq', relocations, offset)
            for position, length, mapping in moves[header[7]]:
                if position <= target < position + length:
                    if target not in mapping or (info & 0xffffffff) != 23:
                        raise ValueError('Unsupported relocation within outlined TLS instruction')
                    if not all(target + i in mapping for i in range(4)):
                        raise ValueError('TLS relocation is not a complete 32-bit displacement')
                    struct.pack_into('<Q', relocations, offset, mapping[target])
                    edited = True
        if edited:
            changed[index] = relocations
    # Append changed payloads and repoint only their existing headers. Every
    # section index, symbol, group and untouched payload retains its identity.
    for index, payload in changed.items():
        header = sections[index]
        alignment = max(header[8], 1)
        if alignment & (alignment - 1):
            raise ValueError('Invalid ELF section alignment')
        data.extend(b'\0' * (-len(data) % alignment))
        header[4], header[5] = len(data), len(payload)
        data.extend(payload)
        struct.pack_into('<IIQQQQIIQQ', data, table + index * stride, *header)
    path.write_bytes(data)
