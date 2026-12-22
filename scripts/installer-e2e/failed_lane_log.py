#!/usr/bin/env python3
"""Print the verdict and serial console tail of each lane into the job log.

Usage: failed_lane_log.py WORK [LINES]

For every WORK/evidence/*-stages.json it prints the lane's exit code and
each stage that did not pass, with its error and every report it holds.
For every WORK/serial-*.log it prints the last LINES distinct messages
(default 300). A message that repeats is printed once, and the messages of
sshd, tailscaled and systemd-resolved are left out: the stage probes SSH
every ten seconds, and these filled the tail of tromso:kde runs 48658207656
and 48663829672. A second group holds every line of the display manager and
the login session, wherever it is in the log: a crash loop (orca, tromso:kde
run 48670474189) can fill the tail after the session has gone. Recovery keys
are masked.
It never fails: a missing file is reported and skipped.
"""

import json
import re
import sys
from pathlib import Path

RECOVERY_KEY_RE = re.compile(r"\b(?:[a-z]{8}-){7}[a-z]{8}\b", re.IGNORECASE)


# Every other key of a stage that did not pass is printed: guest,
# steps, first-boot-diagnostics, login-diagnostics, blank-diagnosis.
SHOWN_KEYS = {"id", "status", "error", "title", "checks"}
KERNEL_STAMP_RE = re.compile(r"^\[\s*\d+\.\d+\]\s*")
SESSION_RE = re.compile(
    r"sddm|plasmalogin|gdm|lightdm|greetd|autologin|display-manager|"
    r"pam_|systemd-logind|user@\d+|liveuser|plasma|kwin|gnome-shell|"
    r"medium-live|tuna-installer|installer-live",
    re.IGNORECASE,
)
NOISE_RE = re.compile(r"\b(?:sshd|sshd-session|tailscaled|systemd-resolved)\[\d+\]:")


def mask(text):
    return RECOVERY_KEY_RE.sub("<recovery key>", text)


def one_line(text):
    return re.sub(r"[\r\n]+", " ", mask(text))


def distinct_tail(text, lines):
    """The last `lines` lines, each message once, at its first place."""
    seen = set()
    out = []
    for line in text.splitlines():
        key = KERNEL_STAMP_RE.sub("", line).strip()
        if key and key not in seen and not NOISE_RE.search(key):
            seen.add(key)
            out.append(line)
    return out[-lines:]


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: failed_lane_log.py WORK [LINES]", file=sys.stderr)
        return 0
    work = Path(argv[1])
    lines = int(argv[2]) if len(argv) == 3 else 300
    stages = sorted((work / "evidence").glob("*-stages.json"))
    verdicts = []
    if not stages:
        print(f"no lane verdicts under {work / 'evidence'}")
    for path in stages:
        try:
            lane = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            print(f"{path.name}: unreadable ({exc})")
            continue
        print(f"::group::{path.name}: code {lane.get('code')}")
        annotations = []
        for stage in lane.get("stages", []):
            stage_id = stage.get("id")
            status = stage.get("status")
            verdicts.append((path.stem, stage_id, status))
            if stage.get("status") != "pass":
                error = mask(str(stage.get("error", stage.get("note", ""))))
                print(f"{stage.get('id')}: {stage.get('status')}: {error}")
                for key in sorted(set(stage) - SHOWN_KEYS):
                    value = stage[key]
                    if value not in (None, "", [], {}):
                        if not isinstance(value, str):
                            value = json.dumps(value, indent=1)
                        print(f"--- {key}")
                        print(mask(value))
            title = one_line(f"{path.stem} {stage_id}")
            if status == "pass":
                annotations.append(f"::notice title={title}::pass")
            else:
                error = one_line(str(stage.get("error", stage.get("note", ""))))[:200]
                annotations.append(f"::error title={title}::{one_line(str(status))}: {error}")
        print("::endgroup::")
        for annotation in annotations:
            print(annotation)
    for path in sorted(work.glob("serial-*.log")):
        tail = distinct_tail(path.read_text(errors="replace"), lines)
        print(f"::group::{path.name} (last {len(tail)} distinct lines)")
        print(mask("\n".join(tail)))
        print("::endgroup::")
        session = [
            line for line in distinct_tail(path.read_text(errors="replace"), 10**6)
            if SESSION_RE.search(line)
        ][-lines:]
        print(f"::group::{path.name}: display manager and session ({len(session)} lines)")
        print(mask("\n".join(session)))
        print("::endgroup::")
    print("=== lane verdicts ===")
    for lane, stage_id, status in verdicts:
        print(one_line(f"{lane} {stage_id}: {status}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
