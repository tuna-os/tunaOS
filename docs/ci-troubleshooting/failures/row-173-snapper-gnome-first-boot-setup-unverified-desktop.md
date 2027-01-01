---
symptom: "`snapper:gnome` first-boot-setup unverified, desktop-status \"no session of the user on a seat\" (#5661)"
area: "boot"
legacy_row: 173
---

# `snapper:gnome` first-boot-setup unverified, desktop-status "no session of the user on a …

**Symptom:** `snapper:gnome` first-boot-setup unverified, desktop-status "no session of the user on a seat" (#5661)

**Measured cause:** The installed system had no account, so GDM ran `ubuntu-desktop-init` ("Welcome to Ubuntu", core26-desktop) as the greeter; run 48599498654 and 48900317732. The GNOME `pages.conf` omits the `user` page because other cells make the account at first boot with gnome-initial-setup. The first fix named a `user` page in `pages-snapper.conf`, but the pinned gnome-setup has no such page: it logs `Pages config contains unsupported page` and skips the name. Measured in run 51308820651 on both lanes: the account `tester` does not exist, and the wizard holds seat0. Stage installer-pages said pass all the same.

**Fix:** Maintainer decision Option 3: the installer makes the account. Patch 0012 in `installer-medium/frontends/gnome-setup/patches` adds the `user` page, which gives the account to fishermand (`ConfigureTarget`). On a Snapper medium `install-gnome-setup.sh` installs `gnome/pages-snapper.conf` (user page); `medium-payload.sh` seeds `/usr/share/snapper` first so the marker exists at frontend install time. `post_finish` rewrites installer-made `/var/home/...` homes to `/home/...` for snapd. The harness fills the user page (`walk_to_disk`) and logs in with that account (`installer_made_account`) instead of driving a wizard. On a `snapper:` cell the disk page is now an error until the walk typed the username and the password. Test: `tests/regressions/test_issue_5661_*.py`; `test_issue_5661_every_named_page_exists.py` rejects a page name that gnome-setup does not have. Proven by scheduled `image-installer` run 52116840296, booted `sha256:df77a0e804041b8826d31f04598e118def07f873517754aad645a138b6b85713` (the published digest; the run artifact does not record its source commit): first-boot-setup and desktop-status pass on cdrom and usb, no wizard shows, and `tester` has a session on seat0. Before that, run 51432517807 did not test it, because the published image had no user page: see row 248. Run 50589591642 failed on the known switch-rollback stage, and its log tail hid the stage verdicts, so `failed_lane_log.py` now prints stage annotations and the lane verdict block last.
