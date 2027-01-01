"""Frontend-neutral AT-SPI matchers for the image-installer e2e (tunaOS#4910).

Rules ported from Utah's raw_e2e.py (projectbluefin/utah#1437) and the test
contract in tuna-os/installer shared/flow/README.md (PR #447):

1. Dump the tree inside the guest, click from the host. This module only
   matches; scripts/qmp_input.py builds the host-side click events.
2. One name can belong to many nodes. Qualify press targets by role AND
   sensitive, and prefer the node in the topmost dialog.
3. The recovery key is a label whose name IS the key. Match it by shape
   (8 groups of 8 letters), never by a node named "Recovery Key".
4. Classify the page from its text on every poll. Test for failure before
   done. Never use fixed click lists.
5. glib renders sizes with a non-breaking space. Normalise NBSP (U+00A0)
   and narrow NBSP (U+202F) before every comparison.

Where a toolkit has no AT-SPI (niri, cosmic), driver.py falls back to QEMU
key events and OCR, as scripts/installer-walkthrough.py does.
"""

from __future__ import annotations

import re
from enum import Enum

# The recovery key shape from shared/flow/screens.yaml: a text label whose
# value is the key, "8 groups of 8 letters".
RECOVERY_KEY_RE = re.compile(r"\b(?:[a-z]{8}-){7}[a-z]{8}\b", re.IGNORECASE)

DIALOG_ROLES = ("dialog", "window", "frame")
PRESS_ROLES = ("push button", "button")


class Page(Enum):
    """The page the installer shows, from its accessible text only."""

    WAIT = "waiting"
    NEXT = "next"
    DISK = "disk"
    DISK_CONFIRMATION = "disk-confirmation"
    INSTALL_CONFIRMATION = "install-confirmation"
    PROGRESS = "progress"
    PASSPHRASE = "passphrase"
    RECOVERY_KEY = "recovery-key"
    COMPLETE = "complete"
    FAILURE = "failure"


def canon_space(text):
    """Plain spaces for glib's NBSP size formatting (Utah canon_space)."""
    return (text or "").replace("\u00a0", " ").replace("\u202f", " ")


def norm(text):
    """Case-folded name match: mnemonics ("_Next") never block a match."""
    return (text or "").replace("_", "").strip().lower()


def is_sensitive(node):
    """True when AT-SPI reports the node sensitive (clickable now)."""
    return "sensitive" in node.get("states", [])


def is_showing(node):
    """True when AT-SPI reports the node showing on screen."""
    return "showing" in node.get("states", [])


def text_of(node):
    """Every user-facing word on the node, normalised for comparison."""
    return canon_space(
        f"{node.get('name', '')} {node.get('text', '')} {node.get('description') or ''}"
    )


def dialog_depth(node, by_path):
    """Depth of the nearest ancestor dialog, or -1 when the node is in none."""
    parts = node.get("path", "").split(".")
    depth = -1
    for i in range(1, len(parts)):
        ancestor = by_path.get(".".join(parts[:i]))
        if ancestor and ancestor.get("role") in DIALOG_ROLES:
            depth = i
    return depth


def topmost_first(nodes):
    """Nodes in the topmost dialog first; the QR dialog beats the page."""
    by_path = {n["path"]: n for n in nodes if n.get("path")}
    return sorted(nodes, key=lambda n: dialog_depth(n, by_path), reverse=True)


def qualify(nodes, name, role=None, sensitive=True):
    """The node named `name`, qualified by role AND sensitivity.

    Several nodes can share a name (recovery page: a panel, a button and a
    label are all "Done"). A sensitive panel must never stand in for a
    still-insensitive button, so press targets pass a button role and keep
    sensitive=True. The topmost dialog wins: its nodes come first.
    """
    want = norm(name)
    for node in topmost_first(nodes):
        if role is not None and node.get("role") != role:
            continue
        got = norm(node.get("name", ""))
        match = want[1:] in got if want.startswith("~") else got == want
        if match and (not sensitive or is_sensitive(node)):
            return node
    return None


def has_text(nodes, text):
    """True when any node's name or text contains `text` (spacing-safe)."""
    want = canon_space(text).lower()
    return any(want in text_of(n).lower() for n in nodes)


def find_recovery_key(nodes):
    """The label whose value matches the recovery-key shape, or None."""
    for node in nodes:
        if node.get("role") == "label" and RECOVERY_KEY_RE.search(text_of(node)):
            return node
    return None


# The target of the harness: the only virtio disk, 64 GiB (68.7 GB).
TARGET_RE = re.compile(r"/dev/vda\b|\b(?:64(?:\.0+)?\s?Gi?B|68\.7\d*\s?GB)", re.IGNORECASE)


def lists_target(nodes):
    """True when a node that shows names the target disk as one to install to."""
    showing = [n for n in nodes if is_showing(n)]
    if any("unusable disks" in text_of(n).lower() for n in showing):
        return False
    return any(TARGET_RE.search(text_of(n)) for n in showing)


