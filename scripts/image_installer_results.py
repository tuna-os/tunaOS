"""Per-cell results of the scheduled image-installer.yml end-to-end runs.

gen-matrix-status.py reads this for its "Image installer" section (tunaOS#5966).
Every cell of that workflow uploads `image-installer-<variant>-<flavor>`, on
pass and on fail, for 9 days. Promoted cells run Monday to Saturday, and all
grid cells run on Sunday. It holds, among screenshots and serial logs:

    results.json          {"cell": ..., "boot": {"cdrom": <exit>, "usb": <exit>}}
    <lane>-stages.json    {"stages": [{"id": ..., "status": ...}, ...]}

Only those files are read, with HTTP range requests, so the 76 cells of a run
cost about 5 MB instead of whole artifacts of screenshots.

An `unverified` or `todo` stage is never a pass, and a stage that a lane did
not report is not tested.
"""

from __future__ import annotations

import concurrent.futures
import functools
import http.client
import io
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

WORKFLOW = "image-installer.yml"
LANES = ("cdrom", "usb")

# Stage ids of scripts/installer-e2e/stages.py, by the green criterion they
# are evidence for. tests/test_image_installer_results.py keeps both lists
# equal, so a new stage has to be placed here.
AXES = {
    "iso": ("live-boot", "installer-pages"),
    "install": ("install", "unlock", "first-boot-setup", "desktop-status"),
    "lifecycle": ("switch-rollback",),
}
# What "installable" needs. Update and rollback are reported beside it.
INSTALLABLE = ("iso", "install")
STATUSES = ("pass", "fail", "unverified", "todo")

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def combine(verdicts) -> str:
    """fail beats untested, and untested beats pass."""
    verdicts = list(verdicts)
    if "fail" in verdicts:
        return "fail"
    return "pass" if verdicts and all(v == "pass" for v in verdicts) else "untested"


def lane_statuses(lane: str, stages: dict | None) -> dict[str, str]:
    """stage id -> status for one boot lane; {} for a lane with no report."""
    known = {stage for ids in AXES.values() for stage in ids}
    found = {}
    for stage in (stages or {}).get("stages", []):
        if stage["id"] not in known or stage["status"] not in STATUSES:
            raise ValueError(f"unknown {lane} stage result {stage['id']!r}: {stage['status']!r}")
        found[stage["id"]] = stage["status"]
    return found


def score(files: dict[str, dict]) -> dict:
    """One cell's verdicts from its artifact's {file name: JSON}.

    Returns {"verdict", "axes", "failed", "published"}. `verdict` covers the
    INSTALLABLE axes in both boot lanes. `published` is the index digest the
    `:testing` tag named while the cell ran, or "".
    """
    exits = (files.get("results.json") or {}).get("boot") or {}
    axes = {axis: [] for axis in AXES}
    failed, published = [], set()
    for lane in LANES:
        stages = files.get(f"{lane}-stages.json")
        statuses = lane_statuses(lane, stages)
        # A lane that exits non-zero without naming a stage that is not a
        # pass broke outside the stages: its passes prove nothing.
        unexplained = exits.get(lane) != 0 and all(s == "pass" for s in statuses.values())
        for axis, ids in AXES.items():
            for stage in ids:
                status = statuses.get(stage)
                verdict = status if status in ("pass", "fail") else "untested"
                axes[axis].append("untested" if unexplained else verdict)
                if status == "fail":
                    failed.append(f"{lane}/{stage}")
        for stage in (stages or {}).get("stages", []):
            if DIGEST.fullmatch(str(stage.get("published") or "")):
                published.add(stage["published"])
    verdicts = {axis: combine(values) for axis, values in axes.items()}
    return {
        "verdict": combine(verdicts[axis] for axis in INSTALLABLE),
        "axes": verdicts,
        "failed": failed,
        # Two lanes that saw two images do not describe one image.
        "published": published.pop() if len(published) == 1 else "",
    }


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class RangeFile(io.RawIOBase):
    """A seekable read-only view of a URL that serves HTTP ranges."""

    def __init__(self, url: str):
        self.url, self.position = url, 0
        with self._get(0, 0) as response:
            self.size = int(response.headers["Content-Range"].rsplit("/", 1)[1])

    def _get(self, first: int, last: int):
        response = urllib.request.urlopen(
            urllib.request.Request(self.url, headers={"Range": f"bytes={first}-{last}"}),
            timeout=60,
        )
        if response.status != 206:
            response.close()
            raise OSError(f"no range support: HTTP {response.status}")
        return response

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        self.position = (0, self.position, self.size)[whence] + offset
        return self.position

    def readinto(self, buffer):
        if self.position >= self.size:
            return 0
        last = min(self.position + len(buffer), self.size) - 1
        with self._get(self.position, last) as response:
            data = response.read()
        buffer[: len(data)] = data
        self.position += len(data)
        return len(data)


