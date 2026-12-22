"""The hostname the installer proposes on its "Confirm installation" page.

Report-only (#5533): the close criterion is a run that reads `branded` for
marlin, so the harness prints it instead of someone reading a frame. Nothing
gates on this value.
"""

import re

LABEL_RE = re.compile(r"^(?:hostname\b\s*:?\s*)+", re.IGNORECASE)
VALUE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
IMAGE_RE = re.compile(r"^\s*image\s*:\s*(\S+)", re.IGNORECASE)


def _value(text):
    """One hostname token, or the same token twice (GtkLabel name == text)."""
    tokens = text.split()
    if not tokens or len(set(tokens)) != 1 or not VALUE_RE.fullmatch(tokens[0]):
        return None
    return None if tokens[0].lower() == "hostname" else tokens[0]


def proposed_hostname(text):
    """The value of the Hostname row of the confirm page text, else None.

    Real AT-SPI dumps repeat the label ("Hostname Hostname", or a parent and a
    child row on two lines); the value is the first non-label text after it."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    for i, line in enumerate(lines):
        match = LABEL_RE.match(line)
        if not match:
            continue
        rest = line[match.end():].strip()
        if rest:
            value = _value(rest)
            if value:
                return value
            continue
        for nxt in lines[i + 1:]:
            if not nxt:
                continue
            label = LABEL_RE.match(nxt)
            if label:
                if nxt[label.end():].strip():
                    break
                continue
            value = _value(nxt)
            if value:
                return value
            break
    return None


def variant_of(cell):
    """`marlin:pantheon` -> `marlin`."""
    return (cell or "").split(":")[0]


def variant_from_summary(text, variant=None):
    """Get the image variant from the run environment or the summary's Image row."""
    if variant:
        return variant.split(":")[0].lower()
    for line in (text or "").splitlines():
        match = IMAGE_RE.match(line)
        if not match:
            continue
        image = match.group(1).split("@", 1)[0].rsplit("/", 1)[-1]
        candidate = image.split(":", 1)[0].lower()
        if re.fullmatch(r"[a-z0-9][a-z0-9-]*", candidate):
            return candidate
    return ""


def classify(hostname, cell):
    """`branded` for `<variant>` or `<variant>-xxxx` (4 hex), else `not-branded`."""
    variant = variant_of(cell)
    if not hostname or not variant:
        return "not-branded"
    if hostname == variant or re.fullmatch(re.escape(variant) + r"-[0-9a-f]{4}", hostname):
        return "branded"
    return "not-branded"


def report_line(text, cell):
    """One report line for the confirm page text, or None without a Hostname row."""
    value = proposed_hostname(text)
    if value is None:
        return None
    return f"proposed hostname: {value} ({classify(value, cell)}, expected {variant_of(cell)}-xxxx, #5533)"
