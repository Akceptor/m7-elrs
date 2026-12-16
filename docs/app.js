import { ESPLoader, Transport } from "https://unpkg.com/esptool-js@0.4.5/bundle.js";

const PREBUILT_BASES = ["./prebuilt", "../prebuilt"];

const BACKUP_TARGETS = {
  full: { offset: 0x0, size: 0x800000, filename: "m7-full-backup-8mb.bin", label: "Full 8 MB Flash" },
  meshtastic: { offset: 0x10000, size: 0x2f0000, filename: "m7-meshtastic-backup.bin", label: "Meshtastic App" },
  elrs: { offset: 0x400000, size: 0x300000, filename: "m7-elrs-backup.bin", label: "ExpressLRS App" },
  bootloader: { offset: 0x0, size: 0x9000, filename: "m7-bootloader-partitions-backup.bin", label: "Bootloader + Partitions" },
};

const OFFSETS = {
  bootloader: 0x0,
  partitions: 0x8000,
  meshtastic: 0x10000,
  expresslrs: 0x400000,
  elrsfs: 0x700000,
  elrsfsSize: 0x40000,
  slotctr: 0x740000,
  slotctrSize: 0x1000,
};

const PRESETS = {
  "add-elrs": {
    bootloader: true,
    partitions: true,
    meshtastic: false,
    expresslrs: true,
    initElrs: true,
  },
  "full-first": {
    bootloader: true,
    partitions: true,
    meshtastic: true,
    expresslrs: true,
    initElrs: true,
  },
  "update-both": {
    bootloader: true,
    partitions: true,
    meshtastic: true,
    expresslrs: true,
    initElrs: false,
  },
};

const el = {
  browserWarning: document.getElementById("browser-warning"),
  status: document.getElementById("connection-status"),
  btnConnect: document.getElementById("btn-connect"),
  btnDisconnect: document.getElementById("btn-disconnect"),
  baudSelect: document.getElementById("baud-select"),
  chipInfo: document.getElementById("chip-info"),
  presetBtns: document.querySelectorAll(".preset-btn"),
  chkBootloader: document.getElementById("chk-bootloader"),
  chkPartitions: document.getElementById("chk-partitions"),
  chkMeshtastic: document.getElementById("chk-meshtastic"),
  chkExpresslrs: document.getElementById("chk-expresslrs"),
  chkInitElrs: document.getElementById("chk-init-elrs"),
  btnFlash: document.getElementById("btn-flash"),
  btnSwitchOta: document.getElementById("btn-switch-ota"),
  backupTarget: document.getElementById("backup-target"),
  btnBackup: document.getElementById("btn-backup"),
  btnReadMesh: document.getElementById("btn-read-mesh"),
  btnReadElrs: document.getElementById("btn-read-elrs"),
  deviceInfoOut: document.getElementById("device-info-out"),
  progressWrap: document.getElementById("progress-wrap"),
  progressText: document.getElementById("progress-text"),
  progressPct: document.getElementById("progress-pct"),
  progressFill: document.getElementById("progress-fill"),
  consoleLog: document.getElementById("console-log"),
  btnClearLog: document.getElementById("btn-clear-log"),
};

let port = null;
let transport = null;
let espLoader = null;
let isBusy = false;

if (!("serial" in navigator)) {
  el.browserWarning.classList.remove("hidden");
  el.btnConnect.disabled = true;
}

function log(msg) {
  const ts = new Date().toLocaleTimeString();
  el.consoleLog.textContent += `[${ts}] ${msg}\n`;
  el.consoleLog.scrollTop = el.consoleLog.scrollHeight;
}

const espTerminal = {
  clean() {
    el.consoleLog.textContent = "";
  },
  writeLine(data) {
    log(data);
  },
  write(data) {
    el.consoleLog.textContent += data;
    el.consoleLog.scrollTop = el.consoleLog.scrollHeight;
  },
};

