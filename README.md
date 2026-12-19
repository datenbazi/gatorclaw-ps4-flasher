# gatorclaw-ps4-flasher

**🇬🇧 English** · [🇩🇪 Deutsch](README.de.md)

A cross-platform (Linux / macOS / Windows 10-11) firmware updater for the
**Gator Claw** wired PS4 controller (Zeroplus `0c12:57a8`), reverse-engineered
from the vendor's Windows-only updater. Plus full protocol/firmware
documentation and an **experimental** turbo-fire firmware mod.

> **TL;DR** — these DS4-protocol clones freeze ~8 minutes into a PS4 session.
> The manufacturer's fix is a firmware update shipped as a Windows `.exe`. This
> repo is a clean, OS-independent reimplementation of that updater's flashing
> protocol, so you can update the pad from any OS, plus notes on how it all works.

---

## The problem it solves

The Gator Claw presents itself to the PS4 as a DualShock 4. Sony's controllers
answer a cryptographic **auth challenge**; third-party pads are given an ~8
minute *grace period* and then their input is frozen by the console (the pad
stays enumerated, but stops responding). Affected batches shipped with a
firmware bug around this handshake, and the vendor released a **batch-specific**
updater to fix it — but only as a Windows executable.

This project reimplements that updater's **Nuvoton ISP-over-HID** flashing
protocol in portable Python so the pad can be updated from Linux, macOS or
Windows, and documents the protocol and firmware for anyone doing their own
research or repair.

## Status & safety

- **Updating with the stock image is well-tested** and does the same thing the
  vendor tool does.
- **A bad flash is recoverable, not a brick.** The ISP bootloader lives in a
  separate **LDROM** that this tool never writes. If an APROM image misbehaves,
  re-enter bootloader mode and reflash a known-good image. The tool never
  touches the chip **config/lock bits**.
- Use on **your own hardware**. No warranty — see `LICENSE`.

## Supported hardware

| Mode | USB ID | Notes |
|------|--------|-------|
| Normal (gamepad) | `0c12:57a8` | ZEROPLUS "GATOR CLAW CONTROLLER - FOR USE WITH PS4" |
| ISP bootloader   | `0416:a316` | Nuvoton/Winbond "HID Transfer" — update mode |

The MCU is an ARM Cortex-M (ARMv7-M) running FreeRTOS. This repo targets the
**batch 1034** firmware. **Do not** cross-flash another batch's image (e.g.
"1035") — the images differ and mismatches have been reported to brick pads.

---

## Install

```sh
python3 -m pip install hidapi
```

- **Windows 10/11** — `pip install hidapi`; no admin rights needed for this device.
- **macOS** — `pip3 install hidapi`; no `sudo` needed (uses native IOHIDManager).
- **Linux** — `pip install hidapi`, **or** skip it and use the built-in
  `/dev/hidraw` fallback (run with `sudo`, or add a udev rule granting your user
  access to the `0416:a316` device).

## Getting a firmware image (not included)

**Firmware images are not distributed here** — they are the manufacturer's
copyrighted code. You supply your own, carved from *your* copy of the official
updater for *your* batch. The `research/` tools do this:

```sh
# 1. carve the Intel-HEX records embedded in the vendor updater .exe
python3 research/carve_hex.py  1034-GATOR-CLAW-MARCH-2018.exe  fw1034.hex

# 2. flatten to a raw image and print its sum16 (sanity check)
python3 research/flatten_sum.py  fw1034.hex  fw1034.bin
```

For the batch-1034 image the flattened `sum16` is `0x6F3D`; the bootloader
echoes this value back after a good flash, which is how the updater verifies it.

## Usage

Put the pad in **bootloader mode** first: unplug it, hold **L3** (left-stick
click) **+ Right on the D-pad**, and plug the USB cable in *while holding*. It
should enumerate as `0416:a316`.

```sh
python3 gatorclaw_update.py list                 # show pad + which HID backend/OS
python3 gatorclaw_update.py probe                # read-only: fwver / devid / config
python3 gatorclaw_update.py flash fw1034.bin --yes
```

Then unplug and replug the pad **normally** (no buttons held) so it boots the
new firmware.

`--backend hidapi|hidraw` forces a transport; the default auto-selects (hidapi
preferred, hidraw as a Linux fallback). `probe` writes nothing.

---

## How it works

- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — the ISP-over-HID wire protocol
  (report framing, checksum, packet-number handshake, command set, the
  `UPDATE_APROM` sequence).
- [`docs/FIRMWARE.md`](docs/FIRMWARE.md) — the firmware internals: Cortex-M +
  FreeRTOS layout, the USB HID task, and the **full DualShock-4 input-report
  byte/bit map**.
- [`docs/TURBO.md`](docs/TURBO.md) — an **experimental** firmware mod that adds
  per-button turbo/rapid-fire using the (non-functional) touchpad as a modifier.

## Research tooling (`research/`)

| File | What it does |
|------|--------------|
| `carve_hex.py`    | Extract the Intel-HEX firmware records embedded in the vendor `.exe`. |
| `flatten_sum.py`  | Flatten HEX → raw image and compute `sum16` candidates. |
| `fw.py`           | Thumb (Cortex-M) disassembly helper with literal-pool resolution (capstone). |
| `build_turbo.py`  | Build the experimental turbo-patched image (keystone). |

The disassembly/patch tools need `capstone` and `keystone-engine`
(`pip install capstone keystone-engine`).

---

## Legal / disclaimer

This is an independent interoperability and repair project for hardware you own.
It contains **no** manufacturer firmware or executables — only original code and
documentation describing a wire protocol. "PlayStation", "PS4" and "DualShock"
are trademarks of Sony Interactive Entertainment; "Gator Claw" and "Zeroplus"
belong to their respective owners. This project is not affiliated with or
endorsed by any of them. Provided as-is, with no warranty; you are responsible
for anything you flash to your hardware.
