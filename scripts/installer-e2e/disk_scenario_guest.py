"""Guest side of disk_scenarios.py: one call of an installer frontend to fishermand.

Runs as root in the live session, read from stdin: `python3 - REQUEST`, where
REQUEST is base64 of a JSON object:

    {"config": {...}, "target": {...}, "cancel": null | "check" | STEP_ID}

It prints one JSON object per line: each Install event, and {"cancel_reply": ..}.
`cancel: "check"` cancels at once, while fishermand still checks the disks.
A step id cancels at the first progress event of that step.
"""

import base64
import json
import socket
import sys
import threading
import time

NAME = "io.tunaos.Fisherman"


def connect():
    sock = socket.socket(socket.AF_UNIX)
    sock.connect("/run/fisherman/" + NAME)
    return sock


def call(method, parameters, more=False):
    """Yield the replies of one call; an error reply ends the script."""
    sock = connect()
    message = {"method": f"{NAME}.{method}", "parameters": parameters}
    if more:
        message["more"] = True
    sock.sendall(json.dumps(message).encode() + b"\0")
    buf = b""
    while True:
        while b"\0" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                print(
                    json.dumps({"error": f"{method}: fishermand closed the connection"}), flush=True
                )
                sys.exit(1)
            buf += chunk
        head, _, buf = buf.partition(b"\0")
        reply = json.loads(head)
        if "error" in reply:
            print(
                json.dumps({"error": reply["error"], "parameters": reply.get("parameters")}),
                flush=True,
            )
            sys.exit(1)
        yield reply.get("parameters") or {}
        if not reply.get("continues"):
            return


def cancel():
    print(json.dumps({"cancel_reply": next(call("Cancel", {}))}), flush=True)


def main():
    request = json.loads(base64.b64decode(sys.argv[1]))
    reply = next(call("ConfigureTarget", request["target"]))
    if not reply.get("configured"):
        print(json.dumps({"error": "ConfigureTarget refused", "parameters": reply}), flush=True)
        sys.exit(1)
    when = request.get("cancel")
    canceller = None
    if when == "check":
        # From a second connection, as a person pressing Cancel at once.
        canceller = threading.Thread(target=lambda: (time.sleep(0.05), cancel()))
        canceller.start()
    for event in call("Install", {"config": request["config"], "confirmed": True}, more=True):
        print(json.dumps(event), flush=True)
        if (
            canceller is None
            and when
            and event.get("stepId") == when
            and event.get("event") == "progress"
        ):
            canceller = threading.Thread(target=cancel)
            canceller.start()
    if canceller:
        canceller.join(timeout=600)


if __name__ == "__main__":
    main()
