---
symptom: "`TUNAOS_DESKTOP_CONTRACT_OK` appears while `dbus-broker.service` and `dbus.socket` are failed on the same boot. yellowfin:kde (run 35957716969) and skipjack:kde (run 34705564876) promoted in this state; #2664 found the same false desktop verdict on an installed yellowfin:niri"
area: "boot"
legacy_row: 46
---

# `TUNAOS_DESKTOP_CONTRACT_OK` appears while `dbus-broker.service` and `dbus.socket` are …

**Symptom:** `TUNAOS_DESKTOP_CONTRACT_OK` appears while `dbus-broker.service` and `dbus.socket` are failed on the same boot. yellowfin:kde (run 35957716969) and skipjack:kde (run 34705564876) promoted in this state; #2664 found the same false desktop verdict on an installed yellowfin:niri

**Root cause:** The desktop contract checked only that the selected display manager was active. SDDM and greetd can remain active without the system message bus, so that check passed while logind, NetworkManager and every D-Bus desktop service failed. The separate base contract correctly printed `TUNAOS_BASE_CONTRACT_FAIL`, but the original disk Gate read only the desktop marker

**Fix:** The runtime desktop contract now resolves the `dbus.service` alias, requires its implementation to be active, and emits `TUNAOS_DESKTOP_CONTRACT_FAIL reason=system_bus_inactive` before any OK marker when it is not. The disk Gate still consumes the base-contract verdict as an independent guard. `tests/regressions/test_issue_2664_*.py` drives both real helpers against failed-bus serial and systemctl fixtures. **The rule:** a desktop verdict must assert the system bus directly; an active display manager is not a substitute
