#!/bin/bash
# 20-nvidia.sh — install the NVIDIA driver stack on a *-nvidia overlay.
#
# WHY THIS FILE EXISTS (tunaOS was shipping driverless "nvidia" images):
# build_scripts/overlay/nvidia.sh calls `run_buildscripts_for nvidia`, which
# resolves ${BUILD_SCRIPTS_PATH}/overrides/nvidia (lib.sh) — a directory that
# did not exist. run_buildscripts_for prints "No build script overrides for
# 'nvidia', skipping." and returns 0, so every *-nvidia image was its parent
# DE image plus three VS Code setup hooks: no kernel module, no userspace
# driver, no kargs, no nouveau blacklist. The akmods-nvidia-open RPMs were
# bind-mounted at /tmp/akmods-nvidia-open-rpms (Containerfile.overlay) and
# never consumed. Nothing could catch it: no check mentioned nvidia at all.
#
# Ported from the proven prior art for the exact same akmods bundle:
# _upstream-snapshots/bluefin-lts/build_scripts/overrides/gdx/20-nvidia.sh
# (bluefin-lts GDX consumes ghcr.io/ublue-os/akmods-nvidia-open:centos-10,
# which is what scripts/build-image-inner.sh passes for the EL10 variants;
# bonito passes coreos-stable-<N>). Deliberate differences from the port:
#
#   * No `dnf config-manager` calls. The EL10 variants have dnf4
#     (--set-enabled/--set-disabled) while bonito has dnf5 (setopt) — the two
#     syntaxes are mutually incompatible, so repos are written with enabled=0
#     baked into the file and enabled per-transaction with --enablerepo.
#   * SELinux module install and ublue-nvctk-cdi enablement are guarded on
#     the file/unit existing, because the ublue-os addons payload differs
#     between the centos-10 and coreos-stable akmods bundles.
#   * Suspend/resume/hibernate units are enabled IF the driver packaging
#     ships them. Measured against negativo17 fedora-nvidia 43 (filelists,
#     2026-08-07): that packaging ships nvidia-persistenced.service and
#     nvidia-powerd.service but NO nvidia-suspend/resume/hibernate units, so
#     on today's repo the loop is a documented no-op — it exists so a
#     packaging change that adds them cannot ship them disabled.
#
# The kmod install below globs kmod-nvidia-${KERNEL_VRA}-*.rpm — an EXACT
# kernel EVR.ARCH match. If the akmods bundle was built for a different
# kernel than this image ships, dnf receives the unexpanded glob and fails
# the build. That is deliberate: a kmod for the wrong kernel is a black
# screen on real hardware, and a loud build failure is the only place to
# learn it. build_scripts/checks/verify-nvidia.sh re-proves this and the
# rest of the contract independently at the end of the overlay.

set -xeuo pipefail

# /*
# Get Kernel Version
# */
KERNEL_NAME="kernel"
KERNEL_VRA="$(rpm -q "$KERNEL_NAME" --queryformat '%{EVR}.%{ARCH}')"
KERNEL_SUFFIX=""
QUALIFIED_KERNEL="$(rpm -qa | grep -P 'kernel-(|'"$KERNEL_SUFFIX"'-)(\d+\.\d+\.\d+)' | sed -E 's/kernel-(|'"$KERNEL_SUFFIX"'-)//' | tail -n 1)"

