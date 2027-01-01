---
symptom: "error: building at STEP \"RUN printf '# Let GDM start Initial Setup"
area: "build"
---

# The guppy:gnome build stops at the GDM Initial Setup PAM step

**Symptom:** `Build Guppy` fails for `gnome / linux-amd64` with
``error: building at STEP "RUN printf '# Let GDM start Initial Setup`` (run
53039069514; first filed from scheduled run 52549645326).

**Cause:** the step edited `/etc/pam.d/gdm-launch-environment` only. guppy takes
GNOME from `~amd64`, so it moved to GDM 51. GDM 51's `data/meson.build` installs
its PAM service files in `/usr/lib/pam.d`; GDM 50.3 installed them in
`/etc/pam.d`. The cause comes from the upstream GDM source, not from a listing
of a built image.

**Fix:** the step in `Containerfile.gentoo` edits
`/etc/pam.d/gdm-launch-environment` if it exists, else the file in
`/usr/lib/pam.d`, which is the order Linux-PAM reads them. It still fails the
build if neither file exists or the edit does not apply.
`tests/regressions/test_issue_5437_guppy_gdm_admits_dynamic_initial_setup_user.py`
runs the step in both layouts.
