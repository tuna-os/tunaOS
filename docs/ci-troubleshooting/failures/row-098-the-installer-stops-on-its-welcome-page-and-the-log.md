---
symptom: "The installer stops on its welcome page and the log has `attribute 'translatable' invalid for element 'constant'` followed by SIGABRT (`gurnard:pantheon` on GTK 4.14, run 45931354235; `albacore:tuna` on GTK 4.16.7, run 46196582757)"
area: "installer"
legacy_row: 98
---

# The installer stops on its welcome page and the log has …

**Symptom:** The installer stops on its welcome page and the log has `attribute 'translatable' invalid for element 'constant'` followed by SIGABRT (`gurnard:pantheon` on GTK 4.14, run 45931354235; `albacore:tuna` on GTK 4.16.7, run 46196582757)

**Measured cause:** The upstream gnome-setup templates pass `_()` strings into closures. GtkBuilder accepts a translatable `<constant>` only from GTK 4.20 (`gtkbuilderparser.c` has it in 4.20.0, not in 4.18.6). A first fix that named GTK 4.16 was wrong

**Fix:** The compat set `translatable-constant` in `installer-medium/frontends/gnome-setup/compat/` applies to the cells in its `cells` file only (tunaOS#5093, #5170). The build stops when a set sits on GTK 4.20 or newer, or when no set sits on an older GTK. Retire the set when the base of the cell ships GTK 4.20
