#!/usr/bin/env bash
set -euo pipefail

# iPadOS 27 (24A446) variant of scripts/build-ath12k-tuna.sh (Phase 4 Wi-Fi).
# Differences vs the macOS-track script:
#   - sources repos-ipados27.env (ATH12K_URL / ATH12K_COMMIT / ATH12K_FREEBSD_COMMIT
#     pins added there for this port);
#   - Ath12kWifi checkout lives under checkouts-ipados27/UniXNU-sheng (Phase-4 clone
#     at SHENG_COMMIT 7ef60815, whose gitlink for drivers/Ath12kWifi is aa9a1b02...);
#   - objects land in checkouts-ipados27/UniXNU/out/iceland/ath12k-wifi-ios27, which
#     device-ipados27/package/wifi/build_wifi.py consumes via ICELAND_ATH12K_OBJS_DIR.

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos-ipados27.env
source "$WS_ROOT/repos-ipados27.env"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"
# Xcode 26.3 clang compatibility (same override as scripts/build-ath12k-tuna.sh)
export CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"
# Target objects to the same arch/deployment as the XNU 4K arm64e kernel.
export UNIXNU_XNU_ARCH="${UNIXNU_XNU_ARCH:-arm64e}"
export UNIXNU_IOS_VERSION="${UNIXNU_IOS_VERSION:-27.0}"

ATH_DIR="$WS_ROOT/checkouts-ipados27/UniXNU-sheng/drivers/Ath12kWifi"
ATH_OUT="$WS_ROOT/checkouts-ipados27/UniXNU/out/iceland/ath12k-wifi-ios27"
TREE="$WS_ROOT/checkouts-ipados27/UniXNU/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k/tree"

if [ ! -d "$TREE/scripts" ]; then
  echo "ERROR: Build tree not found at $TREE. Run ./scripts/setup-workspace-ipados27.sh first."
  exit 1
fi

echo "==> Pinning Ath12kWifi to Phase 4 upstream commit ${ATH12K_COMMIT:0:12}..."
if [ -d "$ATH_DIR/.git" ] || [ -f "$ATH_DIR/.git" ]; then
  cur="$(git -C "$ATH_DIR" rev-parse HEAD 2>/dev/null || true)"
  if [ "$cur" != "$ATH12K_COMMIT" ]; then
    git -C "$ATH_DIR" remote set-url origin "$ATH12K_URL"
    if ! git -C "$ATH_DIR" cat-file -e "$ATH12K_COMMIT^{commit}" 2>/dev/null; then
      git -C "$ATH_DIR" fetch --depth 1 origin "$ATH12K_COMMIT"
    fi
    git -C "$ATH_DIR" checkout --force --detach "$ATH12K_COMMIT"
  fi
else
  echo "ERROR: Ath12kWifi checkout missing at $ATH_DIR; run ./scripts/setup-workspace-ipados27.sh first" >&2
  exit 1
fi

# Redirect git.kernel.org linux-stable to TUNA mirror if configured
if [ -n "${LINUX_STABLE_MIRROR:-}" ]; then
  echo "==> Using linux-stable mirror: $LINUX_STABLE_MIRROR"
  export GIT_CONFIG_COUNT=1
  export GIT_CONFIG_KEY_0="url.${LINUX_STABLE_MIRROR}.insteadOf"
  export GIT_CONFIG_VALUE_0="https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git"
fi

echo "==> Fetching Ath12kWifi upstream sources (Linux + FreeBSD deps)..."
set +e
bash "$ATH_DIR/tools/fetch-sources.sh"
fetch_rc=$?
set -e

# FreeBSD branch head moves ahead of locked commit; pin explicitly if needed
if [ "$fetch_rc" -ne 0 ] && [ -d "$ATH_DIR/deps/freebsd/.git" ]; then
  echo "==> Pinning deps/freebsd to locked commit $ATH12K_FREEBSD_COMMIT..."
  git -C "$ATH_DIR/deps/freebsd" fetch --depth 1 origin "$ATH12K_FREEBSD_COMMIT"
  git -C "$ATH_DIR/deps/freebsd" checkout FETCH_HEAD
  bash "$ATH_DIR/tools/fetch-sources.sh"
elif [ "$fetch_rc" -ne 0 ]; then
  echo "ERROR: fetch-sources.sh failed (rc=$fetch_rc)"
  exit "$fetch_rc"
fi

echo "==> Applying OPD2513 WCN7860 + QDSS patch set to Ath12kWifi tools/patches..."
patch="$WS_ROOT/patches/m3/iceland-ath12k-wcn7860.patch"
if git -C "$ATH_DIR" apply --reverse --check "$patch" >/dev/null 2>&1; then
  echo "    $(basename "$patch"): already applied"
elif git -C "$ATH_DIR" apply --check "$patch" >/dev/null 2>&1; then
  git -C "$ATH_DIR" apply "$patch"
  echo "    $(basename "$patch"): applied"
else
  echo "ERROR: $(basename "$patch") does not apply cleanly to $ATH_DIR" >&2
  exit 1
fi

echo "==> Compiling Ath12kWifi kernel objects into $ATH_OUT..."
cd "$TREE"
PYTHONPATH="$TREE/scripts" python3 "$WS_ROOT/checkouts-ipados27/UniXNU-sheng/scripts/build-ath12k-wifi.py" "$ATH_DIR" "$ATH_OUT"

count="$(find "$ATH_OUT" -maxdepth 1 -name '*.o' | wc -l | tr -d ' ')"
printf '%s\n' "$ATH12K_COMMIT" > "$ATH_OUT/.ath12k-commit"
echo "==> Done! Built $count Ath12kWifi .o objects in $ATH_OUT"
