#!/usr/bin/env python3
"""
gatorclaw_update.py -- cross-platform firmware updater for the Gator Claw PS4
controller (Zeroplus 0c12:57a8).  Runs on Linux, macOS and Windows 10/11.

It talks the Nuvoton ISP-over-HID protocol reverse-engineered from the official
Windows updater (1034-GATOR-CLAW-MARCH-2018.exe). The protocol is identical on
every OS; only the way we open the HID device differs, so this tool uses the
cross-platform `hidapi` library, with an automatic fallback to Linux /dev/hidraw.

--------------------------------------------------------------------------------
QUICK START
  1. Put the controller in BOOTLOADER mode:
       unplug it, hold  L3 (left-stick click) + Right on the D-pad,
       then plug the USB cable in WHILE holding. It enumerates as HID 0416:a316.
  2. Install the HID backend (one time):
       python3 -m pip install hidapi
  3. Probe (read-only, safe):
       python3 gatorclaw_update.py probe
  4. Flash:
       python3 gatorclaw_update.py flash fw1034.bin --yes
  5. Unplug and replug the pad NORMALLY (no buttons) to boot the new firmware.

PER-OS NOTES
  * Windows 10/11 : `pip install hidapi`. No admin rights needed for this HID
                    device. If Python can't find the DLL, `pip install hidapi`
                    ships it; otherwise install the "hidapi" release DLL on PATH.
  * macOS         : `pip3 install hidapi`. No sudo needed. (Apple Silicon and
                    Intel both fine; hidapi uses the native IOHIDManager.)
  * Linux         : `pip install hidapi`, OR rely on the built-in /dev/hidraw
                    fallback. Raw HID needs permission: run with sudo, or add a
                    udev rule (see --help-udev) so your user can access it.

SAFETY: the default-ish "probe" is read-only. "flash" requires --yes. A bad
flash is RECOVERABLE: re-enter bootloader mode (key combo above) and reflash a
known-good image -- the bootloader lives in separate LDROM and is not touched.
"""
import argparse, struct, sys, time, platform

VID_BOOT, PID_BOOT = 0x0416, 0xA316      # ISP bootloader (update mode)
VID_RUN,  PID_RUN  = 0x0C12, 0x57A8      # normal DS4-clone mode
RPT = 64                                  # HID report payload size (report id stripped)
EXPECT_SUM = 0x6F3D                       # sum16 of the stock 1034 image

CMD_UPDATE_APROM = 0xA0
CMD_READ_CONFIG  = 0xA2
CMD_ERASE_ALL    = 0xA3
CMD_SYNC_PACKNO  = 0xA4
CMD_GET_FWVER    = 0xA6
CMD_RUN_APROM    = 0xAB
CMD_CONNECT      = 0xAE
CMD_GET_DEVICEID = 0xB1
CMD_VERIFY       = 0xC8
CMD_COMMIT       = 0xC9

IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_LIN = platform.system() == "Linux"


# ---------------------------------------------------------------------------
# Transport layer: cross-platform (hidapi) with a Linux hidraw fallback.
# Each transport exposes write(payload64) and read(n, timeout_ms)->bytes.
# ---------------------------------------------------------------------------
class HidapiTransport:
    """Uses the `hidapi` package (import hid). Works on Win/mac/Linux."""
    backend = "hidapi"

    def __init__(self, hid_mod, dev):
        self._hid = hid_mod
        self.dev = dev
        try:
            self.dev.set_nonblocking(1)
        except Exception:
            pass

    @classmethod
    def available(cls):
        try:
            import hid  # noqa
            return True
        except Exception:
            return False

    @classmethod
    def find(cls, vid, pid):
        import hid
        try:
            infos = hid.enumerate(vid, pid)
        except Exception:
            infos = []
        return [(i.get("path"), i.get("product_string") or "") for i in infos]

    @classmethod
    def open(cls, vid, pid, path=None):
        import hid
        dev = hid.device()
        if path is not None:
            dev.open_path(path if isinstance(path, bytes) else path.encode())
        else:
            dev.open(vid, pid)
        return cls(hid, dev)

    def write(self, payload64):
        # Prepend report id 0x00 -> 65 bytes (required on Windows/macOS/Linux).
        self.dev.write(b"\x00" + bytes(payload64))

    def read(self, n, timeout_ms):
        data = self.dev.read(n, timeout_ms)   # returns list[int]; [] on timeout
        return bytes(data) if data else b""

    def close(self):
        try: self.dev.close()
        except Exception: pass