function setConnectedUI(connected) {
  el.status.textContent = connected ? "Connected" : "Disconnected";
  el.status.className = `status-pill ${connected ? "connected" : "disconnected"}`;
  el.btnConnect.disabled = connected || isBusy;
  el.btnDisconnect.disabled = !connected || isBusy;
  el.btnFlash.disabled = !connected || isBusy;
  el.btnSwitchOta.disabled = !connected || isBusy;
  el.btnBackup.disabled = !connected || isBusy;
  el.baudSelect.disabled = connected || isBusy;
}

function setBusy(busy) {
  isBusy = busy;
  setConnectedUI(Boolean(espLoader));
}

function setProgress(text, pct) {
  el.progressWrap.classList.remove("hidden");
  el.progressText.textContent = text;
  const clamped = Math.max(0, Math.min(100, Math.round(pct)));
  el.progressPct.textContent = `${clamped}%`;
  el.progressFill.style.width = `${clamped}%`;
}

function uint8ToBinaryString(bytes) {
  const CHUNK = 0x8000;
  let result = "";
  for (let i = 0; i < bytes.length; i += CHUNK) {
    result += String.fromCharCode.apply(null, bytes.subarray(i, i + CHUNK));
  }
  return result;
}

function makeErasedBlock(size) {
  const buf = new Uint8Array(size);
  buf.fill(0xff);
  return uint8ToBinaryString(buf);
}

async function fetchBinary(filename) {
  for (const base of PREBUILT_BASES) {
    const url = `${base}/${filename}`;
    try {
      const resp = await fetch(url);
      if (resp.ok) {
        const buf = await resp.arrayBuffer();
        log(`Loaded ${filename} (${buf.byteLength} bytes) from ${url}`);
        return uint8ToBinaryString(new Uint8Array(buf));
      }
    } catch {
      // Try next base path
    }
  }
  throw new Error(`Could not fetch ${filename} from prebuilt/`);
}

function applyPreset(name) {
  const preset = PRESETS[name];
  if (!preset) return;
  el.chkBootloader.checked = preset.bootloader;
  el.chkPartitions.checked = preset.partitions;
  el.chkMeshtastic.checked = preset.meshtastic;
  el.chkExpresslrs.checked = preset.expresslrs;
  el.chkInitElrs.checked = preset.initElrs;
  el.presetBtns.forEach((b) => {
    b.classList.toggle("active", b.dataset.preset === name);
  });
}

el.presetBtns.forEach((btn) => {
  btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
});

el.btnClearLog.addEventListener("click", () => {
  el.consoleLog.textContent = "";
});

el.btnConnect.addEventListener("click", async () => {
  try {
    setBusy(true);
    port = await navigator.serial.requestPort();
    transport = new Transport(port, true);
    const baudrate = Number(el.baudSelect.value);

    espLoader = new ESPLoader({
      transport,
      baudrate,
      terminal: espTerminal,
    });

    log(`Connecting at ${baudrate} baud...`);
    const chip = await espLoader.main();
    log(`Detected chip: ${chip}`);

    if (!chip.toUpperCase().includes("ESP32-S3")) {
      throw new Error(`Expected ESP32-S3, got ${chip}. Aborting.`);
    }

    el.chipInfo.textContent = `Chip: ${chip} | Baud: ${baudrate}`;
    el.chipInfo.classList.remove("hidden");
  } catch (err) {
    log(`Connection error: ${err.message}`);
    await disconnect();
  } finally {
    setBusy(false);
  }
});

async function disconnect() {
  try {
    if (transport) {
      await transport.disconnect();
    }
  } catch {
    // Ignore disconnect errors
  }
  port = null;
  transport = null;
  espLoader = null;
  el.chipInfo.classList.add("hidden");
  setConnectedUI(false);
}

el.btnDisconnect.addEventListener("click", async () => {
  await disconnect();
  log("Disconnected.");
});

