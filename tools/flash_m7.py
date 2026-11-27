#!/usr/bin/env python3
"""Back up and flash a validated ThinkNode M7 dual-boot package over USB."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from m7 import FLASH_SIZE, ROOT, digest, read_partition_binary, read_partitions, validate_image, validate_partition_binary
from read_m7_flash import MAX_BAUD


def flash_commands(package, esptool, first_install):
    parts = read_partitions(ROOT / "partitions.csv")
    layout = {
        "bootloader.bin": (0, 0x8000),
        "partitions.bin": (0x8000, 0x1000),
        "meshtastic.bin": (parts["app0"]["offset"], parts["app0"]["size"]),
        "expresslrs.bin": (parts["app1"]["offset"], parts["app1"]["size"]),
    }
    entries = json.loads((package / "manifest.json").read_text())["images"]
    images = {entry["file"]: entry for entry in entries}
    if len(entries) != len(layout) or images.keys() != layout.keys():
        raise ValueError("manifest must list each of the four M7 flash images exactly once")

    write_args = ["write_flash", "--flash_mode", "dio", "--flash_freq", "80m", "--flash_size", "8MB"]
    for name, (offset, maximum) in layout.items():
        path = package / name
        data = path.read_bytes()
        entry = images[name]
        if entry["offset"] != offset or entry["size"] != len(data) or entry["sha256"] != digest(data):
            raise ValueError(f"{name}: offset, size or SHA-256 differs from the expected package")
        if name == "partitions.bin":
            if len(data) > maximum:
                raise ValueError("partition image exceeds its flash sector")
            validate_partition_binary(data, parts)
        else:
            validate_image(data, maximum)
        if name == "bootloader.bin" and (data[2] != 2 or data[3] != 0x3F):
            raise ValueError("bootloader must use DIO/80 MHz/8 MB")
        write_args.extend([hex(offset), str(path)])

    stay_in_bootloader = esptool + ["--after", "no_reset"]
    commands = [(stay_in_bootloader if first_install else esptool) + write_args]
    if first_install:
        filesystem, counter = parts["elrsfs"], parts["slotctr"]
        commands.extend([
            stay_in_bootloader + ["erase_region", hex(filesystem["offset"]), hex(filesystem["size"])],
            esptool + ["erase_region", hex(counter["offset"]), hex(counter["size"])],
        ])
    return commands


def verify_installed_layout(backup, package):
    if backup.count(0xFF) == FLASH_SIZE:
        return
    current = read_partition_binary(backup[0x8000:0x9000])
    expected = read_partition_binary((package / "partitions.bin").read_bytes())
    for name in ("nvs", "otadata", "spiffs"):
        if current.get(name) != expected[name]:
            raise ValueError(f"board has a different {name} partition layout. Review the saved backup before flashing.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="M7 USB serial port, e.g. COM5 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=MAX_BAUD, help=f"serial speed (default and maximum: {MAX_BAUD})")
    parser.add_argument("--package", type=Path, default=ROOT / "prebuilt", help="directory with the flash package")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--first-install", action="store_true", help="initialize the ELRS filesystem and counter")
    mode.add_argument("--backup-only", action="store_true", help="read the full flash without writing to the board")
    parser.add_argument("--dry-run", action="store_true", help="check inputs and print the commands without running them")
    args = parser.parse_args()
    if not 0 < args.baud <= MAX_BAUD:
        parser.error(f"--baud must be between 1 and {MAX_BAUD}")
    package = args.package.resolve()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    backup = ROOT / "backups" / f"m7-{timestamp}.bin"
    partial = backup.with_suffix(".bin.partial")
    esptool = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port", args.port, "--baud", str(args.baud)]
    backup_command = [sys.executable, "-u", str(Path(__file__).with_name("read_m7_flash.py")),
                      "--port", args.port, "--baud", str(args.baud), str(partial)]
    if not args.backup_only:
        backup_command.append("--stay-in-bootloader")

    try:
        commands = [backup_command]
        if not args.backup_only:
            commands.extend(flash_commands(package, esptool, args.first_install))
        if args.dry_run:
            format_command = subprocess.list2cmdline if os.name == "nt" else shlex.join
            for command in commands:
                print(format_command(command))
            return 0
        backup.parent.mkdir(exist_ok=True)
        with partial.open("xb"):
            pass
        subprocess.run(commands[0], check=True)
        if partial.stat().st_size != FLASH_SIZE:
            raise ValueError(f"flash backup must be exactly {FLASH_SIZE} bytes")
        partial.rename(backup)
        data = backup.read_bytes()
        print(f"Full flash backup saved to {backup} ({FLASH_SIZE} bytes)", flush=True)
        print(f"SHA-256 {digest(data)}", flush=True)
        if not args.backup_only:
            verify_installed_layout(data, package)
        for command in commands[1:]:
            subprocess.run(command, check=True)
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Flashing stopped: {error}", file=sys.stderr)
        return 1
    if not args.backup_only:
        print("ThinkNode M7 dual-boot images flashed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
