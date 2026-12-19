# Experimental: touchpad-modifier turbo-fire mod

> **Status: EXPERIMENTAL / UNVERIFIED.** This is a work-in-progress firmware
> patch. The current build has **not** been confirmed to boot and run on real
> hardware — treat it as a reference design, not a finished mod. A bad APROM is
> recoverable by reflashing a stock image (see the main README), but only flash
> this if you understand and accept that risk on your own hardware.

## Idea

The Gator Claw's "touchpad" is a plain clickable button with no touch surface,
so it makes an ideal **turbo modifier** — repurposing it costs you nothing
in-game.

**Modifier model:**

1. **Hold the touchpad** to enter programming mode.
2. While holding, **tap** any face button (Square/Cross/Circle/Triangle) or
   shoulder (L1/R1/L2/R2) to toggle it into the *armed* set (rising-edge, so
   holding doesn't flicker it).
3. **Release** the touchpad — armed buttons now auto-fire whenever pressed; the
   set persists.
4. **Clear** the set by holding the touchpad with no buttons for ~90 frames.
5. The touchpad's own click is suppressed from the report while it is held as
   the modifier.

Auto-fire blanks an armed button's bit on 4 of every 8 report frames (~50% duty,
rate ≈ report-rate ÷ 8).

## How the patch works

All logic operates on the **output report bytes** produced by `0x774c` (see
[`FIRMWARE.md`](FIRMWARE.md)), so it never touches the DS4 auth task.

1. **Carve state RAM** by lowering the initial MSP (`vector[0]`) from
   `0x20004AC8` to `0x20004AB8`, reserving 16 bytes at the top of the main stack.
   This is safe because FreeRTOS tasks run on their own PSP stacks and the MSP
   never climbs above its reset value. State layout at `0x20004AB8`:
   `armed4, armed5, frame, clear_timer, prev4, prev5, magic(0x5A5A)`.
2. **Append** a `wrapper` + `turbo_apply` routine in the free (erased) tail of
   the last flash page (`0x9528`).
3. **Retarget** `vUsbHidTask`'s `bl 0x774c` call to the wrapper. The wrapper
   calls the original report-assembly, then post-processes the buffer, then
   returns — a one-instruction, trivially reversible hook.
4. **Recompute** the image `sum16` (the flasher verifies the device echo against
   the image's own sum, not a hard-coded constant).

See [`../research/build_turbo.py`](../research/build_turbo.py) for the full
annotated Thumb-2 source and the exact byte patches; it self-verifies by
disassembling the assembled output.

## Build

```sh
pip install capstone keystone-engine
python3 research/build_turbo.py  fw1034.bin  fw1034_turbo.bin
```

## Known open questions

- **Boot:** the first on-hardware test did not re-enumerate after flashing;
  cause not yet isolated (candidates: a boot-time side effect, the hook, or the
  state-RAM carve). Needs debugging before this can be called working.
- **Rate:** the auto-fire rate depends on the firmware's report loop frequency,
  which was not pinned down statically. If it feels too fast/slow, adjust the
  `cmp #4` / `and #7` duty constants in `build_turbo.py` and rebuild.