class HidrawTransport:
    """Linux-only fallback using /dev/hidrawN directly (no extra deps)."""
    backend = "hidraw"

    def __init__(self, path):
        import os
        self._os = os
        self.path = path
        self.fd = os.open(path, os.O_RDWR | getattr(os, "O_NONBLOCK", 0))

    @classmethod
    def available(cls):
        return IS_LIN

    @classmethod
    def find(cls, vid, pid):
        import glob, os
        hits = []
        for hp in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
            try:
                node = os.path.realpath(os.path.join(hp, "device"))
                for _ in range(8):
                    vf, pf = os.path.join(node, "idVendor"), os.path.join(node, "idProduct")
                    if os.path.exists(vf) and os.path.exists(pf):
                        if int(open(vf).read().strip(), 16) == vid and \
                           int(open(pf).read().strip(), 16) == pid:
                            hits.append(("/dev/" + os.path.basename(hp), "hidraw"))
                        break
                    node = os.path.dirname(node)
            except Exception:
                pass
        return hits

    @classmethod
    def open(cls, vid, pid, path=None):
        if path is None:
            found = cls.find(vid, pid)
            if not found:
                raise RuntimeError("no matching /dev/hidraw device")
            path = found[0][0]
        return cls(path)

    def write(self, payload64):
        self._os.write(self.fd, b"\x00" + bytes(payload64))

    def read(self, n, timeout_ms):
        import select
        r, _, _ = select.select([self.fd], [], [], timeout_ms / 1000.0)
        if not r:
            return b""
        try:
            return bytes(self._os.read(self.fd, n))
        except BlockingIOError:
            return b""

    def close(self):
        try: self._os.close(self.fd)
        except Exception: pass


def choose_transport(prefer=None):
    """Return the transport class to use. hidapi preferred (cross-platform)."""
    order = []
    if prefer == "hidraw":
        order = [HidrawTransport, HidapiTransport]
    elif prefer == "hidapi":
        order = [HidapiTransport, HidrawTransport]
    else:
        order = [HidapiTransport, HidrawTransport]
    for t in order:
        if t.available():
            return t
    return None


# ---------------------------------------------------------------------------
# ISP protocol (OS-independent) -- drives a transport.
# ---------------------------------------------------------------------------
class ISP:
    def __init__(self, transport):
        self.t = transport
        self.pkt = 1
        self.debug = False

    def close(self):
        self.t.close()

    @staticmethod
    def _sum16(payload):
        return sum(payload) & 0xFFFF

    def _send(self, cmd, data=b""):
        seq = self.pkt
        payload = bytearray(RPT)
        struct.pack_into("<II", payload, 0, cmd, seq)
        payload[8:8 + len(data)] = data
        chk = self._sum16(payload)
        self.t.write(payload)
        self.pkt += 1
        return chk, seq

    def _xfer(self, cmd, data=b"", read_timeout=5.0, check_seq=True):
        chk, seq = self._send(cmd, data)
        deadline = time.time() + read_timeout
        while time.time() < deadline:
            r = self.t.read(RPT, 100)
            if not r:
                continue
            r = bytes(r).ljust(RPT, b"\x00")
            rchk = struct.unpack_from("<H", r, 0)[0]
            rseq = struct.unpack_from("<I", r, 4)[0]
            if self.debug:
                print(f"    [dbg] cmd=0x{cmd:02X} seq={seq} -> rchk=0x{rchk:04X}"
                      f"(want 0x{chk:04X}) rseq={rseq}(want {self.pkt}) r[0:12]={r[:12].hex(' ')}")
            if rchk != chk:
                continue
            if check_seq and rseq != self.pkt:
                raise RuntimeError(f"PACKET-NUMBER DESYNC on cmd 0x{cmd:02X}: device returned "
                                   f"seq {rseq}, expected {self.pkt}. Replug into bootloader "
                                   f"mode for a fresh session and retry.")
            self.pkt += 1
            return r
        raise TimeoutError(f"no valid reply to cmd 0x{cmd:02X} (expected checksum 0x{chk:04X})")

    # read-only
    def sync(self):
        self._xfer(CMD_SYNC_PACKNO, struct.pack("<I", self.pkt), check_seq=False)
    def get_fwver(self):
        return self._xfer(CMD_GET_FWVER)[8]
    def get_deviceid(self):
        return struct.unpack_from("<I", self._xfer(CMD_GET_DEVICEID), 8)[0]
    def read_config(self):
        return self._xfer(CMD_READ_CONFIG)[8:16]
    def verify(self, start, length, read_timeout=20.0):
        r = self._xfer(CMD_VERIFY, struct.pack("<II", start, length), read_timeout=read_timeout)
        return struct.unpack_from("<H", r, 8)[0]
    def connect(self):
        self._xfer(CMD_CONNECT, check_seq=False)
    def erase_all(self, read_timeout=20.0):
        self._xfer(CMD_ERASE_ALL, read_timeout=read_timeout)

    # write path
    def update_aprom(self, image, start=0, progress=None):
        total = len(image)
        first = struct.pack("<II", start, total) + image[:48]
        r = self._xfer(CMD_UPDATE_APROM, first, read_timeout=20.0)
        off = 48
        while off < total:
            chunk = image[off:off + 56]
            r = self._xfer(0x00000000, chunk, read_timeout=20.0)
            off += len(chunk)
            if progress: progress(min(off, total), total)
        return struct.unpack_from("<H", r, 8)[0]

    def commit(self, length, sum16):
        self._xfer(CMD_COMMIT, struct.pack("<II", length, sum16), read_timeout=20.0)
    def run_aprom(self):
        self._send(CMD_RUN_APROM)


