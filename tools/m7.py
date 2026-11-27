#!/usr/bin/env python3
"""Prepare, build and validate M7 firmware. This tool never flashes hardware."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FLASH_SIZE = 0x800000


def run(args, cwd=None, capture=False, env=None):
    return subprocess.run([str(arg) for arg in args], cwd=cwd, check=True,
                          text=True, stdout=subprocess.PIPE if capture else None,
                          env=env).stdout


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_partitions(path):
    result = {}
    previous_end = 0x9000
    for row in csv.reader(Path(path).read_text().splitlines()):
        if not row or row[0].lstrip().startswith("#"):
            continue
        name, kind, subtype, offset, size = [value.strip() for value in row[:5]]
        start, length = int(offset, 0), int(size, 0)
        if name in result or start < previous_end:
            raise ValueError("duplicate partition or partition overlap")
        if length <= 0 or start + length > FLASH_SIZE:
            raise ValueError("partition exceeds flash capacity")
        if start % 0x1000 or length % 0x1000 or (kind == "app" and start % 0x10000):
            raise ValueError("partition alignment")
        result[name] = dict(type=kind, subtype=subtype, offset=start, size=length)
        previous_end = start + length
    if not result:
        raise ValueError("empty partition table")
    return result


def validate_image(data, maximum):
    if not data or len(data) > maximum:
        raise ValueError("image empty or exceeds slot")
    if len(data) < 24 or data[0] != 0xe9 or not 1 <= data[1] <= 16:
        raise ValueError("truncated or invalid ESP image")
    if int.from_bytes(data[12:14], "little") != 9:
        raise ValueError("image is not for ESP32-S3")
    pos, checksum = 24, 0xef
    for _ in range(data[1]):
        if pos + 8 > len(data):
            raise ValueError("truncated segment header")
        _, size = struct.unpack_from("<II", data, pos)
        pos += 8
        if pos + size > len(data):
            raise ValueError("truncated segment data")
        for value in data[pos:pos + size]:
            checksum ^= value
        pos += size
    end = (pos + 16) & ~15
    if end > len(data):
        raise ValueError("truncated checksum")
    if data[end - 1] != checksum:
        raise ValueError("invalid image checksum")
    if data[23] == 1:
        if end + 32 > len(data) or hashlib.sha256(data[:end]).digest() != data[end:end + 32]:
            raise ValueError("invalid image SHA-256")


def read_partition_binary(data):
    records = {}
    for offset in range(0, len(data) - 31, 32):
        record = data[offset:offset + 32]
        if record[:2] == b"\xff\xff":
            break
        if record[:2] == b"\xeb\xeb":
            if hashlib.md5(data[:offset]).digest() != record[16:]:
                raise ValueError("partition MD5 mismatch")
            break
        magic, kind, subtype, start, size, label, flags = struct.unpack("<HBBII16sI", record)
        if magic != 0x50aa or flags:
            raise ValueError("unexpected partition header or flags")
        name = label.rstrip(b"\0").decode("ascii")
        if name in records:
            raise ValueError("duplicate binary partition")
        records[name] = (kind, subtype, start, size)
    return records


def validate_partition_binary(data, expected):
    records = read_partition_binary(data)
    types = {"app": 0, "data": 1}
    subtypes = {"nvs": 2, "ota": 0, "spiffs": 0x82, "ota_0": 0x10, "ota_1": 0x11}
    wanted = {}
    for name, part in expected.items():
        subtype = part["subtype"]
        wanted[name] = (types[part["type"]], subtypes[subtype] if subtype in subtypes else int(subtype, 0),
                        part["offset"], part["size"])
    if records != wanted:
        raise ValueError("compiled partition table differs from partitions.csv")


def source_config():
    return json.loads((ROOT / "sources.json").read_text())


def patch_path(name):
    return ROOT / "patches" / (name + ".patch")


def recipe_hash(name):
    config = source_config()[name]
    patch = patch_path(name)
    if not patch.is_file():
        raise ValueError(f"missing patch: {patch}")
    data = json.dumps(config, sort_keys=True).encode() + patch.read_bytes() + (ROOT / "partitions.csv").read_bytes()
    for source in overlay_files(name):
        data += str(source.relative_to(ROOT / "overlays" / name)).encode() + source.read_bytes()
    guard = ROOT / "tools/guard_arduino_nvs.py"
    if guard.exists():
        data += guard.read_bytes()
    return digest(data)


def overlay_files(name):
    return sorted(path for path in (ROOT / "overlays" / name).rglob("*") if path.is_file())


def source_diff(path):
    return run(["git", "diff", "--binary", "HEAD"], cwd=path, capture=True)


def verify_prepared(name):
    path = ROOT / "build" / name
    marker = ROOT / "build" / (name + ".prepared.json")
    if not marker.exists():
        raise ValueError(f"{name}: run prepare first")
    state = json.loads(marker.read_text())
    config = source_config()[name]
    if name == "expresslrs" and (path / config["project"] / "super_defines.txt").exists():
        raise ValueError("expresslrs: super_defines.txt overrides are not allowed; use reviewed patches")
    if state["recipe"] != recipe_hash(name):
        raise ValueError(f"{name}: recipe changed; move build/{name} aside and run prepare")
    if run(["git", "rev-parse", "HEAD"], cwd=path, capture=True).strip() != config["revision"]:
        raise ValueError(f"{name}: source revision changed")
    if digest(source_diff(path).encode()) != state["diff"]:
        raise ValueError(f"{name}: build checkout has local changes; refusing to overwrite")
    if (path / config["partitions"]).read_bytes() != (ROOT / "partitions.csv").read_bytes():
        raise ValueError(f"{name}: partition table changed")
    if run(["git", "ls-files", "--others", "--exclude-standard"], cwd=path, capture=True).strip():
        raise ValueError(f"{name}: untracked source files; refusing to overwrite")
    return path, state


def prepare(local_root=None):
    (ROOT / "build").mkdir(exist_ok=True)
    read_partitions(ROOT / "partitions.csv")
    for name, config in source_config().items():
        recipe = recipe_hash(name)
        path = ROOT / "build" / name
        if (ROOT / "build" / (name + ".prepared.json")).exists():
            verify_prepared(name)
            print(f"{name}: prepared and unchanged")
            continue
        if not path.exists():
            local = Path(local_root) / config["local"] if local_root else None
            origin = local.resolve() if local and local.is_dir() else config["url"]
            run(["git", "clone", "--config", "core.autocrlf=false", "--no-hardlinks", origin, path])
            # Meshtastic derives its repository metadata from the last two URL path components.
            upstream = config["url"].replace("git@github.com:", "ssh://git@github.com/")
            run(["git", "remote", "set-url", "origin", upstream], cwd=path)
            run(["git", "switch", "--detach", config["revision"]], cwd=path)
        if run(["git", "rev-parse", "HEAD"], cwd=path, capture=True).strip() != config["revision"]:
            raise ValueError(f"{name}: existing checkout is at wrong revision")
        if run(["git", "status", "--porcelain"], cwd=path, capture=True).strip():
            raise ValueError(f"{name}: existing checkout is dirty; refusing to overwrite")
        run(["git", "apply", "--check", patch_path(name)], cwd=path)
        run(["git", "apply", "--index", patch_path(name)], cwd=path)
        for source in overlay_files(name):
            relative = source.relative_to(ROOT / "overlays" / name)
            target = path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            run(["git", "add", "-f", relative], cwd=path)
        guard = ROOT / "tools/guard_arduino_nvs.py"
        if guard.exists():
            relative = Path(config["project"]) / "m7_guard_nvs.py"
            shutil.copyfile(guard, path / relative)
            run(["git", "add", "-f", relative], cwd=path)
        shutil.copyfile(ROOT / "partitions.csv", path / config["partitions"])
        run(["git", "add", "-f", config["partitions"]], cwd=path)
        state = {"recipe": recipe, "diff": digest(source_diff(path).encode())}
        (ROOT / "build" / (name + ".prepared.json")).write_text(json.dumps(state, indent=2) + "\n")
        print(f"{name}: prepared {config['revision']}")


def platformio():
    override = os.environ.get("M7_PIO")
    executable = override or shutil.which("pio") or shutil.which("platformio")
    if not executable:
        raise ValueError("PlatformIO not found; install it or set M7_PIO to its executable")
    return executable


def build(component):
    env = os.environ.copy()
    env["PLATFORMIO_CORE_DIR"] = str(ROOT / "build/platformio")
    env["PLATFORMIO_SETTING_ENABLE_TELEMETRY"] = "no"
    if component == "bootloader":
        # IDF 4.4's bundled component manager crashes on import with current `schema`
        # releases; the bootloader has no managed components, so turn it off.
        env["IDF_COMPONENT_MANAGER"] = "0"
        # IDF uses an isolated project copy so sdkconfig and CMake output stay ignored.
        path = ROOT / "build/bootloader"
        if path.exists():
            shutil.rmtree(path)
        shutil.copytree(ROOT / "bootloader", path)
        shutil.copyfile(ROOT / "partitions.csv", path / "partitions.csv")
        fingerprint = bootloader_hash()
        project, environment = path, "m7_bootloader"
    else:
        name = "expresslrs" if component == "elrs" else component
        path, state = verify_prepared(name)
        fingerprint = state["recipe"]
        config = source_config()[name]
        project, environment = path / config["project"], config["environment"]
    stamp = ROOT / "build" / (component + ".built.json")
    stamp.unlink(missing_ok=True)
    log = ROOT / "build" / (component + ".log")
    command = [platformio(), "run", "-d", str(project), "-e", environment]
    print(" ".join(command), flush=True)
    with log.open("w") as output:
        process = subprocess.run(command, env=env, stdout=output, stderr=subprocess.STDOUT)
    print(log.read_text()[-6000:])
    if process.returncode:
        raise ValueError(f"{component} build failed ({process.returncode}); see {log}")
    artifacts = component_artifacts(component)
    stamp.write_text(json.dumps({"recipe": fingerprint, "artifacts": {
        str(file.relative_to(ROOT)): digest(file.read_bytes()) for file in artifacts
    }}, indent=2) + "\n")


def bootloader_hash():
    data = (ROOT / "partitions.csv").read_bytes()
    for path in sorted((ROOT / "bootloader").rglob("*")):
        if path.is_file():
            data += str(path.relative_to(ROOT)).encode() + path.read_bytes()
    return digest(data)


def component_artifacts(component):
    if component == "elrs":
        directory = ROOT / "build/expresslrs/src/.pio/build" / source_config()["expresslrs"]["environment"]
        return [directory / name for name in ("firmware.bin", "partitions.bin", "firmware.elf")]
    if component == "meshtastic":
        directory = ROOT / "build/meshtastic/.pio/build/thinknode_m7"
        candidates = [path for path in directory.glob("firmware-thinknode_m7-*.bin")
                      if not path.name.endswith(".factory.bin")]
        if len(candidates) != 1:
            raise ValueError("expected exactly one Meshtastic application image")
        return [candidates[0], directory / "partitions.bin"]
    directory = ROOT / "build/bootloader/.pio/build/m7_bootloader"
    return [directory / "bootloader.bin", directory / "partitions.bin", directory / "bootloader.elf"]


def validate_bootloader_symbols(output):
    defined = {line.split()[-1] for line in output.splitlines()
               if len(line.split()) == 3 and line.split()[1] in ("T", "t")}
    missing = {"bootloader_before_init", "bootloader_after_init"} - defined
    if missing:
        raise ValueError("bootloader slot-switch hook not linked: " + ", ".join(sorted(missing)))


def validate_symbols(output):
    if not output.strip():
        raise ValueError("empty ELF symbol table")
    forbidden = ("BeginUpdate", "WriteUpdateBytes", "EndUpdate", "lr11xx_firmware_image")
    if any(symbol in output for symbol in forbidden):
        raise ValueError("LR1121 radio updater present in ELRS ELF")


def package():
    parts = read_partitions(ROOT / "partitions.csv")
    artifacts, provenance = {}, {}
    for component in ("elrs", "meshtastic", "bootloader"):
        if component != "bootloader":
            name = "expresslrs" if component == "elrs" else component
            _, state = verify_prepared(name)
            fingerprint = state["recipe"]
        else:
            fingerprint = bootloader_hash()
        stamp = ROOT / "build" / (component + ".built.json")
        if not stamp.is_file():
            raise ValueError(f"{component}: no successful build recorded")
        state = json.loads(stamp.read_text())
        if state["recipe"] != fingerprint:
            raise ValueError(f"{component}: build is stale")
        files = component_artifacts(component)
        for path in files:
            if state["artifacts"].get(str(path.relative_to(ROOT))) != digest(path.read_bytes()):
                raise ValueError(f"{component}: artifact changed since build")
        artifacts[component] = files
        provenance[component] = state
        validate_partition_binary(files[1].read_bytes(), parts)
    for component, slot in (("elrs", "app1"), ("meshtastic", "app0")):
        validate_image(artifacts[component][0].read_bytes(), parts[slot]["size"])
    boot = artifacts["bootloader"][0].read_bytes()
    validate_image(boot, 0x8000)
    if boot[2] != 2 or boot[3] != 0x3f:
        raise ValueError("bootloader must use DIO/80 MHz/8 MB")
    nm_name = "xtensa-esp32s3-elf-nm.exe" if os.name == "nt" else "xtensa-esp32s3-elf-nm"
    nm = list((ROOT / "build/platformio/packages").glob(f"**/{nm_name}"))
    if not nm:
        raise ValueError("ESP32-S3 nm tool missing; cannot verify radio updater absence")
    validate_symbols(run([nm[0], "-C", artifacts["elrs"][2]], capture=True))
    validate_bootloader_symbols(run([nm[0], artifacts["bootloader"][2]], capture=True))
    directory = ROOT / "dist"
    directory.mkdir(exist_ok=True)
    outputs = [("bootloader.bin", artifacts["bootloader"][0], 0),
               ("partitions.bin", artifacts["bootloader"][1], 0x8000),
               ("meshtastic.bin", artifacts["meshtastic"][0], 0x10000),
               ("expresslrs.bin", artifacts["elrs"][0], 0x400000)]
    manifest = {"sources": source_config(), "builds": provenance,
                "partition_table_sha256": digest((ROOT / "partitions.csv").read_bytes()), "images": []}
    for name, source, offset in outputs:
        data = source.read_bytes()
        (directory / name).write_bytes(data)
        manifest["images"].append(dict(file=name, offset=offset, size=len(data), sha256=digest(data)))
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Validated package: {directory}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--local-root", type=Path)
    builder = commands.add_parser("build")
    builder.add_argument("component", choices=("elrs", "meshtastic", "bootloader"))
    commands.add_parser("package")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args.local_root)
        elif args.command == "build":
            build(args.component)
        else:
            package()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
