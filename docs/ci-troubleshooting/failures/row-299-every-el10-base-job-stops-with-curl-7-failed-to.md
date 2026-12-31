---
symptom: "Every EL10 base job stops with `curl: (7) Failed to connect to negativo17.org port 443` in `10-base-packages.sh`, after six tries ([#6060](https://github.com/tuna-os/tunaOS/issues/6060), [run 51116477950](https://github.com/tuna-os/tunaOS/actions/runs/51116477950))"
area: "nvidia"
legacy_row: 299
---

# Every EL10 base job stops with `curl: (7) Failed to connect to negativo17.org port 443` …

**Symptom:** Every EL10 base job stops with `curl: (7) Failed to connect to negativo17.org port 443` in `10-base-packages.sh`, after six tries ([#6060](https://github.com/tuna-os/tunaOS/issues/6060), [run 51116477950](https://github.com/tuna-os/tunaOS/actions/runs/51116477950))

**Measured cause:** The base stage got `ffmpeg` and `libavcodec` from negativo17.org only, with no second source.

**Fix:** When the site does not answer, the codecs come from RPM Fusion for EL 10, checked with the committed `build_scripts/keys/RPM-GPG-KEY-rpmfusion-free-el-10`. The build stops if `ffmpeg -decoders` lacks `h264` or `hevc`. `--max-time` bounds each attempt, so a stalled server reaches the fallback too.