# ---------------------------------------------------------------------------
def _hidapi_hint():
    print("\n[!] The `hidapi` HID backend isn't installed.", file=sys.stderr)
    print("    Install it with:   python3 -m pip install hidapi", file=sys.stderr)
    if IS_LIN:
        print("    (On Linux you can also just run this tool with sudo to use the", file=sys.stderr)
        print("     built-in /dev/hidraw fallback -- no pip needed.)", file=sys.stderr)


def open_pad(prefer=None):
    """Return (ISP, transport_class, bootloader?) or (None, tclass, False)."""
    tclass = choose_transport(prefer)
    if tclass is None:
        _hidapi_hint()
        return None, None, False
    # bootloader first
    boot = tclass.find(VID_BOOT, PID_BOOT)
    if boot:
        path = boot[0][0]
        return ISP(tclass.open(VID_BOOT, PID_BOOT, path)), tclass, True
    run = tclass.find(VID_RUN, PID_RUN)
    if run:
        print("!! Pad found in NORMAL mode (0c12:57a8), not bootloader mode.", file=sys.stderr)
        print("   Unplug it, hold L3 (left-stick click) + Right on the D-pad,", file=sys.stderr)
        print("   then plug it in while holding, and re-run.", file=sys.stderr)
    return None, tclass, False


def cmd_list(args):
    tclass = choose_transport(args.backend)
    if tclass is None:
        _hidapi_hint(); sys.exit(2)
    print(f"[i] backend: {tclass.backend}   OS: {platform.system()}")
    for label, vid, pid in (("bootloader", VID_BOOT, PID_BOOT), ("normal", VID_RUN, PID_RUN)):
        found = tclass.find(vid, pid)
        if found:
            for path, name in found:
                print(f"  {label:10s} {vid:04x}:{pid:04x}  {name}  [{path}]")
        else:
            print(f"  {label:10s} {vid:04x}:{pid:04x}  (not present)")


def cmd_probe(args):
    isp, tclass, _boot = open_pad(args.backend)
    if not isp or not tclass:
        sys.exit("No Gator Claw bootloader (0416:a316) found. Put the pad in bootloader mode.")
    print(f"[+] connected via {tclass.backend} backend (bootloader 0416:a316)")
    isp.debug = args.debug
    try:
        isp.sync()
        print("[+] SYNC_PACKNO ok (comms + checksum echo verified)")
        print(f"[+] bootloader FW version : 0x{isp.get_fwver():02X}")
        print(f"[+] device id             : 0x{isp.get_deviceid():08X}")
        print(f"[+] config bytes          : {isp.read_config().hex(' ')}")
        if args.verify_len:
            print(f"[+] current APROM sum16   : 0x{isp.verify(0, args.verify_len):04X}")
        print("\nRead-only probe complete. Nothing was written.")
    finally:
        isp.close()


