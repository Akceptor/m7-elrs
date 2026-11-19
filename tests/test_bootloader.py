from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BootPolicyTests(unittest.TestCase):
    def test_counting_reset_filter_corruption_and_sequence_overflow(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "boot-test"
            subprocess.run([shutil.which("cc") or "cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-I", str(ROOT / "bootloader/bootloader_components/slot_switch"),
                            str(ROOT / "tests/boot_counter_test.c"), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)
