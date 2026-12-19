# gatorclaw-ps4-flasher

[🇬🇧 English](README.md) · **🇩🇪 Deutsch**

Ein plattformübergreifendes (Linux / macOS / Windows 10-11) Firmware-Update-Tool
für den **Gator Claw** PS4-Controller mit Kabel (Zeroplus `0c12:57a8`),
nachgebaut (reverse-engineered) aus dem nur für Windows erhältlichen Hersteller-
Updater. Dazu eine vollständige Protokoll- und Firmware-Dokumentation sowie ein
**experimenteller** Turbo-/Dauerfeuer-Firmware-Mod.

> **Kurzfassung** — diese DS4-Protokoll-Klone frieren etwa 8 Minuten nach
> Sitzungsbeginn an der PS4 ein. Die Lösung des Herstellers ist ein Firmware-
> Update, das nur als Windows-`.exe` ausgeliefert wird. Dieses Repository ist
> eine saubere, betriebssystemunabhängige Neuimplementierung des Flash-Protokolls
> dieses Updaters — so lässt sich der Controller von jedem Betriebssystem aus
> aktualisieren, inklusive Notizen zur Funktionsweise.

---

## Das Problem, das es löst

Der Gator Claw gibt sich gegenüber der PS4 als DualShock 4 aus. Sonys eigene
Controller beantworten eine kryptografische **Authentifizierungs-Anfrage**;
Fremdhersteller-Pads bekommen eine etwa **8-minütige Schonfrist** und werden
danach von der Konsole eingefroren (das Pad bleibt angemeldet, reagiert aber
nicht mehr). Betroffene Produktionschargen wurden mit einem Firmware-Fehler rund
um diesen Handshake ausgeliefert, und der Hersteller veröffentlichte einen
**chargenspezifischen** Updater zur Behebung — allerdings nur als Windows-
Programm.

Dieses Projekt implementiert das **Nuvoton-ISP-über-HID**-Flash-Protokoll jenes
Updaters in portablem Python neu, sodass das Pad unter Linux, macOS oder Windows
aktualisiert werden kann. Zusätzlich dokumentiert es Protokoll und Firmware für
alle, die eigene Forschung oder Reparaturen durchführen möchten.

## Status & Sicherheit

- **Das Update mit dem Original-Image ist gut getestet** und macht genau
  dasselbe wie das Hersteller-Tool.
- **Ein fehlgeschlagener Flash ist wiederherstellbar, kein Totalschaden.** Der
  ISP-Bootloader liegt in einem separaten **LDROM**, das dieses Tool niemals
  beschreibt. Verhält sich ein APROM-Image fehlerhaft, geht man erneut in den
  Bootloader-Modus und flasht ein bekanntes, funktionierendes Image zurück. Das
  Tool fasst die **Config-/Lock-Bits** des Chips nie an.
- Nur auf **eigener Hardware** verwenden. Keine Gewährleistung — siehe `LICENSE`.

## Unterstützte Hardware

| Modus | USB-ID | Hinweise |
|-------|--------|----------|
| Normal (Gamepad) | `0c12:57a8` | ZEROPLUS "GATOR CLAW CONTROLLER - FOR USE WITH PS4" |
| ISP-Bootloader   | `0416:a316` | Nuvoton/Winbond "HID Transfer" — Update-Modus |

Der Mikrocontroller ist ein ARM Cortex-M (ARMv7-M) mit FreeRTOS. Dieses
Repository ist auf die **Charge 1034** zugeschnitten. Flashe **niemals** das
Image einer anderen Charge quer (z. B. "1035") — die Images unterscheiden sich,
und bei Verwechslungen wurden bereits unbrauchbar gewordene Pads gemeldet.

---

## Installation

```sh
python3 -m pip install hidapi
```

- **Windows 10/11** — `pip install hidapi`; für dieses Gerät sind keine
  Administratorrechte nötig.
- **macOS** — `pip3 install hidapi`; kein `sudo` nötig (nutzt den nativen
  IOHIDManager).
- **Linux** — `pip install hidapi`, **oder** darauf verzichten und den
  eingebauten `/dev/hidraw`-Fallback verwenden (mit `sudo` ausführen oder eine
  udev-Regel anlegen, die deinem Benutzer Zugriff auf das Gerät `0416:a316`
  gewährt).

