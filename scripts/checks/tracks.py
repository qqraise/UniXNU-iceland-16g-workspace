"""Build-track presets shared by the workspace gates (macOS 27.3 / iPadOS 27).

Import from scripts/ or scripts/checks/ via:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
Works on Python 3.9+ (no tomllib dependency).
"""
from pathlib import Path

WS_ROOT = Path(__file__).resolve().parents[2]

TRACKS = {
    'macos': {
        'checkouts': WS_ROOT / 'checkouts',
        'unixnu': WS_ROOT / 'checkouts/UniXNU',
        'device': WS_ROOT / 'checkouts/UniXNU-iceland',
        'uefi': WS_ROOT / 'checkouts/uefi-iceland',
        'out': WS_ROOT / 'checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos',
        'profile': WS_ROOT / 'checkouts/UniXNU/profiles/os/macos-27.3-26C5035r/profile.toml',
        'abi_suffix': '26C5035r',
        'ioaccel_virtual_entries': 272,
    },
    'ipados': {
        'checkouts': WS_ROOT / 'checkouts-ipados27',
        'unixnu': WS_ROOT / 'checkouts-ipados27/UniXNU',
        'device': WS_ROOT / 'checkouts-ipados27/UniXNU-iceland',
        'uefi': WS_ROOT / 'checkouts-ipados27/uefi-iceland',
        'out': WS_ROOT / 'checkouts-ipados27/UniXNU/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k',
        'profile': WS_ROOT / 'checkouts-ipados27/UniXNU/profiles/os/ipados-27.0.1-24A446/profile.toml',
        'abi_suffix': '24A446',
        'ioaccel_virtual_entries': 168,
    },
}


def track_preset(name):
    if name not in TRACKS:
        raise ValueError(f'unknown track {name!r} (choose from {", ".join(TRACKS)})')
    return TRACKS[name]