### install Nvidia driver packages and dependencies
# kmod-nvidia requires nvidia-kmod-common (and the userspace below requires
# the whole driver set) from negativo17, which publishes parallel trees per
# family. Derive the family from the akmods RPM dist tags so kmod and
# userspace come from the same world:
#   *.elNN → epel-nvidia.repo (epel-NN). Measured for epel-10: the repo
#            exists and carries the full set this script installs
#            (nvidia-driver{,-cuda}, nvidia-settings, libnvidia-fbc,
#            nvidia-kmod-common, all .el10 builds). The centos-10 akmods
#            RPMs are .el10-tagged — first contact showed
#            ublue-os-nvidia-addons-0.14-1.el10.noarch.rpm in the bundle —
#            so the EL10 variants land here, not on Fedora userspace.
#   *.fcNN → fedora-nvidia.repo (fedora-NN) — bluefin-lts's arm, right for
#            bonito's coreos-stable akmods.
# Fallback when neither tag is readable: fedora-44, matching bonito's
# build-config base. It was 43 — bluefin-lts's pinned default — which is now a
# release behind the base we actually ship, so a bundle that hit this fallback
# would have pointed a Fedora 44 image at Fedora 43 NVIDIA userspace. Both
# releasevers exist upstream today (negativo17 fedora-43 and fedora-44 both
# return 200; fedora-45 is 404), so this is a currency bump, not a
# reachability fix. tests/bats/test_fedora_base_currency.bats ties it to
# build-config so the next Fedora transition cannot leave it behind again.
#
# `head -1` after grep, and not grep's own -m1: -m1 stops after the first
# matching LINE, while -o prints every match ON that line. A bundle whose
# first matching filename carries the dist tag twice -- e.g.
# kmod-nvidia-open-6.12.0-257.el10.x86_64-...el10.rpm -- therefore yields
# "10\n10", not "10". The embedded newline survives into NVIDIA_RELEASEVER
# and then into the sed expression that templates $releasever below, which
# dies with:
#
#   sed: -e expression #1, char 16: unterminated `s' command
#
# That killed yellowfin's cosmic-nvidia, niri-nvidia and xfce-nvidia builds
# on every nightly. The value must be exactly one line.
AKMODS_EL_VERSION="$(find /tmp/akmods-nvidia-open-rpms -name "*.rpm" -print | grep -oP '(?<=\.el)\d+' | head -1 || true)"
AKMODS_FEDORA_VERSION="$(find /tmp/akmods-nvidia-open-rpms -name "*.rpm" -print | grep -oP '(?<=\.fc)\d+' | head -1 || true)"
if [[ -n "${AKMODS_EL_VERSION}" ]]; then
	NVIDIA_REPO_ID="epel-nvidia"
	NVIDIA_RELEASEVER="${AKMODS_EL_VERSION}"
elif [[ -n "${AKMODS_FEDORA_VERSION}" ]]; then
	NVIDIA_REPO_ID="fedora-nvidia"
	NVIDIA_RELEASEVER="${AKMODS_FEDORA_VERSION}"
else
	NVIDIA_REPO_ID="fedora-nvidia"
	NVIDIA_RELEASEVER="${FEDORA_AKMODS_VERSION:-44}"
fi
echo "==> NVIDIA userspace repo: ${NVIDIA_REPO_ID} releasever=${NVIDIA_RELEASEVER}"
# --retry alone skips connection failures (curl exit 7), which is what an
# outage at negativo17.org looks like; --retry-all-errors covers them.
#
# On EL10 only nvidia-driver-selinux has no other source: the akmods bundle has
# the driver and EPEL has the EGL libraries (tunaOS#6060). When the site stays
# down, that one package comes from tunaOS' signed copy, pinned by digest and
# mounted by Containerfile.overlay.
# The Fedora path (bonito) needs the same single package from fedora-nvidia:
# the coreos-stable bundle has the driver and Fedora has egl-gbm, egl-wayland2,
# egl-x11 and libglvnd-egl (measured for Fedora 44, x86_64 and aarch64; table in
# docs/ci-troubleshooting/failures/row-304-*.md).
# nvidia-driver-selinux is in no other repo, so it comes from the signed Fedora
# copy (nvidia-driver-selinux-fc44), with the same checks as the EL10 one.
# That holds on the measured release only: a Fedora base whose VERSION_ID equals
# the bundle's release (44). Two other bases also get the coreos-stable (fc44)
# bundle and so the fedora-nvidia repo id, and nothing measures that the EGL
# libraries or the fc44 policy's dependencies resolve on them:
#   - an EL10 HWE image has no Fedora repos;
#   - bonito-rawhide (fedora-bootc:rawhide, VERSION_ID above 44) is not built by
#     the proof job.
# Both still stop, as they did before the copy existed.
NVIDIA_REPO_FILE="/etc/yum.repos.d/${NVIDIA_REPO_ID}.repo"
NVIDIA_REPO_ARGS=(--enablerepo="${NVIDIA_REPO_ID}")
NVIDIA_SELINUX_RPMS=()
if curl --retry 5 --retry-delay 5 --retry-all-errors --connect-timeout 20 --max-time 60 -fsSL \
	"https://negativo17.org/repos/${NVIDIA_REPO_ID}.repo" -o "$NVIDIA_REPO_FILE"; then
	# Disabled at rest; enabled per-transaction below (see header for why this
	# is not `dnf config-manager`).
	sed -i -e "s/\$releasever/${NVIDIA_RELEASEVER}/g" -e 's/^enabled=1/enabled=0/' "$NVIDIA_REPO_FILE"
	cat "$NVIDIA_REPO_FILE"