## Ein Firmware-Image beschaffen (nicht enthalten)

**Firmware-Images werden hier nicht mitgeliefert** — sie sind der urheberrechtlich
geschützte Code des Herstellers. Du stellst dein eigenes Image bereit,
herausgelöst aus *deiner* Kopie des offiziellen Updaters für *deine* Charge. Die
Werkzeuge in `research/` erledigen das:

```sh
# 1. Die im Hersteller-Updater (.exe) eingebetteten Intel-HEX-Datensätze herauslösen
python3 research/carve_hex.py  1034-GATOR-CLAW-MARCH-2018.exe  fw1034.hex

# 2. Zu einem Roh-Image verflachen und dessen sum16 ausgeben (Plausibilitätsprüfung)
python3 research/flatten_sum.py  fw1034.hex  fw1034.bin
```

Für das Image der Charge 1034 ist die verflachte `sum16` gleich `0x6F3D`; der
Bootloader meldet diesen Wert nach einem erfolgreichen Flash zurück — genau damit
überprüft der Updater das Ergebnis.

## Verwendung

Versetze das Pad zuerst in den **Bootloader-Modus**: USB-Kabel abziehen, **L3**
(linken Stick drücken) **+ Steuerkreuz nach rechts** gedrückt halten und das USB-
Kabel *während des Haltens* einstecken. Es sollte sich als `0416:a316` anmelden.

```sh
python3 gatorclaw_update.py list                 # Pad + verwendetes HID-Backend/OS anzeigen
python3 gatorclaw_update.py probe                # nur lesen: fwver / devid / config
python3 gatorclaw_update.py flash fw1034.bin --yes
```

Danach das Pad **normal** (ohne gedrückte Tasten) abziehen und wieder einstecken,
damit es die neue Firmware startet.

`--backend hidapi|hidraw` erzwingt einen Transportweg; die Vorgabe wählt
automatisch (hidapi bevorzugt, hidraw als Linux-Fallback). `probe` schreibt
nichts.

---

## Funktionsweise

- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — das ISP-über-HID-Drahtprotokoll
  (Report-Rahmung, Prüfsumme, Paketnummern-Handshake, Befehlssatz, die
  `UPDATE_APROM`-Sequenz).
- [`docs/FIRMWARE.md`](docs/FIRMWARE.md) — das Innenleben der Firmware: Cortex-M-
  + FreeRTOS-Aufbau, der USB-HID-Task und die **vollständige DualShock-4-
  Eingabe-Report-Byte-/Bit-Zuordnung**.
- [`docs/TURBO.md`](docs/TURBO.md) — ein **experimenteller** Firmware-Mod, der pro
  Taste Turbo-/Dauerfeuer ermöglicht und das (funktionslose) Touchpad als
  Modifikator nutzt.

## Forschungswerkzeuge (`research/`)

| Datei | Zweck |
|-------|-------|
| `carve_hex.py`    | Löst die im Hersteller-`.exe` eingebetteten Intel-HEX-Firmware-Datensätze heraus. |
| `flatten_sum.py`  | Verflacht HEX → Roh-Image und berechnet `sum16`-Kandidaten. |
| `fw.py`           | Thumb-(Cortex-M)-Disassembler-Helfer mit Auflösung des Literal-Pools (capstone). |
| `build_turbo.py`  | Erzeugt das experimentelle, Turbo-gepatchte Image (keystone). |

Die Disassembler-/Patch-Werkzeuge benötigen `capstone` und `keystone-engine`
(`pip install capstone keystone-engine`).

---

## Rechtliches / Haftungsausschluss

Dies ist ein unabhängiges Interoperabilitäts- und Reparaturprojekt für Hardware,
die dir gehört. Es enthält **keine** Hersteller-Firmware und keine ausführbaren
Hersteller-Dateien — nur eigenen Code und Dokumentation, die ein Drahtprotokoll
beschreibt. „PlayStation", „PS4" und „DualShock" sind Marken von Sony Interactive
Entertainment; „Gator Claw" und „Zeroplus" gehören ihren jeweiligen Eigentümern.
Dieses Projekt steht in keiner Verbindung zu ihnen und wird von ihnen nicht
unterstützt. Bereitstellung wie besehen, ohne jede Gewährleistung; du bist selbst
dafür verantwortlich, was du auf deine Hardware flashst.
