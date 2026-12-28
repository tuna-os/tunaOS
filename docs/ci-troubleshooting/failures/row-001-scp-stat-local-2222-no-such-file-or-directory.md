---
symptom: "`scp: stat local \"2222\": No such file or directory`"
area: "general"
legacy_row: 1
---

# `scp: stat local "2222": No such file or directory`

**Symptom:** `scp: stat local "2222": No such file or directory`

**Root cause:** Reused ssh's `-p 2222` port flag for scp too — scp's port flag is `-P` (capital); `-p` means "preserve attributes" and consumed the port number as a filename

**Fix:** Separate `-P` for scp, `-p` for ssh
