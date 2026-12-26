"""x86-64 helpers built on Capstone."""
from collections import Counter

import capstone
from capstone import x86

_md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
_md.detail = True


def disassemble(data: bytes, address: int, count: int = 0) -> list[dict]:
    return [{"address": hex(i.address), "bytes": i.bytes.hex(" ").upper(),
             "asm": f"{i.mnemonic} {i.op_str}".strip()} for i in _md.disasm(data, address, count)]


def previous_instruction(data: bytes, start: int, end: int) -> dict | None:
    """Instruction ending exactly at `end` (watchpoints trap after the access).

    x86 can't be decoded backwards, so decode from many starts and take the majority.
    """
    votes: Counter = Counter()
    found = {}
    for skip in range(len(data)):
        last = None
        for i in _md.disasm(data[skip:], start + skip):
            last = i
        if last and last.address + last.size == end:
            votes[last.address] += 1
            found[last.address] = last
    if not votes:
        return None
    i = found[votes.most_common(1)[0][0]]
    return {"address": hex(i.address), "bytes": i.bytes.hex(" ").upper(),
            "asm": f"{i.mnemonic} {i.op_str}".strip()}


def signature_tokens(data: bytes, address: int) -> list[list[str]]:
    """Bytes per instruction, with relocatable operands turned into wildcards."""
    out = []
    for i in _md.disasm(data, address):
        t = [f"{b:02X}" for b in i.bytes]
        rip = any(o.type == x86.X86_OP_MEM and o.mem.base == x86.X86_REG_RIP for o in i.operands)
        if rip and i.disp_size == 4:
            t[i.disp_offset:i.disp_offset + 4] = ["??"] * 4
        branch = i.group(capstone.CS_GRP_JUMP) or i.group(capstone.CS_GRP_CALL)
        if branch and i.imm_size == 4:
            t[i.imm_offset:i.imm_offset + 4] = ["??"] * 4
        out.append(t)
    return out
