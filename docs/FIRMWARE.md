# Gator Claw firmware internals (batch 1034)

Notes from statically reversing the batch-1034 application image (the APROM
payload carved from the vendor updater). Addresses are image offsets with the
image loaded at `0x0`; all code is **Thumb-2**.

## Architecture

- **ARM Cortex-M (ARMv7-M)** — confirmed by use of `bfi` / `ubfx` / `movw` /
  `movt` / `.w` wide encodings, which ARMv7-M has and Cortex-M0 does not.
- **FreeRTOS** — task names and scheduler strings are present:
  `vUsbHidTask`, `vAuthF0F1Task`, `vMainBluetoothTask`, `IDLE`, `Tmr Svc`.
- Vector table at `0x0`: `vector[0]` = initial MSP (`0x20004AC8`), `vector[4]` =
  reset (`0x9399`, Thumb). SRAM is at `0x20000000`; MMIO at `0x400Cxxxx`.

## Tasks of interest

| string @ | task | role |
|---------:|------|------|
| `button_init()` | — | button GPIO init |
| `USBHID_Init()` | — | HID interface init |
| `vUsbHidTask` | `0x8378` | build & send the DS4 input report each frame |
| `vAuthF0F1Task` / `usbauth_replyF1()` | `0x8…` | **DS4 auth handshake** — do not touch |

`vUsbHidTask` (`0x8378`) loops: wait for an event → `0x774c` (assemble report,
`r0` = report buffer) → `0x8008` (copy 64 bytes to the USB endpoint FIFO) →
small housekeeping → repeat. The report buffer lives at SRAM `0x20004691`
(`0x20004690` holds the report-ID byte `0x01` that is prepended on send).

## DualShock-4 input report map

`0x774c` fills the report byte-by-byte at base `sb` (= the buffer pointer). Byte
offsets are **relative to the buffer** (`0x20004691`); the USB send prepends the
report-ID byte, so wire byte *N+1* = buffer byte *N*.

| byte | contents |
|-----:|----------|
| 0 | Left stick X (12-bit ADC → 8-bit, `>>4`) |
| 1 | Left stick Y |
| 2 | Right stick X |
| 3 | Right stick Y |
| 4 | `b4`=Square `b5`=Cross `b6`=Circle `b7`=Triangle; `b0..3` = D-pad hat (4-direction → hat lookup) |
| 5 | `b0`=L1 `b1`=R1 `b2`=L2 `b3`=R2 `b4`=Share `b5`=Options `b6`=L3 `b7`=R3 |
| 6 | `b0`=PS, **`b1` = touchpad click (`0x02`)**, `b2..7` = report counter |
| 7 | L2 analog |
| 8 | R2 analog |
| 9.. | gyro/accel/touch (mostly zero on this clone) |

Each button source is an active-low debounced RAM variable; `0x774c` writes the
resulting bits into the output report. Because turbo/remap logic can operate on
these **output bytes**, a mod never needs to touch the button-source code or the
auth task.

## Why modding is low-risk here

- **No firmware signature.** The only integrity check is the additive `sum16`
  the bootloader echoes; a patched image just carries its own sum.
- **Auth is isolated.** The DS4 handshake is a separate task; report-level mods
  (turbo, remap) do not go near it, so PS4 compatibility is unaffected.
- **Recoverable.** The ISP bootloader is in separate LDROM; reflashing a stock
  image restores a bad APROM, as long as config/lock bits are left alone.
