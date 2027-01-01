---
symptom: "`Build Yellowfin` kde and niri legs fail on both architectures in DNF (issue #5691, runs 49189614895 to 49718122042): `nothing provides libQt6Core.so.6(Qt_6.11)(64bit)` / `libQt6Gui.so.6(Qt_6.11_PRIVATE_API)` needed by `kf6-kwindowsystem-6.30.0-2.el10_4`, reached via `polkit-kde` (niri) and `plasma-workspace` (kde). dnf reports `unresolvable transaction (not a transient error)`. The `Curl error (60)` mirror lines and the bootc lint `Checks failed: 2` are not the cause"
area: "boot"
legacy_row: 147
---

# `Build Yellowfin` kde and niri legs fail on both architectures in DNF (issue #5691, runs …

**Symptom:** `Build Yellowfin` kde and niri legs fail on both architectures in DNF (issue #5691, runs 49189614895 to 49718122042): `nothing provides libQt6Core.so.6(Qt_6.11)(64bit)` / `libQt6Gui.so.6(Qt_6.11_PRIVATE_API)` needed by `kf6-kwindowsystem-6.30.0-2.el10_4`, reached via `polkit-kde` (niri) and `plasma-workspace` (kde). dnf reports `unresolvable transaction (not a transient error)`. The `Curl error (60)` mirror lines and the bootc lint `Checks failed: 2` are not the cause

**Measured cause:** EPEL update FEDORA-EPEL-2026-79039da9b7 rebuilt `kf6-kwindowsystem` and `kf6-kxmlgui` against Qt 6.11. The AlmaLinux Kitten AppStream still tops out at `qt6-qtbase-6.10.1` on x86_64 and aarch64. EPEL 10.4 Plasma packages still require the Qt 6.10 private ABI, so Qt 6.11 alone would not resolve either. The EPEL and Kitten sets disagree; a retry cannot fix it

**Fix:** No repo change: pinning EPEL 10.3 would also move QtWebEngine from 6.11.3 to 6.10.1. Wait for Kitten, EPEL Qt, Plasma and KF6 to agree, then verify the kde and niri transactions on both architectures before closing the issue. Check first with `dnf repoquery --whatprovides 'libQt6Core.so.6(Qt_6.11)(64bit)'` inside the build base. **2026-12-20 update:** kde has passed since run 50331215998; niri still fails on Kitten (linux-amd64, linux-arm64) while niri on amd64-v2 passes, so the Qt 6.11 skew no longer fully explains it. Public metadata on that day: Kitten AppStream lists `qt6-qtbase` 6.10.1 and 6.11.3 builds, and EPEL 10 `polkit-kde-6.7.5-1.el10_3` / `kf6-kwindowsystem-6.30.0-1.el10_3` require `Qt_6.10` (private API). The exact niri dnf line was not reproduced (no podman in the worker). `dnf_retry` now emits `::error title=dnf (niri)::` with the last `Problem`/`nothing provides` lines, and a failed COPR install emits `::warning title=dnf copr (niri/<repo>)::`; read those annotations on the next scheduled run before changing the package list.
