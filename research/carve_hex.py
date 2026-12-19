import re, sys

data = open(sys.argv[1], "rb").read()
# Intel HEX records as ASCII: ':' LL AAAA TT ...DD CC  (hex), terminated by CR/LF
rec = re.compile(rb':[0-9A-Fa-f]{10,}')
recs = [m.group(0) for m in rec.finditer(data)]
print("raw regex records:", len(recs))

def valid(r):
    try:
        b = bytes.fromhex(r[1:].decode())
    except Exception:
        return False
    if len(b) < 5: return False
    ln = b[0]
    if len(b) != ln + 5: return False
    return (sum(b) & 0xFF) == 0

good = [r for r in recs if valid(r)]
print("checksum-valid records:", len(good))
types = {}
data_bytes = 0
addrs = []
for r in good:
    b = bytes.fromhex(r[1:].decode())
    t = b[3]
    types[t] = types.get(t, 0) + 1
    if t == 0:
        data_bytes += b[0]
        addrs.append((b[1] << 8) | b[2])
print("types:", {hex(k): v for k, v in sorted(types.items())})
print("data payload bytes:", data_bytes)
if addrs:
    print("data addr range: 0x%04x .. 0x%04x" % (min(addrs), max(addrs)))
out = sys.argv[2]
open(out, "wb").write(b"\r\n".join(good) + b"\r\n")
print("wrote", out, "(", len(good), "records )")