elif [[ "$NVIDIA_REPO_ID" == epel-nvidia ]] || {
	[[ "$NVIDIA_REPO_ID" == fedora-nvidia ]] && grep -qx 'ID=fedora' /etc/os-release &&
		grep -Eqx "VERSION_ID=\"?${NVIDIA_RELEASEVER}\"?" /etc/os-release
}; then
	echo "::warning title=NVIDIA SELinux policy from the tunaOS copy::negativo17.org does not answer; nvidia-driver-selinux comes from the signed copy for this build (tunaOS#6060)"
	rm -f "$NVIDIA_REPO_FILE"
	if [[ "$NVIDIA_REPO_ID" == epel-nvidia ]]; then
		# EPEL carries the EGL libraries the driver needs.
		NVIDIA_REPO_ARGS=(--enablerepo=epel)
		NVIDIA_SELINUX_DIST="el${NVIDIA_RELEASEVER}"
	else
		# Fedora has no `epel` repo; its own repos carry the EGL libraries.
		NVIDIA_REPO_ARGS=()
		NVIDIA_SELINUX_DIST="fc${NVIDIA_RELEASEVER}"
	fi
	mapfile -t NVIDIA_SELINUX_RPMS < <(compgen -G "/run/nvidia-driver-selinux/nvidia-driver-selinux-[0-9]*.${NVIDIA_SELINUX_DIST}.noarch.rpm" || true)
	if [[ "${#NVIDIA_SELINUX_RPMS[@]}" -ne 1 ]]; then
		echo "ERROR: the copy has ${#NVIDIA_SELINUX_RPMS[@]} nvidia-driver-selinux RPMs for ${NVIDIA_SELINUX_DIST}, expected 1" >&2
		exit 1
	fi
	# dnf does not check the signature of a local file by default. Check it
	# against the committed key alone, not the keys already in the image.
	_nv_keyring="$(mktemp -d)"
	rpmkeys --dbpath "$_nv_keyring" --import /run/context/build_scripts/keys/RPM-GPG-KEY-negativo17
	_nv_signature="$(rpmkeys --dbpath "$_nv_keyring" --checksig "${NVIDIA_SELINUX_RPMS[0]}" || true)"
	rm -rf "$_nv_keyring"
	# "digests OK" without "signatures" is an unsigned package.
	if [[ "$_nv_signature" != *": digests signatures OK" ]]; then
		echo "ERROR: nvidia-driver-selinux is not signed by the negativo17 key: ${_nv_signature}" >&2
		exit 1
	fi
else
	echo "ERROR: negativo17.org does not answer and ${NVIDIA_REPO_ID} has no second source on this base (the signed copy is measured for EL10 with epel-nvidia and for Fedora ${NVIDIA_RELEASEVER} on a Fedora ${NVIDIA_RELEASEVER} base; see /etc/os-release)" >&2
	exit 1
