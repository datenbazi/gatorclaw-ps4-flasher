#!/usr/bin/env python3
"""Build a turbo-patched Gator Claw firmware image.
  argv[1] = stock fw1034.bin   argv[2] = out fw1034_turbo.bin
Patch summary:
  * lower initial MSP (vector[0]) 0x20004AC8 -> 0x20004AB8, carving 16 B of
    guaranteed-free SRAM at 0x20004AB8 for turbo state (tasks use PSP; MSP
    never climbs above its init value).
  * append wrapper + turbo_apply at CODE_BASE (0x9528) in the already-erased
    tail of the last flash page (free through 0x95FF).
  * retarget vUsbHidTask's `bl 0x774c` at 0x83A0 to the wrapper.
Turbo = modifier model: hold touchpad (report byte6 bit1) to program; tapping a
face (byte4 b4-7) or shoulder (byte5 b0-3) button toggles it into the armed set
(rising-edge). Armed buttons auto-fire (~31 Hz: blanked on 4 of every 8 frames).
Hold touchpad with no buttons ~90 frames to clear the set. Touchpad click is
suppressed from the report while held so games don't see it.
"""
import sys, struct
from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB, KS_MODE_LITTLE_ENDIAN
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

STOCK, OUT = sys.argv[1], sys.argv[2]
img = bytearray(open(STOCK, "rb").read())

CODE_BASE = 0x9528          # free flash (last erased page tail)
HOOK_ADDR = 0x83A0          # the `bl 0x774c` in vUsbHidTask
TARGET    = 0x774C          # original report-assembly fn
STATE     = 0x20004AB8      # carved SRAM for turbo state
MSP_OLD   = 0x20004AC8
MSP_NEW   = 0x20004AB8

# state layout at STATE: +0 armed4(byte4 mask) +1 armed5(byte5 mask)
#   +2 frame +3 clear_timer +4 prev4 +5 prev5 +6..7 magic(0x5A5A)
asm = f"""
wrapper:
    push   {{r0, lr}}
    bl     #0x{TARGET:X}
    ldr    r0, [sp, #0]
    bl     turbo_apply
    pop    {{r0, pc}}

turbo_apply:
    push   {{r4, r5, r6, r7, lr}}
    mov    r7, r0                 /* r7 = report buffer */
    movw   r3, #0x{STATE & 0xFFFF:X}
    movt   r3, #0x{STATE >> 16:X} /* r3 = state base */
    /* lazy init on first run (magic) */
    ldrh   r0, [r3, #6]
    movw   r1, #0x5A5A
    cmp    r0, r1
    beq    inited
    movs   r0, #0
    strb   r0, [r3, #0]
    strb   r0, [r3, #1]
    strb   r0, [r3, #2]
    strb   r0, [r3, #3]
    strb   r0, [r3, #4]
    strb   r0, [r3, #5]
    strh   r1, [r3, #6]
inited:
    ldrb   r4, [r7, #4]           /* b4 (face/dpad) */
    ldrb   r5, [r7, #5]           /* b5 (shoulders/etc) */
    ldrb   r6, [r7, #6]           /* b6 (touchpad/PS/counter) */
    and    r0, r4, #0xF0          /* p4 = pressed face bits */
    and    r1, r5, #0x0F          /* p5 = pressed shoulder bits */
    tst    r6, #2                 /* touchpad held? */
    beq    fire
    /* ---- programming mode ---- */
    ldrb   r2, [r3, #4]           /* prev4 */
    bic    r2, r0, r2             /* newly4 = p4 & ~prev4 */
    ldrb   r6, [r3, #0]           /* armed4 */
    eor    r6, r6, r2
    strb   r6, [r3, #0]
    ldrb   r2, [r3, #5]           /* prev5 */
    bic    r2, r1, r2             /* newly5 = p5 & ~prev5 */
    ldrb   r6, [r3, #1]           /* armed5 */
    eor    r6, r6, r2
    strb   r6, [r3, #1]
    orrs   r2, r0, r1             /* any button pressed? */
    bne    ct_reset
    ldrb   r6, [r3, #3]           /* clear_timer++ */
    adds   r6, r6, #1
    strb   r6, [r3, #3]
    cmp    r6, #90
    blo    prog_done
    movs   r6, #0                 /* long empty-hold -> clear armed set */
    strb   r6, [r3, #0]
    strb   r6, [r3, #1]
    strb   r6, [r3, #3]
    b      prog_done
ct_reset:
    movs   r6, #0
    strb   r6, [r3, #3]
prog_done:
    ldrb   r6, [r7, #6]           /* suppress touchpad click from report */
    bic    r6, r6, #2
    strb   r6, [r7, #6]
    b      save_prev
fire:
    movs   r6, #0
    strb   r6, [r3, #3]           /* clear_timer = 0 */
save_prev:
    strb   r0, [r3, #4]           /* prev4 = p4 */
    strb   r1, [r3, #5]           /* prev5 = p5 */
    /* ---- apply auto-fire on the off phase ---- */
    ldrb   r6, [r3, #2]           /* frame++ */
    adds   r6, r6, #1
    strb   r6, [r3, #2]
    and    r6, r6, #7
    cmp    r6, #4
    bhs    done                   /* frames 4..7: leave pressed */
    ldrb   r2, [r3, #0]           /* armed4 -> blank those bits in b4 */
    bic    r4, r4, r2
    strb   r4, [r7, #4]
    ldrb   r2, [r3, #1]           /* armed5 -> blank those bits in b5 */
    bic    r5, r5, r2
    strb   r5, [r7, #5]
done:
    pop    {{r4, r5, r6, r7, pc}}
"""

ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB | KS_MODE_LITTLE_ENDIAN)
code, _ = ks.asm(asm, CODE_BASE)
code = bytes(code)
end = CODE_BASE + len(code)
print(f"[i] turbo code: {len(code)} bytes  @0x{CODE_BASE:X}..0x{end:X}")
assert end <= 0x9600, f"code overruns free page (ends 0x{end:X} > 0x9600)"

