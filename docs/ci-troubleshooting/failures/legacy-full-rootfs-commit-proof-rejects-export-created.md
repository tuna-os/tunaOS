---
symptom: "Full-rootfs commit proof rejects export-created mountpoint mtimes or fractional non-root mtimes despite equal payload bytes"
area: "general"
---

# Full-rootfs commit proof rejects export-created mountpoint mtimes or fractional non-root …

**Symptom:** Full-rootfs commit proof rejects export-created mountpoint mtimes or fractional non-root mtimes despite equal payload bytes

**Measured cause:** Parent-executed private VFS smokes using the actual helpers observed selected mtime `1771891200123456789` become `1771891200000000000` ns. Go `archive/tar.Writer.WriteHeader` rounds an unspecified-format header's `ModTime` to the nearest whole second. A subsequent public-node diagnostic established that the extraction-created root `/` has a fresh mountpoint mtime, not an image-entry timestamp; all portable non-time fields agreed, and non-root timestamps rounded as declared. RPM header `FILEMTIMES` values are whole seconds (the experiment's libEGL value is `1771891200`).

**Fix:** Full-rootfs proof schema 2 declares `mtime_precision: nearest-second` and `root_mtime_policy: mountpoint-not-an-image-entry`. Only the mountpoint root's mtime is omitted: its mode, uid/gid and xattrs stay exact, as do every file's bytes and all other portable metadata. Every non-root mtime uses the declared rounding precision. The independent selected-RPM `file_metadata.mtime_ns` comparison stays nanosecond-exact and must reject the fractional-selected smoke. Never touch installed timestamps or weaken `rpm -V`; this proof describes serialization, not an RPM mutation. Whole-second selected files plus fractional unselected generated files are the positive smoke; wrong bytes, root mode/owner/xattrs, other metadata or a non-root timestamp crossing a rounded-second boundary still fail.
