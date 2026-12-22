"""Icefish's AppArmor profiles (tunaOS#5487), checked without Nix.

The profiles enforce, so a missing rule breaks an install. The needs below come
from the pinned fishermand source and the medium's launch wrapper. The gnome
install-boot VM test measures the same profiles on a kernel.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "icefish/modules/medium-live.nix").read_text()
INSTALL_BOOT = (ROOT / "icefish/tests/install-boot.nix").read_text()
WRAPPER = (ROOT / "installer-medium/live/usr/libexec/medium-fishermand").read_text()
LIVE_SETUP = (ROOT / "installer-medium/live/usr/libexec/medium-live-setup").read_text()
BASE = (ROOT / "icefish/modules/icefish-base.nix").read_text()


def policies():
    """{policy key: (state, profile text without comments)}"""
    found = re.findall(
        r"([\w-]+) = \{\s*state = \"(\w+)\";\s*profile = ''\n(.*?)\n\s*'';", MODULE, re.DOTALL
    )
    return {key: (state, re.sub(r"(?m)#.*$", "", text)) for key, state, text in found}


def profile_name(text):
    """The kernel's name: the declared one, or else the attachment path."""
    head = text.split("{\n", 1)[0].split()
    return head[1] if head[0] == "profile" else head[0]


def file_rules(text):
    return re.findall(r"(?m)^\s*(/\S+)\s+([a-z]+),", text)


def granted(text, path):
    """Union of the permissions that the file rules grant on path."""
    perms = set()
    for glob, mode in file_rules(text):
        pattern = re.escape(glob).replace(r"\*\*", ".+").replace(r"\*", "[^/]+")
        if re.fullmatch(pattern, path):
            perms |= set(mode)
    return perms


def test_both_profiles_enforce():
    assert {k: state for k, (state, _) in policies().items()} == {
        "fishermand": "enforce",
        "gnome-setup": "enforce",
    }


def test_the_gate_enters_a_profile_that_exists():
    names = {profile_name(text) for _, text in policies().values()}
    entered = re.findall(r"aa-exec -p (\S+)", INSTALL_BOOT)
    assert entered, "the gate runs no disk operation under a profile"
    assert set(entered) <= names, f"aa-exec names {entered}, the kernel loads {names}"
    labels = re.findall(r'test "\$label" = "(\S+) \(enforce\)"', INSTALL_BOOT)
    assert labels == entered


def test_fishermand_may_run_the_pinned_systemd_tools():
    # medium-fishermand puts this mount on PATH and LD_LIBRARY_PATH.
    mount = re.search(r"MEDIUM_SYSEXT_MOUNT:-([^}]+)\}", WRAPPER).group(1)
    _, text = policies()["fishermand"]
    assert {"r", "i", "x"} <= granted(text, f"{mount}/usr/libexec/medium-sysinstall/systemd-repart")
    assert {"r", "m"} <= granted(text, f"{mount}/usr/lib64/medium-sysinstall/libsystemd-shared.so")


def test_fishermand_may_do_what_an_install_does():
    _, text = policies()["fishermand"]
    # systemd-repart locks the target disk; efibootmgr writes the boot entry;
    # the target is mounted below the daemon's work directory.
    assert {"r", "w", "k"} <= granted(text, "/dev/vdb")
    assert {"r", "w"} <= granted(text, "/sys/firmware/efi/efivars/Boot0001-guid")
    assert "w" not in granted(text, "/sys/kernel/uevent_helper")
    assert {"r", "w", "k", "l"} <= granted(text, "/run/fishermand/install-1/mnt/root/etc/passwd")
    capabilities = set(re.findall(r"capability (\w+),", text))
    assert {"sys_admin", "ipc_lock", "linux_immutable"} <= capabilities
    assert re.search(r"network alg,", text), "cryptsetup uses AF_ALG for keyslots"
    assert re.search(r"(?m)^\s*dbus,", text), "pkcheck and systemctl use the system bus"


def test_fishermand_may_stat_a_mount_before_it_is_attached():
    # mount(8) stats the new filesystem before it has a place in the tree. The
    # kernel denies that as a disconnected path (name="") whatever the file
    # rules say; the flag resolves it to `/`, which needs a read rule.
    _, text = policies()["fishermand"]
    header = text.split("{\n", 1)[0]
    flags = re.search(r"flags=\(([^)]*)\)", header)
    assert flags and "attach_disconnected" in re.split(r"[,\s]+", flags.group(1))
    assert re.search(r"(?m)^\s*/ r,", text)


def test_no_rule_names_a_path_that_icefish_links_into_var():
    # AppArmor matches the resolved path, so a rule on /home/... never applies.
    links = dict(re.findall(r"(?m)^\s*link (\w+) (var/\w+) ", BASE))
    assert links["home"] == "var/home"
    for name, (_, text) in policies().items():
        dead = [g for g, _ in file_rules(text) if g.split("/")[1] in links]
        assert not dead, f"{name}: {dead} cannot match, use the path in /var"


def test_a_tree_rule_also_lets_the_program_list_the_directory():
    # `/dir/**` needs one more character, so it does not match `/dir/`.
    for name, (_, text) in policies().items():
        for glob, mode in file_rules(text):
            if glob.endswith("/**") and "r" in mode:
                directory = glob[: -len("**")].replace("*", "x")
                assert "r" in granted(text, directory), f"{name}: cannot list {directory}"


