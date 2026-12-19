#!/usr/bin/env python3
"""Exact-image visual validation journey for the image-installer harness (#4103, #3475).

Integrates Splash, Pre-auth GDM Greeter, real authentication entry into the
GNOME session, Fresh-session Wallpaper, and actual GNOME Settings About UI
checkpoints into scripts/installer-e2e/run_e2e.py for one named GNOME image
(yellowfin:gnome amd64).

All guest, QEMU monitor, clock, and inspection boundaries are injected or
isolated cleanly so unit and negative-control suites run without KVM or network.
"""

from __future__ import annotations

import glob
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_SPEC = REPO_ROOT / "tests" / "install-pipeline-screens.yaml"
DEFAULT_SCHEMA = REPO_ROOT / "schemas" / "qualification-report-v1.schema.json"
BLANK_STDDEV = 0.02
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SAFE_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")

REQUIRED_ASSERTIONS = (
    "secret-entry-observers-stopped",
    "actual-early-boot-frame",
    "early-boot-splash-consumer",
    "exact-installed-identity",
    "fresh-session-wallpaper-consumer",
    "actual-about-ui",
    "about-process-cleanup",
    "pre-auth-greeter-state",
    "greeter-consumed-setting",
    "password-field-ready",
    "authenticated-gnome-session",
    "owned-process-cleanup",
)

