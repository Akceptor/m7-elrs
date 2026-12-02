#!/usr/bin/env python3
"""Send joystick axes and buttons to the ThinkNode M7 as CRSF RC channels."""
import ipaddress
import json
import os
from pathlib import Path
import socket
from tempfile import NamedTemporaryFile
import time
import tkinter as tk
from tkinter import ttk

CHANNEL_COUNT = 16
LOW, CENTER, HIGH = 172, 992, 1811
THROTTLE = 2
PERIOD = 0.01
PORT = 5005
LEARN_AXIS_DELTA = 0.45


def mapping_path():
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "M7 Joystick" / "mappings.json"
    config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(config) / "m7-joystick" / "mappings.json"


def load_mappings(path):
    try:
        profiles = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(profiles, dict):
        raise ValueError("The joystick mappings file must contain an object.")
    return profiles


def save_mappings(path, profiles):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(profiles, output, indent=2)
            output.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def crsf_frame(channels):
    if len(channels) != CHANNEL_COUNT or any(not 0 <= value <= 2047 for value in channels):
        raise ValueError("CRSF requires 16 unsigned 11-bit channels")
    packed = sum(value << (11 * index) for index, value in enumerate(channels))
    body = b"\x16" + packed.to_bytes(22, "little")
    crc = 0
    for byte in body:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0xD5 if crc & 0x80 else 0)) & 0xFF
    return b"\xee\x18" + body + bytes([crc])


def channel_value(joystick, source, inverted, index):
    if source == "Unmapped":
        return CENTER if index < 4 and index != THROTTLE else LOW
    kind, number = source.split()
    control = int(number) - 1
    if kind == "Axis":
        position = joystick.get_axis(control)
    else:
        position = 1.0 if joystick.get_button(control) else -1.0
    if inverted:
        position = -position
    position = min(1.0, max(-1.0, position))
    span = CENTER - LOW if position < 0 else HIGH - CENTER
    return CENTER + round(span * position)


