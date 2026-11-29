#!/usr/bin/env python3
"""Read the full ThinkNode M7 flash with esptool 4.x."""
import argparse
import os
from pathlib import Path
import sys
import threading

from m7 import FLASH_SIZE

MAX_BAUD = 115200
CHUNK_SIZE = 0x40000
READ_ATTEMPTS = 5


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--baud", type=int, default=MAX_BAUD)
    parser.add_argument("--stay-in-bootloader", action="store_true")
    parser.add_argument("output")
    args = parser.parse_args()
    if not 0 < args.baud <= MAX_BAUD:
        parser.error(f"--baud must be between 1 and {MAX_BAUD}")

    try:
        import esptool
        from esptool.loader import ESPLoader
        from esptool.util import FatalError
        import serial
    except ImportError as error:
        parser.exit(1, f"Install esptool 4.x with python -m pip install 'esptool>=4,<5': {error}\n")

    if sys.platform == "win32":
        # The CH340K on Windows dropped bytes during full-size esptool reads.
        open_port = serial.Serial.open

        def open_with_larger_buffer(port):
            open_port(port)
            port.set_buffer_size(rx_size=262144, tx_size=65536)

        serial.Serial.open = open_with_larger_buffer

    output = Path(args.output)
    output.touch(exist_ok=True)
    if output.stat().st_size not in range(0, FLASH_SIZE + 1, CHUNK_SIZE):
        parser.exit(1, "The partial backup does not end at a verified chunk boundary.\n")
    read_flash = ESPLoader.read_flash
    chunk_timeout = CHUNK_SIZE * 20 / args.baud + 15

    def read_in_chunks(loader, offset, length, progress_fn=None):
        if sys.platform == "win32":
            # Esptool 4 uses this value as the read packet size.
            loader.FLASH_SECTOR_SIZE = 1024
        try:
            with output.open("ab") as partial:
                for position in range(partial.tell(), length, CHUNK_SIZE):
                    watchdog = threading.Timer(chunk_timeout, loader._port.cancel_read)
                    watchdog.start()
                    try:
                        data = read_flash(loader, offset + position, CHUNK_SIZE)
                    finally:
                        watchdog.cancel()
                        watchdog.join()
                    partial.write(data)
                    partial.flush()
                    print(f"{partial.tell() * 100 // length}% of flash verified", flush=True)
        except (FatalError, serial.SerialException):
            # Esptool's CLI closes the port on success. Close it here for a retry.
            loader._port.close()
            raise
        return output.read_bytes()

    ESPLoader.read_flash = read_in_chunks
    command = ["--chip", "esp32s3", "--port", args.port, "--baud", str(args.baud)]
    if args.stay_in_bootloader:
        command.extend(["--after", "no_reset"])
    for attempt in range(READ_ATTEMPTS):
        try:
            esptool.main(command + ["read_flash", "--no-progress", "0x0", hex(FLASH_SIZE), os.devnull])
            return
        except (FatalError, serial.SerialException) as error:
            if attempt == READ_ATTEMPTS - 1:
                parser.exit(1, f"Flash read failed: {error}\n")
            print(f"Retrying at offset {output.stat().st_size:#x}: {error}", flush=True)


if __name__ == "__main__":
    main()
