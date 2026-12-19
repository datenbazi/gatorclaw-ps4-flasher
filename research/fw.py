#!/usr/bin/env python3
"""Thumb (Cortex-M0) RE helpers for the Gator Claw fw1034 image.
Base address == file offset (image loads at 0x0). Pass bin path as argv[1]."""
import sys, struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

BIN = sys.argv[1]
IMG = open(BIN, "rb").read()
N = len(IMG)

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
md.detail = True

# string-region map for annotation
def str_at(addr):
    if 0 <= addr < N and 0x20 <= IMG[addr] < 0x7f:
        end = addr
        while end < N and IMG[end] not in (0, 0x0a) and 0x20 <= IMG[end] < 0x7f and end-addr < 40:
            end += 1
        if end - addr >= 3:
            return IMG[addr:end].decode('ascii', 'replace')
    return None

def u32(off):
    return struct.unpack_from("<I", IMG, off)[0]

def find_word(val):
    out, i, needle = [], 0, struct.pack("<I", val)
    while True:
        j = IMG.find(needle, i)
        if j < 0: break
        out.append(j); i = j + 1
    return out

def annotate(ins):
    """Resolve ldr rX,[pc,#imm] to the pool word + optional string/region tag."""
    s = ins.op_str
    if ins.mnemonic == "ldr" and "pc" in s:
        # pc = (addr+4) & ~3 for Thumb
        try:
            imm = int(s.split("#")[-1].rstrip("]"), 0)
        except Exception:
            return ""
        pool = ((ins.address + 4) & ~3) + imm
        if 0 <= pool < N - 3:
            w = u32(pool)
            tag = ""
            st = str_at(w)
            if st: tag = ' "%s"' % st
            elif 0x20000000 <= w < 0x20010000: tag = " <RAM>"
            elif 0x40000000 <= w < 0x50000000: tag = " <MMIO>"
            elif w < N: tag = " <code/data 0x%x>" % w
            return "  ; =0x%08x%s (pool@0x%x)" % (w, tag, pool)
    return ""

def disasm(addr, n=60, stop_on_ret=False):
    code = IMG[addr:addr + n * 4 + 16]
    cnt = 0
    for ins in md.disasm(code, addr):
        print("  %06x  %-10s %-7s %-24s%s" % (ins.address, ins.bytes.hex(),
              ins.mnemonic, ins.op_str, annotate(ins)))
        cnt += 1
        if cnt >= n: break
        if stop_on_ret and (ins.mnemonic == "pop" and "pc" in ins.op_str
                            or ins.mnemonic in ("bx",) and "lr" in ins.op_str):
            break

def find_func_start(addr):
    """Scan back for a push {...,lr} prologue (b5xx) aligned to 2."""
    a = addr & ~1
    for off in range(a, max(0, a-0x400), -2):
        hw = struct.unpack_from("<H", IMG, off)[0]
        if (hw & 0xff00) == 0xb500:   # push {..,lr}
            return off
    return None

if __name__ == "__main__":
    cmd = sys.argv[2] if len(sys.argv) > 2 else "ptr"
    if cmd == "ptr":
        for name, a in [("button_init",0x9348),("USBHID_Init",0x9358),
                        ("vUsbHidTask",0x9420),("vAuthF0F1Task",0x9368),
                        ("vMainBluetoothTask",0x9300)]:
            print("%-20s str@0x%04x  word-refs: %s"
                  % (name, a, [hex(x) for x in find_word(a)]))
    elif cmd == "dis":
        disasm(int(sys.argv[3],16), int(sys.argv[4]) if len(sys.argv)>4 else 60)
    elif cmd == "func":
        a = int(sys.argv[3],16)
        st = find_func_start(a)
        print("; func start for 0x%x -> %s" % (a, hex(st) if st else "?"))
        if st: disasm(st, int(sys.argv[4]) if len(sys.argv)>4 else 80, stop_on_ret=True)
    elif cmd == "ldrefs":
        # find code that pc-loads a given pool address holding target value
        target = int(sys.argv[3],16)
        for pooloff in find_word(target):
            # scan a window before the pool for ldr pc that resolves here
            for a in range(max(0,pooloff-0x400), pooloff, 2):
                for ins in md.disasm(IMG[a:a+4], a):
                    if ins.mnemonic=="ldr" and "pc" in ins.op_str:
                        try: imm=int(ins.op_str.split("#")[-1].rstrip("]"),0)
                        except: break
                        if ((a+4)&~3)+imm==pooloff:
                            print("  code 0x%06x loads pool 0x%x (=0x%x)"%(a,pooloff,target))
                    break
