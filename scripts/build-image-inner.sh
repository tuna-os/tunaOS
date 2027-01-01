#!/usr/bin/env bash
# build-image-inner.sh — The container image build engine.
#
# Replaces the Justfile _build recipe. Driven by environment variables
# (not positional args) for readability and testability.
#
# Required env vars:
#   IMAGE_TAG          — full tag (e.g. "yellowfin:gnome")
#   VARIANT            — variant name (e.g. "yellowfin")
#   CONTAINERFILE      — which Containerfile to use
#   BASE_IMAGE         — the FROM image for the build
#   PLATFORM           — target platform(s) (e.g. "linux/amd64")
#   DESKTOP_FLAVOR     — the --target stage name (hummingbird tuna/cosmic: <flavor>-hummingbird)
#   ENABLE_HWE         — 0 or 1
#   ENABLE_NVIDIA      — 0 or 1
#   ENABLE_SSHD        — 0 or 1
#
# Optional env vars:
#   OVERLAY_TYPE       — overlay script for Containerfile.overlay (hwe, nvidia, hardware, ...)
#   HARDWARE_PROFILE   — [hardware.<id>] profile id when OVERLAY_TYPE=hardware
#   USE_CACHE          — 1 to enable local dnf cache mounts
#   IS_CI              — 1 if running in CI
#   SKIP_RECHUNK       — 1 to skip chunkah passes (PR builds)
#   IMAGE_REGISTRY     — publish registry host; overrides [build.publish]
#   REPO_ORGANIZATION  — publish namespace; overrides [build.publish]
#   CHUNKAH_IMAGE      — override chunkah image ref
#   CHUNKAH_BUILD_FROM_SOURCE — 1 to build chunkah from upstream source when the
#                        pinned image cannot be pulled (local builds only)
#   BUILDAH_CACHE_FLAGS — extra flags for buildah layer cache
#   TUNAOS_ENFORCE_SIGPOLICY — 1 to ship the release-key signature policy
#                        (#4695); default 0
#   SIMULATE_NEGATIVO17_OUTAGE — 1 to make negativo17.org refuse connections in
#                        the build (tunaOS#6060 proof); default 0
#   TUNAOS_REPO_SHIM_LOCAL — PREFIX=DIR local override for the package shim
#   CI_DNF_CACHEDIR    — bihar per-slot DNF package cache dir (yellowfin pilot)

set -euxo pipefail

# ── Defaults ──────────────────────────────────────────────────────────────────
IS_CI="${IS_CI:-0}"
USE_CACHE="${USE_CACHE:-0}"
SKIP_RECHUNK="${SKIP_RECHUNK:-0}"
ENABLE_SSHD="${ENABLE_SSHD:-0}"
YQ="${YQ:-yq}"

# ── Source shared helpers ─────────────────────────────────────────────────────
source scripts/_registry.sh
# shellcheck source=lib/build-config.sh
source scripts/lib/build-config.sh
BUILD_CONFIG="$(tunaos_build_config)"
# shellcheck source=lib/publish-destination.sh
source scripts/lib/publish-destination.sh
# shellcheck source=lib/repo-shim.sh
source scripts/lib/repo-shim.sh
read -r IMAGE_REGISTRY REPO_ORGANIZATION < <(tunaos_publish_destination "$BUILD_CONFIG")
# The project name for the final image's title label (tunaos.toml [project] name).
# shellcheck source=../build_scripts/lib/identity.env
source build_scripts/lib/identity.env

# ── Resolve pinned build inputs ───────────────────────────────────────────────
# scripts/resolve-image.sh is the one resolver for these refs (ADR 0007); the
# build engine asks it rather than keeping its own copy, so the tests that
# exercise the resolver exercise what the build passes to buildah.
# utah-packages carries Hummingbird's GNOME dnf repository (read by the gnome,
# cosmic-hummingbird and tuna-hummingbird stages) and gnome50-el10-packages
# carries EL10's (tuna-os/tunaos-packages); both are resolved for every build so
# Containerfile.el10 has one contract, and only the stages that bind-mount them
# read them.
resolve_image_ref() {
	./scripts/resolve-image.sh "${VARIANT}" "$1"
}
common_image_ref="$(resolve_image_ref common)"
brew_image_ref="$(resolve_image_ref brew)"
utah_packages_ref="$(resolve_image_ref utah-packages)"
gnome50_el10_packages_ref="$(resolve_image_ref gnome50-el10-packages)"
# Both pins are passed; Containerfile.el10 picks one by TARGETARCH, set below.
gnome50_el10_packages_aarch64_ref="$(resolve_image_ref gnome50-el10-packages-aarch64)"
# Containerfile.el10 picks its GNOME repository by TARGETARCH (tunaOS#5973).
# Pass it: buildah 1.46.1 fills the automatic value with the HOST's architecture
# in a FROM line. One value serves one architecture, so a PLATFORM list that
# mixes amd64 and arm64 stops here.
target_arch_args=()
if [[ "${CONTAINERFILE:-}" == "Containerfile.el10" ]]; then
	# linux/amd64/v2 is amd64: the architecture is the second field.
	target_arch="$(tr ',' '\n' <<<"${PLATFORM}" | cut -d/ -f2 | sort -u)"
	case "${target_arch}" in
	amd64 | arm64) target_arch_args=("--build-arg" "TARGETARCH=${target_arch}") ;;
	*)
		echo "ERROR: Containerfile.el10 builds one architecture at a time, amd64 or arm64; PLATFORM is '${PLATFORM}'. Run one build per architecture (tunaOS#5973)." >&2
		exit 1
		;;
	esac
