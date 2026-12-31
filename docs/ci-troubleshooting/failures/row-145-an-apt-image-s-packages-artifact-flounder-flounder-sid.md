---
symptom: "An apt image's `.packages` artifact (flounder, flounder-sid, grouper, gurnard, stingray) holds only `# NO PACKAGE DATABASE IN IMAGE`. The build log says `1 packages recorded`, and the parity cells of these bases measure nothing (run 47288971537, [#5643](https://github.com/tuna-os/tunaOS/issues/5643))"
area: "build"
legacy_row: 145
---

# An apt image's `.packages` artifact (flounder, flounder-sid, grouper, gurnard, stingray) …

**Symptom:** An apt image's `.packages` artifact (flounder, flounder-sid, grouper, gurnard, stingray) holds only `# NO PACKAGE DATABASE IN IMAGE`. The build log says `1 packages recorded`, and the parity cells of these bases measure nothing (run 47288971537, [#5643](https://github.com/tuna-os/tunaOS/issues/5643))

**Measured cause:** The dpkg DB is present: `/var/lib/dpkg` links to `/usr/lib/sysimage/dpkg`, and grouper:base answers `dpkg-query -W` with 718 packages. The "Publish package manifest" step runs its query under the image's `sh -c '...'`, which expanded the unescaped `"${Package}\t${Version}\n"` to `"\t\n"`. dpkg-query printed one tab per package, and `sort -u` left 1 line, below the threshold of 20

**Fix:** The step escapes the format (`\${Package}`), as `scripts/package-parity.sh` already does. `tests/regressions/test_issue_5643_apt_images_publish_their_package_list.py` runs the step's script against a fake dpkg-query. Shell text in `sh -c '...'` with `${...}` inside double quotes is expanded by the inner shell, so escape it.