def cmd_flash(args):
    image = open(args.image, "rb").read()
    img_sum = sum(image) & 0xFFFF
    print(f"[i] image {args.image}: {len(image)} bytes, sum16=0x{img_sum:04X}")
    if not (0 < len(image) <= 0x9600) and not args.force:
        sys.exit(f"image size {len(image)} bytes looks wrong; refusing (use --force to override)")
    if img_sum != EXPECT_SUM:
        print(f"[i] note: sum16 0x{img_sum:04X} != stock 0x{EXPECT_SUM:04X} (expected for a patched image)")
    if not args.yes:
        sys.exit("refusing to write without --yes")
    isp, tclass, _boot = open_pad(args.backend)
    if not isp or not tclass:
        sys.exit("No Gator Claw bootloader (0416:a316) found.")
    print(f"[+] connected via {tclass.backend} backend (bootloader 0416:a316)")
    isp.debug = args.debug
    try:
        isp.connect();  print("[+] CONNECT (0xAE) ok")
        isp.sync();     print("[+] sync ok")
        print(f"[+] fwver 0x{isp.get_fwver():02X}  devid 0x{isp.get_deviceid():08X}  cfg {isp.read_config().hex(' ')}")
        isp.pkt = 1
        isp.connect(); isp.sync()
        if args.erase:
            print("[+] ERASE_ALL (0xA3) ..."); isp.erase_all(); print("[+] erase ok")
        print("[+] UPDATE_APROM ...")
        def prog(done, tot):
            sys.stdout.write(f"\r    {done}/{tot} bytes ({100*done//tot}%)"); sys.stdout.flush()
        s = isp.update_aprom(image, progress=prog); print()
        print(f"[+] device programmed-APROM sum16 = 0x{s:04X} (image sum16 0x{img_sum:04X})")
        if s != img_sum:
            sys.exit("PROGRAM MISMATCH -- do NOT unplug; just re-run flash. (APROM is re-flashable.)")
        print("[+] PROGRAM OK: new firmware verified in APROM.")
        if args.commit:
            isp.commit(len(image), img_sum); print("[+] commit (0xC9) sent")
        if args.run:
            isp.run_aprom(); print("[+] RUN_APROM (0xAB) sent")
        print("\nDONE. Unplug the controller and replug it NORMALLY (no buttons held)")
        print("so it boots the new firmware.")
    finally:
        isp.close()


def main():
    ap = argparse.ArgumentParser(
        description="Cross-platform (Linux/macOS/Windows) Gator Claw PS4 firmware updater")
    ap.add_argument("--backend", choices=["hidapi", "hidraw"], default=None,
                    help="force a HID backend (default: auto; hidapi preferred)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("list", help="list connected Gator Claw devices + backend/OS")
    pl.set_defaults(func=cmd_list)

    pp = sub.add_parser("probe", help="read-only: confirm comms, show fwver/devid/config (SAFE)")
    pp.add_argument("--verify-len", type=lambda x: int(x, 0), default=0,
                    help="bytes of APROM to checksum (0 = skip)")
    pp.add_argument("--debug", action="store_true")
    pp.set_defaults(func=cmd_probe)

    pf = sub.add_parser("flash", help="WRITE firmware (destructive; needs --yes)")
    pf.add_argument("image", help="flat firmware image, e.g. fw1034.bin")
    pf.add_argument("--yes", action="store_true", help="actually write")
    pf.add_argument("--commit", action="store_true", help="send vendor 0xC9 seal (usually not needed)")
    pf.add_argument("--run", action="store_true", help="send RUN_APROM (0xAB) to reboot into new fw")
    pf.add_argument("--erase", action="store_true", help="send CMD_ERASE_ALL (0xA3) first")
    pf.add_argument("--force", action="store_true", help="flash even with an odd-size image")
    pf.add_argument("--debug", action="store_true")
    pf.set_defaults(func=cmd_flash)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
