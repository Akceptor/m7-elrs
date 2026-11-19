# M7 integration implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development for isolated firmware tasks. Keep all work local and review each generated patch.

**Goal:** Build an M7 Ethernet ExpressLRS transmitter alongside Meshtastic with reversible boot selection.

**Architecture:** A new integration repository owns pinned upstream revisions, patches, overlay files, host tests, build tools, and the S3 bootloader. Disposable build checkouts isolate the existing repositories.

**Tech stack:** Python standard library, C++11/17, PlatformIO, ESP-IDF, ESP32-S3, LR1110, CH390D.

## Tasks and files

- [x] 1. Create `sources.json`, `partitions.csv`, `tools/m7.py`, and `tests/test_workflow.py`. Test revision pinning, refusal to overwrite dirty checkouts, partition overlaps and slot-size limits before implementing preparation/packaging. `python3 -m unittest discover -s tests -v` must pass.
- [x] 2. Prepare ELRS revision `288efe1acf223e479f81349d68dda5505135301a` from local ElrsDual and Meshtastic revision `1b6fd3a06cf8c28494792a61dbfa3e32ce746cde` from local meshtastic_firmware under ignored `build/`. Use `git clone --no-hardlinks` and detached revisions; generate tracked patches with `git diff --binary` including newly added files.
- [ ] 3. Implement M7-specific ELRS target, radio safeguards, Ethernet handset, isolated filesystem/NVS paths and slot selection. Files live in `patches/expresslrs.patch` and `overlays/expresslrs/`. Write host C++ tests for malformed/concatenated CRSF input, CRC rejection, RC timeout, and timer wraparound before implementing their helpers. Compile using the dedicated M7 PlatformIO environment. Inspect updater symbols in the resulting ELF.
- [ ] 4. Implement `bootloader/` with a pure C reset-counter state machine, tests in `tests/boot_counter_test.c`, and the ESP-IDF bootloader hook. Test power-on/external reset counting, third-boot switching, crash/software reset clearing, and invalid counter recovery. Build for S3 with the shared partition table and check image headers.
- [ ] 5. Implement `patches/meshtastic.patch` with M7 dual partitions and all relevant firmware OTA paths disabled. Check reverse slot selection implementation. Build `thinknode_m7`, inspect application size and filesystem partition offsets. Preserve original sources and GPIO4 behavior.
- [ ] 6. Implement packaging in `tools/m7.py`: require all images, correct chip, matching partition tables, fitting slots, absence of updater symbols, and SHA-256 provenance. Tests must reject missing/oversize/wrong-chip artifacts. Write `README.md` with preparation/build/test commands, backup-first USB instructions, fixed offsets and explicit hardware limitations.
- [ ] 7. Run host tests, patch reproducibility checks, all available builds and code review. Record exact build results and any environment blocker in `BUILD-STATUS.md`. Commit local source only after checking identity and diff; never push or flash.

## Verification commands

```sh
python3 -m unittest discover -s tests -v
python3 tools/m7.py prepare --local-root ..
python3 tools/m7.py build elrs
python3 tools/m7.py build meshtastic
python3 tools/m7.py build bootloader
python3 tools/m7.py package
git diff --check
```

Every build must run to completion before a successful-build claim. Network/toolchain failures are not build successes. RF, Ethernet, reset-reason and boot preservation behavior require later hardware tests.

## Execution record

Tasks 1 and 2 are complete. Implementation and host verification for tasks 3–6 are present; successful firmware builds and artifact packaging remain blocked by platform downloads. Task 7 host checks and code reviews pass; target verification remains outstanding. See BUILD-STATUS.md for evidence and resume commands.
