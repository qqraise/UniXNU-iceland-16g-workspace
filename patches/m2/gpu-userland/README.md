# Phase M2 GPU userland patches

- `adrenoprobed-macos-gate.patch`, `adrenometal-turnip-smoke-macos-service.patch`: verbatim from
  `mzakamin-hub/iceland-gpu-userland` (`eec4c5de50fc`), MIT.
- `adrenometal-mac-gpu-profile.patch`: the `agx-mac-profile=1` / `agx-mac-fetch=0` Mac GPU
  profile from the same repository, rebased onto the Phase M0 AdrenoMetal pin (`a28c12ee2ab`).
  The baseline already answers 16-byte IOSurface alignment, so the rebase keeps that answer
  and adds `supportsFamily:`/`featureProfile` and withheld-feature overrides.
- `vendor/`: pristine copy of every userland patch + `pins/inputs.json` from the reference
  commit for provenance; only the three patches above are applied by `scripts/apply-m2-fixes.sh`.