# The step counter of the native frontends ("Step 3 of 9 · Target Disk"), and
# the accessible page names of shared/flow/screens.yaml in bootc-installer.
# The install page counts its own steps with a dash, so the dot is required.
STEP_RE = re.compile(r"\bstep (\d+) of (\d+) · (.+)", re.IGNORECASE)
NATIVE_STEPS = {
    "disk selection": Page.DISK,
    "done": Page.COMPLETE,
    "target disk": Page.DISK,
    "installing": Page.PROGRESS,
    "recovery key": Page.RECOVERY_KEY,
    "handoff": Page.COMPLETE,
    "finished": Page.COMPLETE,
}


def native_step(nodes):
    """The step name a native frontend shows, in lower case; "" when it shows none."""
    for node in nodes:
        match = STEP_RE.search(text_of(node)) if is_showing(node) else None
        if match:
            return match.group(3).strip().lower()
    for node in nodes:
        # A page is a container: "Done" is also a button.
        if is_showing(node) and node.get("role") not in (*PRESS_ROLES, "label"):
            name = norm(node.get("name", ""))
            if name in NATIVE_STEPS:
                return name
    return ""


def classify_native(nodes):
    """The page of a native frontend: its failure texts, then its step counter.

    Hidden steps stay in a Qt tree, so only a node that shows counts."""
    showing = [n for n in nodes if is_showing(n)]
    text = "\n".join(text_of(n).lower() for n in showing)
    if any(
        bad in text
        for bad in (
            "installation failed",
            "no disks found",
            "could not detect disks",
            "cannot reach the installer",
        )
    ):
        return Page.FAILURE
    if find_recovery_key(showing) is not None:
        return Page.RECOVERY_KEY
    step = native_step(showing)
    if step:
        return NATIVE_STEPS.get(step, Page.NEXT)
    return classify_page(showing)


# Our installer on Rune (tuna-os/installer, shared/wizard/src/words.rs): the
# heading of a page or dialog names it. Its welcome text says the product "is
# installed on this computer", which classify_page reads as the done page.
RUNE_HEADINGS = {
    "installation failed": Page.FAILURE,
    "installation cancelled": Page.FAILURE,
    "no disk found": Page.FAILURE,
    "choose a disk": Page.DISK,
    "begin installation?": Page.INSTALL_CONFIRMATION,
    "erase the whole disk?": Page.INSTALL_CONFIRMATION,
    "set a disk passphrase": Page.PASSPHRASE,
    "save your recovery key": Page.RECOVERY_KEY,
}


def classify_rune(nodes):
    """The page of our installer on Rune, from the headings that show."""
    showing = [n for n in nodes if is_showing(n)]
    headings = [norm(n.get("name", "")) for n in showing if n.get("role") == "heading"]
    # A dialog comes after the page under it in the tree: it wins.
    for name in reversed(headings):
        if name in RUNE_HEADINGS:
            return RUNE_HEADINGS[name]
        if name.startswith("installing "):
            return Page.PROGRESS
        if name.endswith((" is installed", " is ready")):
            return Page.COMPLETE
    # A branding file may word the done page its own way.
    if qualify(showing, "Restart now", sensitive=False) is not None:
        return Page.COMPLETE
    return Page.NEXT if headings else Page.WAIT


def classify_page(nodes):
    """The page from its accessible text. Failure always beats done."""
    text = "\n".join(norm(n.get("name", "")) for n in nodes)
    failed = (
        # gnome-setup with no disk it accepts: the page has "disks" and a
        # "Power Off" button, and it read as the disk page on the first run
        # that reached it (run 45606046787: the stage record said "pass", the
        # screenshot said "No Usable Disks Detected").
        "no usable disks" in text
        or "installation failed" in text
        or "error during installation" in text
        or ("recovery key" in text and "failed" in text)
    )
    if failed:
        return Page.FAILURE
    # gnome-setup's disk passphrase page (patches 0005 and 0013) names the
    # recovery key in its description, and read as the recovery key page
    # (tunaOS#6529, run 52853155305). Showing only: the page stays in the tree.
    if any(norm(n.get("name", "")) == "choose a disk passphrase" and is_showing(n) for n in nodes):
        return Page.PASSPHRASE
    if find_recovery_key(nodes) is not None or "recovery key" in text:
        return Page.RECOVERY_KEY
    if (
        " is installed" in text
        # gnome-setup at the pinned commit (src/page/done, src/page/installer).
        or "installation complete" in text
        or "has been installed to this device" in text
        or "restart now to complete the installation" in text
        or "restart system" in text
        or ("finished!" in text and "reboot now" in text)
    ):
        return Page.COMPLETE
    if "confirm installation" in text or "begin installation?" in text:
        return Page.INSTALL_CONFIRMATION
    if "confirm changes" in text:
        return Page.DISK_CONFIRMATION
    if "install location" in text or ("select" in text and "disk" in text):
        return Page.DISK
    if "installing" in text or ("copying" in text and "files" in text):
        return Page.PROGRESS
    if any(norm(n.get("name", "")) == "next" for n in nodes):
        return Page.NEXT
    return Page.WAIT
