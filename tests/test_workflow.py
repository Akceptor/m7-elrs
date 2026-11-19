import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("m7", ROOT / "tools/m7.py")
m7 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m7)


class PartitionTests(unittest.TestCase):
    def test_canonical_layout_preserves_meshtastic_offsets(self):
        parts = m7.read_partitions(ROOT / "partitions.csv")
        self.assertEqual(parts["spiffs"]["offset"], 0x300000)
        self.assertEqual(parts["app1"]["offset"], 0x400000)
        self.assertEqual(parts["elrsfs"]["size"], 0x40000)

    def test_overlap_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "partitions.csv"
            path.write_text("a,app,ota_0,0x10000,0x20000\nb,data,nvs,0x20000,0x1000\n")
            with self.assertRaisesRegex(ValueError, "overlap"):
                m7.read_partitions(path)

    def test_flash_overflow_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "partitions.csv"
            path.write_text("a,app,ota_0,0x10000,0x800000\n")
            with self.assertRaisesRegex(ValueError, "flash"):
                m7.read_partitions(path)


class ImageTests(unittest.TestCase):
    @staticmethod
    def image(chip=9, payload=b"data"):
        # Minimal S3 image with one checksum-protected segment and no SHA trailer.
        import struct
        header = bytearray(24)
        header[:4] = bytes([0xe9, 1, 2, 0x3f])
        header[12:14] = chip.to_bytes(2, "little")
        result = header + struct.pack("<II", 0x3c000020, len(payload)) + payload
        checksum = 0xef
        for value in payload:
            checksum ^= value
        result += bytes((15 - len(result) % 16) % 16) + bytes([checksum])
        return result

    def test_accepts_esp32s3_image(self):
        m7.validate_image(self.image(), 4096)

    def test_rejects_wrong_chip(self):
        with self.assertRaisesRegex(ValueError, "ESP32-S3"):
            m7.validate_image(self.image(chip=0), 4096)

    def test_rejects_oversized_image(self):
        with self.assertRaisesRegex(ValueError, "slot"):
            m7.validate_image(self.image(), 8)

    def test_rejects_truncated_image(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            m7.validate_image(self.image()[:30], 4096)

    def test_rejects_bad_checksum(self):
        data = self.image()
        data[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "checksum"):
            m7.validate_image(data, 4096)

    def test_rejects_bad_appended_sha256(self):
        data = self.image()
        data[23] = 1
        data += bytes(32)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            m7.validate_image(data, 4096)


class CompiledPartitionTests(unittest.TestCase):
    def setUp(self):
        import hashlib
        import struct
        self.parts = m7.read_partitions(ROOT / "partitions.csv")
        subtype = {"nvs": 2, "ota": 0, "ota_0": 16, "ota_1": 17, "spiffs": 130, "0x40": 64}
        self.binary = b"".join(struct.pack("<HBBII16sI", 0x50aa, 0 if p["type"] == "app" else 1,
                           subtype[p["subtype"]], p["offset"], p["size"], name.encode(), 0)
                           for name, p in self.parts.items())
        self.binary += b"\xeb\xeb" + b"\xff" * 14 + hashlib.md5(self.binary).digest()
        self.binary += b"\xff" * (0xc00 - len(self.binary))

    def test_accepts_matching_compiled_table(self):
        m7.validate_partition_binary(self.binary, self.parts)

    def test_rejects_different_compiled_layout(self):
        expected = {key: value.copy() for key, value in self.parts.items()}
        expected["app1"]["offset"] = 0x410000
        with self.assertRaisesRegex(ValueError, "differs"):
            m7.validate_partition_binary(self.binary, expected)

    def test_rejects_corrupt_partition_digest(self):
        corrupt = bytearray(self.binary)
        corrupt[10] ^= 1
        with self.assertRaisesRegex(ValueError, "MD5"):
            m7.validate_partition_binary(corrupt, self.parts)


class RadioSymbolTests(unittest.TestCase):
    def test_rejects_radio_firmware_updater(self):
        for symbol in ("LR1121Driver::BeginUpdate", "LR1121Driver::WriteUpdateBytes", "LR1121Driver::EndUpdate", "lr11xx_firmware_image"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, "updater"):
                m7.validate_symbols("40370000 T " + symbol)

    def test_rejects_unavailable_symbol_table(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            m7.validate_symbols("")

    def test_accepts_regular_radio_functions(self):
        m7.validate_symbols("40370000 T LR1121Driver::Begin()\n40371000 T m7UdpRcActive(unsigned int)")


class BootloaderSymbolTests(unittest.TestCase):
    def test_rejects_stock_bootloader_without_hooks(self):
        with self.assertRaisesRegex(ValueError, "slot-switch hook"):
            m7.validate_bootloader_symbols("403c8000 T call_start_cpu0\n         U bootloader_hooks_include")

    def test_rejects_undefined_hook_reference(self):
        with self.assertRaisesRegex(ValueError, "slot-switch hook"):
            m7.validate_bootloader_symbols("         U bootloader_after_init\n403c9000 T bootloader_before_init")

    def test_accepts_linked_hooks(self):
        m7.validate_bootloader_symbols("403c9000 T bootloader_after_init\n403c9010 T bootloader_before_init")


class ArtifactSelectionTests(unittest.TestCase):
    def test_merged_factory_image_is_never_selected_as_application(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory, patch.object(m7, "ROOT", Path(directory)):
            outputs = Path(directory) / "build/meshtastic/.pio/build/thinknode_m7"
            outputs.mkdir(parents=True)
            (outputs / "firmware-thinknode_m7-test.bin").touch()
            (outputs / "firmware-thinknode_m7-test.factory.bin").touch()
            result = m7.component_artifacts("meshtastic")
            self.assertEqual(result[0].name, "firmware-thinknode_m7-test.bin")


if __name__ == "__main__":
    unittest.main()
