---
symptom: "`bonito:gnome-x13s` (linux-arm64) fails all three build attempts with `ERROR: hardware profile x13s payload incomplete:` / `MISSING pcie_qcom`, while the same report shows `CONFIG_PCIE_QCOM=y` (run 42266581085, job 128095323612)"
area: "desktop"
---

# `bonito:gnome-x13s` (linux-arm64) fails all three build attempts with …

**Symptom:** `bonito:gnome-x13s` (linux-arm64) fails all three build attempts with `ERROR: hardware profile x13s payload incomplete:` / `MISSING pcie_qcom`, while the same report shows `CONFIG_PCIE_QCOM=y` (run 42266581085, job 128095323612)

**Measured cause:** `inventory_module` accepts a loadable `.ko` or a `modules.builtin` entry. `CONFIG_PCIE_QCOM` is a `bool` Kconfig symbol (drivers/pci/controller/dwc/Kconfig), so the driver is always built in and `modules.builtin`, which lists tristate objects only, never names it. Every other line in the report was `PRESENT`.

**Fix:** `pcie_qcom` is out of `[hardware.x13s.require].modules`; `CONFIG_PCIE_QCOM` stays in `require.kconfig`, which is the check that can see it. Before you list a driver under `modules`, check that its Kconfig symbol is `tristate`.
