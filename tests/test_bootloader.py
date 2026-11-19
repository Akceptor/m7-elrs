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


import importlib.util

_spec = importlib.util.spec_from_file_location(
    "m7_bootloader_components", ROOT / "bootloader/m7_bootloader_components.py")
components = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(components)

STOCK_CALL = '''    code_model = get_cmake_code_model(
        bootloader_src_dir,
        os.path.join(BUILD_DIR, "bootloader"),
        [
            "-DIDF_TARGET=" + idf_variant,
            "-DEXTRA_COMPONENT_DIRS="
            + os.path.join(FRAMEWORK_DIR, "components", "bootloader"),
        ],
    )
'''


class BootloaderBuilderTests(unittest.TestCase):
    def test_passes_project_dir_to_bootloader_subproject(self):
        patched = components.patched_builder(STOCK_CALL)
        self.assertIn('"-DPROJECT_SOURCE_DIR=" + PROJECT_DIR', patched)
        self.assertLess(patched.index("-DEXTRA_COMPONENT_DIRS="), patched.index("-DPROJECT_SOURCE_DIR="))

    def test_patch_is_idempotent(self):
        once = components.patched_builder(STOCK_CALL)
        self.assertEqual(components.patched_builder(once), once)

    def test_unknown_builder_fails(self):
        with self.assertRaisesRegex(RuntimeError, "Unsupported"):
            components.patched_builder("def build_bootloader(sdk_config):\n    pass\n")
