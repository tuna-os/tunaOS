---
symptom: "`bonito-rawhide:tuna` stage 5 stops on the gnome-initial-setup \"About You\" page: `no button: [... 'Full Name Full Name', 'Username Username' ...] entries=[]` (run 46703632252). `bonito:tuna` passes the same stage"
area: "desktop"
legacy_row: 125
---

# `bonito-rawhide:tuna` stage 5 stops on the gnome-initial-setup "About You" page …

**Symptom:** `bonito-rawhide:tuna` stage 5 stops on the gnome-initial-setup "About You" page: `no button: [... 'Full Name Full Name', 'Username Username' ...] entries=[]` (run 46703632252). `bonito:tuna` passes the same stage

**Measured cause:** gnome-initial-setup 51 puts the entries in `AdwEntryRow`s. The rows are at AT-SPI depth 29 and the `text` entries at depth 32 (fedora:45 container, gnome-initial-setup 51.1). `atspi_dump_guest.py` stopped at depth 30. The role (`text`) is in `ENTRY_ROLES`; it is not the cause

**Fix:** The dump stops at `MAX_DEPTH` 64; `MAX_NODES` still limits its size. `tests/regressions/test_issue_5292_*` builds the measured tree. If a page shows a row name twice (`X X`) and no `X` entry, count the depth of the row
