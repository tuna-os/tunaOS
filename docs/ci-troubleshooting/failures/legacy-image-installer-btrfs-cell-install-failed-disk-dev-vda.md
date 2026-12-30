---
symptom: "Image installer, btrfs cell: `install failed disk=/dev/vda step=mount reason=internal_error` after the copy (run 45624212413)"
area: "installer"
---

# Image installer, btrfs cell …

**Symptom:** Image installer, btrfs cell: `install failed disk=/dev/vda step=mount reason=internal_error` after the copy (run 45624212413)

**Measured cause:** `btrfstune -f -S 0` exits 1 on a file system that is no seed

**Fix:** fisherman#527 reads the seed flag first
