"""Compile and run the firmware's actual CRSF parser/watchdog on the host."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ElrsInputTests(unittest.TestCase):
    def test_binding_bypasses_rc_gate(self):
        patch = (ROOT / "patches/expresslrs.patch").read_text()
        self.assertIn("if (!InBindingMode && !m7UdpRcActive(micros())) return;", patch)

    def test_crsf_parser_and_watchdog(self):
        include = ROOT / 'overlays/expresslrs/src/lib/Handset'
        self.assertTrue((include / 'M7Input.h').is_file(), 'Canonical M7Input.h overlay is missing')
        with tempfile.TemporaryDirectory(prefix='m7-elrs-test-') as temporary:
            binary = Path(temporary) / 'input-test'
            subprocess.run(['c++', '-std=c++11', '-Wall', '-Wextra', '-Werror', '-I' + str(include), str(ROOT / 'tests/elrs_input.cpp'), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

if __name__ == '__main__': unittest.main()
