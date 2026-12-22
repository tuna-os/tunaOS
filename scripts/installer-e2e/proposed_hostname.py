"""The hostname the installer proposes on its "Confirm installation" page.

Report-only (#5533): the close criterion is a run that reads `branded` for
marlin, so the harness prints it instead of someone reading a frame. Nothing
gates on this value.
"""

import re

LABEL_RE = re.compile(r"(?:hostname\b\s*:?\s*)+", re.IGNORECASE)
LABEL_WORD_RE = re.compile(r"\bhostname\b", re.IGNORECASE)
VALUE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
IMAGE_RE = re.compile(r"^\s*image\s*:\s*(\S+)", re.IGNORECASE)

# OCR reads an icon beside the row as punctuation or as a token of 1-2
# characters. These words are just as short, but they mean the line is prose.
MAX_NOISE_WORDS = 2
PROSE_WORDS = {
    "a", "an", "as", "at", "be", "by", "do", "go", "he", "if", "in", "is",
    "it", "me", "my", "no", "of", "on", "or", "so", "to", "up", "us", "we",
}
CUT_RE = re.compile(r"…|\.\.")


def _is_noise(text):
    """Whether text is only punctuation and at most two 1-2 character tokens."""
    words = re.findall(r"[^\W_]+", text.lower())
    return len(words) <= MAX_NOISE_WORDS and all(
        len(word) <= 2 and word not in PROSE_WORDS for word in words)


def _after_label(line):
    """The text after the Hostname label of a row, or None if the line is no row."""
    word = LABEL_WORD_RE.search(line)
    if not word or not _is_noise(line[:word.start()]):
        return None
    return line[LABEL_RE.match(line, word.start()).end():].strip()


def _bare(token):
    """The token without the punctuation after it."""
    return re.sub(r"[^\w-]+$", "", token)


def _value(text):
    """One hostname token, maybe repeated (GtkLabel name == text), then only noise.

    The characters of the value are never repaired. An ellipsis or a loose
    "-xxxx" means a part of the value is missing, so that is no value."""
    if not text or CUT_RE.search(text):
        return None
    tokens = text.split()
    value = _bare(tokens[0])
    # A shorter value cannot be told apart from noise.
    if len(value) < 3 or not VALUE_RE.fullmatch(value) or value.lower() == "hostname":
        return None
    rest = [token for token in tokens[1:] if _bare(token) != value]
    if any(token.startswith("-") for token in rest) or not _is_noise(" ".join(rest)):
        return None
    return value


def proposed_hostname(text):
    """The value of the Hostname row of the confirm page text, else None.

    Real AT-SPI dumps repeat the label ("Hostname Hostname", or a parent and a
    child row on two lines); the value is the first non-label text after it."""
    lines = [ln.strip() for ln in (text or "").splitlines()]
    for i, line in enumerate(lines):
        rest = _after_label(line)
        if rest is None:
            continue
        if rest:
            value = _value(rest)
            if value:
                return value
            continue
        for nxt in lines[i + 1:]:
            if not nxt:
                continue
            label_rest = _after_label(nxt)
            if label_rest is not None:
                if label_rest:
                    break
                continue
            value = _value(nxt)
            if value:
                return value
            break
    return None


def clip(text, limit):
    """At most `limit` characters of screen text, one line per screen line.

    A line that contains "hostname" is kept (with the line after it, which can
    hold the value) even if it is past the limit. Rows go before prose."""
    lines = [" ".join(ln.split()) for ln in (text or "").splitlines() if ln.strip()]
    whole = "\n".join(lines)
    if len(whole) <= limit:
        return whole
    rows, prose = [], []
    for i, line in enumerate(lines):
        word = LABEL_WORD_RE.search(line)
        if not word:
            continue
        kept = [line[max(0, word.start() - 20):][:limit // 4]]
        if _after_label(line) is None:
            prose += kept
        else:
            rows += kept + [nxt[:limit // 4] for nxt in lines[i + 1:i + 2]]
    kept = rows + prose
    if all(line in whole[:limit] for line in kept):
        return whole[:limit]
    tail = "\n".join(kept)[:limit // 2]
    return whole[:limit - len(tail) - 1] + "\n" + tail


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
