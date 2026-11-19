from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MeshtasticSlotTests(unittest.TestCase):
    def test_only_selects_valid_elrs_layout_and_propagates_idf_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            source = ROOT / "overlays/meshtastic/src/platform/esp32"
            binary = Path(directory) / "slot-test"
            subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                            "-DM7_DUAL_BOOT", "-I", str(ROOT / "tests/stubs"), "-I", str(source),
                            str(ROOT / "tests/meshtastic_slot_test.cpp"), str(source / "M7DualBoot.cpp"),
                            "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
