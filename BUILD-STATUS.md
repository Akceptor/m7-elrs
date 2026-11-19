# Verification status — 2026-11-19

All three firmware images build and `tools/m7.py package` produces a validated `dist/`. **No device has been flashed, rebooted, or configured by this work.**

| Check | Result |
| --- | --- |
| Host tests (`python3 -m unittest discover -s tests -v`) | 32 passed |
| ELRS M7 build, espressif32 6.4.0 | Built; 1,486,784 B image in 3 MB `app1` slot; M7 hardware layout embedded |
| ELRS ELF radio-updater symbols | None found (`BeginUpdate`, `WriteUpdateBytes`, `EndUpdate`, `lr11xx_firmware_image`) |
| Meshtastic M7 build, espressif32 6.13.0 | Built; 1,937,968 B image in 0x2f0000 `app0` slot |
| ESP32-S3 bootloader, espressif32 5.4.0 / IDF 4.4.5 | Built; 22,240 B; DIO/80 MHz/8 MB header; `bootloader_before_init`/`bootloader_after_init` linked |
| Compiled partition tables | All match `partitions.csv` |
| Packaging | `dist/` with four images and manifest |

Fixes needed once packages were downloadable:

- ELRS `-D Regulatory_Domain_EU_868` had a space, so ELRS's `build_flags.py` did not see a domain.
- `M7Udp.cpp` used `SPI3_HOST` without including `driver/spi_master.h`.
- The ELRS env had no `board_config` and the overlay `src/hardware/` held no `targets.json`, so the image would have been built without a hardware layout. A one-entry `targets.json` overlay and `board_config = elecrow.tx_900.thinknode-m7` fix this.
- `framework-espidf@3.40405.0` does not exist in the registry; IDF 4.4.5 is `3.40405.230623`.
- espressif32 5.4.0 does not pass `PROJECT_SOURCE_DIR` to the bootloader subproject, so `bootloader_components` was silently ignored and a stock bootloader was produced. `bootloader/m7_bootloader_components.py` adds the argument, and packaging now rejects a bootloader without the hook symbols.
- IDF 4.4.5's component manager crashes with current `schema`; bootloader builds set `IDF_COMPONENT_MANAGER=0`.

## Build environment

espressif32 5.4.0 imports `pkg_resources`, which setuptools 81+ removed, and installs IDF Python requirements into the PlatformIO Python. Use a dedicated PlatformIO environment:

```sh
python3 -m venv build/pio-venv
build/pio-venv/bin/pip install "platformio==6.2.0" "setuptools<81"
export M7_PIO=$PWD/build/pio-venv/bin/pio
python3 tools/m7.py prepare --local-root ..
python3 tools/m7.py build elrs
python3 tools/m7.py build meshtastic
python3 tools/m7.py build bootloader
python3 tools/m7.py package
```

Hardware validation remains necessary: LR1110 version/commands and RX compatibility, actual RF power, Ethernet link/DHCP/static fallback, RC expiry stopping transmission, reset reasons, both switching directions, and preservation of existing Meshtastic configuration. The earlier notes reported Ethernet link failures on this board; this implementation does not establish that those are resolved.