fi

# Say what the bundle holds right where the exact-EVR glob consumes it —
# 10-kernel-swap.sh printed the full listing, but this is the line a
# truncated log gets read from (the first mismatch's log showed only the
# unexpanded glob, which cost a diagnosis step).
ls -l /tmp/akmods-nvidia-open-rpms/kmods/ || true
# Userspace comes from the akmods bundle, not from the negativo17 repo.
#
# The bundle ships the driver userspace it built the kmod against, under
# /tmp/akmods-nvidia-open-rpms/nvidia/ (listed above: nvidia-driver{,-libs,
# -common,-cuda,-cuda-libs}, nvidia-kmod-common, nvidia-modprobe,
# nvidia-settings, nvidia-persistenced, libnvidia-fbc). negativo17 keeps only
# its newest driver. When it moves ahead of the bundle, a repo install pinned
# to the kmod's version finds nothing, and every *-nvidia cell of that family
# goes red at once. Skipjack's weekly nvidia night, run 47559152674
# (2026-12-06): the centos-10 bundle carried kmod-nvidia 615.78.08, epel-10
# had moved to 620.85.02, and dnf answered
#
#   Error: Unable to find a match: libnvidia-fbc-3:615.78.08 nvidia-driver-3:615.78.08 ...
#
# The same transaction had already pulled nvidia-kmod-common 620.85.02 and
# akmod-nvidia 620.85.02 from the repo to satisfy kmod-nvidia's dependencies,
# so even the first install was mixing driver generations. Installing the
# bundle's own RPMs in the kmod's transaction keeps kmod, kmod-common and
# userspace one build. The repo stays enabled for what the driver needs that
# is not versioned with it (nvidia-driver-selinux, egl-*).
#
# Every package must be in the bundle exactly once, for this architecture or
# noarch, at the kmod's version. Otherwise the bundle is not used at all and
# the second transaction installs the userspace from the repo, pinned to the
# kmod's version, exactly as before this change.
AKMODS_NVIDIA_USERSPACE_DIR="/tmp/akmods-nvidia-open-rpms/nvidia"
NVIDIA_USERSPACE_PACKAGES=(
	nvidia-kmod-common
	nvidia-modprobe
	nvidia-driver
	nvidia-driver-libs
	nvidia-driver-common
	nvidia-driver-cuda
	nvidia-driver-cuda-libs
	libnvidia-fbc
	nvidia-settings
	nvidia-persistenced
)
BUNDLE_KMOD_VERSION="$(rpm -qp --queryformat '%{VERSION}' /tmp/akmods-nvidia-open-rpms/kmods/kmod-nvidia-"${KERNEL_VRA}"-*.rpm 2>/dev/null | head -1 || true)"
BUNDLE_USERSPACE_RPMS=()
for _nv_pkg in "${NVIDIA_USERSPACE_PACKAGES[@]}"; do
	mapfile -t _nv_rpms < <(compgen -G "${AKMODS_NVIDIA_USERSPACE_DIR}/${_nv_pkg}-[0-9]*.$(uname -m).rpm" || true)
	mapfile -t -O "${#_nv_rpms[@]}" _nv_rpms < <(compgen -G "${AKMODS_NVIDIA_USERSPACE_DIR}/${_nv_pkg}-[0-9]*.noarch.rpm" || true)
	if [[ "${#_nv_rpms[@]}" -ne 1 ]]; then
		echo "==> akmods bundle has ${#_nv_rpms[@]} RPMs for ${_nv_pkg}; installing userspace from ${NVIDIA_REPO_ID}"
		BUNDLE_USERSPACE_RPMS=()
		break
	fi
	_nv_version="$(rpm -qp --queryformat '%{VERSION}' "${_nv_rpms[0]}")"
	if [[ -z "${BUNDLE_KMOD_VERSION}" || "${_nv_version}" != "${BUNDLE_KMOD_VERSION}" ]]; then
		echo "==> akmods bundle ${_nv_pkg} is ${_nv_version}, kmod is ${BUNDLE_KMOD_VERSION:-unknown}; installing userspace from ${NVIDIA_REPO_ID}"
		BUNDLE_USERSPACE_RPMS=()
		break
	fi
	BUNDLE_USERSPACE_RPMS+=("${_nv_rpms[0]}")