el.btnFlash.addEventListener("click", async () => {
  if (!espLoader) return;

  const fileArray = [];
  try {
    setBusy(true);
    setProgress("Loading firmware images...", 0);

    if (el.chkBootloader.checked) {
      fileArray.push({ data: await fetchBinary("bootloader.bin"), address: OFFSETS.bootloader });
    }
    if (el.chkPartitions.checked) {
      fileArray.push({ data: await fetchBinary("partitions.bin"), address: OFFSETS.partitions });
    }
    if (el.chkMeshtastic.checked) {
      fileArray.push({ data: await fetchBinary("meshtastic.bin"), address: OFFSETS.meshtastic });
    }
    if (el.chkExpresslrs.checked) {
      fileArray.push({ data: await fetchBinary("expresslrs.bin"), address: OFFSETS.expresslrs });
    }
    if (el.chkInitElrs.checked) {
      log("Preparing erased ELRS FS (0x700000, 256 KB) and Boot Counter (0x740000, 4 KB)...");
      fileArray.push({ data: makeErasedBlock(OFFSETS.elrsfsSize), address: OFFSETS.elrsfs });
      fileArray.push({ data: makeErasedBlock(OFFSETS.slotctrSize), address: OFFSETS.slotctr });
    }

    if (fileArray.length === 0) {
      log("Nothing selected to flash.");
      return;
    }

    log(`Flashing ${fileArray.length} region(s)...`);
    await espLoader.writeFlash({
      fileArray,
      flashSize: "8MB",
      flashMode: "dio",
      flashFreq: "80m",
      eraseAll: false,
      compress: true,
      reportProgress: (fileIndex, written, total) => {
        const pct = total > 0 ? (written / total) * 100 : 0;
        setProgress(`Flashing region ${fileIndex + 1}/${fileArray.length}`, pct);
      },
    });

    setProgress("Flash complete! Resetting device...", 100);
    await espLoader.hardReset();
    log("Done! Device reset. Use 3x quick power cycles to switch between Meshtastic and ExpressLRS.");
  } catch (err) {
    log(`Flash failed: ${err.message}`);
    setProgress("Flash failed", 0);
  } finally {
    setBusy(false);
  }
});

