# Verification status — 2026-11-19

The integration sources are implemented and reviewed. **There is no verified firmware build or flashable package yet.** No device has been flashed, rebooted, or configured by this work.

| Check | Result |
| --- | --- |
| Host tests (`python3 -m unittest discover -s tests -v`) | 26 passed |
| Fresh preparation from pinned local repositories | Both patches/overlays applied successfully |
| Resolved Meshtastic PlatformIO config | Shared table and all inherited ESP32 scripts plus NVS guard present |
| Spec review | Passed after explicit Meshtastic filesystem label fix |
| Independent code review | No remaining concrete findings after override/build-script fixes; 26 tests independently passed |
| ELRS M7 build, espressif32 6.4.0 | Blocked downloading platform: `HTTPClientError` |
| Meshtastic M7 build, espressif32 6.13.0 | Blocked downloading platform: `HTTPClientError` |
| ESP32-S3 bootloader build, espressif32 5.4.0 / IDF 4.4.5 | Blocked downloading platform: `HTTPClientError` |
| Packaging without successful builds | Correctly rejects with `elrs: no successful build recorded` |

PlatformIO recognizes the M7 environments and partition settings but cannot install the required platforms in this session. The failures occur before compiler execution. Logs stay under ignored `build/`; no application sizes, target ELF symbols, compiled partition binaries, or bootloader image headers could be checked. The packaging checks are implemented and host tested, but have not run against real artifacts.

## Resume on a machine/session with package access

From this repository, with PlatformIO on PATH (or `M7_PIO` pointing to its executable):

```sh
python3 tools/m7.py prepare --local-root ..
python3 tools/m7.py build elrs
python3 tools/m7.py build meshtastic
python3 tools/m7.py build bootloader
python3 tools/m7.py package
```

Resolve any compiler/linker or package compatibility errors exposed by those first builds before treating the port as built. In particular, CH390 v1.1.0 with the ELRS Arduino/IDF version is unverified.

After successful packaging, hardware validation remains necessary: LR1110 version/commands and RX compatibility, actual RF power, Ethernet link/DHCP/static fallback, RC expiry stopping transmission, reset reasons, both switching directions, and preservation of existing Meshtastic configuration. The earlier notes reported Ethernet link failures on this board; this implementation does not establish that those are resolved.
