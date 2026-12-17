"""Bounded private passphrase input and serial redaction.

The production caller pipes the test passphrase on stdin, so it never appears
in argv. The serial transcript is redacted with the same value: a guest that
echoes input cannot leak it into the uploaded log. Only fixed categories are
ever reported for malformed input.
"""

import os
import select
import time

MAX_PASSPHRASE = 256


def read_passphrase(fd=0, timeout=5):
    """Read one bounded UTF-8 passphrase line from fd; raise ValueError."""
    clock = getattr(time, "monotonic", time.time)
    deadline = clock() + timeout
    data = bytearray()
    while len(data) <= MAX_PASSPHRASE:
        remaining = deadline - clock()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise ValueError("passphrase input timed out")
        chunk = os.read(fd, MAX_PASSPHRASE + 1 - len(data))
        if not chunk:
            break
        data.extend(chunk)
        if b"\n" in data:
            break
    if data.endswith(b"\n"):
        data.pop()
    if not 1 <= len(data) <= MAX_PASSPHRASE or any(c < 32 or c == 127 for c in data):
        raise ValueError("invalid passphrase input")
    try:
        return data.decode("utf-8")
    except UnicodeError:
        raise ValueError("invalid passphrase encoding") from None


class RedactedSerial:
    """Write bytes to a binary stream with the passphrase replaced.

    A match-width suffix is retained between writes so a secret split across
    two serial reads is still redacted. Errors never include the input.
    """

    def __init__(self, secret, output):
        if not secret:
            raise ValueError("empty passphrase cannot be redacted")
        self.secret = secret.encode()
        self.output = output
        self.pending = b""

    def write(self, data):
        self.pending += data
        while self.pending:
            index = self.pending.find(self.secret)
            if index >= 0:
                self.output.write(self.pending[:index] + b"[REDACTED]")
                self.pending = self.pending[index + len(self.secret) :]
                continue
            keep = 0
            for size in range(1, min(len(self.secret), len(self.pending) + 1)):
                if self.pending.endswith(self.secret[:size]):
                    keep = size
            end = len(self.pending) - keep
            self.output.write(self.pending[:end])
            self.pending = self.pending[end:]
            break

    def flush(self):
        self.output.flush()

    def finish(self):
        if self.pending:
            self.output.write(b"[REDACTED-PARTIAL]")
            self.pending = b""
