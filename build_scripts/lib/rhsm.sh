#!/usr/bin/env bash

# Red Hat Subscription Manager helpers (Redfin / RHEL builds). Sourcing only
# defines functions. Callers run under `set -x`, so every function that touches
# the RHSM secret turns xtrace off first and restores it afterwards (#4699).

# rhsm_load_secret [file] — source the BuildKit secret file with xtrace off.
rhsm_load_secret() {
	local file="${1:-/run/secrets/rhsm}"
	local had_x=0 rc=0
	[[ $- == *x* ]] && had_x=1
	{ set +x; } 2>/dev/null
	if [[ -f "$file" ]]; then
		# shellcheck disable=SC1090,SC1091 # path only exists at build time
		. "$file" || rc=$?
	fi
	if ((had_x)); then set -x; fi
	return "$rc"
}

# rhsm_register — register with RHSM from RHSM_* variables, if present.
# Never echoes the credentials: no xtrace, and a failure is reported without
# the argument list.
rhsm_register() {
	local had_x=0 rc=0 mode=""
	[[ $- == *x* ]] && had_x=1
	{ set +x; } 2>/dev/null
	if [[ -n "${RHSM_USER:-}" && -n "${RHSM_PASSWORD:-}" ]]; then
		mode="credentials"
		echo "Registering with Red Hat Subscription Manager using credentials..."
		subscription-manager register --username "${RHSM_USER}" --password "${RHSM_PASSWORD}" || rc=$?
	elif [[ -n "${RHSM_ORG:-}" && -n "${RHSM_ACTIVATION_KEY:-}" ]]; then
		mode="activation key"
		echo "Registering with Red Hat Subscription Manager using activation key..."
		subscription-manager register --org "${RHSM_ORG}" --activationkey "${RHSM_ACTIVATION_KEY}" || rc=$?
	fi
	if ((rc != 0)); then
		printf '::warning title=Operation failed (%s on %s)::subscription-manager register (%s) exited with %d (arguments withheld)\n' \
			"${IMAGE_NAME:-?}" "${MAJOR_VERSION_NUMBER:-?}" "$mode" "$rc"
	fi
	if ((had_x)); then set -x; fi
	return 0
}
