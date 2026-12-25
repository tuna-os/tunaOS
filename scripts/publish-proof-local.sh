#!/usr/bin/env bash
# Prove the non-owner publish path against a throwaway registry (#3801, RFC 016).
#
# Usage: publish-proof-local.sh [port]
#
# Needs docker, podman, skopeo, cosign, htpasswd and curl. The registry listens
# on 127.0.0.1 only, with a random account that exists for this run. Nothing
# leaves the host, and no repository secret is read. It does NOT prove GitHub
# environment-secret resolution, the publish environment, anonymous pull or the
# build pipeline.
set -euo pipefail

port="${1:-5000}"
[[ "$port" =~ ^[0-9]+$ ]] || {
	echo "usage: publish-proof-local.sh [port]" >&2
	exit 2
}
registry_image="docker.io/library/registry@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373"
registry="localhost:${port}"
destination="${registry}/publish-proof"
image="${destination}/tiny"
container="tunaos-publish-proof-$$"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

die() {
	printf '::error::publish proof: %s\n' "$1" >&2
	exit 1
}

work="$(mktemp -d)"
[[ "$work" == /*/* ]] || die "mktemp returned '${work}'"
cleanup() {
	docker rm -f "$container" >/dev/null 2>&1 || true
	podman rmi -f "${image}:proof" >/dev/null 2>&1 || true
	rm -rf -- "$work"
}
trap cleanup EXIT

username="proof$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
password="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
	printf '::add-mask::%s\n' "$username" "$password"
fi

# htpasswd reads the password from stdin (-i), so it is not in any argv.
printf '%s' "$password" | htpasswd -niB "$username" >"${work}/htpasswd"
docker run -d --name "$container" -p "127.0.0.1:${port}:5000" \
	-v "${work}/htpasswd:/auth/htpasswd:ro" \
	-e REGISTRY_AUTH=htpasswd \
	-e REGISTRY_AUTH_HTPASSWD_REALM=publish-proof \
	-e REGISTRY_AUTH_HTPASSWD_PATH=/auth/htpasswd \
	"$registry_image" >/dev/null
# 401 is a ready registry, so do not use curl -f.
curl -s -o /dev/null --retry 30 --retry-delay 1 --retry-all-errors "http://${registry}/v2/" ||
	die "the registry did not start"

# The registry speaks plain HTTP. Only this run's podman and skopeo are told so;
# docker and cosign already treat localhost that way. podman reads
# CONTAINERS_REGISTRIES_CONF. skopeo does not: it reads the file under $HOME, so
# every skopeo command below runs with HOME="$skopeo_home".
skopeo_home="${work}/home"
registries_conf="${skopeo_home}/.config/containers/registries.conf"
mkdir -p "${registries_conf%/*}"
printf '[[registry]]\nlocation = "%s"\ninsecure = true\n' "$registry" >"$registries_conf"
export CONTAINERS_REGISTRIES_CONF="$registries_conf"

# One auth store per tool, so no tool can pass on another tool's login.
for tool in podman skopeo anonymous; do
	echo '{}' >"${work}/${tool}.json"
done
for tool in docker cosign; do
	mkdir "${work}/${tool}"
	echo '{}' >"${work}/${tool}/config.json"
done

# Ask the resolver. This script's destination is always localhost, so it names a
# trusted event itself: the resolver rightly refuses pull_request, which is how
# CI runs this proof. Do not copy this override to a real destination.
resolve() { # <scope> <has_password>
	TUNAOS_PUBLISH_DESTINATION="$destination" TUNAOS_PUBLISH=true \
		GITHUB_REPOSITORY_OWNER="${GITHUB_REPOSITORY_OWNER:-tuna-os}" \
		TUNAOS_PUBLISH_EVENT=workflow_dispatch TUNAOS_PUBLISH_SCOPE="$1" \
		TUNAOS_HAS_PUBLISH_USERNAME=true TUNAOS_HAS_PUBLISH_PASSWORD="$2" \
		python3 "${script_dir}/publish-credential.py"
}
selection="$(resolve "$destination" true)" || die "the resolver refused ${destination}"
grep -qx 'mode=registry-secret' <<<"$selection" || die "expected mode=registry-secret, got: ${selection}"

refused() { # <what> <expected stderr pattern> <command...>
	local what="$1" pattern="$2"
	shift 2
	if "$@" >/dev/null 2>"${work}/refusal"; then
		die "${what} was not refused"
	fi
	grep -Eqi -- "$pattern" "${work}/refusal" ||
		die "${what} failed for another reason: $(tr '\n' ' ' <"${work}/refusal")"
	echo "refused as expected: ${what}"
}

login() { # <tool> <password>
	TUNAOS_PUBLISH_MODE=registry-secret TUNAOS_PUBLISH_USERNAME="$username" \
		TUNAOS_PUBLISH_PASSWORD="$2" "${script_dir}/publish-registry-login.sh" "$1" "$destination"
}

refused "a mismatched scope" scope-mismatch resolve "${registry}/other" true
refused "a missing password at the resolver" partial-credentials resolve "$destination" false
refused "a missing password at login" "must both be set" login podman ""

REGISTRY_AUTH_FILE="${work}/podman.json" login podman "$password"
HOME="$skopeo_home" REGISTRY_AUTH_FILE="${work}/skopeo.json" login skopeo "$password"
DOCKER_CONFIG="${work}/docker" login docker "$password"
DOCKER_CONFIG="${work}/cosign" login cosign "$password"

run_id="$(date -u +%Y%m%dT%H%M%SZ)"
echo "publish proof ${run_id}" >"${work}/proof.txt"
tar -C "$work" -cf - proof.txt | podman import - "${image}:proof" >/dev/null

unauthorized='unauthorized|authentication required|denied'
refused "an unauthenticated push" "$unauthorized" \
	podman push --authfile="${work}/anonymous.json" "${image}:proof"

podman push --authfile="${work}/podman.json" --digestfile="${work}/digest" "${image}:proof"
digest="$(<"${work}/digest")"
[[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || die "push returned no digest: '${digest}'"
reference="${image}@${digest}"

refused "an unauthenticated pull" "$unauthorized" \
	env "HOME=${skopeo_home}" skopeo copy --src-authfile="${work}/anonymous.json" "docker://${reference}" "dir:${work}/anonymous-copy"

podman rmi -f "${image}:proof" >/dev/null
podman pull --authfile="${work}/podman.json" "$reference" >/dev/null
podman rmi -f "$reference" >/dev/null
HOME="$skopeo_home" skopeo copy --src-authfile="${work}/skopeo.json" "docker://${reference}" "dir:${work}/skopeo-copy" >/dev/null
DOCKER_CONFIG="${work}/docker" docker pull "$reference" >/dev/null
DOCKER_CONFIG="${work}/docker" docker rmi "$reference" >/dev/null

# Throwaway key pair; no keyless signing and no transparency log.
export COSIGN_PASSWORD=""
cosign generate-key-pair --output-key-prefix="${work}/key" >/dev/null
DOCKER_CONFIG="${work}/cosign" cosign sign --yes --key "${work}/key.key" \
	--use-signing-config=false --tlog-upload=false --allow-http-registry "$reference"
DOCKER_CONFIG="${work}/cosign" cosign verify --key "${work}/key.pub" \
	--insecure-ignore-tlog=true --allow-http-registry "$reference" >/dev/null

echo "source: $(git -C "$script_dir" rev-parse HEAD 2>/dev/null || echo unknown)"
echo "run: ${run_id}"
echo "tools: $(docker --version); $(podman --version); $(skopeo --version)"
cosign version 2>&1 | grep -i gitversion || true
echo "registry image: ${registry_image}"
echo "image: ${image}"
echo "image digest: ${digest}"
echo "publish proof passed: login, push, pull by digest, sign and verify on a throwaway registry"