done
# The bundle's other RPMs at the kmod's version go in the same transaction:
# they are what the listed packages need from that build. Run 47667939246
# (skipjack base-nvidia, 2026-12-06) failed with "nothing provides
# nvidia-libXNVCtrl = 3:615.78.08 needed by nvidia-settings" because the repo
# only carries the newest driver. -devel and -debuginfo are left out.
#
# A Fedora bundle on a non-Fedora base (EL10 HWE) also leaves out the X11
# driver: EL10 has no Xorg server. Run 52755686118 (albacore:gnome-nvidia-hwe)
# failed with "nothing provides xorg-x11-server-Xorg(x86-64) needed by
# xorg-x11-nvidia-3:620.85.02-1.fc44.x86_64". nvidia-xconfig requires
# xorg-x11-nvidia (negativo17 fedora-44 repodata), so it goes with it.
if [[ "${#BUNDLE_USERSPACE_RPMS[@]}" -gt 0 ]]; then
	mapfile -t _nv_extra < <(compgen -G "${AKMODS_NVIDIA_USERSPACE_DIR}/*.$(uname -m).rpm" || true)
	mapfile -t -O "${#_nv_extra[@]}" _nv_extra < <(compgen -G "${AKMODS_NVIDIA_USERSPACE_DIR}/*.noarch.rpm" || true)
	for _nv_rpm in "${_nv_extra[@]}"; do
		case " ${BUNDLE_USERSPACE_RPMS[*]} " in *" ${_nv_rpm} "*) continue ;; esac
		_nv_name="$(rpm -qp --queryformat '%{NAME}' "${_nv_rpm}")"
		case "${_nv_name}" in *-devel | *-debuginfo | *-debugsource) continue ;; esac
		case "${_nv_name}" in
		xorg-x11-nvidia | nvidia-xconfig)
			if [[ "${NVIDIA_REPO_ID}" == fedora-nvidia ]] && ! grep -qx 'ID=fedora' /etc/os-release; then
				echo "==> skipping ${_nv_name}: it needs an Xorg server, which this non-Fedora base does not have"
				continue
			fi
			;;
		esac
		if [[ "$(rpm -qp --queryformat '%{VERSION}' "${_nv_rpm}")" == "${BUNDLE_KMOD_VERSION}" ]]; then
			BUNDLE_USERSPACE_RPMS+=("${_nv_rpm}")
		fi
	done
	echo "==> NVIDIA userspace ${BUNDLE_KMOD_VERSION} from the akmods bundle: ${BUNDLE_USERSPACE_RPMS[*]##*/}"
elif [[ "${#NVIDIA_SELINUX_RPMS[@]}" -gt 0 ]]; then
	# The copy holds the policy only, so the whole driver must be in the bundle.
	echo "ERROR: negativo17.org does not answer and the akmods bundle has no driver that matches its kmod" >&2
	exit 1
fi

