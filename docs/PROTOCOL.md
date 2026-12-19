# Gator Claw ISP-over-HID flashing protocol

Reverse-engineered from the official batch-1034 updater. The controller MCU is a
Nuvoton/Winbond ARM Cortex-M part; in update mode it runs the standard Nuvoton
**ISP (In-System Programming) bootloader** exposed over USB HID as `0416:a316`.

## Transport

- Fixed **64-byte HID reports**, report ID `0` (unnumbered). On the wire a write
  is 65 bytes: a leading `0x00` report-ID byte followed by the 64-byte payload.
- Every request payload is:

  | offset | size | field |
  |-------:|-----:|-------|
  | 0 | 4 | `cmd` (u32 LE) |
  | 4 | 4 | `packetNo` (u32 LE) |
  | 8 | .. | command data (zero-padded to 64) |

- **Checksum** = `sum(all 64 payload bytes) & 0xFFFF`.
- The device **reply** (64 bytes):

  | offset | size | field |
  |-------:|-----:|-------|
  | 0 | 2 | echoed checksum |
  | 4 | 4 | echoed `packetNo` |
  | 8 | .. | command result |

  A valid reply echoes **both** the checksum and the expected packet number.

## Packet-number handshake (the tricky bit)

`packetNo` starts at **1**. The counter advances by **two per command**: the
vendor tool increments it once when building the request and again in its
response handler. So the host sends sequence numbers `1, 3, 5, …` and the device
echoes `2, 4, 6, …` (i.e. `sent + 1`). A flasher that only increments once will
desync and have its `UPDATE_APROM` packets silently dropped (reads are not
sequence-checked, so a read-only probe still *looks* fine).

`CMD_CONNECT` and `CMD_SYNC_PACKNO` (re)establish the counter, so the sequence
echo is not enforced on those.

## Session unlock

`CMD_CONNECT (0xAE)` must be sent **before** any write: it unlocks the ISP write
session. Without it, reads work but writes are silently ignored (the APROM is
not even erased).

## Command set

| cmd | name | data in | result |
|----:|------|---------|--------|
| `0xAE` | CONNECT | — | unlocks write session |
| `0xA4` | SYNC_PACKNO | `packetNo` u32 | resyncs counter |
| `0xA6` | GET_FWVER | — | bootloader version byte at reply[8] (observed `0x26`) |
| `0xB1` | GET_DEVICEID | — | device id u32 at reply[8] (observed `0x00845321`) |
| `0xA2` | READ_CONFIG | — | 8 config bytes at reply[8] (observed `7d ff fe ff ff ff ff ff`) |
| `0xA3` | ERASE_ALL | — | mass-erase APROM (not needed; UPDATE self-erases) |
| `0xA0` | UPDATE_APROM | see below | programs APROM |
| `0xC8` | VERIFY | `start`,`len` | reply[8] = checksum (see caveat) |
| `0xC9` | COMMIT | `len`,`sum16` | optional seal |
| `0xAB` | RUN_APROM | — | reboot into application firmware |

## UPDATE_APROM sequence

1. **First packet**, `cmd = 0xA0`, data = `[startAddr u32][totalLen u32][first 48 image bytes]`.
2. **Continuation packets**, `cmd = 0x00000000`, data = next **56** image bytes each.
3. The APROM self-erases as part of the update (a separate `ERASE_ALL` is not
   required).

### Success signal

On this bootloader (version `0x26`) the **programmed-APROM checksum is returned
inline at reply[8] of the final `UPDATE_APROM` reply**, and equals `sum16(image)`
on success (`0x6F3D` for the stock batch-1034 image).

**Caveat:** the standalone `VERIFY (0xC8)` command on this bootloader version
does *not* return the APROM checksum — it echoes config (observed `0xFF7D`). Do
not use it as the success test; use the inline checksum from `UPDATE_APROM`.

## Read timeouts

Commands `0xA0`, `0xA3`, `0xC3` use a long (~20 s) read timeout; everything else
~5 s.
