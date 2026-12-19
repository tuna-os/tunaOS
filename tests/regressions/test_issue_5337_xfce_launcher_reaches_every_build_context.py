"""tunaOS#5337: the XFCE user-bus launcher reaches every image that names it.

Shipped: tunaOS#5281 put /usr/libexec/tunaos/xfce-wayland-session in
experiences/xfce/files and xfce-greeter.sh named it in the XFCE session
entry. Containerfile.el10 (and .debian, .ubuntu, .opensuse) copy only
experiences/tuna into the build context, so install-desktop.sh never applied
experiences/xfce and the launcher never landed. verify-desktop-experience.sh
then stopped every EL10 xfce build: "gtkgreet's session list ... names
/usr/libexec/tunaos/xfce-wayland-session, but the image has no executable
launcher there" (Build Yellowfin run 46829601546, Build Skipjack run
46847787814).

The test reads what each Containerfile copies into its context stage and
checks that the file xfce-greeter.sh installs the launcher from is inside it.

Falsification: on the unfixed tree xfce-greeter.sh installs no launcher (the
first test fails), and the launcher sits in experiences/xfce, which no
reduced context copies (the second test fails for Containerfile.el10).
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GREETER = REPO / "build_scripts/desktop/xfce-greeter.sh"


def _context_sources(containerfile: Path) -> list[str]:
    text = containerfile.read_text()
    stage = re.search(r"^FROM [^\n]* [Aa][Ss] context\n(.*?)(?=^FROM )", text, re.M | re.S)
    assert stage, f"{containerfile.name} has no context stage"
    return re.findall(r"^COPY (?!--from)(\S+) /", stage.group(1), re.M)


def _launcher_source() -> str:
    match = re.search(r'install -Dm0755 "\$\{_TD_CTX:-/run/context\}/(\S+)" \\\n\s*/usr/libexec/tunaos/xfce-wayland-session',
                      GREETER.read_text())
    assert match, "xfce-greeter.sh does not install /usr/libexec/tunaos/xfce-wayland-session"
    return match.group(1)


def test_the_greeter_installs_the_launcher_it_names():
    text = GREETER.read_text()
    assert "/usr/libexec/tunaos/xfce-wayland-session xfwl4" in text
    assert (REPO / _launcher_source()).is_file()


def test_every_build_context_carries_the_launcher_source():
    source = _launcher_source()
    checked = []
    for containerfile in sorted(REPO.glob("Containerfile.*")):
        if not re.search(r"^FROM \S+ [Aa][Ss] context$", containerfile.read_text(), re.M):
            continue
        if containerfile.name == "Containerfile.overlay":
            continue  # overlays build on a published desktop image; they run no desktop install
        copied = _context_sources(containerfile)
        assert any(source == c or source.startswith(c.rstrip("/") + "/") for c in copied), (
            f"{containerfile.name} copies {copied} into its context; {source} is not among them"
        )
        checked.append(containerfile.name)
    assert "Containerfile.el10" in checked, checked
