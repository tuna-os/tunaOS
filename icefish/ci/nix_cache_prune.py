#!/usr/bin/env python3
"""Snapshot, prune, and garbage-collect the Icefish Nix binary cache in CI.

Used by .github/workflows/build-icefish.yml on refs/heads/main:
- `snapshot` and `prune` cap each matrix leg's local file:// cache directory at
  DEFAULT_MAX_BYTES (128 MiB) before actions/cache/save uploads only when new
  .narinfo entries were added.
- `gc-remote` runs in cleanup-nix-cache after the build jobs finish on
  refs/heads/main to keep at most DEFAULT_KEEP_GENERATIONS (1) entry per
  matrix leg in GitHub Actions caches and delete older generations.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

DEFAULT_MAX_BYTES = 128 * 1024 * 1024
DEFAULT_KEEP_GENERATIONS = 1
DEFAULT_CACHE_KEY_PREFIX = "icefish-nix-"
LEG_KEY_RE = re.compile(r"^(icefish-nix-.+)-[0-9a-fA-F]{16,}$")


@dataclass(frozen=True)
class NarInfoEntry:
    path: Path
    name: str
    size: int
    mtime_ns: int
    nar_rel: str | None


def _default_cache_dir() -> Path | None:
    if env := os.environ.get("NIX_CACHE_DIR"):
        return Path(env)
    if runner_temp := os.environ.get("RUNNER_TEMP"):
        return Path(runner_temp) / "nix-cache"
    return None


def _default_before_file() -> Path | None:
    if runner_temp := os.environ.get("RUNNER_TEMP"):
        return Path(runner_temp) / "nix-cache.before"
    return None


def _write_output(github_output: Path | None, save: bool) -> None:
    if github_output is None:
        return
    with github_output.open("a", encoding="utf-8") as fh:
        fh.write(f"save={'true' if save else 'false'}\n")


def _parse_nar_rel(narinfo_path: Path, cache_root: Path) -> str | None:
    try:
        text = narinfo_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("URL:"):
            raw = line.split(":", 1)[1].strip().lstrip("./")
            if not raw:
                return None
            candidate = (cache_root / raw).resolve()
            try:
                rel = candidate.relative_to(cache_root)
            except ValueError:
                return None
            return rel.as_posix()
    return None


def cmd_snapshot(cache_dir: Path, before_file: Path) -> int:
    names: list[str] = []
    if cache_dir.is_dir():
        names = sorted(
            p.name
            for p in cache_dir.iterdir()
            if p.is_file() and p.name.endswith(".narinfo")
        )
    before_file.parent.mkdir(parents=True, exist_ok=True)
    before_file.write_text("\n".join(names) + ("\n" if names else ""), encoding="utf-8")
    return 0


def cmd_prune(
    cache_dir: Path,
    before_file: Path | None,
    github_output: Path | None,
    max_bytes: int,
) -> int:
    if not cache_dir.is_dir():
        _write_output(github_output, False)
        print("nix-cache-prune: cache dir absent; skipping save")
        return 0

    cache_root = cache_dir.resolve()
    before: set[str] = set()
    if before_file is not None and before_file.is_file():
        before = {
            line.strip()
            for line in before_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }

    entries: list[NarInfoEntry] = []
    for p in cache_dir.iterdir():
        if not p.is_file() or not p.name.endswith(".narinfo"):
            continue
        st = p.stat()
        entries.append(
            NarInfoEntry(
                path=p,
                name=p.name,
                size=st.st_size,
                mtime_ns=st.st_mtime_ns,
                nar_rel=_parse_nar_rel(p, cache_root),
            )
        )

    referenced = Counter(e.nar_rel for e in entries if e.nar_rel is not None)

    # Remove orphan nar files not referenced by any remaining .narinfo.
    nar_dir = cache_dir / "nar"
    removed_nars = 0
    if nar_dir.is_dir():
        for p in list(nar_dir.rglob("*")):
            if p.is_symlink() or not p.is_file():
                continue
            try:
                rel = p.resolve().relative_to(cache_root).as_posix()
            except ValueError:
                continue
            if referenced.get(rel, 0) == 0:
                try:
                    p.unlink(missing_ok=True)
                    removed_nars += 1
                except OSError as exc:
                    print(f"nix-cache-prune: warning: failed to remove {p}: {exc}")

    if not any(e.name not in before for e in entries):
        _write_output(github_output, False)
        print("nix-cache-prune: no new narinfo entries; skipping save")
        return 0

    total_bytes = sum(
        p.stat().st_size
        for p in cache_dir.rglob("*")
        if not p.is_symlink() and p.is_file()
    )
    # Evict pre-existing entries oldest-first before touching newly added ones.
    evict_order = sorted(entries, key=lambda e: (e.name not in before, e.mtime_ns, e.name))

    kept = {e.name for e in entries}
    removed_narinfos = 0
    for entry in evict_order:
        if total_bytes <= max_bytes:
            break
        try:
            entry.path.unlink(missing_ok=True)
        except OSError as exc:
            print(f"nix-cache-prune: warning: failed to remove {entry.path}: {exc}")
            continue
        kept.discard(entry.name)
        total_bytes -= entry.size
        removed_narinfos += 1
        if entry.nar_rel is not None:
            referenced[entry.nar_rel] -= 1
            if referenced[entry.nar_rel] <= 0:
                nar_file = cache_root / entry.nar_rel
                if not nar_file.is_symlink() and nar_file.is_file():
                    nar_size = nar_file.stat().st_size
                    try:
                        nar_file.unlink(missing_ok=True)
                        total_bytes -= nar_size
                        removed_nars += 1
                    except OSError as exc:
                        print(f"nix-cache-prune: warning: failed to remove {nar_file}: {exc}")

    should_save = any(name not in before for name in kept)
    _write_output(github_output, should_save)
    print(
        f"nix-cache-prune: save={should_save} total_bytes={total_bytes} max_bytes={max_bytes} "
        f"kept_narinfos={len(kept)} removed_narinfos={removed_narinfos} removed_nars={removed_nars}"
    )
    return 0


def _created_sort_key(entry: dict) -> tuple[datetime, int]:
    raw = str(entry.get("created_at") or "")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.min.replace(tzinfo=timezone.utc)
    return (dt, int(entry.get("id") or 0))


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "icefish-nix-cache-prune",
    }


def _list_remote_caches(
    api_url: str,
    repo: str,
    token: str,
    ref: str,
    key_prefix: str,
) -> list[dict]:
    base = api_url.rstrip("/")
    caches: list[dict] = []
    page = 1
    per_page = 100
    while True:
        query = urlencode(
            {
                "ref": ref,
                "key": key_prefix,
                "per_page": per_page,
                "page": page,
                "sort": "created_at",
                "direction": "desc",
            }
        )
        url = f"{base}/repos/{repo}/actions/caches?{query}"
        req = urllib.request.Request(url, headers=_github_headers(token), method="GET")
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        batch = payload.get("actions_caches") or []
        caches.extend(batch)
        if len(batch) < per_page:
            break
        page += 1
    return caches


def _delete_remote_cache(api_url: str, repo: str, token: str, cache_id: int) -> bool:
    base = api_url.rstrip("/")
    url = f"{base}/repos/{repo}/actions/caches/{cache_id}"
    req = urllib.request.Request(url, headers=_github_headers(token), method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=30):
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise


def cmd_gc_remote(
    repo: str,
    token: str,
    api_url: str,
    ref: str,
    key_prefix: str,
    keep: int,
) -> int:
    if "/" not in repo:
        print(f"nix-cache-gc: invalid repository {repo!r}", file=sys.stderr)
        return 2
    if not token:
        print("nix-cache-gc: missing GH_TOKEN / GITHUB_TOKEN", file=sys.stderr)
        return 2
    if keep < 1:
        print(f"nix-cache-gc: --keep must be >= 1, got {keep}", file=sys.stderr)
        return 2

    try:
        caches = _list_remote_caches(api_url, repo, token, ref, key_prefix)
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        print(f"nix-cache-gc: failed to list caches: {exc}", file=sys.stderr)
        return 1

    by_leg: dict[str, list[dict]] = defaultdict(list)
    for entry in caches:
        if entry.get("ref") != ref:
            continue
        key = str(entry.get("key") or "")
        if not key.startswith(key_prefix):
            continue
        match = LEG_KEY_RE.fullmatch(key)
        if match is None:
            continue
        by_leg[match.group(1)].append(entry)

    kept = 0
    deleted = 0
    already_gone = 0
    errors = 0
    for leg_prefix, entries in sorted(by_leg.items()):
        ordered = sorted(entries, key=_created_sort_key, reverse=True)
        kept += min(len(ordered), keep)
        for stale in ordered[keep:]:
            cache_id = stale.get("id")
            if cache_id is None:
                continue
            try:
                if _delete_remote_cache(api_url, repo, token, int(cache_id)):
                    deleted += 1
                else:
                    already_gone += 1
            except (urllib.error.URLError, OSError, ValueError) as exc:
                print(
                    f"nix-cache-gc: failed to delete {leg_prefix} id={cache_id}: {exc}",
                    file=sys.stderr,
                )
                errors += 1

    print(
        f"nix-cache-gc: legs={len(by_leg)} kept={kept} deleted={deleted} "
        f"already_gone={already_gone} errors={errors}"
    )
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("snapshot", "prune"):
        p = sub.add_parser(name)
        p.add_argument("--cache-dir", type=Path, default=_default_cache_dir())
        p.add_argument("--before", type=Path, default=_default_before_file())
        if name == "prune":
            github_output_env = os.environ.get("GITHUB_OUTPUT")
            p.add_argument(
                "--github-output",
                type=Path,
                default=Path(github_output_env) if github_output_env else None,
            )
            p.add_argument(
                "--max-bytes",
                type=int,
                default=int(os.environ.get("NIX_CACHE_MAX_BYTES", DEFAULT_MAX_BYTES)),
            )

    gc_p = sub.add_parser("gc-remote")
    gc_p.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    gc_p.add_argument(
        "--token",
        default=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "",
    )
    gc_p.add_argument(
        "--api-url",
        default=os.environ.get("GITHUB_API_URL", "https://api.github.com"),
    )
    gc_p.add_argument("--ref", default="refs/heads/main")
    gc_p.add_argument("--key-prefix", default=DEFAULT_CACHE_KEY_PREFIX)
    gc_p.add_argument("--keep", type=int, default=DEFAULT_KEEP_GENERATIONS)

    args = parser.parse_args(argv)
    if args.command == "snapshot":
        if args.cache_dir is None or args.before is None:
            parser.error("--cache-dir and --before (or RUNNER_TEMP) are required")
        return cmd_snapshot(args.cache_dir, args.before)

    if args.command == "gc-remote":
        return cmd_gc_remote(
            args.repo,
            args.token,
            args.api_url,
            args.ref,
            args.key_prefix,
            args.keep,
        )

    if args.cache_dir is None:
        _write_output(args.github_output, False)
        return 0
    return cmd_prune(args.cache_dir, args.before, args.github_output, args.max_bytes)


if __name__ == "__main__":
    raise SystemExit(main())
