---
symptom: "An EL10 install takes a full reboot instead of a soft reboot although the daemon chose `soft_reboot` (bootc-installer PRs [#450](https://github.com/tuna-os/bootc-installer/pull/450), [#451](https://github.com/tuna-os/bootc-installer/pull/451))"
area: "installer"
---

# An EL10 install takes a full reboot instead of a soft reboot although the daemon chose …

**Symptom:** An EL10 install takes a full reboot instead of a soft reboot although the daemon chose `soft_reboot` (bootc-installer PRs [#450](https://github.com/tuna-os/bootc-installer/pull/450), [#451](https://github.com/tuna-os/bootc-installer/pull/451))

**Measured cause:** fisherman puts `soft_reboot` on the wire (`fisherman/internal/handoff/handoff.go` `ModeSoftReboot`, `io.tunaos.Fisherman.varlink` `HandoffDecision(mode: (migrate, soft_reboot, reboot))`). KDE's probe parser and both COSMIC page copies matched the prose spelling `soft-reboot` (the one used in `shared/flow/screens.yaml`). An unrecognised mode falls back to `reboot`, so the mismatch silently downgraded every EL10 soft reboot; no gate saw an error because the parser happily accepted the wrong string. Measured by reading the daemon enum against the frontend match arms after the handoff PRs.

**Fix:** Match the wire spelling exactly and keep one test per frontend that feeds `soft_reboot` from the probe reply and asserts the parsed mode and page copy. The "Changelog (supervisor rulings slice)" section of [`docs/FISHERMAND.md` in `tuna-os/fisherman`](https://github.com/tuna-os/fisherman/blob/dev/docs/FISHERMAND.md#changelog-supervisor-rulings-slice) records the deliberate wire/prose split; `screens.yaml` prose is a label, not a wire contract. Cross-frontend audit: [bootc-installer#454](https://github.com/tuna-os/bootc-installer/issues/454).
