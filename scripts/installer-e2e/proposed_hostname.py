"""The hostname the installer proposes on its "Confirm installation" page.

Report-only (#5533): the close criterion is a run that reads `branded` for
marlin, so the harness prints it instead of someone reading a frame. Nothing
gates on this value.
"""

import re

# "Hostname: x" or "Hostname" and the value on the next line.
ROW_RE = re.compile(r"^\s*hostname\s*:?[ \t]*(?:\n\s*)?([A-Za-z0-9][A-Za-z0-9._-]*)\s*$", re.IGNORECASE | re.MULTILINE)


def proposed_hostname(text):
    """The value of the Hostname row of the confirm page text, else None."""
    match = ROW_RE.search(text or "")
    return match.group(1) if match else None


def variant_of(cell):
    """`marlin:pantheon` -> `marlin`."""
    return (cell or "").split(":")[0]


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
