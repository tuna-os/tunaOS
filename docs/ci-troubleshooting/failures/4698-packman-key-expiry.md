---
symptom: "signing key has expired"
area: "build"
---

# sailfin: zypper refuses `packman-essentials` because the signing key expired

**Symptom.** A `sailfin` build stops at the `packman-essentials` refresh with a
message that the signing key has expired.

**Cause.** PackMan extends the expiry date of one key
(`F887 5B88 0D51 8B6B 8C53 0D13 45A1 D067 1ABD 1AFB`) instead of making a new
one. The committed copy `config/package-keys/packman.asc` keeps the old date.
Measured on 2026-12-31: the copy taken on 2026-12-13 expired on 2027-01-01
(`gpg --show-keys`), and the copy that the mirror served that day expired on
2027-03-31.

**Fix.** Download
`https://ftp.gwdg.de/pub/linux/misc/packman/suse/openSUSE_Tumbleweed/Essentials/repodata/repomd.xml.key`,
check that the fingerprint is the same, and replace the file. Update the SHA-256
in `config/package-keys/README.md` and in
`tests/regressions/test_issue_4698_unsigned_repositories_cannot_be_added.py`.
If the fingerprint changed, stop and verify the new key with PackMan first.
