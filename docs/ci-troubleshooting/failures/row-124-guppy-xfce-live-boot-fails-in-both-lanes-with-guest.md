---
symptom: "`guppy:xfce` live boot fails in both lanes with `guest sshd never answered; ssh: Connection timed out during banner exchange` (image-installer run 46703632252). The screen shows the desktop. The serial log has sshd on `0.0.0.0:22`, `ok - a network manager is active` and an empty `# ipv4:` line"
area: "installer"
legacy_row: 124
---

# `guppy:xfce` live boot fails in both lanes with …

**Symptom:** `guppy:xfce` live boot fails in both lanes with `guest sshd never answered; ssh: Connection timed out during banner exchange` (image-installer run 46703632252). The screen shows the desktop. The serial log has sshd on `0.0.0.0:22`, `ok - a network manager is active` and an empty `# ipv4:` line

**Measured cause:** The guest has no address. guppy:xfce has no NetworkManager (KDE and GNOME pull it in), so `tunaos_enable_network_manager` enabled systemd-networkd. systemd ships no `.network` file for a plain NIC, only `80-*` profiles and `89-ethernet.network.example`, so networkd configured nothing. With SLIRP, the host side accepts the connection and ssh then waits for a banner

**Fix:** `40-services.sh` writes `/usr/lib/systemd/network/89-tunaos-ethernet.network` (DHCP on `Type=ether`) when it enables networkd and the image has no wired profile ([#5286](https://github.com/tuna-os/tunaOS/issues/5286)). When banner timeouts come with an empty `# ipv4:` line, look at the network stack before sshd. `tests/regressions/test_issue_5286_networkd_images_get_a_wired_dhcp_profile.py`
