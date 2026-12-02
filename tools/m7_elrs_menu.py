#!/usr/bin/env python3
"""Configure the ThinkNode M7's ExpressLRS handset menu over Ethernet."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
from queue import Empty, SimpleQueue
import socket
from threading import Thread
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

PORT = 5005
TRANSMITTER = 0xEE
LUA_HANDSET = 0xEF
DEVICE_PING, DEVICE_INFO = 0x28, 0x29
PARAMETER_ENTRY, PARAMETER_READ, PARAMETER_WRITE = 0x2B, 0x2C, 0x2D
COMMAND_IDLE, COMMAND_START, COMMAND_RUNNING, COMMAND_CONFIRM = 0, 1, 2, 3
COMMAND_ACCEPT, COMMAND_CANCEL, COMMAND_QUERY = 4, 5, 6
INTEGER_TYPES = (0, 1)  # UINT8 and INT8, the one-byte Lua write values


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0xD5 if crc & 0x80 else 0)) & 0xFF
    return crc


def send_frame(sock, kind, payload):
    body = bytes((kind, TRANSMITTER, LUA_HANDSET)) + payload
    frame = bytes((TRANSMITTER, len(body) + 1)) + body + bytes((crc8(body),))
    sock.send(frame)


def request(sock, kind, payload, expected, field=None, attempts=4):
    for _ in range(attempts):
        send_frame(sock, kind, payload)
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
    kind: int
    current: int | None = None
    minimum: int = 0
    maximum: int = 0
    choices: tuple[str, ...] = ()
    command_state: int = COMMAND_IDLE
    command_message: str = ""


def decode_field(index, data):
    if len(data) < 3 or data[1] & 0x80:
        return None
    kind = data[1] & 0x3F
    name, terminator, tail = data[2:].partition(b"\0")
    if not terminator or not name:
        return None
    value = ""
    properties = {}
    if kind == 9:
        options, _, selection = tail.partition(b"\0")
        choices = tuple(display(options).split(";"))
        if len(selection) >= 4 and selection[0] < len(choices):
            units = display(selection[4:].partition(b"\0")[0])
            value = choices[selection[0]] + units
            properties.update(current=selection[0], minimum=selection[1],
                              maximum=selection[2], choices=choices)
    elif kind in INTEGER_TYPES and len(tail) >= 4:
        current, minimum, maximum = (
            int.from_bytes(bytes((byte,)), "big", signed=kind == 1) for byte in tail[:3])
        value = str(current) + display(tail[4:].partition(b"\0")[0])
        properties.update(current=current, minimum=minimum, maximum=maximum)
    elif kind in (10, 12):
        value = display(tail.partition(b"\0")[0])
    elif kind == 13:
        if len(tail) < 3:
            return None
        message = display(tail[2:].partition(b"\0")[0]).strip()
        value = message or "Command"
        properties.update(command_state=tail[0], command_message=message)
    return Field(index, data[0], display(name), value, kind, **properties)


def read_field(sock, index):
    chunks = []
    for chunk in range(16):
        reply = request(sock, PARAMETER_READ, bytes((index, chunk)), PARAMETER_ENTRY, index)
        if reply is None or len(reply) < 3:
            break
        chunks.append(reply[2:])
        if reply[1] == 0:
            return decode_field(index, b"".join(chunks)), True
    return None, False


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
            field, received = read_field(sock, index)
            if field:
                fields.append(field)
            if not received:
                missed.append(index)
    return display(name), fields, missed


def write_parameter(address, field, value):
    if (field.current is None or not field.minimum <= value <= field.maximum
            or (field.kind == 9 and (value >= len(field.choices) or not field.choices[value]))):
        raise ValueError(f"{field.name}: value is outside the available settings.")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((address, PORT))
        send_frame(sock, PARAMETER_WRITE, bytes((field.index, value & 0xFF)))
        for _ in range(4):
            time.sleep(0.08)
            readback, _ = read_field(sock, field.index)
            if readback is not None and readback.current == value:
                return readback
    raise ValueError(f"{field.name}: the M7 did not report the requested value.")


def command_response(sock, index, step):
    chunks = []
    for _ in range(16):
        reply = request(sock, PARAMETER_WRITE, bytes((index, step)),
                        PARAMETER_ENTRY, index, attempts=1)
        if reply is None or len(reply) < 3:
            raise TimeoutError("The M7 did not acknowledge the command. Its outcome is unknown.")
        chunks.append(reply[2:])
        if reply[1] == 0:
            field = decode_field(index, b"".join(chunks))
            if field is not None and field.kind == 13:
                return field
            break
        step = COMMAND_QUERY
    raise ValueError("The M7 returned an invalid command response.")


def run_command(address, index, step):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((address, PORT))
        result = command_response(sock, index, step)
        deadline = time.monotonic() + 3
        while result.command_state == COMMAND_RUNNING and time.monotonic() < deadline:
            time.sleep(0.25)
            try:
                result = command_response(sock, index, COMMAND_QUERY)
            except TimeoutError:
                raise TimeoutError(
                    "The M7 accepted the command and stopped responding before reporting completion."
                ) from None
        return result


class SelectionDialog(simpledialog.Dialog):
    def __init__(self, parent, field):
        self.field = field
        self.options = [(index, label) for index, label in enumerate(field.choices)
                        if field.minimum <= index <= field.maximum and label]
        super().__init__(parent, title=field.name)

    def body(self, frame):
        labels = [label for _, label in self.options]
        self.menu = ttk.Combobox(frame, values=labels, state="readonly")
        self.menu.pack(fill="x", expand=True)
        current = next((i for i, (index, _) in enumerate(self.options)
                        if index == self.field.current), 0)
        self.menu.current(current)
        return self.menu

    def apply(self):
        self.result = self.options[self.menu.current()][0]


class MenuApp:
    def __init__(self, root):
        self.root = root
        self.results = SimpleQueue()
        self.fields = {}
        self.menu_address = None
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
        self.title = ttk.Label(frame, text="ExpressLRS menu")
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
        actions = ttk.Frame(frame)
        actions.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.edit_button = ttk.Button(actions, text="Edit value", command=self.edit)
        self.edit_button.pack(side="left")
        self.run_button = ttk.Button(actions, text="Run command", command=self.run)
        self.run_button.pack(side="left", padx=8)
        self.cancel_button = ttk.Button(actions, text="Cancel command", command=self.cancel)
        self.cancel_button.pack(side="left")
        self.status = tk.StringVar(value="Stop any joystick stream before using the menu.")
        ttk.Label(frame, textvariable=self.status, wraplength=510).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.entry.bind("<Return>", lambda _: self.load())
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.update_actions())
        self.address.trace_add("write", lambda *_: self.update_actions())
        self.update_actions()

    def selected_field(self):
        selected = self.tree.selection()
        if (selected and self.menu_address == self.address.get().strip()
                and not self.refresh.instate(("disabled",))):
            return self.fields.get(int(selected[0]))
        return None

    def update_actions(self):
        field = self.selected_field()
        editable = field is not None and field.current is not None
        is_command = field is not None and field.kind == 13
        running = is_command and field.command_state == COMMAND_RUNNING
        self.edit_button.configure(state="normal" if editable else "disabled")
        self.run_button.configure(text="Check command" if running else "Run command",
                                  state="normal" if is_command else "disabled")
        self.cancel_button.configure(state="normal" if running else "disabled")

    def edit(self):
        field = self.selected_field()
        if field is None or field.current is None:
            return
        if field.kind == 9:
            if not any(label for index, label in enumerate(field.choices)
                       if field.minimum <= index <= field.maximum):
                self.status.set(f"{field.name} has no available options.")
                return
            value = SelectionDialog(self.root, field).result
        else:
            value = simpledialog.askinteger(field.name, "New value", parent=self.root,
                                            initialvalue=field.current, minvalue=field.minimum,
                                            maxvalue=field.maximum)
        if value is not None and value != field.current:
            self.submit("edit", f"Saving {field.name}…", write_parameter,
                        self.menu_address, field, value)

    def run(self):
        field = self.selected_field()
        if field is not None and field.kind == 13:
            step = COMMAND_QUERY if field.command_state == COMMAND_RUNNING else COMMAND_START
            self.submit("command", f"Waiting for {field.name}…", run_command,
                        self.menu_address, field.index, step)

    def cancel(self):
        field = self.selected_field()
        if field is not None and field.command_state == COMMAND_RUNNING:
            self.submit("command", f"Canceling {field.name}…", run_command,
                        self.menu_address, field.index, COMMAND_CANCEL)

    def load(self):
        if self.refresh.instate(("disabled",)):
            return
        try:
            address = str(ipaddress.IPv4Address(self.address.get().strip()))
        except ValueError:
            self.status.set("Enter the M7's IPv4 address.")
            return
        self.submit("menu", f"Reading menu from {address}:{PORT}…", read_menu, address)

    def submit(self, kind, message, operation, *args):
        self.refresh.state(("disabled",))
        self.entry.state(("disabled",))
        self.update_actions()
        self.status.set(message)
        Thread(target=self.fetch, args=(kind, operation, args), daemon=True).start()
        self.root.after(50, self.show_result)

    def fetch(self, kind, operation, args):
        try:
            result = operation(*args)
        except (OSError, ValueError) as error:
            result = error
        self.results.put((kind, result))

    def show_result(self):
        try:
            kind, result = self.results.get_nowait()
        except Empty:
            self.root.after(50, self.show_result)
            return
        self.refresh.state(("!disabled",))
        self.entry.state(("!disabled",))
        self.update_actions()
        if isinstance(result, Exception):
            self.status.set(str(result))
            return
        if kind != "menu":
            self.fields[result.index] = result
            self.tree.set(str(result.index), "value", result.value)
            self.update_actions()
            if kind == "edit":
                self.status.set(f"{result.name} set to {result.value}.")
            elif result.command_state == COMMAND_CONFIRM:
                confirm = messagebox.askyesno(result.name, result.command_message or "Continue?",
                                              parent=self.root)
                self.submit("command", f"Waiting for {result.name}…", run_command,
                            self.menu_address, result.index,
                            COMMAND_ACCEPT if confirm else COMMAND_CANCEL)
            else:
                fallback = ("Still running." if result.command_state == COMMAND_RUNNING
                            else "Command returned to idle.")
                self.status.set(f"{result.name}: {result.command_message or fallback}")
            return
        name, fields, missed = result
        self.menu_address = self.address.get().strip()
        self.fields = {field.index: field for field in fields}
        self.tree.delete(*self.tree.get_children())
        self.title.configure(text=name)
        for field in fields:
            parent = str(field.parent) if self.tree.exists(str(field.parent)) else ""
            self.tree.insert(parent, "end", iid=str(field.index), text=field.name,
                             values=(field.value,), open=True)
        unread = f" {len(missed)} fields did not reply." if missed else ""
        self.status.set(f"{len(fields)} visible entries read.{unread}")
        self.update_actions()


if __name__ == "__main__":
    root = tk.Tk()
    MenuApp(root)
    root.mainloop()
