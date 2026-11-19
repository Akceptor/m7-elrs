"""PlatformIO pre-script: preserve shared NVS on Arduino startup errors.

Audited Arduino-ESP32 2.0.11 and 2.0.17 esp32-hal-misc.c, initArduino:
https://github.com/espressif/arduino-esp32/blob/2.0.11/cores/esp32/esp32-hal-misc.c
https://github.com/espressif/arduino-esp32/blob/2.0.17/cores/esp32/esp32-hal-misc.c
The package is local to this integration build. Other targets keep stock behavior.
"""
from pathlib import Path
import re

MARKER = 'M7_SHARED_NVS_NO_AUTO_ERASE_V1'

def guarded_core(source):
    if MARKER in source:
        if '#if !defined(M7_DUAL_BOOT)' not in source or 'ESP_ERROR_CHECK(err)' not in source:
            raise RuntimeError('Incomplete Arduino shared-NVS guard')
        return source
    matches = list(re.finditer(r'    if\s*\(err == ESP_ERR_NVS_NO_FREE_PAGES \|\| err == ESP_ERR_NVS_NEW_VERSION_FOUND\)\s*\{', source))
    if len(matches) != 1 or 'void initArduino()' not in source:
        raise RuntimeError('Unsupported Arduino core: expected one initArduino NVS recovery block')
    match = matches[0]
    begin, cursor, depth = match.start(), match.end(), 1
    while cursor < len(source) and depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    block = source[begin:cursor]
    if depth or 'esp_partition_erase_range(partition, 0, partition->size)' not in block or 'err = nvs_flash_init();' not in block:
        raise RuntimeError('Unsupported Arduino core: unexpected NVS recovery implementation')
    replacement = ('    // ' + MARKER + '\n#if !defined(M7_DUAL_BOOT)\n' + block +
                   '\n#else\n    // Stop before any application or RF initialization; preserve shared NVS.\n'
                   '    ESP_ERROR_CHECK(err);\n#endif')
    return source[:begin] + replacement + source[cursor:]

def install(env):
    if not any('M7_DUAL_BOOT' in str(flag) for flag in env.get('BUILD_FLAGS', [])):
        raise RuntimeError('Shared-NVS guard requires explicit M7_DUAL_BOOT build flag')
    framework = env.PioPlatform().get_package_dir('framework-arduinoespressif32')
    if not framework:
        raise RuntimeError('Arduino ESP32 framework package is unavailable')
    core = Path(framework) / 'cores/esp32/esp32-hal-misc.c'
    if not core.is_file():
        raise RuntimeError('Unsupported Arduino core: esp32-hal-misc.c missing')
    original = core.read_text()
    patched = guarded_core(original)
    if original != patched:
        core.write_text(patched)

if 'Import' in globals():
    Import('env')
    install(env)