el.btnBackup.addEventListener("click", async () => {
  if (!espLoader) return;
  const target = BACKUP_TARGETS[el.backupTarget.value] || BACKUP_TARGETS.full;
  try {
    setBusy(true);
    setProgress(`Reading ${target.label}...`, 0);
    log(`Reading ${target.label} (0x${target.offset.toString(16)}, ${target.size} bytes)...`);

    const data = await espLoader.readFlash(target.offset, target.size, (packet, progress, totalSize) => {
      const pct = totalSize > 0 ? (progress / totalSize) * 100 : 0;
      setProgress(`Backing up ${target.label}...`, pct);
    });

    const blob = new Blob([data], { type: "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = target.filename;
    a.click();
    URL.revokeObjectURL(url);

    setProgress("Backup complete!", 100);
    log(`Saved ${target.filename}`);
  } catch (err) {
    log(`Backup failed: ${err.message}`);
    setProgress("Backup failed", 0);
  } finally {
    setBusy(false);
  }
});

// --- OTA Slot Switching ---
function espCrc32Le(uint32Val) {
  let crc = 0xffffffff;
  for (let i = 0; i < 4; i++) {
    crc ^= (uint32Val >>> (i * 8)) & 0xff;
    for (let b = 0; b < 8; b++) {
      crc = (crc & 1) ? ((crc >>> 1) ^ 0xedb88320) : (crc >>> 1);
    }
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function readU32LE(buf, offset) {
  return (buf[offset] | (buf[offset + 1] << 8) | (buf[offset + 2] << 16) | (buf[offset + 3] << 24)) >>> 0;
}

function writeU32LE(buf, offset, val) {
  buf[offset] = val & 0xff;
  buf[offset + 1] = (val >>> 8) & 0xff;
  buf[offset + 2] = (val >>> 16) & 0xff;
  buf[offset + 3] = (val >>> 24) & 0xff;
}

el.btnSwitchOta.addEventListener("click", async () => {
  if (!espLoader) return;
  try {
    setBusy(true);
    setProgress("Reading otadata (0xe000)...", 20);
    const otadata = await espLoader.readFlash(0xe000, 0x2000);
    const seq0 = readU32LE(otadata, 0);
    const seq1 = readU32LE(otadata, 0x1000);

    const valid0 = seq0 !== 0xffffffff && seq0 !== 0;
    const valid1 = seq1 !== 0xffffffff && seq1 !== 0;
    let activeSlot = 0;
    let maxSeq = 0;
    if (valid0 && valid1) {
      activeSlot = seq1 > seq0 ? 1 : 0;
      maxSeq = Math.max(seq0, seq1);
    } else if (valid1) {
      activeSlot = 1;
      maxSeq = seq1;
    } else if (valid0) {
      activeSlot = 0;
      maxSeq = seq0;
    }

    const nextSlot = activeSlot === 0 ? 1 : 0;
    const nextSeq = maxSeq + 1;
    const sectorOffset = 0xe000 + nextSlot * 0x1000;

    const sector = new Uint8Array(0x1000);
    sector.fill(0xff);
    writeU32LE(sector, 0, nextSeq);
    writeU32LE(sector, 24, 0xffffffff); // ESP_OTA_IMG_VALID / NEW
    writeU32LE(sector, 28, espCrc32Le(nextSeq));

    log(`Current OTA slot: ${activeSlot} (${activeSlot === 0 ? "Meshtastic" : "ExpressLRS"}). Switching to slot ${nextSlot} (${nextSlot === 0 ? "Meshtastic" : "ExpressLRS"})...`);
    setProgress(`Writing otadata for slot ${nextSlot}...`, 70);

    await espLoader.writeFlash({
      fileArray: [{ data: uint8ToBinaryString(sector), address: sectorOffset }],
      flashSize: "8MB",
      flashMode: "dio",
      flashFreq: "80m",
      eraseAll: false,
      compress: true,
    });

    setProgress(`Switched to slot ${nextSlot}! Resetting...`, 100);
    await espLoader.hardReset();
    log(`Switched to slot ${nextSlot} (${nextSlot === 0 ? "Meshtastic" : "ExpressLRS"}) and reset device.`);
  } catch (err) {
    log(`OTA switch failed: ${err.message}`);
    setProgress("OTA switch failed", 0);
  } finally {
    setBusy(false);
  }
});

// --- Normal Boot Mode: Meshtastic / ELRS Info ---
function showDeviceInfo(text) {
  el.deviceInfoOut.classList.remove("hidden");
  el.deviceInfoOut.textContent = text;
}

function parseProtoFields(bytes) {
  const fields = [];
  let i = 0;
  const readVarint = () => {
    let val = 0, shift = 0;
    while (i < bytes.length) {
      const b = bytes[i++];
      val |= (b & 0x7f) << shift;
      if ((b & 0x80) === 0) break;
      shift += 7;
    }
    return val >>> 0;
  };
  while (i < bytes.length) {
    const tag = readVarint();
    const fieldNum = tag >>> 3;
    const wireType = tag & 0x7;
    if (wireType === 0) {
      fields.push({ fieldNum, wireType, value: readVarint() });
    } else if (wireType === 2) {
      const len = readVarint();
      fields.push({ fieldNum, wireType, value: bytes.subarray(i, i + len) });
      i += len;
    } else if (wireType === 5) {
      fields.push({ fieldNum, wireType, value: readU32LE(bytes, i) });
      i += 4;
    } else if (wireType === 1) {
      i += 8;
    } else {
      break;
    }
  }
  return fields;
}

function decodeText(bytes) {
  return new TextDecoder().decode(bytes);
}

el.btnReadMesh.addEventListener("click", async () => {
  let serPort = null;
  try {
    serPort = await navigator.serial.requestPort();
    await serPort.open({ baudRate: 115200 });
    showDeviceInfo("Requesting Meshtastic node list...");

    const writer = serPort.writable.getWriter();
    // ToRadio { want_config_id: 1 } framed with 0x94 0xC3
    await writer.write(new Uint8Array([0x94, 0xc3, 0x00, 0x02, 0x18, 0x01]));
    writer.releaseLock();

    const reader = serPort.readable.getReader();
    const chunks = [];
    const deadline = Date.now() + 2500;
    while (Date.now() < deadline) {
      const res = await Promise.race([
        reader.read(),
        new Promise((r) => setTimeout(() => r({ done: true }), Math.max(50, deadline - Date.now()))),
      ]);
      if (res.done || !res.value) break;
      chunks.push(res.value);
    }
    reader.releaseLock();

    const totalLen = chunks.reduce((s, c) => s + c.length, 0);
    const buf = new Uint8Array(totalLen);
    let off = 0;
    for (const c of chunks) {
      buf.set(c, off);
      off += c.length;
    }

    const nodes = [];
    let myNodeNum = null;
    for (let idx = 0; idx + 4 < buf.length; idx++) {
      if (buf[idx] === 0x94 && buf[idx + 1] === 0xc3) {
        const len = (buf[idx + 2] << 8) | buf[idx + 3];
        if (len > 0 && idx + 4 + len <= buf.length) {
          const payload = buf.subarray(idx + 4, idx + 4 + len);
          for (const f of parseProtoFields(payload)) {
            if (f.fieldNum === 3 && f.wireType === 2) {
              const myF = parseProtoFields(f.value).find((x) => x.fieldNum === 1);
              if (myF) myNodeNum = myF.value;
            } else if (f.fieldNum === 4 && f.wireType === 2) {
              const nf = parseProtoFields(f.value);
              const num = nf.find((x) => x.fieldNum === 1)?.value;
              const userBytes = nf.find((x) => x.fieldNum === 2 && x.wireType === 2)?.value;
              let shortName = "", longName = "";
              if (userBytes) {
                const uf = parseProtoFields(userBytes);
                const lf = uf.find((x) => x.fieldNum === 2 && x.wireType === 2);
                const sf = uf.find((x) => x.fieldNum === 3 && x.wireType === 2);
                if (lf) longName = decodeText(lf.value);
                if (sf) shortName = decodeText(sf.value);
              }
              if (num !== undefined) {
                nodes.push(`!${num.toString(16).padStart(8, "0")}  ${shortName || "????"}  ${longName || "(unknown)"}`);
              }
            }
          }
          idx += 3 + len;
        }
      }
    }

    if (nodes.length === 0 && myNodeNum === null) {
      showDeviceInfo("No Meshtastic protobuf frames received. Make sure the M7 is booted in Meshtastic mode.");
    } else {
      const header = myNodeNum !== null ? `My Node: !${myNodeNum.toString(16).padStart(8, "0")}\n` : "";
      showDeviceInfo(`${header}Nodes around (${nodes.length}):\n${nodes.join("\n")}`);
    }
  } catch (err) {
    showDeviceInfo(`Meshtastic read error: ${err.message}`);
  } finally {
    if (serPort) {
      try { await serPort.close(); } catch {}
    }
  }
});

el.btnReadElrs.addEventListener("click", async () => {
  let serPort = null;
  try {
    serPort = await navigator.serial.requestPort();
    await serPort.open({ baudRate: 115200 });
    showDeviceInfo("Listening on USB serial (115200 baud) for 2s...\nNote: Full ELRS Lua menu is served over Ethernet UDP port 5005 (see tools/m7_elrs_menu.py).");

    const reader = serPort.readable.getReader();
    let text = "";
    const deadline = Date.now() + 2000;
    while (Date.now() < deadline) {
      const res = await Promise.race([
        reader.read(),
        new Promise((r) => setTimeout(() => r({ done: true }), Math.max(50, deadline - Date.now()))),
      ]);
      if (res.done || !res.value) break;
      text += new TextDecoder().decode(res.value);
    }
    reader.releaseLock();

    showDeviceInfo(
      `ELRS Serial Output:\n${text.trim() || "(no serial output)"}\n\n` +
      `Tip: For full ELRS Lua menu & parameters, run tools/m7_elrs_menu.py over Ethernet (192.168.88.50:5005).`
    );
  } catch (err) {
    showDeviceInfo(`ELRS serial read error: ${err.message}`);
  } finally {
    if (serPort) {
      try { await serPort.close(); } catch {}
    }
  }
});
