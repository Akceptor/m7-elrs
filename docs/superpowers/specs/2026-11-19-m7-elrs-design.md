# ThinkNode M7 ExpressLRS and Meshtastic dual boot

Proposed design, 2026-11-19. Awaiting owner review.

## Deliverable and repository

Create a local `m7-elrs` integration repository. Keep source revisions pinned, maintain focused ExpressLRS and Meshtastic patches, and build disposable source checkouts under its ignored build directory. Reuse the locally available ExpressLRS v3.6.3 base from `ElrsDual` and Meshtastic `develop-2.7.26`; record their full commit IDs during implementation. Keep existing checkouts unchanged. Do not create a GitHub repository or push without a further request.

Alternatives considered: a standalone ExpressLRS fork is convenient for firmware development but splits the coordinated firmware builds across repositories; extending ElrsDual directly adds board-specific concerns to its existing targets. The integration repository keeps the two applications and bootloader reproducible together.

## ExpressLRS application

Implement an explicit ESP32-S3 M7 TX target using the hardware pins in the recovered notes, checked against the Meshtastic variant. Use the LR1110 sub-GHz radio, EU868, TCXO at 1.8 V, and the board RF-switch configuration. Leave GPIO4 unconfigured by ELRS, honoring the recorded instruction not to touch the user button.

Compile out the LR1121 radio firmware updater and embedded firmware image for this target. Accept the LR1110 chip type and stop radio initialization on an unexpected identity. Audit radio commands, frequency/rate selection, and power configuration against LR1110 support; exclude unsupported modes rather than exposing them as working settings. Compilation alone cannot establish radio compatibility or output power.

Implement Ethernet over CH390D on the second SPI bus and UDP CRSF input on port 5005. Use DHCP with the documented static fallback. Validate frame lengths and CRCs, bound parser buffers, and forward valid frames through normal handset handling. Only valid RC-channel frames refresh the 500 ms input timeout; stop RF channel transmission after that timeout. Return telemetry to the active sender. UDP input has no authentication and is intended for a dedicated local link.

## Shared flash layout

Use one checked partition-table source for all three builds on the 8 MB device:

| Partition | Offset | Size |
| --- | --- | --- |
| nvs | 0x9000 | 0x5000 |
| otadata | 0xe000 | 0x2000 |
| app0: Meshtastic | 0x10000 | 0x2f0000 |
| spiffs: Meshtastic filesystem | 0x300000 | 0x100000 |
| app1: ExpressLRS | 0x400000 | 0x300000 |
| elrsfs: ExpressLRS filesystem | 0x700000 | 0x40000 |
| slotctr: boot counter | 0x740000 | 0x1000 |

Use each application's existing filesystem implementation with an explicit partition label. Audit NVS namespaces and initialization so an ELRS recovery path cannot erase shared Meshtastic configuration. Disable firmware OTA paths in both applications that could overwrite the other application's slot. Document that a deliberate full NVS erase or factory reset may affect both applications.

## Switching and bootloader

Adapt the existing ElrsDual bootloader hook for ESP32-S3 and the dedicated counter sector. Prefer the same ESP-IDF generation as the application builds if the hook APIs permit it. Count power-on/external reset events; do not count software restarts, watchdogs, or crashes. Three quick counted boots select the other valid application. Validate partition/image availability before changing the boot selection and bound the boot delay.

Provide ELRS-to-Meshtastic switching through the existing Lua slot menu pattern and an explicit UDP SLOT0 command on port 5006. Use Meshtastic's existing reboot-to-OTA command for the reverse direction, verifying that its implementation selects the intended ELRS partition. Do not use GPIO4 for switching.

## Build, packaging, and validation

Provide preparation and build commands for ExpressLRS, Meshtastic, and the bootloader, followed by packaging with a manifest containing source revisions, offsets, sizes, and hashes. Fail packaging on oversized images, mismatched partition tables, or wrong target architecture. Generate explicit USB flash instructions with backup steps and fixed offsets; do not use a generic PlatformIO upload command.

Use host tests for CRSF parsing, timeout behavior, and boot-counter/reset-selection logic where practical. Build both firmware images and the bootloader. Inspect the ELRS ELF to verify that radio update functions and the LR1121 firmware payload are absent. Inspect image headers and partition binaries, and check application sizes against slot limits. Report dependency/network failures accurately if the environment prevents completion.

No hardware flashing is included in this implementation request. Ethernet operation, RF compatibility, physical output power, reset reasons, preservation of existing device configuration, and actual boot switching remain hardware validation items even after successful builds.