def read_result_files(archive) -> dict[str, dict]:
    """{base name: JSON} for the result files in an artifact zip."""
    wanted = {"results.json", *(f"{lane}-stages.json" for lane in LANES)}
    with zipfile.ZipFile(archive) as bundle:
        return {
            name.rsplit("/", 1)[-1]: json.loads(bundle.read(name))
            for name in bundle.namelist()
            if name.rsplit("/", 1)[-1] in wanted
        }


@functools.cache
def _token() -> str:
    return subprocess.run(
        ["gh", "auth", "token"], capture_output=True, text=True, check=True
    ).stdout.strip()


def open_artifact(repo: str, artifact_id: int) -> io.BufferedReader:
    """One artifact's zip, read in ranges. Costs one API call. Raises OSError."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/artifacts/{artifact_id}/zip",
        headers={"Authorization": f"Bearer {_token()}"},
    )
    try:
        # Redirects to signed storage, which must not get the token.
        urllib.request.build_opener(_NoRedirect).open(request, timeout=60).close()
        raise OSError("artifact download did not redirect")
    except urllib.error.HTTPError as error:
        location = error.headers.get("Location")
        if error.code != 302 or not location:
            raise
    return io.BufferedReader(RangeFile(location), 65536)


def fetch_artifact(repo: str, artifact_id: int) -> dict[str, dict]:
    """The result files of one artifact. Raises OSError or ValueError."""
    return read_result_files(open_artifact(repo, artifact_id))


@functools.cache
def amd64_digest(registry: str, repository: str, digest: str) -> str:
    """The amd64 manifest behind an index digest, "" when it is gone.

    The Gate and Promote record per-architecture digests; the installer run
    records the index that `:testing` named.
    """
    with urllib.request.urlopen(
        f"https://{registry}/token?scope=repository:{repository}:pull", timeout=30
    ) as response:
        token = json.load(response)["token"]
    request = urllib.request.Request(
        f"https://{registry}/v2/{repository}/manifests/{digest}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.oci.image.index.v1+json, "
                      "application/vnd.docker.distribution.manifest.list.v2+json, "
                      "application/vnd.oci.image.manifest.v1+json, "
                      "application/vnd.docker.distribution.manifest.v2+json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            manifest = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return ""
        raise
    if "manifests" not in manifest:
        return digest
    for entry in manifest["manifests"]:
        platform = entry.get("platform") or {}
        # A variant (amd64/v2) is another build, which Promote records apart.
        if (platform.get("os"), platform.get("architecture"),
                platform.get("variant")) == ("linux", "amd64", None):
            return entry["digest"]
    return ""


def retried(call, *args, attempts: int = 3):
    """call(*args), or None with a warning once every attempt failed."""
    for attempt in range(1, attempts + 1):
        try:
            return call(*args)
        except (OSError, ValueError, http.client.HTTPException, zipfile.BadZipFile) as error:
            if attempt == attempts:
                # The type and status only: the message can hold a signed URL.
                reason = getattr(error, "code", type(error).__name__)
                print(f"warning: {call.__name__}{args}: {reason}", file=sys.stderr)
                return None
            time.sleep(2 * attempt)


def collect(repo: str, cells: dict[str, str], runs: list[dict], artifacts_of,
            image_of, fetch=fetch_artifact, resolve=amd64_digest) -> dict[str, dict]:
    """Newest result per cell over `runs`, newest run first.

    cells maps artifact name -> cell. artifacts_of(run id) lists a run's
    {"id", "name", "expired"}. image_of(cell) is its (registry, repository).
    A cell whose newest artifact cannot be read is left untested: an older
    result would hide that. When none can be read, this raises.
    """
    newest: dict[str, tuple[dict, dict]] = {}
    for run in runs:
        for artifact in artifacts_of(run["databaseId"]):
            cell = cells.get(artifact["name"])
            if cell and not artifact["expired"]:
                newest.setdefault(cell, (run, artifact))

    def one(cell: str) -> dict | None:
        run, artifact = newest[cell]
        files = retried(fetch, repo, artifact["id"])
        if files is None:
            return None
        result = score(files)
        published = result.pop("published")
        digest = retried(resolve, *image_of(cell), published) if published else ""
        result["date"] = run["createdAt"][:10]
        result["run_id"] = str(run["databaseId"])
        result["tested"] = {"amd64": digest} if digest else None
        return result

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        found = dict(zip(newest, pool.map(one, newest)))
    if found and not any(found.values()):
        raise RuntimeError(f"no {WORKFLOW} artifact could be read")
    return {cell: result for cell, result in found.items() if result}