fi
# One signed nvidia-driver-selinux copy, read only by the nvidia overlay when
# negativo17.org does not answer (tunaOS#6060). It follows the akmods stream
# chosen further down: Fedora 44 for HWE and bonito, EL10 otherwise. The fc44
# copy is used on a Fedora 44 base only (bonito). An EL10 HWE overlay and
# bonito-rawhide are handed it too, and 20-nvidia.sh stops there, as it did
# before the copy existed.
if [[ "${ENABLE_HWE}" == "1" ]] || [[ "${VARIANT}" == bonito* ]]; then
	nvidia_driver_selinux_ref="$(resolve_image_ref nvidia-driver-selinux-fc44)"
else
	nvidia_driver_selinux_ref="$(resolve_image_ref nvidia-driver-selinux-el10)"
fi
# Wolfi's boot stack (linux, bootc, ostree, dracut) and later its desktops come
# from tuna-os/tunaos-packages wolfi/ (tunaOS#5346), an apk repository shipped
# as an OCI image. Only Containerfile.wolfi reads it, so it is resolved only for
# that build, and an unpinned image stops the build here instead of at FROM.
wolfi_packages_args=()
if [[ "${CONTAINERFILE:-}" == "Containerfile.wolfi" ]]; then
	wolfi_packages_ref="$(resolve_image_ref wolfi-packages)" || {
		echo "ERROR: wolfi-packages has no digest in image-versions.yaml. Publish tunaos-packages wolfi-publish.yml (owner's OK) and pin it (tunaOS#5346)." >&2
		exit 1
	}
	wolfi_packages_args=("--build-arg" "WOLFI_PACKAGES_IMAGE_REF=${wolfi_packages_ref}")
fi

resolve_published_image_ref() {
	IMAGE_REGISTRY="${IMAGE_REGISTRY}" REPO_ORGANIZATION="${REPO_ORGANIZATION}" \
		./scripts/published-image-ref.sh "${VARIANT}" \
		"${TUNAOS_IMAGE_FLAVOR:?original image flavor is required}" ghcr
}
PUBLISHED_IMAGE_REF="$(resolve_published_image_ref)"

