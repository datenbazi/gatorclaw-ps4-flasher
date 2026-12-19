import sys

# Flatten carved Intel HEX (data records only) into a flat image.
recs = open(sys.argv[1], "rb").read().split(b"\r\n")
mem = {}
ext = 0
for r in recs:
    r = r.strip()
    if not r.startswith(b":"):
        continue
    b = bytes.fromhex(r[1:].decode())
    ln, addr, typ = b[0], (b[1] << 8) | b[2], b[3]
    data = b[4:4 + ln]
    if typ == 0:
        for i, v in enumerate(data):
            mem[ext + addr + i] = v
    elif typ == 4:
        ext = ((data[0] << 8) | data[1]) << 16
    elif typ == 2:
        ext = ((data[0] << 8) | data[1]) << 4

lo, hi = min(mem), max(mem)
size = hi - lo + 1
img = bytearray(b"\xff" * size)          # unwritten = 0xFF (flash erased state)
img0 = bytearray(b"\x00" * size)         # alt: pad with 0x00
for a, v in mem.items():
    img[a - lo] = v
    img0[a - lo] = v
print("addr lo=0x%x hi=0x%x size=%d (0x%x)  written=%d bytes" % (lo, hi, size, size, len(mem)))

def sum16(buf):
    return sum(buf) & 0xFFFF

print("sum16 over written bytes only      : 0x%04x" % (sum(mem.values()) & 0xFFFF))
print("sum16 span padded 0xFF             : 0x%04x" % sum16(img))
print("sum16 span padded 0x00             : 0x%04x" % sum16(img0))
for fsz in (0x4000,0x4800,0x8000,0x9000,0x9800,0xA000,0xC000,0xE000,0x10000):
    if fsz >= size:
        pad = img0 + b"\x00" * (fsz - size)
        padf = img0 + b"\xff" * (fsz - size)
        print("sum16 APROM=0x%05x pad00=0x%04x  pad(tail 0xff)=0x%04x"
              % (fsz, sum16(pad), sum16(padf)))
open(sys.argv[2], "wb").write(img0)
print("wrote flat image (0x00-padded span) ->", sys.argv[2])
