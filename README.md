# ThinkNode M7: ExpressLRS + Meshtastic

Local integration project for the ESP32-S3 / LR1110 / CH390D ThinkNode M7. It builds an Ethernet-controlled ExpressLRS v3 transmitter beside Meshtastic, with a shared partition table and an ESP32-S3 bootloader that switches applications after three quick power cycles.

**Firmware builds and packages, but nothing has been tested on hardware.** See [BUILD-STATUS.md](BUILD-STATUS.md) for build results and the required PlatformIO environment.

## Web Flasher
https://akceptor.github.io/m7-elrs/

## Sources and layout

`sources.json` pins ExpressLRS to `Akceptor/ElrsDual` v3.6.3 base revision `288efe1acf223e479f81349d68dda5505135301a` and Meshtastic to `Akceptor/meshtastic_firmware` revision `1b6fd3a06cf8c28494792a61dbfa3e32ce746cde` (`develop-2.7.26`). Patches modify those exact revisions; overlays add board-specific files. Preparation creates independent disposable checkouts under ignored `build/` and leaves sibling repositories unchanged.

`bootloader/` adapts the ElrsDual slot-switch hook for S3, using ESP-IDF 4.4.5 through pinned PlatformIO packages. All applications receive the same root `partitions.csv`:

| Contents | Offset | Size |
| --- | --- | --- |
| Shared NVS | `0x9000` | `0x5000` |
| OTA selection | `0xe000` | `0x2000` |
| Meshtastic (`app0`) | `0x10000` | `0x2f0000` |
| Meshtastic LittleFS (`spiffs`) | `0x300000` | `0x100000` |
| ExpressLRS (`app1`) | `0x400000` | `0x300000` |
| ExpressLRS SPIFFS (`elrsfs`) | `0x700000` | `0x40000` |
| Boot counter (`slotctr`) | `0x740000` | `0x1000` |

Meshtastic's existing NVS, OTA metadata, and filesystem offsets stay in place. The old firmware must already use those offsets; inspect its partition table before installation. A backup is still required.

## Build and test

Install PlatformIO Core 6 and a host C/C++ compiler, and make `pio` available on PATH. Python 3.9 or newer runs the integration tooling; use a Python version supported by PlatformIO for its own environment. Set `M7_PIO=/absolute/path/to/pio` when it is installed outside PATH.

```sh
python3 -m unittest discover -s tests -v
python3 tools/m7.py prepare --local-root ..
python3 tools/m7.py build elrs
python3 tools/m7.py build meshtastic
python3 tools/m7.py build bootloader
python3 tools/m7.py package
```

Preparation prefers sibling `ElrsDual` and `meshtastic_firmware` repositories; without local copies it clones the SSH URLs in `sources.json`. Network access is still needed for frameworks, toolchains and libraries. Build logs are `build/elrs.log`, `build/meshtastic.log`, and `build/bootloader.log`.

Preparation refuses to overwrite local changes. When changing this project's patches or overlays, move the corresponding `build/<source>` directory **and** `build/<source>.prepared.json` marker aside, then prepare again. For example, after changing ELRS:

```sh
mv build/expresslrs build/expresslrs-old
mv build/expresslrs.prepared.json build/expresslrs-old.prepared.json
python3 tools/m7.py prepare --local-root ..
```

The Arduino pre-script guards the framework's automatic NVS erase recovery for M7 builds. It edits only the framework package inside this repository's `build/platformio` directory; unsupported framework code fails the build instead of proceeding without the guard. An NVS initialization error stops boot rather than erasing shared settings. Application NVS recovery erases are also disabled in ELRS.

Packaging requires three recorded successful builds, unchanged artifacts and recipes, matching compiled partition tables, ESP32-S3 image checksums/hashes, and images that fit their slots. It checks the ELRS ELF symbol table for radio updater functions and the LR1121 firmware payload. Only then does it produce `dist/` with four flash images and a provenance/hash manifest. No command in `tools/m7.py` uploads firmware.

Ignored ELRS `super_defines.txt` overrides are rejected. Make reviewed configuration changes in the tracked patches instead. Meshtastic's stock combined factory-image generation is disabled. Use the validated package from `dist/` or `prebuilt/` with the custom bootloader.

## Ethernet handset

