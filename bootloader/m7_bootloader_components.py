"""PlatformIO pre-script: build this project's bootloader_components into the bootloader.

espressif32 5.4.0 configures ESP-IDF's bootloader subproject without PROJECT_SOURCE_DIR,
so the subproject looks for bootloader_components inside itself and silently links a
stock bootloader. espressif32 6.13.0 passes the variable; this adds the same argument.
The package is local to this integration build.
"""
from pathlib import Path

MARKER = '"-DPROJECT_SOURCE_DIR=" + PROJECT_DIR,'
ANCHOR = ('            "-DEXTRA_COMPONENT_DIRS="\n'
          '            + os.path.join(FRAMEWORK_DIR, "components", "bootloader"),\n')


def patched_builder(source):
    if MARKER in source:
        return source
    if source.count(ANCHOR) != 1:
        raise RuntimeError("Unsupported espidf builder: expected one bootloader subproject call")
    return source.replace(ANCHOR, ANCHOR + "            " + MARKER + "\n")


def install(env):
    platform = env.PioPlatform()
    builder = Path(platform.get_dir()) / "builder/frameworks/espidf.py"
    if not builder.is_file():
        raise RuntimeError("Unsupported espressif32 platform: espidf.py missing")
    original = builder.read_text()
    patched = patched_builder(original)
    if original != patched:
        builder.write_text(patched)


if "Import" in globals():
    Import("env")
    install(env)
