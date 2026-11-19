import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_workflow import m7


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.override = patch.object(m7, "ROOT", self.root)
        self.override.start()
        self.addCleanup(self.override.stop)
        self.upstream = self.root / "upstream"
        self.upstream.mkdir()
        self.git("init", "-q")
        (self.upstream / "code.c").write_text("int value = 0;\n")
        self.git("add", "code.c")
        self.git("-c", "user.name=Akceptor", "-c", "user.email=3187448+Akceptor@users.noreply.github.com",
                 "commit", "-qm", "fixture")
        revision = self.git("rev-parse", "HEAD").strip()
        (self.upstream / "code.c").write_text("int value = 1;\n")
        source_patch = self.git("diff", "--binary", "HEAD")
        self.git("restore", "code.c")
        (self.root / "patches").mkdir()
        (self.root / "patches/expresslrs.patch").write_text(source_patch)
        (self.root / "partitions.csv").write_text("app0,app,ota_0,0x10000,0x20000\n")
        (self.root / "sources.json").write_text(json.dumps({"expresslrs": {
            "local": "upstream", "url": "unused", "revision": revision,
            "partitions": "layout.csv", "environment": "test", "project": "."}}))

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.upstream, text=True)

    def test_prepare_pins_revision_and_applies_patch(self):
        m7.prepare(self.root)
        checkout, _ = m7.verify_prepared("expresslrs")
        self.assertEqual((checkout / "code.c").read_text(), "int value = 1;\n")
        self.assertEqual((checkout / "layout.csv").read_bytes(), (self.root / "partitions.csv").read_bytes())
        m7.prepare(self.root)  # Repeated preparation must preserve known patches.

    def test_prepare_refuses_local_changes(self):
        m7.prepare(self.root)
        checkout = self.root / "build/expresslrs"
        (checkout / "code.c").write_text("owner's changes\n")
        with self.assertRaisesRegex(ValueError, "local changes"):
            m7.prepare(self.root)
        self.assertEqual((checkout / "code.c").read_text(), "owner's changes\n")

    def test_prepare_refuses_untracked_source(self):
        m7.prepare(self.root)
        (self.root / "build/expresslrs/new.c").write_text("owner's changes\n")
        with self.assertRaisesRegex(ValueError, "untracked"):
            m7.prepare(self.root)

    def test_prepare_refuses_changed_recipe(self):
        m7.prepare(self.root)
        with (self.root / "partitions.csv").open("a") as stream:
            stream.write("data,data,nvs,0x30000,0x1000\n")
        with self.assertRaisesRegex(ValueError, "recipe changed"):
            m7.prepare(self.root)

    def test_build_refuses_ignored_secret_flag_overrides(self):
        m7.prepare(self.root)
        checkout = self.root / "build/expresslrs"
        with (checkout / ".git/info/exclude").open("a") as stream:
            stream.write("\nsuper_defines.txt\n")
        (checkout / "super_defines.txt").write_text("!-DRADIO_LR1110=1\n")
        with self.assertRaisesRegex(ValueError, "super_defines"):
            m7.verify_prepared("expresslrs")


if __name__ == "__main__":
    unittest.main()
