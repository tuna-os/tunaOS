#!/usr/bin/python3
"""Give the ThinkPad X13s Bluetooth controller an address.

The WCN6855 has no public address of its own, and Linux leaves the controller
unconfigured (so invisible to BlueZ and GNOME) until one is set. The address is
derived from the machine ID, so each laptop keeps its own. To use another, such
as the one Windows shows, write it to /etc/x13s/bt-address.conf.
"""

import ctypes
import hashlib
import hmac
import os
import re
import socket
import struct
import sys
import time

OVERRIDE = "/etc/x13s/bt-address.conf"
MACHINE_ID = "/etc/machine-id"

# linux/include/net/bluetooth/{hci,hci_sock,mgmt}.h
AF_BLUETOOTH, BTPROTO_HCI = 31, 1
NO_INDEX, CHANNEL_CONTROL = 0xFFFF, 3
READ_INDEX_LIST, READ_UNCONFIGURED, SET_PUBLIC_ADDRESS = 0x0003, 0x0036, 0x0039
COMMAND_COMPLETE, COMMAND_STATUS = 1, 2


def derive(machine_id):
    """A stable, locally administered unicast address for this machine ID."""
    digest = hmac.digest(bytes.fromhex(machine_id.strip()), b"x13s-bluetooth-address", hashlib.sha256)
    return bytes([digest[0] & 0xFC | 0x02]) + digest[1:6]


def parse(text):
    text = text.strip()
    if not re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}", text):
        raise ValueError(f"{OVERRIDE} is not a Bluetooth address")
    return bytes.fromhex(text.replace(":", ""))


def address():
    try:
        with open(OVERRIDE) as file:
            return parse(file.read())
    except FileNotFoundError:
        with open(MACHINE_ID) as file:
            return derive(file.read())


def control_socket():
    """The kernel's management socket. Python's own bind() cannot name the channel."""
    sock = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
    libc = ctypes.CDLL(None, use_errno=True)
    name = struct.pack("<HHH", AF_BLUETOOTH, NO_INDEX, CHANNEL_CONTROL)
    if libc.bind(sock.fileno(), name, len(name)):
        raise OSError(ctypes.get_errno(), "cannot bind the Bluetooth management socket")
    sock.settimeout(5)
    return sock


def command(sock, opcode, index=NO_INDEX, data=b""):
    """(status, reply) of one management command."""
    sock.send(struct.pack("<HHH", opcode, index, len(data)) + data)
    while True:
        packet = sock.recv(1024)
        event = struct.unpack_from("<H", packet)[0]
        if event in (COMMAND_COMPLETE, COMMAND_STATUS) and struct.unpack_from("<H", packet, 6)[0] == opcode:
            return packet[8], packet[9:]


def controllers(sock, opcode):
    status, reply = command(sock, opcode)
    if status:
        raise OSError(f"management command {opcode:#06x} failed with status {status}")
    count = struct.unpack_from("<H", reply)[0]
    return struct.unpack_from(f"<{count}H", reply, 2)


def main():
    addr = address()
    sock = control_socket()
    # The controller appears once its firmware is loaded.
    for _ in range(30):
        waiting = controllers(sock, READ_UNCONFIGURED)
        if waiting:
            status, _ = command(sock, SET_PUBLIC_ADDRESS, waiting[0], addr[::-1])
            if status:
                return f"hci{waiting[0]} refused the address, status {status}"
            print(f"hci{waiting[0]} has an address now")
            return 0
        if controllers(sock, READ_INDEX_LIST):
            print("the controller already has an address")
            return 0
        time.sleep(1)
    return "no Bluetooth controller appeared"


if __name__ == "__main__":
    sys.exit(main())