# A hardware overlay (OVERLAY_TYPE=hardware, e.g. bonito:gnome-x13s) is its
# parent plus one [hardware.<id>] profile. Build it FROM exactly one parent
# index, so every platform leg and the label below name the same bytes even if
# the parent tag moves mid-run, and record that index on the image. A local
# parent (localhost/...) has no registry digest and is not pinned.
HARDWARE_PARENT_LABELS=()
if [[ "${OVERLAY_TYPE:-}" == "hardware" && "${BASE_IMAGE}" != localhost/* ]]; then
	hardware_parent="$(./scripts/pin-image-digest.sh "${BASE_IMAGE}")"
	BASE_IMAGE="${hardware_parent% *}"
	hardware_parent_digest="${hardware_parent##* }"
	HARDWARE_PARENT_LABELS=(
		"--label" "org.tunaos.hardware-overlay.base-image=${BASE_IMAGE%@*}"
		"--label" "org.tunaos.hardware-overlay.base-digest=${hardware_parent_digest}"
	)
	echo "==> hardware overlay ${HARDWARE_PROFILE:-?} FROM ${BASE_IMAGE}"
fi

BUILD_ARGS=("${HARDWARE_PARENT_LABELS[@]}")
BUILD_ARGS+=("--build-arg" "IMAGE_NAME=${PUBLIC_IMAGE_NAME:-$VARIANT}")
BUILD_ARGS+=("--build-arg" "TUNAOS_PUBLISHED_IMAGE_REF=${PUBLISHED_IMAGE_REF}")
BUILD_ARGS+=("--build-arg" "IMAGE_VENDOR=${REPO_ORGANIZATION}")
BUILD_ARGS+=("--build-arg" "IMAGE_REGISTRY=${IMAGE_REGISTRY}")
BUILD_ARGS+=("--build-arg" "BASE_IMAGE=${BASE_IMAGE}")
BUILD_ARGS+=("--build-arg" "COMMON_IMAGE_REF=${common_image_ref}")
BUILD_ARGS+=("--build-arg" "BREW_IMAGE_REF=${brew_image_ref}")
BUILD_ARGS+=("--build-arg" "UTAH_PACKAGES_IMAGE_REF=${utah_packages_ref}")
BUILD_ARGS+=("--build-arg" "GNOME50_EL10_PACKAGES_IMAGE_REF=${gnome50_el10_packages_ref}")
BUILD_ARGS+=("--build-arg" "GNOME50_EL10_PACKAGES_AARCH64_IMAGE_REF=${gnome50_el10_packages_aarch64_ref}")
BUILD_ARGS+=("--build-arg" "NVIDIA_DRIVER_SELINUX_IMAGE_REF=${nvidia_driver_selinux_ref}")
BUILD_ARGS+=("${target_arch_args[@]}")
BUILD_ARGS+=("${wolfi_packages_args[@]}")
BUILD_ARGS+=("--build-arg" "ENABLE_HWE=${ENABLE_HWE}")
BUILD_ARGS+=("--build-arg" "ENABLE_ASAHI=${ENABLE_ASAHI:-0}")
BUILD_ARGS+=("--build-arg" "ENABLE_NVIDIA=${ENABLE_NVIDIA}")
BUILD_ARGS+=("--build-arg" "DESKTOP_FLAVOR=${DESKTOP_FLAVOR}")
BUILD_ARGS+=("--build-arg" "TUNAOS_IMAGE_FLAVOR=${TUNAOS_IMAGE_FLAVOR:?original image flavor is required}")
BUILD_ARGS+=("--build-arg" "ENABLE_SSHD=${ENABLE_SSHD}")
BUILD_ARGS+=("--build-arg" "IMAGE_NAME_VARIANT=${VARIANT}")
# apt bases have their own pin: the Arch libselinux ceiling on `bootc` does not
# apply to them (tuna-os/tunaos#4843).
case "${CONTAINERFILE}" in
Containerfile.debian | Containerfile.ubuntu) BOOTC_PIN=bootc_apt ;;
*) BOOTC_PIN=bootc ;;
esac
BOOTC_VERSION=$($YQ -r ".downloads.${BOOTC_PIN}" image-versions.yaml)
BOOTUPD_VERSION=$($YQ -r '.downloads.bootupd' image-versions.yaml)
BUILD_ARGS+=("--build-arg" "BOOTC_VERSION=${BOOTC_VERSION}")
BUILD_ARGS+=("--build-arg" "BOOTUPD_VERSION=${BOOTUPD_VERSION}")

# The on-device release-key policy (#4695), for a VM test. Off by default; no CI
# publish workflow sets it. build_scripts/bootc/sigpolicy.sh reads it.
if [[ -n "${TUNAOS_ENFORCE_SIGPOLICY:-}" ]]; then
	BUILD_ARGS+=("--build-arg" "TUNAOS_ENFORCE_SIGPOLICY=${TUNAOS_ENFORCE_SIGPOLICY}")
fi

# Overlay type for Containerfile.overlay
if [[ -n "${OVERLAY_TYPE:-}" ]]; then
	BUILD_ARGS+=("--build-arg" "OVERLAY_TYPE=${OVERLAY_TYPE}")
fi
# ADR 0020 trial switch. No published build sets it, so Containerfile.overlay
# keeps its asahi default.
if [[ "${OVERLAY_TYPE:-}" == "asahi" && -n "${ASAHI_STACK:-}" ]]; then
	BUILD_ARGS+=("--build-arg" "ASAHI_STACK=${ASAHI_STACK}")
fi
if [[ -n "${HARDWARE_PROFILE:-}" ]]; then
	BUILD_ARGS+=("--build-arg" "HARDWARE_PROFILE=${HARDWARE_PROFILE}")
fi

# The akmods image (kernel and NVIDIA modules), by the digest in
# registry-map.yaml. Only Containerfile.overlay reads it.
if [[ "${CONTAINERFILE}" == "Containerfile.overlay" ]]; then
	if [[ "${ENABLE_HWE}" == "1" ]] || [[ "${VARIANT}" == bonito* ]]; then
		# Keep this default equal to the Justfile's (Justfile:4). Nothing in
		# .github/workflows sets COREOS_STABLE_VERSION, and every real build goes
		# through `just`, which exports it — so this fallback only fires when the
		# script is invoked directly, which is exactly why it sat two Fedora
		# releases behind (41) without anyone noticing. tests/bats/
		# test_fedora_base_currency.bats now compares the two (tunaOS#1171).
		COREOS_STABLE="${COREOS_STABLE_VERSION:-44}"
		akmods_nvidia_ref="$(resolve_image_ref "akmods-nvidia-open-coreos-stable-${COREOS_STABLE}")"
	else
		akmods_nvidia_ref="$(resolve_image_ref akmods-nvidia-open-centos-10)"
	fi
	BUILD_ARGS+=("--build-arg" "AKMODS_NVIDIA_IMAGE_REF=${akmods_nvidia_ref}")
fi

# RHSM secret (RHEL only). The block expands the credentials, so xtrace stays
# off until it ends (#4699); otherwise the values reach the build log.
RHSM_SECRET_FILE=""
{ set +x; } 2>/dev/null
if [[ -n "${RHSM_USER:-}${RHSM_PASSWORD:-}${RHSM_ORG:-}${RHSM_ACTIVATION_KEY:-}" ]]; then
	RHSM_SECRET_FILE=$(mktemp)
	# shellcheck disable=SC2064 # intentional: capture path at definition time
	trap "rm -f '${RHSM_SECRET_FILE}'" EXIT
	chmod 0600 "${RHSM_SECRET_FILE}"
	{
		printf 'export RHSM_USER=%q\n' "${RHSM_USER:-}"
		printf 'export RHSM_PASSWORD=%q\n' "${RHSM_PASSWORD:-}"
		printf 'export RHSM_ORG=%q\n' "${RHSM_ORG:-}"
		printf 'export RHSM_ACTIVATION_KEY=%q\n' "${RHSM_ACTIVATION_KEY:-}"
	} >"${RHSM_SECRET_FILE}"
	BUILD_ARGS+=("--secret" "id=rhsm,src=${RHSM_SECRET_FILE}")
fi
set -x

# Existing resolved target facts select the first native receipt slice. Use a
# private context so simultaneous targets cannot alter each other's COPY input.
BUILD_CONTEXT="."
BUILD_CONTAINERFILE="${CONTAINERFILE}"
if [[ "${CONTAINERFILE}" == "Containerfile.debian" && "${TUNAOS_IMAGE_FLAVOR}" == "gnome" ]]; then
	DESKTOP_CONTEXT_TMP=$(mktemp -d)
	trap 'rm -rf "${DESKTOP_CONTEXT_TMP}"; if [[ -n "${RHSM_SECRET_FILE:-}" ]]; then rm -f "$RHSM_SECRET_FILE"; fi' EXIT
	BUILD_CONTEXT=$(python3 scripts/config.py prepare-debian-context --output "$DESKTOP_CONTEXT_TMP/context" \
		--variant "${VARIANT}" --desktop "${TUNAOS_IMAGE_FLAVOR}" --platform "${PLATFORM}")
	BUILD_CONTAINERFILE="${BUILD_CONTEXT}/${CONTAINERFILE}"
fi

# Build scripts hash for cache invalidation. Include generated adapters too:
# Regenerating an adapter changes no *.sh file; without its bytes a cached
# layer could retain the previous identity or skip new image-wide packages.
build_scripts_hash=$(cd "${BUILD_CONTEXT}" && find build_scripts -type f \( -name '*.sh' -o -path build_scripts/lib/identity.env -o -path build_scripts/lib/image-packages.tsv -o -path build_scripts/lib/published-repositories.tsv -o -path build_scripts/ci-dnf-bin/dnf \) -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
if [[ -f "${BUILD_CONTEXT}/desktop-context-receipt.json" ]]; then
	build_scripts_hash="${build_scripts_hash}-$($YQ -r '.sha256' "${BUILD_CONTEXT}/desktop-context-receipt.json")"
fi
BUILD_ARGS+=("--build-arg" "BUILD_SCRIPTS_HASH=${build_scripts_hash}")
# The layers that upgrade the base's packages expire each ISO week (#6085).
BUILD_ARGS+=("--build-arg" "PACKAGE_REFRESH_WEEK=$(date -u +%G-%V)")

# Git SHA
if [[ -z "$(git status -s)" ]]; then
	BUILD_ARGS+=("--build-arg" "SHA_HEAD_SHORT=$(git rev-parse --short HEAD)")
else
	BUILD_ARGS+=("--build-arg" "SHA_HEAD_SHORT=dirty")
fi

# org.opencontainers.image.revision is the full commit the image was built
# from. scripts/promote-stable.py reads it to find the commits an image
# contains and their Soak-After trailers (RFC 018). CI passes SOURCE_REVISION
# (the PR head on pull requests, where HEAD is a merge commit); a local build
# uses HEAD. A dirty tree is not that commit, so it gets no label.
SOURCE_REVISION="${SOURCE_REVISION:-}"
if [[ -z "${SOURCE_REVISION}" ]] && [[ -z "$(git status -s)" ]]; then
	SOURCE_REVISION="$(git rev-parse HEAD)"
fi
if [[ -n "${SOURCE_REVISION}" ]]; then
	BUILD_ARGS+=("--label" "org.opencontainers.image.revision=${SOURCE_REVISION}")
fi

# The tunaOS package repositories (repo.tunaos.org paths) come from GHCR through
# a shim on this host, at the fixed name build_scripts/lib/tunaos-repo.sh
# writes into repo files (docs/adr/0019-packages-from-ghcr.md).
# Each build registers its PID before it looks for a running shim. The shim
# stops once no registered build is alive, so a second build on the same host
# can share it without losing it when the first build ends.
TUNAOS_REPO_SHIM_PORT=8735
TUNAOS_REPO_SHIM_LOG="${TMPDIR:-/tmp}/ghcr-repo-shim.$$.log"
# One users dir per host, shared with the ISO builders (scripts/lib/repo-shim.sh).
TUNAOS_REPO_SHIM_USERS="${TUNAOS_REPO_SHIM_USERS:-/tmp/ghcr-repo-shim.users}"
# Keep the earlier RHSM secret and desktop context cleanups: this trap replaces them.
trap 'tunaos_unregister_repo_shim_user; if [[ -n "${DESKTOP_CONTEXT_TMP:-}" ]]; then rm -rf "${DESKTOP_CONTEXT_TMP}"; fi; if [[ -n "${RHSM_SECRET_FILE:-}" ]]; then rm -f "$RHSM_SECRET_FILE"; fi' EXIT
tunaos_register_repo_shim_user "${TUNAOS_REPO_SHIM_USERS}" || exit 1
# TUNAOS_REPO_SHIM_LOCAL=PREFIX=DIR serves one route prefix from a directory
# (ghcr-repo-shim.py --local), to qualify a candidate repository. A shim that
# already runs does not have the override, so it is never reused then.
TUNAOS_REPO_SHIM_ARGS=()
if [[ -n "${TUNAOS_REPO_SHIM_LOCAL:-}" ]]; then
	if curl -fsS --max-time 2 "http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/healthz" >/dev/null 2>&1; then
		echo "ERROR: a package shim already runs; TUNAOS_REPO_SHIM_LOCAL needs its own" >&2
		exit 1
	fi
	TUNAOS_REPO_SHIM_ARGS=(--local "${TUNAOS_REPO_SHIM_LOCAL}")
fi
if ! curl -fsS --max-time 2 "http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/healthz" >/dev/null 2>&1; then
	python3 scripts/ghcr-repo-shim.py --bind 0.0.0.0 --port "${TUNAOS_REPO_SHIM_PORT}" \
		--pin-key experiences/tuna/tideforge-public.gpg --users-dir "${TUNAOS_REPO_SHIM_USERS}" \
		"${TUNAOS_REPO_SHIM_ARGS[@]}" \
		>"${TUNAOS_REPO_SHIM_LOG}" 2>&1 &
	for _ in $(seq 1 20); do
		curl -fsS --max-time 2 "http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/healthz" >/dev/null 2>&1 && break
		sleep 0.5
	done
	curl -fsS --max-time 2 "http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/healthz" >/dev/null || {
		cat "${TUNAOS_REPO_SHIM_LOG}" >&2
		echo "ERROR: the GHCR package shim did not start" >&2
		exit 1
	}
fi
# Rootful builders (CI runs under sudo) reach the host on its own address;
# rootless podman reaches it through host-gateway. TUNAOS_REPO_SHIM_HOST
# overrides both.
if [[ -z "${TUNAOS_REPO_SHIM_HOST:-}" ]]; then
	if [[ "$(id -u)" == 0 ]]; then
		TUNAOS_REPO_SHIM_HOST=$(ip -4 route get 1.1.1.1 | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}')
	else
		TUNAOS_REPO_SHIM_HOST=host-gateway
	fi
fi
BUILD_ARGS+=("--add-host" "tunaos-repo.internal:${TUNAOS_REPO_SHIM_HOST:?no address for the GHCR package shim}")

# A qualification of the signed hummingbird index also checks its repomd.xml.asc
# (tunaos_repo_metadata_gpgcheck). The address is unused; only the name matters.
if [[ "${TUNAOS_REPO_SHIM_LOCAL:-}" == "hummingbird/20251124-x86_64/="* ]]; then
	BUILD_ARGS+=("--add-host" "tunaos-repo-signed.internal:127.0.0.1")
fi

# Opt-in proof of tunaOS#6060: negativo17.org resolves to the container's own
# loopback, so curl gets "connection refused" in every RUN step, the way it did
# during the outage. --no-cache keeps a cached layer from skipping those steps.
# Off by default; unset leaves the build command unchanged.
if [[ "${SIMULATE_NEGATIVO17_OUTAGE:-0}" == "1" ]]; then
	BUILD_ARGS+=("--add-host" "negativo17.org:127.0.0.1" "--no-cache")
fi

# Local cache mounts
if [[ "${USE_CACHE}" == "1" ]]; then
	readarray -t CACHE_MOUNTS < <(./scripts/setup-build-cache.sh "${VARIANT}")
	BUILD_ARGS+=("${CACHE_MOUNTS[@]}")
fi

# Self-hosted bihar per-slot DNF package cache (pilot on yellowfin, #5878).
# Mounted outside /var (which bootc/99-cleanup.sh wipes) at a fixed container
# path so every runner slot shares Containerfile layer keys while keeping its
# own host cache directory. Unset leaves hosted builds byte-for-byte unchanged.
CI_DNF_CACHE_MOUNT_TARGET="/run/ci-dnf-cache"
CI_DNF_CACHE_ARGS=()
if [[ "${VARIANT}" == "yellowfin" && -n "${CI_DNF_CACHEDIR:-}" ]]; then
	if [[ "${CI_DNF_CACHEDIR}" != /* ]]; then
		echo "ERROR: CI_DNF_CACHEDIR must be an absolute path (got '${CI_DNF_CACHEDIR}')" >&2
		exit 1
	fi
	resolved_ci_dnf_cachedir="$(readlink -m -- "${CI_DNF_CACHEDIR}")"
	if [[ "${resolved_ci_dnf_cachedir}" == "/" || "${resolved_ci_dnf_cachedir}" == "/var" || "${resolved_ci_dnf_cachedir}" == /var/* ]]; then
		echo "ERROR: CI_DNF_CACHEDIR must not point to / or /var (got '${CI_DNF_CACHEDIR}')" >&2
		exit 1
	fi
	if [[ ! -d "${CI_DNF_CACHEDIR}" ]]; then
		mkdir -p "${CI_DNF_CACHEDIR}"
	fi
	CI_DNF_CACHE_ARGS=("--volume" "${CI_DNF_CACHEDIR}:${CI_DNF_CACHE_MOUNT_TARGET}")
fi

# ── Pass 1: Build image ──────────────────────────────────────────────────────
PRE_CHUNK_TAG="${IMAGE_TAG}-pre-chunk"

BUILDER="podman"
PULL_FLAG="--pull=newer"
if [[ "${IS_CI}" == "1" ]] && command -v buildah &>/dev/null; then
	BUILDER="buildah"
	PULL_FLAG="--pull-always"
	# A local parent has no registry: --pull-always would ask "localhost" for it.
	if [[ "${BASE_IMAGE}" == localhost/* ]]; then PULL_FLAG="--pull=missing"; fi
fi

# Hummingbird's COSMIC and Tuna stages also mount utah-packages; the other
# cosmic and tuna builds keep the plain stages and never pull that image
# (Containerfile.el10).
BUILD_TARGET="${DESKTOP_FLAVOR}"
if [[ "${VARIANT}" == "hummingbird" && ("${DESKTOP_FLAVOR}" == "tuna" || "${DESKTOP_FLAVOR}" == "cosmic") ]]; then
	BUILD_TARGET="${DESKTOP_FLAVOR}-hummingbird"
fi

echo "==> Building ${BUILD_TARGET} stage..."

# --no-hostname: without it the builder bind-mounts its own /etc/hostname over
# the image's in every RUN step, so 90-image-info.sh could neither see nor
# remove the base's copy (ubuntu:resolute ships "localhost.localdomain"), and
# grouper booted with that name. verify-image-hostname.sh checks the result.
# Tee the build log so the retry loop below can tell a cache-push failure
# (best-effort, see there) from a real build failure. pipefail is set, so
# the pipeline still returns the builder's exit code.
# No EXIT trap for cleanup: earlier conditional traps (RHSM secret, desktop
# context, repo shim PID) own it, and a second trap would silently replace
# theirs. The log is removed after the retry loop; a killed build leaves one
# temp file.
BUILD_LOG="$(mktemp)"
build_primary_image() {
	${BUILDER} build \
		--security-opt label=disable \
		--no-hostname \
		--dns=8.8.8.8 \
		--platform "${PLATFORM}" \
		--target="${BUILD_TARGET}" \
		"${BUILD_ARGS[@]}" \
		"${CI_DNF_CACHE_ARGS[@]}" \
		--tag "${PRE_CHUNK_TAG}" \
		${PULL_FLAG} \
		--file "${BUILD_CONTAINERFILE}" \
		${BUILDAH_CACHE_FLAGS:-} \
		"${BUILD_CONTEXT}" 2>&1 | tee "${BUILD_LOG}"
}

# Retry the whole build on failure. Two distinct transients, both of which
# reliably succeed on a fresh invocation of the same inputs:
#
#   * Some amd64/v2 runners intermittently fail before a Buildah build
#     starts with `open out/index.json: no such file or directory`.
#   * Pulling the base image dies mid-blob against the registry CDN:
#
#       Error: creating build container: copying system image from manifest
#       list: writing blob ...: happened during read: unexpected EOF (while
#       reconnecting: Get "https://cdn01.quay.io/...": EOF)
#
#     LUKS albacore:niri, run 31135329021 — 6 seconds in, on almalinux-bootc.
#
# The retry used to be gated on `BUILDER == buildah`, which is where the
# second one got through: the ISO path builds with podman, so it took the
# `!= buildah` branch and exited after ONE attempt. That is what the log said
# ("image build failed after 1 attempt(s)"), and it reads like an exhausted
# retry rather than an absent one. Nothing about a half-transferred blob is
# specific to a builder, so the gate is gone; the loop is the same otherwise.
build_attempt=1
until build_primary_image; do
	# The layer cache is an optimization, never a gate: a failed --cache-to
	# push must not fail a build whose layers built fine. First bihar
	# self-hosted dispatch (run 50360650503, yellowfin kde) died exactly
	# here -- `failed pushing cache to ghcr.io/tuna-os/tunaos-buildcache:
	# ... invalid status code from registry 403` on all 3 attempts.
	# Drop --cache-to (keep --cache-from: reads are public) and retry at
	# once, without consuming a transient-retry attempt. Stripping the flag
	# makes this fire at most once.
	if [[ "${BUILDAH_CACHE_FLAGS:-}" == *"--cache-to"* ]] &&
		grep -q 'failed pushing cache' "${BUILD_LOG:-/dev/null}" 2>/dev/null; then
		BUILDAH_CACHE_FLAGS="$(sed -E 's/--cache-to[= ][^ ]+//g' <<<"${BUILDAH_CACHE_FLAGS}")"
		echo "::warning::layer-cache push failed; retrying without --cache-to (cache is best-effort). Flags now: ${BUILDAH_CACHE_FLAGS}" >&2
		continue
	fi
	if [[ "${build_attempt}" -ge 3 ]]; then
		echo "ERROR: image build failed after ${build_attempt} attempt(s)" >&2
		exit 1
	fi
	# tuna-os/tunaOS#638: the amd64/v2 failure (`open out/index.json: no such
	# file or directory`) is a buildah containers-storage OCI-layout race; a
	# partially-written container from the failed attempt can fail the same
	# way again. Drop buildah's working containers before retrying.
	if [[ "${BUILDER}" == "buildah" ]]; then
		buildah rm -a >/dev/null 2>&1 || true
	fi
	echo "${BUILDER} build attempt ${build_attempt} failed; retrying in $((build_attempt * 10))s..." >&2
	sleep "$((build_attempt * 10))"
	build_attempt=$((build_attempt + 1))
done
rm -f "${BUILD_LOG}"

# ── Skip rechunk for PR builds ───────────────────────────────────────────────
# The image must not name a host; see verify-image-hostname.sh.
./scripts/verify-image-hostname.sh "${PRE_CHUNK_TAG}"

if [[ "${SKIP_RECHUNK}" == "1" ]]; then
	echo "==> SKIP_RECHUNK=1 — tagging pre-chunk image as final"
	${BUILDER} tag "${PRE_CHUNK_TAG}" "${IMAGE_TAG}"
	exit 0
fi

# ── Pass 2: Rechunk ──────────────────────────────────────────────────────────
echo "==> Running chunkah on ${PRE_CHUNK_TAG}..."

# Resolve through registry-map.yaml rather than hardcoding a ref, so chunkah
# comes in digest-pinned like every other build input. registry-map.yaml has
# carried a coreos-chunkah digest (with a "prevent supply-chain attacks via tag
# mutation" comment) the whole time; registry_ref just could not read it —
# see the digest-override note in scripts/_registry.sh (tunaOS#1568). An
# unpinned :latest meant an upstream chunkah regression landed in our builds
# the hour it was published, unreviewed, which is one of the two candidate
# causes for the corrupt archive this block now also detects.
if [[ -z "${CHUNKAH_IMAGE:-}" ]]; then
	CHUNKAH_IMAGE="$(registry_ref coreos-chunkah)"
fi
echo "==> chunkah image: ${CHUNKAH_IMAGE}"
# A failed pull of the pinned image stops the build. scripts/build-chunkah.sh
# clones coreos/chunkah at its default branch (no commit pin), and chunkah
# rewrites every layer of the image that is then signed and published, so a
# silent switch to it would put unreviewed upstream code into a release.
# CHUNKAH_BUILD_FROM_SOURCE=1 opts in for local builds. The pull error is
# printed: it is the only evidence of why the pin failed.
if ! podman image inspect "${CHUNKAH_IMAGE}" &>/dev/null; then
	if ! podman pull "${CHUNKAH_IMAGE}"; then
		if [[ "${CHUNKAH_BUILD_FROM_SOURCE:-0}" != "1" ]]; then
			echo "ERROR: cannot pull the pinned chunkah image ${CHUNKAH_IMAGE}." >&2
			echo "       Not building chunkah from unpinned upstream source instead." >&2
			echo "       Fix the pin in registry-map.yaml, or set CHUNKAH_BUILD_FROM_SOURCE=1" >&2
			echo "       to build it from coreos/chunkah for a local build." >&2
			exit 1
		fi
		echo "==> CHUNKAH_BUILD_FROM_SOURCE=1: building chunkah from unpinned upstream source"
		./scripts/build-chunkah.sh
		CHUNKAH_IMAGE="localhost/chunkah:latest"
	fi
fi

# If the target image has no rpmdb (e.g. Debian, Arch), chunkah would fail with
# "error: cannot open Packages database". We enable chunkah on non-RPM images
# by copying the rootfs into container-local workspace, creating a temporary
# /var/lib/rpm directory so chunkah's rpmdb component loader succeeds, and
# passing `--prune /var/lib/rpm` so the dummy directory is never packed into the OCI archive.
# `--prune /sysroot/` — note the TRAILING SLASH. chunkah's scanner documents
# it as load-bearing:
#
#   "Paths must be absolute. A trailing `/` means prune children only,
#    keeping the directory itself."               (chunkah src/scan.rs)
#
# so `--prune /sysroot` (no slash) would drop the /sysroot directory itself,
# which a bootc image needs as the real sysroot's mountpoint. Upstream's own
# warning — the one bonito's log printed — spells it with the slash:
# "Use --prune /sysroot/ to exclude it". Chunking an ostree object store
# "produces poor results" per that warning, and packs bytes no deployment
# reads. `prune` is a Vec, so it can be passed more than once.
#
# It goes on BOTH branches. The rpmdb branch — the one every RPM variant takes,
# bonito included — passed no --prune at all, so the sysroot has been packed
# into every rechunked RPM image.
chunkah_attempt() {
	local out_dir="$1"
	# --log-driver=k8s-file: the RunsOn runner images ship a conmon built
	# without journald ("[conmon:e]: Include journald in compilation path"),
	# which kills any podman run using the default journald log driver — the
	# same failure tacklebox#235 fixed for its own podman runs. Run
	# 32389521239 hit it here: both chunkah attempts died in conmon before
	# chunkah ever ran, and the retry loop read that as an unreadable
	# oci-archive.
	local -a chunkah_env=()
	if ((${#CI_DNF_CACHE_ARGS[@]} > 0)); then
		chunkah_env=(-e "CHUNKAH_EXTRA_PRUNE=--prune ${CI_DNF_CACHE_MOUNT_TARGET}")
	fi
	podman run --rm \
		--log-driver=k8s-file \
		--security-opt label=disable \
		--network host \
		--entrypoint="" \
		"${chunkah_env[@]}" \
		-v "${out_dir}:/run/out:Z" \
		--mount "type=image,source=${PRE_CHUNK_TAG},target=/chunkah" \
		-v "${CHUNK_EMPTY_DEV}:/chunkah/dev:Z" \
		"${CHUNKAH_IMAGE}" \
		sh -c '
			HAS_RPMDB=0
			if [ -n "$(ls -A /chunkah/usr/lib/sysimage/rpm 2>/dev/null)" ] || [ -n "$(ls -A /chunkah/var/lib/rpm 2>/dev/null)" ]; then
				HAS_RPMDB=1
			fi
			if [ "$HAS_RPMDB" = "1" ]; then
				chunkah build --rootfs /chunkah --prune /sysroot/ ${CHUNKAH_EXTRA_PRUNE:-} --skip-special-files -o /run/out/out.ociarchive
			else
				echo "==> Image has no rpmdb — preparing rootfs copy with dummy rpmdb & pruning it in chunkah build..."
				mkdir -p /tmp/rootfs
				cp -a /chunkah/. /tmp/rootfs/
				mkdir -p /tmp/rootfs/var/lib/rpm
				chunkah build --rootfs /tmp/rootfs --prune /var/lib/rpm --prune /sysroot/ ${CHUNKAH_EXTRA_PRUNE:-} --skip-special-files -o /run/out/out.ociarchive
				rm -rf /tmp/rootfs
			fi
		'
}

# chunkah reported "build complete" and still produced an archive that podman
# could not read ("archive/tar: invalid tar header" mid-blob, bonito base
# 2026-08-14). A zero exit from the builder is therefore not evidence the
# archive is loadable — check the container that podman is about to consume
# before consuming it, so a truncated write is named where it happens rather
# than surfacing as an opaque `podman load` error two steps later.
validate_ociarchive() {
	local f="$1" listing
	if [[ ! -s "$f" ]]; then
		echo "==> archive is missing or empty" >&2
		return 1
	fi
	# oci-archive is a plain (uncompressed) tar, so listing it walks every
	# header — exactly the read that failed. Capture the listing instead of
	# piping it: `tar tf ... | grep -q` lets grep exit at the first match, tar
	# takes SIGPIPE, and under this script's `set -o pipefail` the pipeline
	# then reports failure for a perfectly good archive. The listing is
	# filenames only (an oci-archive has a handful of entries), not content.
	if ! listing="$(tar tf "$f" 2>&1)"; then
		echo "==> archive does not read as a valid tar:" >&2
		printf '%s\n' "$listing" | tail -3 >&2
		return 1
	fi
	# The whole "./" is optional, not just its slash: `tar cf x -C d .` lists
	# entries as ./oci-layout while `tar cf x -C d oci-layout ...` lists them
	# bare, and both are valid OCI archives. `^\./?oci-layout$` would demand
	# the dot and reject the second form — verified against real tarballs of
	# each shape rather than reasoned about.
	if ! grep -qE '^(\./)?oci-layout$' <<<"$listing"; then
		echo "==> archive is a valid tar but has no oci-layout — not an OCI archive" >&2
		return 1
	fi
	return 0
}

# Disk pressure is the other candidate cause: the uncompressed archive is
# several GiB and is written before the prune below frees space. Report it
# rather than guess — one line that either confirms or kills that hypothesis
# the next time this fails.
echo "==> free space before rechunk:"
df -Ph "${TMPDIR:-/tmp}" . 2>/dev/null || true

CHUNK_EMPTY_DEV=$(mktemp -d)
CHUNK_OUT=""
rechunk_ok=0
for attempt in 1 2; do
	# CHUNK_OUT is empty on the first pass, so this is a no-op then and a
	# cleanup of the previous attempt's partial archive on the second —
	# attempt 2 must not end up validating attempt 1's corpse.
	#
	# Spelled as `if` rather than `[[ -n ... ]] && rm`: under `set -e` the &&
	# form is exempt here only because another statement follows it, and it
	# would start failing the build if it were ever moved to the end of a
	# function or loop body. Not worth leaving that dependency on line order.
	if [[ -n "${CHUNK_OUT}" ]]; then
		rm -rf "${CHUNK_OUT}"
	fi
	CHUNK_OUT=$(mktemp -d)
	echo "==> chunkah build (attempt ${attempt}/2)"
	if chunkah_attempt "${CHUNK_OUT}" && validate_ociarchive "${CHUNK_OUT}/out.ociarchive"; then
		rechunk_ok=1
		break
	fi
	echo "::warning::chunkah attempt ${attempt} produced no usable oci-archive" >&2
	df -Ph "${TMPDIR:-/tmp}" . 2>/dev/null || true
done
if [[ "${rechunk_ok}" -ne 1 ]]; then
	echo "ERROR: chunkah produced an unreadable oci-archive twice — not loading it." >&2
	echo "       A corrupt archive here is a truncated/interrupted write, not a" >&2
	echo "       recoverable image; loading it fails later with a far less" >&2
	echo "       obvious 'invalid tar header' (tunaOS#1568)." >&2
	rm -rf "${CHUNK_OUT}" "${CHUNK_EMPTY_DEV}"
	exit 1
fi

mv "${CHUNK_OUT}/out.ociarchive" out.ociarchive
rm -rf "${CHUNK_OUT}" "${CHUNK_EMPTY_DEV}"

# ── Pass 3: Relabel ──────────────────────────────────────────────────────────
echo "==> Applying labels from OCI archive..."

podman system prune -af 2>/dev/null || true

RECHUNKED_REF="localhost/${IMAGE_TAG}-rechunked-$$"
LOADED_ID=$(TMPDIR=${TMPDIR:-/tmp} podman load --input out.ociarchive | awk '/Loaded image/{print $NF}')
rm -f out.ociarchive
if [[ -z "${LOADED_ID}" ]]; then
	echo "ERROR: podman load produced no image ID" >&2
	exit 1
fi
podman tag "${LOADED_ID}" "${RECHUNKED_REF}"

${BUILDER} build \
	--security-opt label=disable \
	--no-hostname \
	--dns=8.8.8.8 \
	"${BUILD_ARGS[@]}" \
	--build-arg "RECHUNKED_BASE=${RECHUNKED_REF}" \
	--build-arg "TUNAOS_PROJECT_NAME=${TUNAOS_PROJECT_NAME}" \
	--tag "${IMAGE_TAG}" \
	--file "Containerfile.final" \
	.

./scripts/verify-image-hostname.sh "${IMAGE_TAG}"
# Containerfile.final resets the machine-id after every package install; this
# reads the result from the image (tunaOS#5258).
./scripts/verify-image-machine-id.sh "${IMAGE_TAG}"

${BUILDER} rmi "${RECHUNKED_REF}" 2>/dev/null || true
