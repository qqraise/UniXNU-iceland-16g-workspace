#!/usr/bin/env bash
# Persist Fix #2: GopFramebuffer must provide NativeLatchSchedule.h.
#
# The unixnu tree sync runs `git submodule update --init --recursive`, which reverts a
# clean submodule to the gitlink recorded in the superproject index.  Checking out
# GOP_FRAMEBUFFER_COMMIT and then staging that gitlink (git add) makes the pin survive
# every tree sync without changing the upstream UniXNU commit itself.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

SUPER="$WS_ROOT/checkouts/UniXNU"
SUB="$SUPER/drivers/GopFramebuffer"
WANT="$GOP_FRAMEBUFFER_COMMIT"

if [ ! -d "$SUB/.git" ] && [ ! -f "$SUB/.git" ]; then
  echo "ERROR: GopFramebuffer submodule missing at $SUB; run ./scripts/setup-workspace.sh first" >&2
  exit 1
fi

cur="$(git -C "$SUB" rev-parse HEAD 2>/dev/null || true)"
if [ "$cur" != "$WANT" ]; then
  if ! git -C "$SUB" cat-file -e "$WANT^{commit}" 2>/dev/null; then
    git -C "$SUB" fetch origin "$WANT" --depth 1 >/dev/null 2>&1 || \
      git -C "$SUB" fetch origin main --depth 1
  fi
  git -C "$SUB" checkout --quiet "$WANT"
fi

# Update the index gitlink so `git submodule update` keeps this commit.
git -C "$SUPER" add drivers/GopFramebuffer

index_pin="$(git -C "$SUPER" ls-files -s drivers/GopFramebuffer | awk '{print $2}')"
if [ "$index_pin" != "$WANT" ]; then
  echo "ERROR: failed to pin GopFramebuffer gitlink (index=$index_pin want=$WANT)" >&2
  exit 1
fi
if [ ! -f "$SUB/NativeLatchSchedule.h" ]; then
  echo "ERROR: $WANT does not contain NativeLatchSchedule.h" >&2
  exit 1
fi
echo "==> Fix #2 active: GopFramebuffer $WANT (NativeLatchSchedule.h present; gitlink staged)"
