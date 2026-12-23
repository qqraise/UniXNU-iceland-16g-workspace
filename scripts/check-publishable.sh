#!/usr/bin/env bash
# Phase M0 publishable gate: block closed binaries, firmware, Apple images,
# personal identifiers/credentials and GPL-contaminated source from entering
# the public workspace.
#
# Usage:
#   scripts/check-publishable.sh          # check staged files (pre-commit default)
#   scripts/check-publishable.sh --all    # check all tracked + untracked non-ignored files
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE="staged"
if [ "${1:-}" = "--all" ]; then
  MODE="all"
elif [ -n "${1:-}" ]; then
  echo "usage: $0 [--all]" >&2
  exit 2
fi

cd "$WS_ROOT"
export CHECK_PUBLISH_MODE="$MODE"
python3 - <<'PY'
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path.cwd()
mode = os.environ.get('CHECK_PUBLISH_MODE', 'staged')

if mode == 'all':
    files = subprocess.run(
        ['git', 'ls-files', '--cached', '--others', '--exclude-standard'],
        capture_output=True, text=True, check=True).stdout.splitlines()
else:
    files = subprocess.run(
        ['git', 'diff', '--cached', '--name-only', '--diff-filter=ACMR'],
        capture_output=True, text=True, check=True).stdout.splitlines()

files = sorted({f for f in files if f and (root / f).exists() and not (root / f).is_dir()})
if not files:
    print(f'publishable-check: no files to check ({mode})')
    sys.exit(0)

FORBIDDEN_EXT = {
    '.bin', '.fw', '.mbn', '.img', '.ipsw', '.dmg', '.aea', '.dbr', '.trustcache',
    '.kernelcache', '.efi', '.fd', '.dtb', '.o', '.a', '.cpo', '.macho', '.elf',
    '.dll', '.exe', '.pdb', '.so', '.dylib', '.log', '.im4p', '.im4m',
}
FORBIDDEN_PREFIXES = ('checkouts/', 'checkouts-ipados27/', 'inputs/', 'out/', 'build/', '.cache/', 'local/')
FORBIDDEN_NAMES = {'unixnu.local.toml', '.env.local'}
BINARY_MAGICS = [
    (b'\xcf\xfa\xed\xfe', 'Mach-O 64-bit'),
    (b'\xfe\xed\xfa\xcf', 'Mach-O 64-bit'),
    (b'\xce\xfa\xed\xfe', 'Mach-O 32-bit'),
    (b'\xfe\xed\xfa\xce', 'Mach-O 32-bit'),
    (b'\xca\xfe\xba\xbe', 'Mach-O universal/Java class'),
    (b'\xbe\xba\xfe\xca', 'Mach-O universal'),
    (b'\x7fELF', 'ELF'),
    (b'PK\x03\x04', 'ZIP/IPSW archive'),
    (b'\x1f\x8b\x08', 'gzip archive'),
    (b'bplist00', 'binary plist'),
]
SECRET_PATTERNS = [
    (re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----'), 'private key block'),
    (re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b'), 'GitHub token'),
    (re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'), 'GitHub fine-grained token'),
    (re.compile(r'\bAKIA[0-9A-Z]{16}\b'), 'AWS access key'),
    (re.compile(r'(?i)\b(?:serial|serial[-_]?number|mlb|rom|ecid|unique_chip_id)\s*=\s*"([^"\n]+)"'),
     'personal device identity'),
]
IDENTITY_KEYS = re.compile(
    r'(?i)(?:serial|serial[-_]?number|mlb|rom|ecid|unique_chip_id)')
PLACEHOLDER = re.compile(
    r'^(?:required|unknown|none|null|example|changeme|<[^>]*>|\*+|x+|0+|\.\.\.|""|"")$',
    re.I)
_gpl_id = 'GPL'
_spdx = 'SPDX-License-' + 'Identifier:'
_gnu = 'GNU ' + '(?:Lesser |Affero )?General Public License'
GPL_PATTERNS = [
    re.compile(_spdx + r'\s*.*\b(?:A?' + _gpl_id + '|' + _gpl_id + r')-?[0-9.]*\b', re.I),
    re.compile(_gnu, re.I),
]
CODE_EXT = {'.c', '.cc', '.cpp', '.cxx', '.h', '.hpp', '.S', '.s', '.m', '.mm',
            '.py', '.sh', '.patch', '.diff', '.mk', '.cmake'}
TEXT_EXT = CODE_EXT | {'.toml', '.json', '.json5', '.env', '.txt', '.yml', '.yaml'}

issues = []
for rel in files:
    path = root / rel
    lower = rel.lower()
    name = path.name

    for prefix in FORBIDDEN_PREFIXES:
        if rel.startswith(prefix):
            issues.append(f'{rel}: local/generated path must not be tracked (prefix {prefix})')
    if name in FORBIDDEN_NAMES:
        issues.append(f'{rel}: local secret config must not be tracked')
    ext = path.suffix.lower()
    if ext in FORBIDDEN_EXT:
        issues.append(f'{rel}: forbidden binary/firmware extension {ext}')

    data = path.read_bytes()
    if len(data) > 8 * 1024 * 1024:
        issues.append(f'{rel}: unusually large file ({len(data)} bytes); confirm no binary payload')
    for magic, kind in BINARY_MAGICS:
        if data.startswith(magic):
            issues.append(f'{rel}: binary content detected ({kind})')
            break

    # Only inspect reasonably small text files for secrets/licenses.
    if len(data) > 4 * 1024 * 1024:
        continue
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        issues.append(f'{rel}: non-UTF-8/binary content')
        continue

    if ext in TEXT_EXT or name.endswith('.gitmodules'):
        for pat, label in SECRET_PATTERNS:
            for match in pat.finditer(text):
                if label == 'personal device identity':
                    value = match.group(1).strip()
                    if PLACEHOLDER.match(value):
                        continue
                    # Shell variable references ($1, ${SERIAL}, ...) are not literals.
                    if value.startswith('$') or '${' in value:
                        continue
                    # Hex-looking serial/ECID values are real personal identifiers.
                    if not re.fullmatch(r'[0-9A-Fa-fx<\-\s]+', value) and not IDENTITY_KEYS.search(match.group(0)):
                        continue
                    issues.append(f'{rel}: {label} value {value[:24]!r} must stay local/untracked')
                else:
                    issues.append(f'{rel}: {label} pattern detected')

    if ext in CODE_EXT:
        for pat in GPL_PATTERNS:
            m = pat.search(text)
            if m:
                issues.append(f'{rel}: GPL license marker detected ({m.group(0)[:60]!r}); '
                              'hardware facts only, no GPL code')
                break

if issues:
    for issue in issues:
        print('BLOCK:', issue)
    print(f'publishable-check: FAIL ({len(issues)} issue(s))')
    sys.exit(1)
print(f'publishable-check: OK ({len(files)} files checked, {mode})')
PY