# One transaction for kmod, driver and policy: dnf refuses a set that does not
# fit together.
dnf -y install "${NVIDIA_REPO_ARGS[@]}" "${NVIDIA_SELINUX_RPMS[@]}" \
	/tmp/akmods-nvidia-open-rpms/kmods/kmod-nvidia-"${KERNEL_VRA}"-*.rpm \
	/tmp/akmods-nvidia-open-rpms/ublue-os/*.rpm \
	"${BUNDLE_USERSPACE_RPMS[@]}"

# Get the kmod-nvidia version to ensure driver packages match
KMOD_VERSION="$(rpm -q --queryformat '%{VERSION}' kmod-nvidia)"
# Determine the expected package version format (epoch:version-release)
NVIDIA_PKG_VERSION="3:${KMOD_VERSION}"

# Fallback only: the bundle lacked a usable userspace set (see above).
NVIDIA_REPO_USERSPACE=()
if [[ "${#BUNDLE_USERSPACE_RPMS[@]}" -eq 0 ]]; then
	NVIDIA_REPO_USERSPACE=(
		"libnvidia-fbc-${NVIDIA_PKG_VERSION}"
		"nvidia-driver-${NVIDIA_PKG_VERSION}"
		"nvidia-driver-cuda-${NVIDIA_PKG_VERSION}"
		"nvidia-settings-${NVIDIA_PKG_VERSION}"
	)
fi

# The nvidia-container-toolkit repo file ships in the ublue-os addons RPMs
# installed above; enable it for this transaction only.
dnf -y install "${NVIDIA_REPO_ARGS[@]}" --enablerepo="nvidia-container-toolkit" \
	"${NVIDIA_REPO_USERSPACE[@]}" \
	nvidia-container-toolkit
# Leave the toolkit repo disabled at rest, matching the driver repo above.
if [[ -f /etc/yum.repos.d/nvidia-container-toolkit.repo ]]; then
	sed -i 's/^enabled=1/enabled=0/' /etc/yum.repos.d/nvidia-container-toolkit.repo
fi

# Ensure the version of the Nvidia module matches the driver
DRIVER_VERSION="$(rpm -q --queryformat '%{VERSION}' nvidia-driver)"
if [ "$KMOD_VERSION" != "$DRIVER_VERSION" ]; then
	echo "Error: kmod-nvidia version ($KMOD_VERSION) does not match nvidia-driver version ($DRIVER_VERSION)"
	exit 1
fi

tee /usr/lib/modprobe.d/00-nouveau-blacklist.conf <<'EOF'
blacklist nouveau
options nouveau modeset=0
EOF

install -d /usr/lib/bootc/kargs.d
tee /usr/lib/bootc/kargs.d/00-nvidia.toml <<'EOF'
kargs = ["rd.driver.blacklist=nouveau", "modprobe.blacklist=nouveau", "nvidia-drm.modeset=1"]
EOF

## nvidia post-install steps
# Container toolkit CDI generation service + SELinux module, both from the
# ublue-os addons payload — guarded because the payload differs between the
# centos-10 and coreos-stable akmods bundles (see header).
if [[ -f /usr/lib/systemd/system/ublue-nvctk-cdi.service ]]; then
	systemctl enable ublue-nvctk-cdi.service
fi
if [[ -f /usr/share/selinux/packages/nvidia-container.pp ]]; then
	# Force copy-up of /etc/selinux/targeted into the top layer so libsemanage's
	# atomic directory renames (tmp -> active) succeed on overlayfs.
	if [[ -d /etc/selinux/targeted ]]; then
		rm -rf /etc/selinux/targeted/tmp /etc/selinux/targeted/previous
		rm -rf /etc/selinux/targeted.copyup
		cp -a /etc/selinux/targeted /etc/selinux/targeted.copyup
		rm -rf /etc/selinux/targeted
		mv /etc/selinux/targeted.copyup /etc/selinux/targeted
	fi
	semodule --verbose --install /usr/share/selinux/packages/nvidia-container.pp
fi
# The copy can be older than the image's selinux-policy, and the package's own
# scriptlet hides a module that does not load. Load it here if it is missing:
# semodule fails the build when the module does not fit the policy.
if [[ "${#NVIDIA_SELINUX_RPMS[@]}" -gt 0 ]]; then
	_nv_modules="$(semodule -l)"
	if ! grep -qx nvidia-driver <<<"$_nv_modules"; then
		semodule -n -X 200 --install /usr/share/selinux/packages/targeted/nvidia-driver.pp.bz2
	fi
fi

# Suspend/resume/hibernate units: enable when the driver packaging ships
# them. Measured no-op on negativo17 fedora-nvidia 43 today — see header.
for _nv_unit in nvidia-suspend nvidia-resume nvidia-hibernate; do
	if [[ -f "/usr/lib/systemd/system/${_nv_unit}.service" ]]; then
		systemctl enable "${_nv_unit}.service"
	fi
done

# Universal Blue specific Initramfs fixes
# nvidia-modeset.conf may not exist on all architectures (e.g. arm64/SBSA)
if [[ -f /etc/modprobe.d/nvidia-modeset.conf ]]; then
	cp /etc/modprobe.d/nvidia-modeset.conf /usr/lib/modprobe.d/nvidia-modeset.conf
fi
# we must force driver load to fix black screen on boot for nvidia desktops.
# 99-nvidia.conf ships in negativo17's nvidia-kmod-common (measured in its
# filelists) — installed above as a nvidia-driver dependency chain member.
if [[ ! -f /usr/lib/dracut/dracut.conf.d/99-nvidia.conf ]]; then
	echo "ERROR: /usr/lib/dracut/dracut.conf.d/99-nvidia.conf is missing —" >&2
	echo "       nvidia-kmod-common did not install; the initramfs would omit" >&2
	echo "       the driver and real hardware would boot to a black screen." >&2
	exit 1
fi
sed -i 's@omit_drivers@force_drivers@g' /usr/lib/dracut/dracut.conf.d/99-nvidia.conf
# As we need forced load, also must pre-load intel/amd iGPU else chromium web
# browsers fail to use hardware acceleration. tunaos#1499: also force
# sr_mod/cdrom/virtio_blk for the live ISO / installed-disk boot path.
#
# CORRECTION (tunaos#1561). #1499 read the 10/10 red *-nvidia nightlies
# (08-03..08-13) as generic-mode autodetection failing to pick these three up,
# and forced them here to compensate. That diagnosis was wrong, and forcing
# them never could have fixed it: the images had swapped to Fedora 43's
# kernel, whose config sets CONFIG_BLK_DEV_SR=y and CONFIG_VIRTIO_BLK=y (EL10
# has both =m). sr_mod, cdrom and virtio_blk are therefore compiled into
# vmlinuz on fc43 — there is no .ko for dracut to install, so no amount of
# force_drivers puts one in the initramfs. What was actually red was
# verify-nvidia.sh's parity check, which demanded a .ko; it now accepts a
# modules.builtin entry as equally good.
#
# The line stays because it is NOT dead: yellowfin/albacore/skipjack's
# non-HWE nvidia flavors build on the EL10 kernel, where these three ARE
# modular and forcing them is load-bearing exactly as #1499 intended. On fc43
# dracut skips them harmlessly. virtio_scsi/isofs/squashfs/overlay/loop are
# =m on both, which is why they were never part of the failure.
sed -i 's@ nvidia @ i915 amdgpu nvidia sr_mod cdrom virtio_blk @g' /usr/lib/dracut/dracut.conf.d/99-nvidia.conf

# Do NOT add `--filesystems` here. It is not the fix, and it breaks the build.
#
# The three EL10 *-nvidia-hwe cells booted to an emergency shell on
# "mount: /sysroot: unknown filesystem type 'xfs'" (albacore run 34745445506,
# yellowfin run 34738897386). `-hwe` picks the coreos-stable akmods bundle, so
# the kernel swap puts a Fedora kernel under EL10 userspace. The first reading
# was that EL10's dracut leaves xfs out of the initramfs. Measured, it does
# not (tunaOS#2518): with dracut-107-11.el10 and this file's own config, the
# initramfs built for both the fc43 (7.2.11-100) and fc44 (7.2.11-200) kernels
# carries kernel/fs/xfs/xfs.ko.xz, and modules are .ko.xz on both families.
# Booting that initramfs (direct kernel boot, xfs root) still failed with the
# exact message above, and from the emergency shell `modprobe xfs` loaded the
# module and `mount -t xfs` succeeded. So the module was there and loadable;
# the kernel just could not ask for it.
#
# Mounting a filesystem the kernel does not have built in makes the kernel run
# request_module("fs-xfs"), which execs CONFIG_MODPROBE_PATH. Fedora kernels
# (fc43 and fc44, read from /usr/lib/modules/<kver>/config) set it to
# /usr/bin/modprobe, because Fedora merged /usr/sbin into /usr/bin. EL10 has
# not: kmod ships /usr/bin/kmod and /usr/sbin/modprobe only, and EL10's own
# kernel says /usr/sbin/modprobe. /proc/sys/kernel/modprobe in the failing boot
# read /usr/bin/modprobe and the file did not exist, so every kernel-initiated
# module load failed, quietly. Fedora's kernel has xfs as a module but ext4
# and btrfs built in, which is why only an xfs root shows it. It is not
# initramfs-only: the installed system has the same missing path.
#
# Fix: make the path the kernel will exec exist, and carry it into the
# initramfs. Derived from the kernel's own config so it does nothing on a
# kernel whose path already resolves (EL10's, i.e. every non-HWE cell).
#
# `--filesystems` is strict. dracut-install requires every module named, and
# EL10's kernel has no btrfs at all, so the rebuild died on the cells that were
# already green (albacore run 34796982699, base-nvidia):
#
#   dracut-install: Failed to find module 'btrfs'
#   dracut[E]: FAILED: /usr/lib/dracut/dracut-install ... -m xfs ext4 btrfs vfat
DRACUT_EXTRA_ARGS=()
KERNEL_CONFIG="/usr/lib/modules/${QUALIFIED_KERNEL}/config"
if [[ -f "$KERNEL_CONFIG" ]]; then
	KERNEL_MODPROBE_PATH="$(sed -n 's/^CONFIG_MODPROBE_PATH="\(.*\)"$/\1/p' "$KERNEL_CONFIG")"
	if [[ -n "$KERNEL_MODPROBE_PATH" && ! -e "$KERNEL_MODPROBE_PATH" ]]; then
		_modprobe_real="$(readlink -f "$(command -v modprobe)")"
		echo "==> kernel ${QUALIFIED_KERNEL} execs ${KERNEL_MODPROBE_PATH} for module autoload and it does not exist; linking it to ${_modprobe_real} (tunaOS#2518)"
		mkdir -p "$(dirname "$KERNEL_MODPROBE_PATH")"
		ln -s "$(realpath --relative-to="$(dirname "$KERNEL_MODPROBE_PATH")" "$_modprobe_real")" "$KERNEL_MODPROBE_PATH"
		DRACUT_EXTRA_ARGS+=(--install "$KERNEL_MODPROBE_PATH")
	fi
else
	echo "==> no ${KERNEL_CONFIG}; cannot check the kernel's module autoload path"
fi
# Reselect the variant's splash before dracut packs it (tunaOS#5319). The
# parent image may carry the generic default.plymouth link that its
# system_files copy laid down after the base initramfs was built.
/run/context/build_scripts/plymouth-set-theme.sh "${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-}}" ||
	echo "WARNING: plymouth-set-theme.sh failed; verify-plymouth-initramfs.sh decides" >&2
# Make sure initramfs is rebuilt after nvidia drivers or kernel replacement
/usr/bin/dracut --no-hostonly --kver "$QUALIFIED_KERNEL" --reproducible --tmpdir /boot --zstd -v --add ostree "${DRACUT_EXTRA_ARGS[@]}" -f "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
# The rebuilt initramfs ships: it must still carry the variant's own splash.
/run/context/build_scripts/checks/verify-plymouth-initramfs.sh \
	"${IMAGE_NAME_VARIANT:-${IMAGE_NAME:-}}" "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
/run/context/build_scripts/checks/verify-initrd-hostname.sh "/lib/modules/$QUALIFIED_KERNEL/initramfs.img"