CH390D uses SPI3: CS21, SCK47, MOSI48, MISO14, INT45. The radio uses SPI2 with SCK11, MISO9, MOSI10, NSS12, reset39, BUSY13, DIO1=38. GPIO4 is not configured by ELRS. The TCXO is configured for 1.8 V.

Ethernet starts with DHCP and falls back to `192.168.88.50/24`, gateway `192.168.88.1`, after five seconds without an address. UDP port **5005** accepts one or more complete CRSF frames in a datagram, up to 1472 bytes:

```text
[0xEE or 0xC8] [length] [type] [payload] [CRC8 polynomial 0xD5]
```

The length byte counts type, payload and CRC. RC frame type `0x16` contains 16 packed 11-bit channels (22 payload bytes, 26 total frame bytes). A typical computer sender transmits valid RC frames at 50–250 Hz. Telemetry and Lua replies return to the source address/port of the last accepted frame. Malformed frames cannot refresh the input watchdog or redirect replies. Unsupported extended frames may be ignored by the standard CRSF handler.

No RC frame for **500 ms** stops RF packet transmission, allowing the receiver's own failsafe to engage. Before the first valid RC frame, normal RF transmission is also blocked. Explicit binding mode can transmit without RC input. This transport has no authentication: use an isolated network or direct cable.

ExpressLRS enters Wi-Fi configuration mode after 60 seconds if it has never detected a CRSF handset since boot. A handset detected during startup suppresses the fallback until the next reboot. Wi-Fi mode joins a configured home network or opens its configuration hotspot. Firmware and radio upload endpoints are disabled.

Initial radio modes are **EU868 100 Hz / 50 Hz LoRa (SF7 / SF8)**. Faster SF5/SF6 modes, GFSK, 2.4 GHz and dual-band modes are excluded. LR1110 firmware writes and the LR1121 firmware image are compiled out. The nominal power table is 10/14/17/20 dBm with a 14 dBm default; actual RF output and receiver compatibility require measurement and hardware testing.

## Desktop joystick app

Connect a USB or Bluetooth joystick to the computer. On Windows, double-click `tools/run_m7_joystick.cmd`. To set up and launch the app from a terminal, use a Python installation that includes Tk.

```sh
python -m pip install pygame==2.6.1
python tools/m7_joystick.py
```

Select the joystick and check the live values. Each of the 16 CRSF channels can use an axis or a button, with an optional inversion. The first four default to roll, pitch, throttle, and yaw in that order. Buttons default to channels 5–16. Confirm that order against the receiver's channel mapping before sending. A button sends the low value when released and the high value when pressed.

To assign an input, select **Learn** beside the channel and move an axis or press a button. Press **Esc** to cancel. Mapping is available while sending is stopped.

The tool automatically saves channel mappings and inversion settings by joystick profile. On Windows it uses `%APPDATA%\M7 Joystick\mappings.json` and restores the profile when you select the joystick again.

With the M7 in ExpressLRS mode, lower throttle and select **Start sending**. On a direct Ethernet link, the default target is `192.168.88.50` on UDP port 5005. If the hotspot has already started, reboot the M7 and begin sending within 60 seconds. **Stop**, **Esc**, window close, and detected joystick disconnection stop the stream.

## Desktop ExpressLRS menu viewer

On Windows, double-click `tools/run_m7_elrs_menu.cmd`. You can also run `python tools/m7_elrs_menu.py` with a Python installation that includes Tk. Keep the M7 in ExpressLRS radio mode, stop the joystick stream, and select **Read menu**. Select a parameter and choose **Edit value** to change a selection or numeric value. Select a command and choose **Run command**. The tool shows any confirmation the transmitter requests and reports the reply over UDP port 5005. Commands that change firmware slot or radio mode can close the menu connection.

## Switch applications

- Three quick power cycles select the other valid application. The first two counted boots pause for about two seconds; interrupt power during that window. A settled boot clears the count. EN/reset is expected to report a counted reset on S3 but requires hardware confirmation. Software, USB/JTAG and watchdog resets do not count.
- ELRS → Meshtastic: use Lua **FW Slot → Meshtastic**, or send exactly the five ASCII bytes `SLOT0` to UDP port **5006**.
- Meshtastic → ELRS: use the client's reboot-to-OTA command (`meshtastic --reboot-ota` with clients that expose it). Both the deprecated `reboot_ota_seconds` request and the newer `ota_request` select ELRS; neither starts a firmware updater. Selection errors leave the current app running.

