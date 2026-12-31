#!/usr/bin/env python3
"""Print the verdict and serial console tail of each lane into the job log.

Usage: failed_lane_log.py [--verdicts-only] WORK [LINES]

With --verdicts-only it prints only the "=== lane verdicts ===" block: one
line for each stage, with a short error for a stage that did not pass. The
last step of the image-installer job uses it (run 50862565013).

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
The start of the first blank-diagnosis of a lane is also an annotation: a
reader with no access to the job log or the artifact sees only those. So is
the start of its first login-summary and of its first reboot-summary, which the
verdict block of --verdicts-only shows too.
It never fails: a missing file is reported and skipped.
"""

import json
import re
import sys
from pathlib import Path

RECOVERY_KEY_RE = re.compile(r"\b(?:[a-z]{8}-){7}[a-z]{8}\b", re.IGNORECASE)


# Every other key of a stage that did not pass is printed: guest,
# steps, first-boot-diagnostics, login-diagnostics, login-summary, reboot-summary, blank-diagnosis.
SHOWN_KEYS = {"id", "status", "error", "title", "checks"}
DIAGNOSIS_CHARS = 1500
ERROR_HEAD, ERROR_TAIL = 100, 300
# The keys of a stage that hold a summary, and the word for each in a line.
SUMMARIES = {"login-summary": "login", "reboot-summary": "reboot"}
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


def short_error(stage):
    """The error of a stage on one line: all of it, or its head and its end.

    A command's output ends with the cause (run 52575176467). The mask runs
    on the whole text before the cut, as in bounded_line.
    """
    text = one_line(str(stage.get("error", stage.get("note", "")))).strip()
    if len(text) <= ERROR_HEAD + ERROR_TAIL:
        return text
    return f"{text[:ERROR_HEAD]} ... {text[-ERROR_TAIL:]}"


def bounded_line(text):
    """The start of the text on one line.

    The mask runs on the whole text first: a key that the cut splits would
    not match it.
    """
    return re.sub(r"\s+", " ", mask(text)).strip()[:DIAGNOSIS_CHARS]


def short_diagnosis(text):
    """The Snapper section of a blank-diagnosis, else its start, on one line."""
    text = mask(text)
    section = re.search(r"^--- snapper$.*?(?=^--- |\Z)", text, re.MULTILINE | re.DOTALL)
    return bounded_line(section.group() if section else text)


def new_summaries(stage, seen):
    """[(word, bounded text)] of the summaries of a stage whose key is not in SEEN yet.

    One of each kind for a lane: GitHub caps the annotations of a step.
    """
    found = [key for key in SUMMARIES if stage.get(key) and key not in seen]
    seen.update(found)
    return [(SUMMARIES[key], bounded_line(str(stage[key]))) for key in found]


def read_lane(path):
    """The lane record, or a ValueError or OSError that says why not."""
    lane = json.loads(path.read_text())
    if not isinstance(lane, dict):
        raise ValueError("not a lane record")
    return lane


def print_verdicts(stages):
    print("=== lane verdicts ===")
    if not stages:
        print("no lane verdicts")
    for path in stages:
        try:
            lane = read_lane(path)
        except (OSError, ValueError) as exc:
            print(one_line(f"{path.name}: unreadable ({exc})"))
            continue
        summarised = set()
        for stage in lane.get("stages", []):
            line = one_line(f"{path.stem} {stage.get('id')}: {stage.get('status')}")
            error = "" if stage.get("status") == "pass" else short_error(stage)
            print(f"{line}: {error}" if error else line)
            if stage.get("status") != "pass":
                name = one_line(f"{path.stem} {stage.get('id')}")
                for word, summary in new_summaries(stage, summarised):
                    print(f"{name} {word}: {summary}")
            language = stage.get("language-page")
            if isinstance(language, dict):
                print(one_line(f"{path.stem} language-page: {language.get('status')}: {language.get('reason')}")[:300])
        # Defects that no stage fails on (evidence_checks.py).
        for warning in lane.get("warnings", []):
            print(one_line(f"{path.stem} warning: {warning}"))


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
    verdicts_only = "--verdicts-only" in argv
    argv = [arg for arg in argv if arg != "--verdicts-only"]
    if len(argv) not in (2, 3):
        print("usage: failed_lane_log.py [--verdicts-only] WORK [LINES]", file=sys.stderr)
        return 0
    work = Path(argv[1])
    stages = sorted((work / "evidence").glob("*-stages.json"))
    if verdicts_only:
        print_verdicts(stages)
        return 0
    lines = int(argv[2]) if len(argv) == 3 else 300
    verdicts = []
    if not stages:
        print(f"no lane verdicts under {work / 'evidence'}")
    for path in stages:
        try:
            lane = read_lane(path)
        except (OSError, ValueError) as exc:
            print(f"{path.name}: unreadable ({exc})")
            continue
        print(f"::group::{path.name}: code {lane.get('code')}")
        annotations = []
        diagnosed, summarised = False, set()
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
                annotations.append(f"::error title={title}::{one_line(str(status))}: {short_error(stage)}")
                # One for each lane: GitHub caps the annotations of a step.
                if stage.get("blank-diagnosis") and not diagnosed:
                    diagnosed = True
                    diagnosis = short_diagnosis(str(stage["blank-diagnosis"]))
                    annotations.append(f"::error title={title} diagnosis::{diagnosis}")
                for word, summary in new_summaries(stage, summarised):
                    annotations.append(f"::error title={title} {word}::{summary}")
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