# assemble the hook (retarget the bl at HOOK_ADDR to the wrapper)
hook, _ = ks.asm(f"bl #0x{CODE_BASE:X}", HOOK_ADDR)
hook = bytes(hook)
assert len(hook) == 4, f"hook not 4 bytes: {hook.hex()}"

# --- apply patches ---
# 1) grow image to hold the code, pad with 0xFF (erased flash)
if len(img) < end:
    img += b"\xFF" * (end - len(img))
img[CODE_BASE:CODE_BASE + len(code)] = code
# 2) lower MSP in vector[0]
assert struct.unpack_from("<I", img, 0)[0] == MSP_OLD, "vector[0] != expected MSP"
struct.pack_into("<I", img, 0, MSP_NEW)
# 3) retarget the bl
orig = bytes(img[HOOK_ADDR:HOOK_ADDR + 4])
assert orig == bytes.fromhex("fff7d4f9"), f"hook site changed: {orig.hex()}"
img[HOOK_ADDR:HOOK_ADDR + 4] = hook

open(OUT, "wb").write(img)
s = sum(img) & 0xFFFF
print(f"[i] out {OUT}: {len(img)} bytes  sum16=0x{s:04X}")
print(f"[i] hook @0x{HOOK_ADDR:X}: {orig.hex()} -> {hook.hex()}")

# --- self-verify: disassemble the injected code + hook + reset vector ---
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
print("\n--- injected code ---")
for ins in md.disasm(code, CODE_BASE):
    print("  %06x  %-10s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
print("--- retargeted hook ---")
for ins in md.disasm(hook, HOOK_ADDR):
    print("  %06x  %-10s %s %s" % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
print("--- new vector[0] (MSP) = 0x%08X ---" % struct.unpack_from("<I", img, 0)[0])