Selection validates the shared layout and target image before changing OTA metadata. All firmware self-update routes that could overwrite the other application are disabled. Update applications over USB with explicit offsets. A deliberate Meshtastic factory reset/whole-NVS erase can still remove ELRS settings.

## USB installation after build and hardware review

Do not install from this project until the builds and packaging checks succeed and the board's current layout is confirmed. **Never flash a stock ELRS LR1121 image to this LR1110 board:** its updater can erase the radio firmware. Do not use `pio run -t upload`; its default application and OTA-data offsets are unsuitable for this layout.

The following commands are reference instructions, not an executed installation. Use your actual serial port and an esptool 4.x environment. Close serial monitors first. Store backups in the ignored `backups/` directory; they contain private keys and network configuration.

Use `tools/flash_m7.py` to validate the committed `prebuilt/` package, save a full 8 MB flash backup, and install all four images over USB at up to 115,200 baud. The script checks the board's NVS, OTA data, and Meshtastic filesystem offsets and sizes against the package before writing. Replace `COM5` with the board's serial port. Use `--first-install` when initializing the ELRS filesystem and boot counter. Omit it when reflashing an existing dual-boot installation. Pass `--package dist` to use a locally rebuilt package.

```sh
python -m pip install "esptool>=4,<5"
python tools/flash_m7.py --port COM5 --backup-only
python tools/flash_m7.py --port COM5 --first-install --dry-run
python tools/flash_m7.py --port COM5 --first-install
```

Use `--backup-only` for a standalone backup of the board's current flash.

The manual commands below perform the same flash operations and show how to export the Meshtastic configuration separately.

```sh
mkdir -p backups
meshtastic --port <PORT> --export-config > backups/m7-config.yaml
python -m esptool --chip esp32s3 -p <PORT> read_flash 0 0x800000 backups/m7-full.bin
```

Keep the channel URL/private-key backup separately and verify that the full dump is exactly 8 MB. From the project root, install the validated package:

```sh
python -m esptool --chip esp32s3 -p <PORT> write_flash \
  --flash_mode dio --flash_freq 80m --flash_size 8MB \
  0x0 dist/bootloader.bin \
  0x8000 dist/partitions.bin \
  0x10000 dist/meshtastic.bin \
  0x400000 dist/expresslrs.bin
```

On first installation only, initialize the newly allocated ELRS filesystem and counter sectors:

```sh
python -m esptool --chip esp32s3 -p <PORT> erase_region 0x700000 0x40000
python -m esptool --chip esp32s3 -p <PORT> erase_region 0x740000 0x1000
```

These commands do not erase shared NVS, existing OTA data, or the Meshtastic filesystem. Existing OTA selection may boot either installed application. Verify Meshtastic configuration first, then switching in both directions, radio identity, Ethernet addressing, RC timeout, receiver compatibility, and output power. Keep the original full dump available for recovery.

## References and license

Firmware patches and the bootloader adaptation derive from [Akceptor/ElrsDual](https://github.com/Akceptor/ElrsDual), [ExpressLRS](https://github.com/ExpressLRS/ExpressLRS), and [Akceptor/meshtastic_firmware](https://github.com/Akceptor/meshtastic_firmware). This integration is GPL-3.0; upstream files retain their original notices/licenses.

Implementation references: [IDF custom bootloader hooks](https://docs.espressif.com/projects/esp-idf/en/v4.4.8/esp32/api-guides/bootloader.html#custom-bootloader), [IDF 4.4.5 S3 reset handling](https://github.com/espressif/esp-idf/blob/v4.4.5/components/bootloader_support/src/esp32s3/bootloader_esp32s3.c), [Arduino 2.0.11 startup/NVS recovery](https://github.com/espressif/arduino-esp32/blob/2.0.11/cores/esp32/esp32-hal-misc.c), and [Arduino 2.0.17 startup/NVS recovery](https://github.com/espressif/arduino-esp32/blob/2.0.17/cores/esp32/esp32-hal-misc.c).