def test_frontend_may_use_the_live_users_home():
    # medium-live-setup's home=/var/home/${user}. fontconfig locks its cache
    # with a hard link; mesa and dconf write below the home too.
    user = re.search(r"(?m)^user=(\S+)$", LIVE_SETUP).group(1)
    home = re.search(r"(?m)^home=(\S+)$", LIVE_SETUP).group(1).replace("${user}", user)
    _, text = policies()["gnome-setup"]
    assert "r" in granted(text, f"{home}/")
    for path in (".cache/", ".cache/fontconfig/x.LCK", ".cache/mesa_shader_cache/marker"):
        assert {"r", "w", "k", "l"} <= granted(text, f"{home}/{path}"), path
    assert "w" not in granted(text, "/var/lib/nixos/x")
    assert "w" not in granted(text, "/var/home/")


def test_frontend_may_open_what_gtk_opens_in_dev():
    _, text = policies()["gnome-setup"]
    assert "r" in granted(text, "/dev/dri/")
    assert {"r", "w"} <= granted(text, "/dev/dri/renderD128")
    assert {"r", "w"} <= granted(text, "/dev/udmabuf")
    assert not granted(text, "/dev/vda")


def test_fishermand_may_use_the_resolved_target_and_the_physical_root():
    # Its default target is /mnt/fisherman-target, which is /var/mnt/... here.
    # It reads the ostree and bootc stores below /sysroot.
    _, text = policies()["fishermand"]
    assert {"r", "w", "k", "l"} <= granted(text, "/var/mnt/fisherman-target/etc/passwd")
    assert granted(text, "/sysroot/ostree/bootc/storage/overlay-images/images.json") == {"r"}


FLAKE = (ROOT / "flake.nix").read_text()


def test_install_boot_node_gets_the_medium_module_and_payload():
    # The gate is under optionalString (mediumPayload != null); without this
    # wiring the node has no icefish.medium.payload and the gate never runs.
    assert "../modules/medium-live.nix" in INSTALL_BOOT
    assert re.search(
        r"lib\.optionalAttrs \(payload != null\) \{\s*medium = \{\s*inherit payload;"
        r"\s*source = mediumSource;",
        INSTALL_BOOT,
    )
    call = FLAKE.split('"${ice}/tests/install-boot.nix"', 1)[1].split("}", 3)[0:4]
    call = "}".join(call)
    assert 'payload = self.packages.${system}."medium-payload-${name}"' in call
    assert "mediumSource = tunaos;" in call


def test_gnome_without_a_payload_is_an_evaluation_error():
    assert re.search(r'flavor == "gnome" && payload == null\s+then\s+throw', INSTALL_BOOT)


def test_flavor_without_a_payload_does_not_define_the_medium_option():
    # `lib.mkIf false` still defines the option. Those flavors do not import
    # medium-live.nix, which declares it, so their evaluation stops.
    assert "lib.optionals (payload != null) [ ../modules/medium-live.nix ]" in INSTALL_BOOT
    assert not re.search(r"\bmedium\s*=\s*lib\.mkIf", INSTALL_BOOT)
    assert "icefish.medium =" not in INSTALL_BOOT


def test_live_argument_comes_from_a_stub_addon():
    # A sealed UKI's entry has no options line (add-live-entry.sh). An added
    # line would replace composefs.digest= of the UKI.
    assert "^options" not in INSTALL_BOOT
    assert "--cmdline=tunaos.live" in INSTALL_BOOT
    install = INSTALL_BOOT.index("/loader/addons/live.addon.efi")
    boot = INSTALL_BOOT.index("machine.start()", install)
    gate = INSTALL_BOOT.index('with subtest("AppArmor enforce-mode gate')
    assert install < boot < gate
    assert 't.assertIn("composefs.digest=", cmdline' in INSTALL_BOOT[boot:gate]


def test_pinned_tools_exist_before_fishermand_starts():
    # Without them the wrapper exits 1 and no process carries the profile.
    mount = re.search(r"MEDIUM_SYSEXT_MOUNT:-([^}]+)\}", WRAPPER).group(1)
    tools = INSTALL_BOOT.index(f"{mount}/usr/libexec/medium-sysinstall")
    start = INSTALL_BOOT.index("systemctl start fishermand.service")
    assert tools < start
    for tool in ("systemd-repart", "systemd-cryptenroll"):
        assert tool in INSTALL_BOOT[tools:start]
    gate = INSTALL_BOOT.split('with subtest("AppArmor enforce-mode gate', 1)[1]
    assert gate.index("fm_active") < gate.index('"fishermand (enforce)"')


def test_frontend_runs_as_the_live_session_user():
    # medium-live-setup gives the live session to liveuser, not to tuna.
    launch = INSTALL_BOOT.split("/bin/gnome-setup", 1)[0].rsplit("evidence(", 1)[1]
    assert "runuser -u liveuser" in launch
    assert "WAYLAND_DISPLAY=wayland-0" in launch
    # runuser -u keeps the test shell's HOME=/root. File modes stop access to
    # it before AppArmor logs anything, so the gate would miss a denied home.
    assert "HOME=$(getent passwd liveuser | cut -d: -f6)" in launch
    assert "USER=liveuser LOGNAME=liveuser" in launch