class JoystickApp:
    def __init__(self, root, pygame):
        self.root = root
        self.pygame = pygame
        self.joystick = None
        self.devices = {}
        self.socket = None
        self.next_packet = 0
        self.preview_at = 0
        self.rescan_needed = False
        self.learning = None
        self.mapping_file = mapping_path()
        self.controls = []
        self.sources = []
        self.inverted = []
        self.values = []
        self.status = tk.StringVar(value="Connect a joystick to begin.")
        self.address = tk.StringVar(value="192.168.88.50")
        self.device = tk.StringVar()

        root.title("M7 Joystick")
        root.minsize(740, 495)
        root.protocol("WM_DELETE_WINDOW", self.close)
        content = ttk.Frame(root, padding=18)
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=1)
        ttk.Label(content, text="Joystick").grid(row=0, column=0, sticky="w")
        self.selector = ttk.Combobox(content, textvariable=self.device, state="readonly")
        self.selector.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.selector.bind("<<ComboboxSelected>>", self.select_device)
        self.refresh_button = ttk.Button(content, text="Refresh", command=self.refresh_devices)
        self.refresh_button.grid(row=1, column=1, sticky="w")
        ttk.Label(content, text="M7 IPv4 address").grid(row=2, column=0, sticky="w", pady=(12, 0))
        self.address_entry = ttk.Entry(content, textvariable=self.address)
        self.address_entry.grid(row=3, column=0, sticky="ew", padx=(0, 8))
        ttk.Label(content, text=f"UDP {PORT} · 100 Hz target").grid(row=3, column=1, sticky="w")

        mappings = ttk.LabelFrame(content, text="CRSF channel mapping", padding=10)
        mappings.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=14)
        channels = ("Roll", "Pitch", "Throttle", "Yaw")
        for index in range(CHANNEL_COUNT):
            column = 5 * (index // 8)
            row = index % 8
            label = f"CH {index + 1}" + (f"  {channels[index]}" if index < 4 else "")
            ttk.Label(mappings, text=label, width=15).grid(row=row, column=column, sticky="w", pady=2)
            source = tk.StringVar(value="Unmapped")
            reverse = tk.BooleanVar()
            value = tk.StringVar(value="—")
            menu = ttk.Combobox(mappings, textvariable=source, state="readonly", width=12)
            menu.grid(row=row, column=column + 1, sticky="ew")
            menu.bind("<<ComboboxSelected>>", self.save_mapping)
            learn = ttk.Button(mappings, text="Learn", width=6,
                               command=lambda index=index: self.learn(index))
            learn.grid(row=row, column=column + 2, padx=(4, 0))
            toggle = ttk.Checkbutton(mappings, text="Invert", variable=reverse,
                                     command=self.save_mapping)
            toggle.grid(row=row, column=column + 3, padx=(4, 0))
            ttk.Label(mappings, textvariable=value, width=5, anchor="e").grid(
                row=row, column=column + 4, padx=(0, 12))
            self.controls.append((menu, toggle, learn))
            self.sources.append(source)
            self.inverted.append(reverse)
            self.values.append(value)

        self.start_button = ttk.Button(content, text="Start sending", command=self.start)
        self.start_button.grid(row=5, column=0, sticky="w")
        self.stop_button = ttk.Button(content, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=5, column=1, sticky="w")
        ttk.Label(content, textvariable=self.status, wraplength=610).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(10, 0))
        root.bind("<Escape>", self.escape)
        self.refresh_devices()
        root.after(5, self.tick)

    def refresh_devices(self):
        selected = self.joystick.get_instance_id() if self.joystick else None
        devices = {}
        for index in range(self.pygame.joystick.get_count()):
            joystick = self.pygame.joystick.Joystick(index)
            devices[f"{joystick.get_name()} ({index + 1})"] = joystick
        self.devices = devices
        self.selector.configure(values=list(devices))
        current = next((key for key, joy in devices.items() if joy.get_instance_id() == selected), "")
        self.device.set(current or next(iter(devices), ""))
        if not current:
            self.select_device()

    def select_device(self, event=None):
        self.cancel_learning()
        self.joystick = self.devices.get(self.device.get())
        axes = self.joystick.get_numaxes() if self.joystick else 0
        buttons = self.joystick.get_numbuttons() if self.joystick else 0
        choices = ["Unmapped"] + [f"Axis {i + 1}" for i in range(axes)] + [
            f"Button {i + 1}" for i in range(buttons)]
        saved = []
        load_error = None
        if self.joystick:
            try:
                saved = load_mappings(self.mapping_file).get(self.joystick.get_guid(), [])
            except (OSError, ValueError) as error:
                load_error = error
        if not isinstance(saved, list):
            saved = []
        for index, (menu, _, learn) in enumerate(self.controls):
            menu.configure(values=choices)
            learn.configure(state="normal" if self.joystick else "disabled")
            if index < min(axes, 4):
                source = f"Axis {index + 1}"
            elif 4 <= index < buttons + 4:
                source = f"Button {index - 3}"
            else:
                source = "Unmapped"
            inverted = False
            if index < len(saved) and isinstance(saved[index], dict):
                entry = saved[index]
                if entry.get("source") in choices:
                    source = entry["source"]
                    inverted = entry.get("inverted") is True
            self.sources[index].set(source)
            self.inverted[index].set(inverted)
        self.start_button.configure(state="normal" if self.joystick else "disabled")
        self.status.set("Confirm channel mapping and lower throttle before starting."
                        if self.joystick else "Connect a joystick to begin.")
        if load_error:
            self.status.set(f"Using default mappings. Could not load saved mappings: {load_error}")

    def save_mapping(self, event=None):
        if not self.joystick:
            return False
        try:
            profiles = load_mappings(self.mapping_file)
            profiles[self.joystick.get_guid()] = [
                {"source": source.get(), "inverted": inverted.get()}
                for source, inverted in zip(self.sources, self.inverted)
            ]
            save_mappings(self.mapping_file, profiles)
        except (OSError, ValueError) as error:
            self.status.set(f"Mapping applied. Could not save mappings: {error}")
            return False
        return True

    def channels(self):
        return [channel_value(self.joystick, source.get(), invert.get(), index)
                for index, (source, invert) in enumerate(zip(self.sources, self.inverted))]

    def learn(self, index):
        if self.socket is not None or not self.joystick:
            return
        self.cancel_learning()
        try:
            axes = [self.joystick.get_axis(i) for i in range(self.joystick.get_numaxes())]
            buttons = [self.joystick.get_button(i) for i in range(self.joystick.get_numbuttons())]
        except self.pygame.error as error:
            self.status.set(f"Cannot read joystick: {error}")
            return
        self.learning = index, axes, buttons
        self.controls[index][2].configure(text="Cancel", command=self.escape)
        self.start_button.configure(state="disabled")
        self.status.set(f"CH {index + 1}: move an axis or press a button. Esc cancels.")

    def cancel_learning(self):
        if self.learning is not None:
            index = self.learning[0]
            self.controls[index][2].configure(text="Learn", command=lambda: self.learn(index))
            self.learning = None
            self.start_button.configure(state="normal" if self.joystick else "disabled")

    def escape(self, event=None):
        if self.learning is not None:
            self.cancel_learning()
            self.status.set("Learning canceled.")
        else:
            self.stop()

    def poll_learning(self):
        index, baseline, buttons = self.learning
        for button, previous in enumerate(buttons):
            pressed = self.joystick.get_button(button)
            buttons[button] = pressed
            if pressed and not previous:
                self.assign_learned(index, f"Button {button + 1}")
                return
        movement = [abs(self.joystick.get_axis(axis) - initial)
                    for axis, initial in enumerate(baseline)]
        if movement:
            axis = max(range(len(movement)), key=movement.__getitem__)
            if movement[axis] >= LEARN_AXIS_DELTA:
                self.assign_learned(index, f"Axis {axis + 1}")

    def assign_learned(self, index, source):
        self.sources[index].set(source)
        self.cancel_learning()
        if self.save_mapping():
            self.status.set(f"CH {index + 1} mapped to {source}. Mapping saved.")

    def set_streaming(self, active):
        for widget in (self.address_entry, self.refresh_button):
            widget.configure(state="disabled" if active else "normal")
        self.selector.configure(state="disabled" if active else "readonly")
        for menu, toggle, learn in self.controls:
            menu.configure(state="disabled" if active else "readonly")
            toggle.configure(state="disabled" if active else "normal")
            learn.configure(state="disabled" if active or not self.joystick else "normal")
        self.start_button.configure(state="disabled" if active or not self.joystick else "normal")
        self.stop_button.configure(state="normal" if active else "disabled")

    def start(self):
        if self.socket is not None or not self.joystick or self.learning is not None:
            return
        try:
            target = str(ipaddress.IPv4Address(self.address.get().strip()))
            if self.channels()[THROTTLE] > LOW + 82:
                self.status.set("Lower CH 3 throttle to start. Check its axis and invert setting.")
                return
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.socket.connect((target, PORT))
            self.socket.setblocking(False)
        except (OSError, ValueError, self.pygame.error) as error:
            self.stop(f"Cannot start: {error}")
            return
        self.next_packet = time.monotonic()
        self.set_streaming(True)
        self.status.set(f"Sending to {target}:{PORT}. Press Esc to stop.")

    def stop(self, message="Stopped sending."):
        self.cancel_learning()
        if self.socket is not None:
            self.socket.close()
            self.socket = None
        self.set_streaming(False)
        self.status.set(message)

    def tick(self):
        for event in self.pygame.event.get():
            if event.type == self.pygame.JOYDEVICEREMOVED:
                if self.joystick and event.instance_id == self.joystick.get_instance_id():
                    self.stop("Joystick disconnected. Sending stopped.")
                    self.joystick = None
                self.rescan_needed = True
            elif event.type == self.pygame.JOYDEVICEADDED:
                self.rescan_needed = True
        if self.rescan_needed and self.socket is None:
            self.rescan_needed = False
            self.refresh_devices()
        now = time.monotonic()
        send = self.socket is not None and now >= self.next_packet
        preview = now >= self.preview_at
        if self.joystick and (send or preview or self.learning is not None):
            try:
                if self.learning is not None:
                    self.poll_learning()
                if send or preview:
                    channels = self.channels()
                if send:
                    self.socket.send(crsf_frame(channels))
                    self.next_packet += PERIOD
                    if self.next_packet <= now:
                        self.next_packet = now + PERIOD
                if preview:
                    for value, channel in zip(self.values, channels):
                        value.set(str(channel))
                    self.preview_at = now + 0.05
            except (OSError, self.pygame.error) as error:
                self.stop(f"Sending stopped: {error}")
        if not self.joystick and preview:
            for value in self.values:
                value.set("—")
            self.preview_at = now + 0.05
        self.root.after(5, self.tick)

    def close(self):
        self.stop()
        self.root.destroy()


def main():
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
    try:
        import pygame
    except ImportError as error:
        raise SystemExit("Install pygame with python -m pip install pygame==2.6.1") from error
    pygame.display.init()
    pygame.joystick.init()
    try:
        root = tk.Tk()
        JoystickApp(root, pygame)
        root.mainloop()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
