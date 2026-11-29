#!/usr/bin/env python3
"""Read the ThinkNode M7's ExpressLRS handset menu over Ethernet."""
from dataclasses import dataclass
import ipaddress
from queue import Empty, SimpleQueue
import socket
from threading import Thread
import time
import tkinter as tk
from tkinter import ttk

PORT = 5005
TRANSMITTER = 0xEE
LUA_HANDSET = 0xEF
DEVICE_PING, DEVICE_INFO = 0x28, 0x29
PARAMETER_ENTRY, PARAMETER_READ = 0x2B, 0x2C


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0xD5 if crc & 0x80 else 0)) & 0xFF
    return crc


def request(sock, kind, payload, expected, field=None):
    body = bytes((kind, TRANSMITTER, LUA_HANDSET)) + payload
    frame = bytes((TRANSMITTER, len(body) + 1)) + body + bytes((crc8(body),))
    for _ in range(4):
        sock.send(frame)
        deadline = time.monotonic() + 0.15
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            try:
                reply = sock.recv(1472)
            except socket.timeout:
                break
            if (len(reply) >= 7 and len(reply) == reply[1] + 2
                    and reply[2] == expected and reply[4] == TRANSMITTER
                    and (field is None or reply[5] == field) and crc8(reply[2:]) == 0):
                return reply[5:-1]
    return None


def display(raw):
    return raw.decode("utf-8", errors="replace")


@dataclass(frozen=True)
class Field:
    index: int
    parent: int
    name: str
    value: str


def decode_field(index, data):
    if len(data) < 3 or data[1] & 0x80:
        return None
    kind = data[1] & 0x3F
    name, terminator, tail = data[2:].partition(b"\0")
    if not terminator or not name:
        return None
    value = ""
    if kind == 9:
        options, _, selection = tail.partition(b"\0")
        choices = display(options).split(";")
        if len(selection) >= 4 and selection[0] < len(choices):
            units = display(selection[4:].partition(b"\0")[0])
            value = choices[selection[0]] + units
    elif kind in (10, 12):
        value = display(tail.partition(b"\0")[0])
    elif kind == 13:
        value = "Command"
    return Field(index, data[0], display(name), value)


def read_menu(address):
    fields, missed = [], []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((address, PORT))
        info = request(sock, DEVICE_PING, b"", DEVICE_INFO)
        if info is None:
            raise TimeoutError("No menu reply. Check the IP and use ExpressLRS radio mode.")
        name, _, details = info.partition(b"\0")
        if len(details) < 14 or details[:4] != b"ELRS":
            raise ValueError("The reply did not identify an ExpressLRS transmitter.")
        for index in range(1, details[12] + 1):
            chunks = []
            for chunk in range(16):
                reply = request(sock, PARAMETER_READ, bytes((index, chunk)), PARAMETER_ENTRY, index)
                if reply is None or len(reply) < 3:
                    break
                chunks.append(reply[2:])
                if reply[1] == 0:
                    field = decode_field(index, b"".join(chunks))
                    if field:
                        fields.append(field)
                    break
            if not chunks or reply is None or len(reply) < 3 or reply[1] != 0:
                missed.append(index)
    return display(name), fields, missed


class MenuApp:
    def __init__(self, root):
        self.root = root
        self.results = SimpleQueue()
        root.title("M7 ELRS Menu")
        root.minsize(560, 430)
        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(2, weight=1)
        ttk.Label(frame, text="M7 IPv4 address").grid(row=0, column=0, padx=(0, 8))
        self.address = tk.StringVar(value="192.168.88.50")
        self.entry = ttk.Entry(frame, textvariable=self.address)
        self.entry.grid(row=0, column=1, sticky="ew")
        self.refresh = ttk.Button(frame, text="Read menu", command=self.load)
        self.refresh.grid(row=0, column=2, padx=(8, 0))
        self.title = ttk.Label(frame, text="ExpressLRS menu · read only")
        self.title.grid(row=1, column=0, columnspan=3, sticky="w", pady=(12, 6))
        self.tree = ttk.Treeview(frame, columns=("value",), selectmode="browse")
        self.tree.heading("#0", text="Menu item", anchor="w")
        self.tree.heading("value", text="Current value", anchor="w")
        self.tree.column("#0", width=300)
        self.tree.column("value", width=175)
        self.tree.grid(row=2, column=0, columnspan=3, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=2, column=3, sticky="ns")
        self.status = tk.StringVar(value="Stop any joystick stream before reading the menu.")
        ttk.Label(frame, textvariable=self.status, wraplength=510).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.entry.bind("<Return>", lambda _: self.load())

    def load(self):
        if self.refresh.instate(("disabled",)):
            return
        try:
            address = str(ipaddress.IPv4Address(self.address.get().strip()))
        except ValueError:
            self.status.set("Enter the M7's IPv4 address.")
            return
        self.refresh.state(("disabled",))
        self.entry.state(("disabled",))
        self.status.set(f"Reading menu from {address}:{PORT}…")
        Thread(target=self.fetch, args=(address,), daemon=True).start()
        self.root.after(50, self.show_result)

    def fetch(self, address):
        try:
            self.results.put(read_menu(address))
        except (OSError, ValueError) as error:
            self.results.put(error)

    def show_result(self):
        try:
            result = self.results.get_nowait()
        except Empty:
            self.root.after(50, self.show_result)
            return
        self.refresh.state(("!disabled",))
        self.entry.state(("!disabled",))
        self.tree.delete(*self.tree.get_children())
        if isinstance(result, Exception):
            self.title.configure(text="ExpressLRS menu · read only")
            self.status.set(str(result))
            return
        name, fields, missed = result
        self.title.configure(text=f"{name} · read only")
        for field in fields:
            parent = str(field.parent) if self.tree.exists(str(field.parent)) else ""
            self.tree.insert(parent, "end", iid=str(field.index), text=field.name,
                             values=(field.value,), open=True)
        unread = f" {len(missed)} fields did not reply." if missed else ""
        self.status.set(f"{len(fields)} visible entries read.{unread}")


if __name__ == "__main__":
    root = tk.Tk()
    MenuApp(root)
    root.mainloop()