CHECKPOINT_ASSERTIONS = (
    "visual-splash",
    "visual-greeter",
    "visual-password-ready",
    "visual-wallpaper",
    "visual-about",
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module {name} from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_bytes(data: bytes) -> str:
    """Return 'sha256:<hex>' for raw bytes."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_file_hex(path: Path | str) -> str:
    """Return bare hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_file(path: Path | str) -> str:
    """Return 'sha256:<hex>' digest of a file."""
    return "sha256:" + sha256_file_hex(path)


def utc_now() -> str:
    """Second-precision UTC timestamp matching qualification-report-v1.schema.json."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pil_image():
    try:
        from PIL import Image
    except ImportError:
        return None
    return Image


def _dhash(img) -> int:
    image_mod = _pil_image()
    resample = getattr(image_mod, "Resampling", image_mod).LANCZOS
    px = img.convert("L").resize((9, 8), resample).tobytes()
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return bits


def _frame_stddev(path: Path) -> float:
    image_mod = _pil_image()
    if image_mod is not None:
        from PIL import ImageStat

        with image_mod.open(path) as img:
            return max(ImageStat.Stat(img.convert("RGB")).stddev) / 255.0
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        res = subprocess.run(
            [magick, str(path), "-colorspace", "Gray", "-format", "%[fx:standard_deviation]", "info:"],
            capture_output=True, text=True, check=False,
        )
        if res.returncode == 0:
            try:
                return float(res.stdout.strip())
            except ValueError:
                pass
    return -1.0


def _ocr_text(path: Path) -> str:
    if not shutil.which("tesseract"):
        return ""
    texts = []
    for psm in ("6", "11"):
        res = subprocess.run(
            ["tesseract", str(path), "stdout", "--psm", psm],
            capture_output=True, text=True, check=False,
        )
        if res.returncode == 0:
            texts.append(res.stdout)
    return " ".join(" ".join(texts).lower().split())


def _despace(text: str) -> str:
    return "".join(text.split())


def render_plymouth_bytes(path: Path, config: dict) -> bytes:
    """Render @TUNAOS_*@ tokens in a .plymouth descriptor the way 90-image-info.sh does."""
    project = config.get("project", {})
    branding = config.get("defaults", {}).get("branding", {})
    text = path.read_text(encoding="utf-8")
    replacements = {
        "@TUNAOS_PROJECT_NAME@": str(project.get("name", "")),
        "@TUNAOS_HOME_URL@": str(branding.get("homepage", "")),
        "@TUNAOS_COUNTME_METRICS_URL@": str(branding.get("countme_metrics_url", "")),
    }
    for token, value in replacements.items():
        if value:
            text = text.replace(token, value)
    return text.encode("utf-8")


def resolve_canonical_assets(variant: str, repo_root: Path = REPO_ROOT) -> dict:
    """Resolve canonical artwork, theme, and display metadata from tunaos.toml."""
    tunaos_config = _load_module("tunaos_config", repo_root / "scripts" / "lib" / "tunaos_config.py")
    config = tunaos_config.load(repo_root / "tunaos.toml")
    if variant not in config.get("variants", {}):
        raise ValueError(f"unknown canonical variant: {variant!r}")
    canonical = config["variants"][variant]
    root = "system_files/usr/share"
    wallpaper = next(
        (
            f"{root}/backgrounds/tunaos/{name}.jpg"
            for name in (f"{variant}-gnome", f"{variant}-anime", variant)
            if (repo_root / f"{root}/backgrounds/tunaos/{name}.jpg").is_file()
        ),
        None,
    )
    if wallpaper is None:
        raise ValueError(f"no canonical GNOME wallpaper source for {variant}")
    theme = canonical.get("branding", {}).get("plymouth", config["defaults"]["branding"]["plymouth"])
    if not re.fullmatch(r"[a-z0-9-]+", theme):
        raise ValueError(f"invalid canonical Plymouth theme: {theme!r}")
    splash = sorted(glob.glob(str(repo_root / root / "plymouth/themes" / theme / "*.png")))
    if not splash:
        raise ValueError(f"canonical Plymouth artwork unavailable for theme {theme!r}")
    script_path = repo_root / root / "plymouth/themes" / theme / f"{theme}.script"
    count = re.search(r"^FRAME_COUNT\s*=\s*(\d+)\s*;", script_path.read_text(encoding="utf-8"), re.M)
    if count is None or not 1 <= int(count.group(1)) <= len(splash):
        raise ValueError("canonical splash frame declaration unavailable or inconsistent")
    plymouth_desc = repo_root / root / "plymouth/themes" / theme / f"{theme}.plymouth"
    return {
        "variant": variant,
        "project": config["project"]["id"],
        "project_name": config["project"]["name"],
        "display_name": (canonical.get("publish_name") or variant).capitalize(),
        "os_variant": canonical.get("publish_name") or variant,
        "theme": theme,
        "splash": os.path.relpath(splash[0], repo_root),
        "splash_motion": os.path.relpath(splash[min(1, len(splash) - 1)], repo_root),
        "splash_frame_count": int(count.group(1)),
        "plymouth_descriptor": os.path.relpath(plymouth_desc, repo_root),
        "plymouth_descriptor_sha256": hashlib.sha256(render_plymouth_bytes(plymouth_desc, config)).hexdigest(),
        "plymouth_script": os.path.relpath(script_path, repo_root),
        "mark": f"{root}/tunaos/lettermarks/{variant}.svg",
        "about": f"{root}/tunaos/logos/{variant}.svg",
        "wallpaper": wallpaper,
    }


def _skopeo_inspect_raw(ref: str) -> bytes:
    return subprocess.run(
        ["skopeo", "inspect", "--raw", f"docker://{ref}"],
        check=True, capture_output=True, timeout=30,
    ).stdout


def resolve_published_digests(
    repository: str,
    index_digest: str,
    platform_digest: str = "",
    config_digest: str = "",
    architecture: str = "amd64",
    inspect_raw=_skopeo_inspect_raw,
) -> dict:
    """Verify and bind OCI index, platform manifest, and image config digests."""
    if not repository or not index_digest:
        raise ValueError("published image repository and index digest are required")
    if not DIGEST_RE.fullmatch(index_digest):
        raise ValueError(f"invalid index digest: {index_digest!r}")
    if platform_digest and not DIGEST_RE.fullmatch(platform_digest):
        raise ValueError(f"invalid platform digest: {platform_digest!r}")
    if config_digest and not DIGEST_RE.fullmatch(config_digest):
        raise ValueError(f"invalid config digest: {config_digest!r}")

    raw_index = inspect_raw(f"{repository}@{index_digest}")
    if sha256_bytes(raw_index) != index_digest:
        raise ValueError("published image index bytes do not match requested digest")
    doc = json.loads(raw_index.decode("utf-8"))
    manifests = doc.get("manifests")
    if isinstance(manifests, list):
        matches = [
            m for m in manifests
            if isinstance(m, dict)
            and m.get("platform", {}).get("os") == "linux"
            and m.get("platform", {}).get("architecture") == architecture
            and not m.get("platform", {}).get("variant")
        ]
        if len(matches) != 1:
            raise ValueError(f"expected one linux/{architecture} manifest in index, found {len(matches)}")
        resolved_platform = matches[0].get("digest", "")
        if not DIGEST_RE.fullmatch(resolved_platform):
            raise ValueError("platform manifest digest missing from index")
        if platform_digest and platform_digest != resolved_platform:
            raise ValueError(f"platform digest mismatch: requested {platform_digest}, index has {resolved_platform}")
        platform_digest = resolved_platform
        platform_meta = matches[0]["platform"]
    else:
        resolved_platform = index_digest
        if platform_digest and platform_digest != resolved_platform:
            raise ValueError(f"platform digest mismatch: requested {platform_digest}, manifest is {resolved_platform}")
        platform_digest = resolved_platform
        platform_meta = {"os": "linux", "architecture": architecture}

    raw_manifest = inspect_raw(f"{repository}@{platform_digest}")
    if sha256_bytes(raw_manifest) != platform_digest:
        raise ValueError("published platform manifest bytes do not match digest")
    manifest_doc = json.loads(raw_manifest.decode("utf-8"))
    resolved_config = (manifest_doc.get("config") or {}).get("digest", "")
    if not DIGEST_RE.fullmatch(resolved_config):
        raise ValueError("platform manifest lacks valid config digest")
    if config_digest and config_digest != resolved_config:
        raise ValueError(f"config digest mismatch: requested {config_digest}, manifest has {resolved_config}")

    return {
        "repository": repository,
        "index_digest": index_digest,
        "platform_digest": platform_digest,
        "config_digest": resolved_config,
        "platform": platform_meta,
    }


def guard_path(work: Path) -> Path:
    """Path of the secret-entry capture guard file for a harness work directory."""
    return Path(work) / ".visual-secret-entry-active"


def is_secret_guard_armed(work: Path) -> bool:
    """True while credential entry is active and foreground capture must be withheld."""
    return guard_path(work).exists()


def _proc_start_ticks(pid: int) -> str:
    return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split()[21]


def _proc_alive(pid: int, start_ticks: str) -> bool:
    try:
        os.kill(pid, 0)
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split()
        return stat[2] != "Z" and stat[21] == start_ticks
    except (FileNotFoundError, ProcessLookupError, IndexError, OSError):
        return False


def _git_source_sha(repo_root: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""


class VisualJourney:
    """Adapter running the #4103 visual checkpoints on an image-installer QEMU lane."""

    def __init__(
        self,
        *,
        work: Path,
        boot: str,
        variant: str,
        flavor: str,
        shots: Path,
        evidence: Path,
        medium: Path,
        ssh_run,
        qmp,
        stop_recorders,
        published: dict,
        user: str = "tester",
        password: str = "",
        deadline_seconds: float = 900.0,
        spec_path: Path = DEFAULT_SPEC,
        repo_root: Path = REPO_ROOT,
        clock=time.monotonic,
        sleep=time.sleep,
    ):
        self.work = Path(work)
        self.boot = boot
        self.variant = variant
        self.flavor = flavor
        self.shots = Path(shots)
        self.evidence = Path(evidence)
        self.medium = Path(medium)
        self.ssh_run_fn = ssh_run
        self.qmp = qmp
        self.stop_recorders = stop_recorders
        self.published = dict(published)
        self.user = user
        self.password = password
        self.spec_path = Path(spec_path)
        self.repo_root = Path(repo_root)
        self.clock = clock
        self.sleep = sleep
        self.deadline = self.clock() + deadline_seconds

        self.visual_dir = self.evidence / f"visual-{boot}"
        self.receipt_path = self.visual_dir / "visual-journey.json"
        self.ownership_marker = self.visual_dir / ".visual-journey-owned"
        if self.receipt_path.exists() or self.ownership_marker.exists():
            raise RuntimeError(f"visual workspace already used: {self.visual_dir}; refusing stale evidence")
        self.visual_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.visual_dir, 0o700)
        self.ownership_marker.write_text(
            json.dumps({"pid": os.getpid(), "boot": boot, "created": utc_now()}) + "\n",
            encoding="utf-8",
        )

        self.assets = resolve_canonical_assets(variant, repo_root=self.repo_root)
        self.session_env = ""
        self.events: list[dict] = []
        self._last_ts = ""
        self._owned_vm = None
        self._owned_swtpm = None

        harness_paths = (
            "scripts/installer-e2e/run_e2e.py",
            "scripts/installer-e2e/visual_journey.py",
            "scripts/install-checkpoints.py",
            "scripts/qualification-evidence.py",
        )
        self.receipt = {
            "run_id": os.environ.get("GITHUB_RUN_ID") or f"local-{int(time.time())}",
            "attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
            "proof_class": "exact-installed-media",
            "scope": {"variant": variant, "flavor": flavor},
            "operations": [],
            "assertions": [],
            "first_failure": None,
            "first_capture_failure": None,
            "assets": self.assets,
            "schema_version": 1,
            "source": _git_source_sha(self.repo_root) or "unknown",
            "harness_path": "scripts/installer-e2e/visual_journey.py",
            "harness_sha256": sha256_file_hex(self.repo_root / "scripts/installer-e2e/visual_journey.py"),
            "harness_sources": {
                rel: sha256_file_hex(self.repo_root / rel)
                for rel in harness_paths
            },
            "account_origin": "fresh-install-recipe",
            "existing_user": "not-run; explicit preferences are not modified",
            "contract_sha256": sha256_file_hex(self.spec_path),
            "config_sha256": sha256_file_hex(self.repo_root / "tunaos.toml"),
            "asset_sha256": {
                key: sha256_file_hex(self.repo_root / self.assets[key])
                for key in ("mark", "about", "wallpaper", "splash", "splash_motion")
            },
            "image_repository": self.published.get("repository", ""),
            "index_digest": self.published.get("index_digest", ""),
            "platform_digest": self.published.get("platform_digest", ""),
            "config_digest": self.published.get("config_digest", ""),
            "platform": self.published.get("platform", {"os": "linux", "architecture": "amd64"}),
            "iso_sha256": sha256_file_hex(self.medium) if self.medium.is_file() else "",
            "medium_bytes": self.medium.stat().st_size if self.medium.is_file() else 0,
            "qemu_sha256": self._resolve_qemu_sha256(),
            "environment": {"python": sys.version, "platform": sys.platform},
            "owned_qemu": {},
            "owned_processes": {},
            "boot_id": "",
            "os_release": {},
            "observers": "pending",
        }
        self.collect_evidence()

    def _resolve_qemu_sha256(self) -> str:
        qemu = shutil.which("qemu-system-x86_64")
        if qemu and Path(qemu).is_file():
            return sha256_file_hex(qemu)
        return ""

    def attach_processes(self, vm_proc=None, swtpm_proc=None) -> None:
        """Bind owned QEMU and swtpm processes by PID and start ticks."""
        if vm_proc is not None and vm_proc.poll() is None:
            info = {"pid": vm_proc.pid, "start_ticks": _proc_start_ticks(vm_proc.pid)}
            self._owned_vm = info
            self.receipt["owned_qemu"] = info
            self.receipt["owned_processes"]["qemu"] = info
            exe = Path(f"/proc/{vm_proc.pid}/exe")
            if exe.exists():
                self.receipt["qemu_sha256"] = sha256_file_hex(exe)
        if swtpm_proc is not None and swtpm_proc.poll() is None:
            info = {"pid": swtpm_proc.pid, "start_ticks": _proc_start_ticks(swtpm_proc.pid)}
            self._owned_swtpm = info
            self.receipt["owned_processes"]["swtpm"] = info
        self.collect_evidence()

    def arm_secret_guard(self) -> None:
        guard_path(self.work).write_text("armed\n", encoding="utf-8")

    def disarm_secret_guard(self) -> None:
        guard_path(self.work).unlink(missing_ok=True)

    def alive(self) -> None:
        if self.clock() >= self.deadline:
            raise TimeoutError("visual journey monotonic deadline expired")
        if self._owned_vm is not None:
            if not _proc_alive(self._owned_vm["pid"], self._owned_vm["start_ticks"]):
                raise RuntimeError("owned QEMU process exited or identity changed unexpectedly")

    def _next_timestamp(self) -> str:
        ts = utc_now()
        if self._last_ts and ts < self._last_ts:
            ts = self._last_ts
        self._last_ts = ts
        return ts

    def collect_evidence(self) -> Path:
        self.visual_dir.mkdir(parents=True, exist_ok=True)
        self.receipt_path.write_text(json.dumps(self.receipt, indent=2) + "\n", encoding="utf-8")
        return self.receipt_path

    def observe_state(self, command: str, user: str = "root", timeout: int = 30) -> str:
        self.alive()
        remaining = max(1, int(self.deadline - self.clock()))
        rc, out = self.ssh_run_fn(command, user=user, timeout=min(timeout, remaining))
        if rc != 0:
            raise RuntimeError(f"guest observation unavailable (exit {rc}): {(out or '').strip()[:240]}")
        return (out or "").strip()

    def perform_action(self, command: str, user: str = "root", timeout: int = 30) -> str:
        return self.observe_state(command, user=user, timeout=timeout)

    def await_predicate(self, predicate, interval: float = 1.0) -> None:
        while True:
            self.alive()
            if predicate():
                return
            remaining = max(0.0, self.deadline - self.clock())
            self.sleep(min(interval, remaining))

    def _frame_matches_readiness(self, png_path: Path, keywords: tuple[str, ...], artwork: str | None) -> bool:
        stddev = _frame_stddev(png_path)
        if 0.0 <= stddev <= BLANK_STDDEV:
            return False
        if stddev < 0:
            return False
        if keywords:
            text = _ocr_text(png_path)
            squeezed = _despace(text)
            if not all(_despace(k.lower()) in squeezed for k in keywords):
                return False
        if artwork:
            image_mod = _pil_image()
            if image_mod is None:
                return False
            from PIL import ImageOps

            with image_mod.open(png_path) as frame, image_mod.open(self.repo_root / self.assets[artwork]) as source:
                rgb = frame.convert("RGB")
                if artwork == "wallpaper":
                    expected = ImageOps.fit(source.convert("RGB"), rgb.size)
                    fw, fh = rgb.size
                    box = (0, int(round(0.08 * fh)), fw, fh)
                    observed = rgb.crop(box)
                    expected = expected.crop(box)
                else:
                    expected = image_mod.new("RGB", source.size, "black")
                    if source.mode == "RGBA":
                        expected.paste(source, mask=source.getchannel("A"))
                    else:
                        expected.paste(source.convert("RGB"))
                    w, h = source.size
                    if w > rgb.width or h > rgb.height:
                        return False
                    x, y = (rgb.width - w) // 2, (rgb.height - h) // 2
                    observed = rgb.crop((x, y, x + w, y + h))
                if (_dhash(observed) ^ _dhash(expected)).bit_count() > 8:
                    return False
        return True

    def capture(self, label: str, keywords: tuple[str, ...] = (), artwork: str | None = None,
                attempts: int = 5, pause: float = 1.0) -> Path:
        """Bounded fresh capture with paint-readiness verification and retry recording."""
        if is_secret_guard_armed(self.work):
            raise RuntimeError("secret-entry capture guard active; capture withheld")
        if _pil_image() is None and not (shutil.which("magick") or shutil.which("convert")):
            raise RuntimeError("Pillow or ImageMagick required for paint readiness")
        if keywords and not shutil.which("tesseract"):
            raise RuntimeError("OCR (tesseract) required for paint readiness")

        for attempt in range(1, attempts + 1):
            self.alive()
            ppm = self.visual_dir / f"{label}-attempt-{attempt}.ppm"
            try:
                written = Path(self.qmp.screendump(ppm))
                png = self._ensure_png(written, ppm.with_suffix(".png"))
                if png is not None and png.is_file() and self._frame_matches_readiness(png, keywords, artwork):
                    final_visual = self.visual_dir / f"{label}.png"
                    final_shot = self.shots / f"{self.boot}-{label}.png"
                    shutil.copyfile(png, final_visual)
                    shutil.copyfile(png, final_shot)
                    self.receipt["operations"].append({
                        "operation": "capture",
                        "label": label,
                        "attempt": attempt,
                        "sha256": sha256_file_hex(final_visual),
                        "monotonic": self.clock(),
                    })
                    self.collect_evidence()
                    return final_visual
            except (OSError, RuntimeError, ValueError):
                pass
            failure_op = {
                "operation": "capture",
                "label": label,
                "attempt": attempt,
                "outcome": "not-run",
                "reason": "missing-unpainted-or-wrong-stage",
                "monotonic": self.clock(),
            }
            self.receipt["operations"].append(failure_op)
            if self.receipt["first_capture_failure"] is None:
                self.receipt["first_capture_failure"] = dict(failure_op)
            self.collect_evidence()
            if attempt < attempts:
                remaining = max(0.0, self.deadline - self.clock())
                self.sleep(min(pause, remaining))
        raise RuntimeError(f"{label}: final painted capture unavailable")

    def _ensure_png(self, captured: Path, png_path: Path) -> Path | None:
        if captured.suffix.lower() == ".png":
            return captured
        image_mod = _pil_image()
        if image_mod is not None:
            with image_mod.open(captured) as img:
                img.save(png_path)
            return png_path
        magick = shutil.which("magick") or shutil.which("convert")
        if magick:
            res = subprocess.run([magick, str(captured), str(png_path)], check=False)
            if res.returncode == 0 and png_path.is_file():
                return png_path
        return None

    def sample_early_boot_splash(self, max_seconds: float = 45.0, interval: float = 0.5,
                                 stop_when=None) -> Path | None:
        """Sample early-boot QEMU frames rapidly to catch the Plymouth splash."""
        if is_secret_guard_armed(self.work):
            raise RuntimeError("secret-entry capture guard active; splash capture withheld")
        end = min(self.deadline, self.clock() + max_seconds)
        attempt = 0
        while self.clock() < end:
            if stop_when is not None and stop_when():
                break
            attempt += 1
            ppm = self.visual_dir / f"visual-splash-sample-{attempt}.ppm"
            try:
                written = Path(self.qmp.screendump(ppm))
                png = self._ensure_png(written, ppm.with_suffix(".png"))
                if png is not None and self._frame_matches_readiness(png, (), "splash"):
                    final_visual = self.visual_dir / "visual-splash.png"
                    final_shot = self.shots / f"{self.boot}-visual-splash.png"
                    shutil.copyfile(png, final_visual)
                    shutil.copyfile(png, final_shot)
                    self.receipt["operations"].append({
                        "operation": "capture",
                        "label": "visual-splash",
                        "attempt": attempt,
                        "sha256": sha256_file_hex(final_visual),
                        "source": "early-boot-sample",
                        "monotonic": self.clock(),
                    })
                    self.collect_evidence()
                    return final_visual
            except (OSError, RuntimeError, ValueError):
                pass
            remaining = max(0.0, min(end, self.deadline) - self.clock())
            if remaining <= 0:
                break
            self.sleep(min(interval, remaining))
        return None

    def record_assertion(self, name: str, operation, *, classification: str = "product") -> bool:
        """Execute `operation`, record its outcome, and preserve first_failure."""
        ts = self._next_timestamp()
        try:
            evidence = operation()
            record = {"id": name, "required": True, "outcome": "passed", "evidence": evidence}
            self.events.append({"assertion": name, "status": "passed", "timestamp": ts})
        except (OSError, ValueError, KeyError, IndexError, RuntimeError, TimeoutError,
                subprocess.SubprocessError) as exc:
            if isinstance(exc, TimeoutError):
                outcome, reason_code, cls = "failed", "timeout", "runner"
            elif isinstance(exc, FileNotFoundError):
                outcome, reason_code, cls = "not-run", "runner-unavailable", "runner"
            elif isinstance(exc, ValueError):
                outcome, reason_code, cls = "failed", "assertion-failed", classification
            else:
                outcome, reason_code, cls = "blocked", "assertion-failed", "harness"
            record = {
                "id": name,
                "required": True,
                "outcome": outcome,
                "reason": str(exc),
                "monotonic": self.clock(),
            }
            if self.receipt["first_failure"] is None:
                self.receipt["first_failure"] = dict(record)
            self.events.append({
                "assertion": name,
                "status": "failed",
                "timestamp": ts,
                "failure": {
                    "classification": cls,
                    "reasonCode": reason_code,
                    "commandId": name if SAFE_TOKEN_RE.fullmatch(name) else "visual-step",
                    "exitCode": 1,
                    "evidenceIds": [f"journey-{self.boot}"],
                },
            })
        self.receipt["assertions"].append(record)
        self.collect_evidence()
        return record["outcome"] == "passed"

    def pause_observers(self) -> bool:
        """Stop any background screen recorders before credential entry."""
        def _stop():
            res = self.stop_recorders()
            self.receipt["observers"] = "stopped-before-secret-entry; not-resumed"
            return res or {"recorder": "stopped"}

        return self.record_assertion("secret-entry-observers-stopped", _stop, classification="harness")

    def verify_installed_identity(self, candidate_switched_digest: str = "") -> None:
        """Verify installed os-release, variant identity, and published image digests."""
        def _identity():
            osr_text = self.observe_state("cat /etc/os-release")
            fields = {
                k: v.strip("'\"")
                for k, v in re.findall(r"^([A-Z_]+)=(.*)$", osr_text, re.M)
            }
            id_env = self.observe_state("cat /usr/share/tunaos/identity.env")
            match = re.search(r"^TUNAOS_VARIANT=['\"]?([^'\"\n]+)", id_env, re.M)
            if match is None or match.group(1) != self.variant:
                raise ValueError("installed canonical variant differs from requested config key")
            if (fields.get("VARIANT_ID") not in (self.variant, self.assets["os_variant"])
                    or fields.get("NAME") != self.assets["display_name"]):
                raise ValueError("installed os-release canonical/display identity mismatch")
            self.receipt["os_release"] = fields
            self.receipt["boot_id"] = self.observe_state("cat /proc/sys/kernel/random/boot_id")
            status = json.loads(self.observe_state("bootc status --format=json"))
            self.receipt["image_status"] = status
            booted = (status.get("status") or {}).get("booted") or {}
            booted_img = booted.get("image") or {}
            booted_digest = booted_img.get("imageDigest") or ""
            if not DIGEST_RE.fullmatch(booted_digest):
                raise ValueError("installed booted digest unavailable")
            self.receipt["installed_booted_digest"] = booted_digest
            if candidate_switched_digest and booted_digest != candidate_switched_digest:
                raise ValueError(
                    f"switched digest mismatch: booted {booted_digest}, expected {candidate_switched_digest}"
                )
            if not all(DIGEST_RE.fullmatch(self.published.get(k, ""))
                       for k in ("index_digest", "platform_digest", "config_digest")):
                raise ValueError("exact published index/platform/config digest unavailable")
            return {
                "variant": self.variant,
                "name": fields.get("NAME"),
                "version_id": fields.get("VERSION_ID"),
                "installed_booted_digest": booted_digest,
                "index_digest": self.published["index_digest"],
                "platform_digest": self.published["platform_digest"],
                "config_digest": self.published["config_digest"],
            }

        self.record_assertion("exact-installed-identity", _identity)

    def verify_splash(self) -> None:
        """Verify early-boot splash frame and initramfs Plymouth theme/plugin/assets."""
        def _splash_frame():
            frame = self.visual_dir / "visual-splash.png"
            if not frame.is_file():
                # One bounded capture attempt in case splash is currently painted
                self.capture("visual-splash", artwork="splash", attempts=3, pause=0.5)
            if not frame.is_file():
                raise FileNotFoundError("actual early-boot splash frame unavailable")
            return {"frame": frame.name, "sha256": sha256_file_hex(frame)}

        def _splash_consumer():
            if not (self.visual_dir / "visual-splash.png").is_file():
                raise FileNotFoundError("actual early-boot frame unavailable; splash consumer not verified")
            theme = self.assets["theme"]
            selected = self.observe_state("plymouth-set-default-theme")
            if selected != theme:
                raise ValueError(f"selected Plymouth theme {selected!r} differs from canonical {theme!r}")
            kver = self.observe_state("uname -r")
            img_path = self.observe_state(
                f"kver={shlex.quote(kver)}; "
                "boot_img=$(sed -n 's/.*BOOT_IMAGE=\\([^ ]*\\).*/\\1/p' /proc/cmdline); "
                "cand=''; "
                "if [ -n \"$boot_img\" ]; then cand=\"/boot${boot_img%/*}/initramfs-${kver}.img\"; fi; "
                "for p in \"$cand\" /boot/ostree/*/initramfs-\"${kver}\".img "
                "\"/boot/initramfs-${kver}.img\" \"/usr/lib/modules/${kver}/initramfs.img\"; do "
                "if [ -n \"$p\" ] && [ -f \"$p\" ]; then echo \"$p\"; exit 0; fi; done; exit 1"
            )
            initramfs_sha = self.observe_state(f"sha256sum {shlex.quote(img_path)}").split()[0]
            listing = self.observe_state(f"lsinitrd {shlex.quote(img_path)}")

            desc_rel = f"usr/share/plymouth/themes/{theme}/{theme}.plymouth"
            actual_desc = self.observe_state(
                f"bash -o pipefail -c 'lsinitrd -f {shlex.quote(desc_rel)} {shlex.quote(img_path)} | sha256sum'"
            ).split()[0]
            if actual_desc != self.assets["plymouth_descriptor_sha256"]:
                raise ValueError(f"built initramfs canonical descriptor mismatch: {desc_rel}")

            files = {desc_rel: actual_desc}
            static_paths = [
                f"usr/share/plymouth/themes/{theme}/{theme}.script",
                self.assets["splash"].removeprefix("system_files/"),
            ]
            if self.assets["splash_frame_count"] > 1:
                static_paths.append(self.assets["splash_motion"].removeprefix("system_files/"))
            for rel in static_paths:
                expected = sha256_file_hex(self.repo_root / "system_files" / rel)
                actual = self.observe_state(
                    f"bash -o pipefail -c 'lsinitrd -f {shlex.quote(rel)} {shlex.quote(img_path)} | sha256sum'"
                ).split()[0]
                if actual != expected:
                    raise ValueError(f"built initramfs canonical asset mismatch: {rel}")
                files[rel] = actual

            plugins = re.findall(r"(?:^|\s)(/?usr/lib(?:64)?(?:/[^/\s]+)?/plymouth/script\.so)\s*$", listing, re.M)
            if not plugins:
                raise ValueError("built initramfs selected script.so plugin unavailable")
            plugin = plugins[0].lstrip("/")
            embedded = self.observe_state(
                f"bash -o pipefail -c 'lsinitrd -f {shlex.quote(plugin)} {shlex.quote(img_path)} | sha256sum'"
            ).split()[0]
            native = self.observe_state(f"sha256sum /{shlex.quote(plugin)}").split()[0]
            if embedded != native:
                raise ValueError("built initramfs plugin bytes differ from installed image")

            return {
                "selected_theme": selected,
                "kernel": kver,
                "initramfs_path": img_path,
                "initramfs_sha256": initramfs_sha,
                "files": files,
                "plugin": {"path": plugin, "sha256": embedded},
                "frame_count_declared": self.assets["splash_frame_count"],
            }

        self.record_assertion("actual-early-boot-frame", _splash_frame)
        self.record_assertion("early-boot-splash-consumer", _splash_consumer)
        if self.assets["splash_frame_count"] > 1:
            def _motion():
                first = self.visual_dir / "visual-splash.png"
                second = self.capture("visual-splash-motion", artwork="splash_motion", attempts=10, pause=0.5)
                if sha256_file_hex(first) == sha256_file_hex(second):
                    raise ValueError("declared splash animation remained pixel-identical")
                return {"frames": [sha256_file_hex(first), sha256_file_hex(second)]}
            self.record_assertion("declared-splash-animation", _motion)

    def verify_splash_and_identity(self, candidate_switched_digest: str = "") -> None:
        """Verify early-boot splash frame, initramfs assets, OS identity, and digests."""
        self.verify_splash()
        self.verify_installed_identity(candidate_switched_digest=candidate_switched_digest)

    def _discover_session_env(self) -> str:
        uid = self.observe_state(f"id -u {shlex.quote(self.user)}")
        shell_env = self.observe_state(
            f"p=$(pgrep -o -u {shlex.quote(uid)} -x gnome-shell); [ -n \"$p\" ] && "
            "tr '\\0' '\\n' < \"/proc/$p/environ\" | "
            "grep -E '^(WAYLAND_DISPLAY|DISPLAY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR)=' || true"
        )
        env_map = {}
        for line in shell_env.splitlines():
            k, sep, v = line.partition("=")
            if sep and v:
                env_map[k] = v
        env_map.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
        env_map.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
        parts = " ".join(f"{k}={shlex.quote(v)}" for k, v in sorted(env_map.items()))
        return f"env {parts} "

    def _as_user_cmd(self, cmd: str) -> str:
        u = shlex.quote(self.user)
        return (
            f"if command -v runuser >/dev/null 2>&1; then "
            f"runuser -u {u} -- sh -c {shlex.quote(cmd)}; "
            f"else setpriv --reuid={u} --regid=$(id -g {u}) --init-groups --reset-env -- "
            f"sh -c {shlex.quote(cmd)}; fi"
        )

    def verify_first_session_and_about(self) -> None:
        """Verify fresh-session wallpaper consumption and actual Settings About UI."""
        uid = self.observe_state(f"id -u {shlex.quote(self.user)}")
        self.observe_state(f"pgrep -u {shlex.quote(uid)} -x gnome-shell >/dev/null")
        self.session_env = self._discover_session_env()

        def _wallpaper():
            settings = {}
            for key in ("picture-uri", "picture-uri-dark"):
                val = self.observe_state(
                    self._as_user_cmd(f"{self.session_env}gsettings get org.gnome.desktop.background {key}")
                )
                if val.strip("'\"") != "file:///usr/share/backgrounds/tunaos/tunaos-default.jpg":
                    raise ValueError(f"fresh session {key}={val!r} consumes noncanonical wallpaper")
                settings[key] = val
            locks = self.observe_state(
                "grep -rnE 'picture-uri' /etc/dconf/db/local.d/locks 2>/dev/null || true"
            )
            if locks:
                raise ValueError(f"wallpaper key is locked for existing users: {locks}")
            digest = self.observe_state("sha256sum /usr/share/backgrounds/tunaos/tunaos-default.jpg").split()[0]
            if digest != self.receipt["asset_sha256"]["wallpaper"]:
                raise ValueError("consumed wallpaper bytes differ from selected canonical source")
            self.qmp.send_keys("esc")
            self.sleep(2.0)
            self.capture("visual-wallpaper", artwork="wallpaper", attempts=8, pause=1.5)
            return {
                "settings": settings,
                "sha256": digest,
                "dconf_locks": "none",
                "existing_user": self.receipt["existing_user"],
            }

        def _about():
            panels = self.observe_state(self._as_user_cmd(f"{self.session_env}gnome-control-center --list"))
            if "system" in panels.split():
                panel = "system about"
            elif "info-overview" in panels.split():
                panel = "info-overview"
            else:
                raise RuntimeError("installed Settings exposes no supported actual About panel")
            self.observe_state(
                f"if pgrep -u {shlex.quote(uid)} -f '(^|/)gnome-control-center( |$)' >/dev/null; then exit 1; fi"
            )
            self.perform_action(
                self._as_user_cmd(
                    f"{self.session_env}systemd-run --user --unit=tunaos-visual-about --collect "
                    f"gnome-control-center {panel}"
                )
            )

            def _running():
                state = self.observe_state(
                    self._as_user_cmd(
                        f"{self.session_env}systemctl --user is-active tunaos-visual-about.service || true"
                    )
                )
                if state not in ("activating", "active"):
                    raise RuntimeError("owned actual About application exited before painting")
                return state == "active"

            self.await_predicate(_running, interval=1.0)
            pid = self.observe_state(
                self._as_user_cmd(
                    f"{self.session_env}systemctl --user show tunaos-visual-about.service -p MainPID --value"
                )
            )
            if not pid.isdecimal() or int(pid) < 1:
                raise RuntimeError("owned About application PID unavailable")
            exe = self.observe_state(f"readlink /proc/{pid}/exe")
            if os.path.basename(exe) != "gnome-control-center":
                raise ValueError(f"About unit owns {exe!r}, not gnome-control-center")
            binary_sha = self.observe_state(f"sha256sum /proc/{pid}/exe").split()[0]

            logo_name = self.receipt.get("os_release", {}).get("LOGO")
            if not isinstance(logo_name, str) or not logo_name:
                raise RuntimeError("installed os-release LOGO is required for About icon binding")
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", logo_name):
                raise ValueError("installed os-release LOGO is not a safe icon name")
            if logo_name != "tunaos":
                raise ValueError(f"installed LOGO={logo_name!r} does not select canonical tunaos icon")

            expected_logo_sha = self.receipt["asset_sha256"]["about"]
            consumed_icons = {}
            for ipath in (
                "/usr/share/icons/hicolor/scalable/apps/tunaos.svg",
                "/usr/share/pixmaps/tunaos.svg",
            ):
                chk = self.observe_state(f"sha256sum {shlex.quote(ipath)}")
                idigest = chk.split()[0] if chk else ""
                if not re.fullmatch(r"[a-f0-9]{64}", idigest):
                    raise RuntimeError(f"installed About icon digest unavailable: {ipath}")
                if idigest != expected_logo_sha:
                    raise ValueError(f"installed icon {ipath} differs from canonical About asset")
                consumed_icons[ipath] = idigest

            self.sleep(3.0)
            self.capture(
                "visual-about",
                keywords=("about", self.assets["display_name"].lower()),
                attempts=8,
                pause=1.5,
            )
            self.observe_state(
                self._as_user_cmd(f"{self.session_env}systemctl --user is-active tunaos-visual-about.service")
            )
            return {
                "application": "gnome-control-center",
                "panel": panel,
                "pid": int(pid),
                "executable": exe,
                "binary_sha256": binary_sha,
                "consumed_icons": consumed_icons,
            }

        self.record_assertion("fresh-session-wallpaper-consumer", _wallpaper)
        try:
            self.record_assertion("actual-about-ui", _about)
        finally:
            self.record_assertion(
                "about-process-cleanup",
                lambda: {
                    "unit": "tunaos-visual-about.service",
                    "stopped": self.perform_action(
                        self._as_user_cmd(
                            f"{self.session_env}systemctl --user stop tunaos-visual-about.service || true"
                        )
                    ),
                },
                classification="harness",
            )

    def verify_greeter_and_auth(
        self,
        *,
        restart_probe,
        unlock=lambda: None,
        gdm_user_rank_fn=None,
        boot_timeout: float = 300.0,
    ) -> None:
        """Reboot to GDM pre-auth greeter, capture it, and traverse real authentication."""
        before_boot_id = self.observe_state("cat /proc/sys/kernel/random/boot_id")
        try:
            self.ssh_run_fn("systemctl reboot", user="root", timeout=30)
        except (subprocess.TimeoutExpired, OSError):
            pass

        # Sample early-boot frames while the installed VM reboots into Plymouth & GDM
        def _ssh_up():
            try:
                rc, out = self.ssh_run_fn("cat /proc/sys/kernel/random/boot_id", user="root", timeout=10)
                return rc == 0 and bool(out.strip()) and out.strip() != before_boot_id
            except (subprocess.TimeoutExpired, OSError):
                return False

        self.sample_early_boot_splash(max_seconds=45.0, interval=0.5, stop_when=_ssh_up)

        deadline = self.clock() + boot_timeout
        new_boot_id = ""
        while self.clock() < deadline:
            self.alive()
            unlock()
            try:
                rc, out = self.ssh_run_fn("cat /proc/sys/kernel/random/boot_id", user="root", timeout=15)
                if rc == 0 and out.strip() and out.strip() != before_boot_id:
                    new_boot_id = out.strip()
                    break
            except (subprocess.TimeoutExpired, OSError):
                pass
            self.sleep(min(5.0, max(0.0, deadline - self.clock())))
        if not new_boot_id:
            raise TimeoutError("VM did not return after reboot for pre-auth greeter verification")
        self.receipt["greeter_boot_id"] = new_boot_id
        if restart_probe is not None:
            restart_probe()

        def _greeter():
            def _greeter_ready():
                state = self.observe_state(
                    "loginctl list-sessions --no-legend | while read -r sid rest; do "
                    "type=$(loginctl show-session \"$sid\" -p Type --value); "
                    "case \"$type\" in x11|wayland) "
                    "loginctl show-session \"$sid\" -p Class -p Name -p Type -p State "
                    "-p User -p Active; esac; done"
                )
                return "Class=greeter" in state and "Active=yes" in state and "Class=user" not in state

            self.await_predicate(_greeter_ready, interval=2.0)
            state = self.observe_state(
                "loginctl list-sessions --no-legend | while read -r sid rest; do "
                "type=$(loginctl show-session \"$sid\" -p Type --value); "
                "case \"$type\" in x11|wayland) "
                "loginctl show-session \"$sid\" -p Class -p Name -p Type -p State "
                "-p User -p Active; esac; done"
            )
            if "Class=greeter" not in state or "Class=user" in state or "Active=yes" not in state:
                raise ValueError("not an exclusive active pre-auth graphical greeter session")
            if not re.search(r"Name=(gdm|Debian-gdm)\n", state + "\n"):
                raise ValueError("greeter UID/name is not GDM")
            gdm_uid = self.observe_state(
                "name=$(getent passwd gdm >/dev/null && echo gdm || echo Debian-gdm); id -u \"$name\""
            )
            if not gdm_uid.isdecimal() or f"User={gdm_uid}\n" not in state + "\n":
                raise ValueError("active greeter UID differs from installed GDM account")
            user_fullname = self.observe_state(
                f"getent passwd {shlex.quote(self.user)} | cut -d: -f5 | cut -d, -f1"
            )
            if not user_fullname:
                raise RuntimeError(f"installed account {self.user!r} display name (GECOS) unavailable")
            self.receipt["user_fullname"] = user_fullname
            self.receipt["greeter_state"] = state
            self.sleep(2.0)
            self.capture("visual-greeter", keywords=("not listed",), attempts=8, pause=1.5)
            return {"session": state, "user_fullname": user_fullname, "greeter_uid": gdm_uid}

        def _greeter_consumer():
            logo = self.observe_state(
                "dir=$(mktemp -d) || exit; trap 'rm -rf \"$dir\"' EXIT; "
                "env XDG_CONFIG_HOME=\"$dir\" DCONF_PROFILE=gdm "
                "GSETTINGS_BACKEND=dconf gsettings get org.gnome.login-screen logo"
            )
            if logo.strip("'\"") != "/usr/share/pixmaps/tunaos-lettermark.svg":
                raise ValueError(f"GDM consumed logo setting {logo!r} is not canonical lettermark")
            digest = self.observe_state("sha256sum /usr/share/pixmaps/tunaos-lettermark.svg").split()[0]
            if digest != self.receipt["asset_sha256"]["mark"]:
                raise ValueError("GDM lettermark bytes differ from canonical source")
            return {
                "logo": logo,
                "sha256": digest,
                "setting_scope": "compiled-gdm-profile",
                "render_scope": "separate-required-pre-auth-region-assertion",
            }

        greeter_ok = self.record_assertion("pre-auth-greeter-state", _greeter)
        self.record_assertion("greeter-consumed-setting", _greeter_consumer)
        if not greeter_ok:
            return

        def _password_ready():
            passwd = self.observe_state("getent passwd")
            rank = gdm_user_rank_fn(passwd) if gdm_user_rank_fn is not None else 0
            for _ in range(rank):
                self.qmp.send_keys("down")
            self.qmp.send_keys("ret")
            self.sleep(2.0)
            self.capture("visual-password-ready", keywords=("password",), attempts=10, pause=1.5)
            return {"rank": rank, "password_field": "ready-empty"}

        if not self.record_assertion("password-field-ready", _password_ready):
            return

        def _authenticate_and_enter_session():
            if not self.password:
                raise RuntimeError("authentication secret unavailable")
            # Ensure no recorder runs during secret entry
            self.stop_recorders()
            self.arm_secret_guard()
            # Keep guard armed until logind confirms active unlocked user session;
            # on timeout/failure it stays armed so failure screenshots cannot expose secret UI.
            self.qmp.send_keys(*self.password, "ret")
            uid = self.observe_state(f"id -u {shlex.quote(self.user)}")

            def _active():
                state = self.observe_state(
                    "loginctl list-sessions --no-legend | while read -r sid uid_col name rest; do "
                    f"[ \"$name\" = {shlex.quote(self.user)} ] || continue; "
                    "type=$(loginctl show-session \"$sid\" -p Type --value); "
                    "case \"$type\" in x11|wayland) "
                    "loginctl show-session \"$sid\" -p Class -p Type -p Desktop "
                    "-p Active -p Name -p User -p State -p LockedHint; esac; done"
                )
                self.receipt["session_state"] = state
                lines = set(state.splitlines())
                return {
                    "Class=user", "Active=yes", "Desktop=gnome",
                    "State=active", "LockedHint=no",
                    f"Name={self.user}", f"User={uid}",
                } <= lines

            self.await_predicate(_active, interval=2.0)
            if self.observe_state("cat /proc/sys/kernel/random/boot_id") != new_boot_id:
                raise ValueError("boot changed during authentication")
            self.observe_state(f"pgrep -u {shlex.quote(uid)} -x gnome-shell >/dev/null")
            self.disarm_secret_guard()
            self.receipt["secret_entry"] = "finished; unlocked active graphical session verified"
            self.capture("visual-session", attempts=6, pause=1.5)
            return {"session_state": self.receipt["session_state"], "boot_id": new_boot_id}

        self.record_assertion("authenticated-gnome-session", _authenticate_and_enter_session)

    def finalize_after_teardown(self, run_checkpoints: bool = True) -> int:
        """Verify owned-process cleanup, run checkpoints, and write #3475 qualification report."""
        def _cleanup():
            remaining = dict(self.receipt["owned_processes"])
            deadline = min(self.deadline, self.clock() + 10.0)
            while remaining:
                for name, owned in list(remaining.items()):
                    if not _proc_alive(owned["pid"], owned["start_ticks"]):
                        del remaining[name]
                if not remaining:
                    break
                if self.clock() >= deadline:
                    raise RuntimeError("owned processes still alive after cleanup: " + ", ".join(sorted(remaining)))
                self.sleep(0.1)
            return {"owned_vm": "terminated"}

        self.record_assertion("owned-process-cleanup", _cleanup, classification="harness")

        ckpt_json = self.evidence / f"{self.boot}-install-checkpoints-gnome.json"
        ckpt_sheet = self.evidence / f"{self.boot}-install-checkpoints-gnome.png"
        ckpt_rc = 0
        if run_checkpoints:
            cmd = [
                sys.executable,
                str(self.repo_root / "scripts" / "install-checkpoints.py"),
                str(self.visual_dir),
                "--variant", self.variant,
                "--flavor", self.flavor,
                "--spec", str(self.spec_path),
                "--phase", "visual",
                "--visual-journey",
                "--strict",
                "--json", str(ckpt_json),
                "--sheet", str(ckpt_sheet),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            ckpt_rc = res.returncode
            (self.visual_dir / "install-checkpoints.tap").write_text(
                res.stdout + res.stderr, encoding="utf-8"
            )
        self._fold_checkpoint_events(ckpt_json)

        try:
            report = self.build_qualification_report(ckpt_json)
        except (ValueError, KeyError, OSError) as exc:
            report = {"schemaVersion": 1, "releasePass": False, "error": str(exc)}
        report_path = self.evidence / f"{self.boot}-qualification-report.json"
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        latest_report = self.evidence / "qualification-report.json"
        latest_report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        (self.evidence / "visual-journey.json").write_text(
            self.receipt_path.read_text(encoding="utf-8"), encoding="utf-8"
        )

        self.receipt["checkpoint_exit_code"] = ckpt_rc
        self.receipt["qualification_report"] = report_path.name
        self.collect_evidence()

        if ckpt_rc != 0 or not report.get("releasePass", False):
            return 1
        return 0

    def _fold_checkpoint_events(self, ckpt_json: Path) -> None:
        if not ckpt_json.is_file():
            for cid in CHECKPOINT_ASSERTIONS:
                self.events.append({
                    "assertion": cid,
                    "status": "failed",
                    "timestamp": self._next_timestamp(),
                    "failure": {
                        "classification": "harness",
                        "reasonCode": "malformed-evidence",
                        "commandId": "install-checkpoints",
                        "exitCode": 1,
                        "evidenceIds": [f"journey-{self.boot}"],
                    },
                })
            return
        summary = json.loads(ckpt_json.read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in summary.get("checkpoints", [])}
        for cid in CHECKPOINT_ASSERTIONS:
            ts = self._next_timestamp()
            rec = by_id.get(cid)
            if rec is None:
                self.events.append({
                    "assertion": cid,
                    "status": "failed",
                    "timestamp": ts,
                    "failure": {
                        "classification": "harness",
                        "reasonCode": "contract-mismatch",
                        "commandId": "install-checkpoints",
                        "exitCode": 1,
                        "evidenceIds": [f"journey-{self.boot}"],
                    },
                })
                continue
            outcome = rec.get("outcome")
            if outcome == "passed":
                self.events.append({"assertion": cid, "status": "passed", "timestamp": ts})
            else:
                self.events.append({
                    "assertion": cid,
                    "status": "failed",
                    "timestamp": ts,
                    "failure": {
                        "classification": "product" if outcome == "failed" else "harness",
                        "reasonCode": "runner-unavailable" if outcome == "not-run" else "assertion-failed",
                        "commandId": "install-checkpoints",
                        "exitCode": 1,
                        "evidenceIds": [f"checkpoints-{self.boot}", f"journey-{self.boot}"],
                    },
                })

    def build_qualification_report(self, ckpt_json: Path | None = None) -> dict:
        """Emit a #3475 qualification-report-v1 document via qualification-evidence.py."""
        qe = _load_module("qualification_evidence", self.repo_root / "scripts" / "qualification-evidence.py")
        repo_slug = os.environ.get("GITHUB_REPOSITORY") or "tuna-os/tunaos"
        run_id = os.environ.get("GITHUB_RUN_ID")
        base_url = (
            f"https://github.com/{repo_slug}/actions/runs/{run_id}"
            if run_id and run_id.isdigit()
            else f"https://github.com/{repo_slug}"
        )

        self.collect_evidence()
        evidence = [
            {"id": f"journey-{self.boot}", "url": base_url, "sha256": sha256_file(self.receipt_path)},
        ]
        if ckpt_json is not None and ckpt_json.is_file():
            evidence.append(
                {"id": f"checkpoints-{self.boot}", "url": base_url, "sha256": sha256_file(ckpt_json)}
            )
        if self.medium.is_file():
            evidence.append(
                {"id": f"medium-{self.boot}", "url": base_url, "sha256": sha256_file(self.medium)}
            )

        declared = list(REQUIRED_ASSERTIONS)
        if self.assets["splash_frame_count"] > 1:
            declared.append("declared-splash-animation")
        for cid in CHECKPOINT_ASSERTIONS:
            if cid not in declared:
                declared.append(cid)

        manifest_digest = self.receipt["platform_digest"]
        config_digest = self.receipt["config_digest"]
        source_sha = self.receipt["source"]
        source_receipt = sha256_bytes(source_sha.encode("utf-8"))
        config_receipt = "sha256:" + self.receipt["config_sha256"]

        context = {
            "schemaVersion": 1,
            "qualificationId": f"{self.variant}-{self.flavor}-amd64",
            "generatedAt": utc_now(),
            "image": {
                "manifestDigest": manifest_digest,
                "configDigest": config_digest,
            },
            "sourceReceipt": source_receipt,
            "configReceipt": config_receipt,
            "platform": {
                "os": "linux",
                "architecture": "amd64",
                "variant": self.variant,
            },
            "reuse": {"mode": "built", "producerRunId": None, "artifactId": None},
            "assertions": declared,
            "evidence": evidence,
            "diagnosticEvidenceId": f"journey-{self.boot}",
        }
        # Deduplicate events preserving first occurrence so build_report stays well-formed
        seen = set()
        unique_events = []
        for ev in self.events:
            if ev["assertion"] in declared and ev["assertion"] not in seen:
                seen.add(ev["assertion"])
                unique_events.append(ev)
        return qe.build_report(context, unique_events)
