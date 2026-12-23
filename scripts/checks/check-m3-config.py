#!/usr/bin/env python3
"""Phase M3 static gate (plan_macos.md Phase M3): Wi-Fi AWDL / Apple Account / AKS fixes.

Checks, in order:
  1. XNU 26C5035r profile wires macos-vmm-present-proc-filter.patch (vmm-hide) in its series.
  2. board.toml kernel_args carries awdl=1 and a valid vmm-hide list (<=255 bytes, no
     spaces/duplicates, required Apple Account / AirDrop daemons present); /defaults keeps
     vmm-present=1 for AMFI.
  3. board.toml [adt.root.string] carries only non-personal placeholders for serial / MLB
     (real values come from local/identity at build time) and no invalid ASCII `rom`.
  4. make-macos-data-seed.py installs the every-boot idempotent SecureToken helper
     (dscl append ;DisabledTags;SecureToken) and tags the initial user record; the
     upstream offline account test covers the helper and the tag.
  5. Wi-Fi M3 wiring: ShengEthernet.cpp implements awdl0 and keeps en0's built-in /
     primary interface properties and full sandbox grant list, build_wifi.py compiles
     WifiAwdl.cpp from the pinned sheng checkout, IcelandWifiNet/Runtime wire AWDL,
     wifi-hw-csum, link speed and board recovery, and Ath12kWifi source-controlled files
     provide AWDL + 70x fast-scan paths.
  6. Ath12kWifi/out checks (block-ack / TWT / HE / EHT generated copies) run whenever
     out/ exists, or strictly when --require-ath12k-out is passed; a clean checkout
     before build-ath12k-tuna.sh only needs the source-controlled checks.
     --allow-injected-identity accepts the build-time serial/MLB from local/identity.
"""
import os
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # macOS /usr/bin/python3 can be 3.9; re-exec Homebrew Python if present.
    for _py in ('/opt/homebrew/bin/python3', '/opt/homebrew/opt/python@3.14/bin/python3', '/usr/local/bin/python3'):
        if os.path.isfile(_py) and os.path.realpath(_py) != os.path.realpath(sys.executable):
            os.execv(_py, [_py, __file__] + sys.argv[1:])
    sys.exit('check-m3-config: Python >= 3.11 required (tomllib); run with /opt/homebrew/bin/python3')

ARGS = [a for a in sys.argv[1:]]
REQUIRE_ATH12K_OUT = '--require-ath12k-out' in ARGS
ALLOW_INJECTED_IDENTITY = '--allow-injected-identity' in ARGS
KNOWN_ARGS = {'--require-ath12k-out', '--allow-injected-identity'}
UNKNOWN_ARGS = [a for a in ARGS if a not in KNOWN_ARGS]

WS_ROOT = Path(__file__).resolve().parents[2]
UNIXNU = WS_ROOT / 'checkouts/UniXNU'
ICELAND = WS_ROOT / 'checkouts/UniXNU-iceland'
SHENG = WS_ROOT / 'checkouts/UniXNU-sheng'
ATH12K = SHENG / 'drivers/Ath12kWifi'
PROFILE_PATCH_DIR = UNIXNU / 'profiles/os/macos-27.3-26C5035r/patches/xnu-12377'

VMM_PATCH = 'macos-vmm-present-proc-filter.patch'
REQUIRED_HIDE = ('adid', 'fairplayd', 'fairplaydeviceidentityd', 'akd', 'corebrightnessd', 'apsd',
                 'identityservicesd', 'imagent', 'AirPlayXPCHelper', 'AirPlayUIAgent', 'sharingd',
                 'rapportd', 'ControlCenter', 'wifip2pd', 'Weather', 'WeatherWidget',
                 'bluetoothd', 'BlueTool', 'AppleIDSettings', 'accountsd', 'appleaccountd', 'cdpd')
NOT_HIDDEN = ('WindowServer', 'watchdogd', 'launchd', 'ControlCenterHelper', 'AirPlay Receiver')
PLACEHOLDERS = {'serial-number': '<local-serial>', 'mlb-serial-number': '<local-mlb>'}
SANDBOX_GRANT = ('airportd,sharingd,wifivelocityd,wifip2pd,rapportd,WiFiAgent,'
                 'networksetup,configd,ControlCenter,locationd')

failures = []
warnings = []


def fail(msg):
    failures.append(msg)
    print(f'  [FAIL] {msg}')


def ok(msg):
    print(f'  [OK]   {msg}')


def check_vmm_patch():
    print('==> 1. XNU vmm-hide patch (macos-vmm-present-proc-filter.patch)')
    series = PROFILE_PATCH_DIR.parent / 'xnu/series'
    patch = PROFILE_PATCH_DIR / VMM_PATCH
    if not patch.is_file():
        fail(f'{patch} missing')
        return
    if not series.is_file() or f'../xnu-12377/{VMM_PATCH}' not in series.read_text():
        fail(f'{VMM_PATCH} is not listed in {series}')
    else:
        ok('vmm-hide patch wired into the macOS 27.3 XNU series')
    text = patch.read_text()
    missing = [n for n in ('PE_parse_boot_arg_str("vmm-hide"', 'native_vmm_present_hidden_in_list',
                           'proc_best_name(req->p)') if n not in text]
    if missing:
        fail(f'{VMM_PATCH} lacks {missing}')
    else:
        ok('vmm-hide matcher exported and per-process (proc_best_name)')


def check_board():
    print('==> 2/3. board.toml boot args + identity placeholders')
    board_path = ICELAND / 'board.toml'
    if not board_path.is_file():
        fail(f'{board_path} missing')
        return
    before = len(failures)
    board = tomllib.loads(board_path.read_text())
    args = board.get('payload', {}).get('kernel_args', [])
    if 'awdl=1' not in args:
        fail('kernel_args lacks awdl=1 (awdl0 / AirDrop disabled)')
    else:
        ok('kernel_args enables awdl=1')
    vmm = [a for a in args if a.startswith('vmm-hide=')]
    if len(vmm) != 1:
        fail(f'expected exactly one vmm-hide= argument, got {len(vmm)}')
    else:
        value = vmm[0].split('=', 1)[1]
        names = value.split(',')
        if len(value) > 255:
            fail(f'vmm-hide value is {len(value)} bytes (>255; PE_parse_boot_arg_str truncates it)')
        elif ' ' in value or any(not (0 < len(n) <= 32) for n in names) or len(names) != len(set(names)):
            fail('vmm-hide has spaces, empty/overlong names, or duplicates')
        elif set(REQUIRED_HIDE) - set(names):
            fail(f'vmm-hide misses {sorted(set(REQUIRED_HIDE) - set(names))}')
        elif set(NOT_HIDDEN) & set(names):
            fail(f'vmm-hide must not hide {sorted(set(NOT_HIDDEN) & set(names))}')
        else:
            ok(f'vmm-hide valid: {len(names)} names, {len(value)}/255 bytes')
    if board.get('adt', {}).get('defaults', {}).get('u32', {}).get('vmm-present') != 1:
        fail('[adt.defaults.u32] vmm-present must stay 1 for AMFI (vmm-hide filters sysctl only)')
    else:
        ok('AMFI keeps /defaults/vmm-present=1')
    if 'icewifi_recover=1' not in args:
        warnings.append('icewifi_recover=1 not in kernel_args (board default is 1)')
        print('  [WARN] icewifi_recover=1 not in kernel_args (code default is 1)')
    root = board.get('adt', {}).get('root', {}).get('string', {})
    identity = None
    if ALLOW_INJECTED_IDENTITY:
        id_path = WS_ROOT / 'local/identity'
        if id_path.is_file():
            fields = id_path.read_text().split()
            if len(fields) >= 2:
                identity = {'serial-number': fields[0], 'mlb-serial-number': fields[1]}
    injected = False
    for key, placeholder in PLACEHOLDERS.items():
        value = root.get(key)
        if value == placeholder:
            continue
        if identity is not None and value == identity.get(key):
            injected = True
            continue
        fail(f'[adt.root.string] {key} must stay placeholder {placeholder!r} in Git (got {value!r}); '
             'run scripts/board-identity.sh --restore')
    if 'rom' in root:
        fail('[adt.root.string] must not emit an ASCII `rom` (macOS ignores ASCII /rom; keep the '
             '6-byte ROM in local/identity for a future CHRP NVRAM bank)')
    if len(failures) == before:
        if injected:
            ok('serial / MLB injected from local/identity for this build; no invalid ASCII root rom')
        else:
            ok('serial / MLB placeholders intact; no invalid ASCII root rom')
    for key in ('model-number', 'regulatory-model-number', 'region-info'):
        if key not in root:
            fail(f'[adt.root.string] missing {key}')
    if 'model-number' in root:
        ok('model-number / regulatory-model-number / region-info present')


def check_seed_script():
    print('==> 4. first-init SecureToken / AKS fix in make-macos-data-seed.py')
    for path in (UNIXNU / 'scripts/make-macos-data-seed.py',
                 UNIXNU / 'out/iceland/macos-27.3-26C5035r/iceland_macos/tree/scripts/make-macos-data-seed.py'):
        if not path.is_file():
            if 'out/iceland' not in str(path):
                fail(f'{path} missing')
            continue
        text = path.read_text()
        needles = ('com.iceland.firstinit', 'firstinit.sh', 'DisabledTags;SecureToken',
                   'add_first_init_securetoken', '/usr/bin/dscl . -append',
                   "'RunAtLoad': True", "'LaunchOnlyOnce': True")
        missing = [n for n in needles if n not in text]
        forbidden = [n for n in ('FIRSTINIT_MARKER', '$MARK', 'iceland-firstinit-securetoken') if n in text]
        label = 'assembled tree' if 'out/iceland' in str(path) else 'checkout'
        if missing:
            fail(f'{label} make-macos-data-seed.py lacks {missing}')
        elif forbidden:
            fail(f'{label} make-macos-data-seed.py still has one-shot marker logic: {forbidden}')
        else:
            ok(f'{label} make-macos-data-seed.py installs every-boot idempotent SecureToken fix')
    test_path = UNIXNU / 'tests/macos/test_seed_account.py'
    if not test_path.is_file():
        fail(f'{test_path} missing')
    else:
        ttext = test_path.read_text()
        if 'test_first_init_securetoken_helper' not in ttext or "'/bin/sh', '-n'" not in ttext:
            fail('test_seed_account.py lacks the offline first-init helper unit test')
        elif ';DisabledTags;SecureToken' not in ttext:
            fail('test_seed_account.py does not assert the initial user authentication_authority tag')
        else:
            ok('test_seed_account.py covers first-init script sh -n, plist and user auth tag')


def check_wifi_wiring():
    print('==> 5. Wi-Fi AWDL / fast-scan / WCN7860 M3 wiring')
    eth = (ICELAND / 'package/ShengEthernet.cpp').read_text()
    expected_eth = ('sheng_ethernet_awdl_attach', 'IO80211P2PInterface', 'IO80211VirtualInterfaceRole',
                    'interface->setProperty("IOBuiltin", kOSBooleanTrue)',
                    'interface->setProperty("IOPrimaryInterface", kOSBooleanTrue)',
                    f'"{SANDBOX_GRANT}"')
    missing = [n for n in expected_eth if n not in eth]
    if missing:
        fail(f'ShengEthernet.cpp lacks {missing}')
    elif eth.count('IOPrimaryInterface') < 2:
        fail('ShengEthernet.cpp must set IOPrimaryInterface on en0 in both attachToDataLinkLayer and start()')
    else:
        ok('ShengEthernet.cpp publishes awdl0; en0 keeps IOBuiltin/IOPrimaryInterface and the 10-daemon sandbox grant')
    bw = (ICELAND / 'package/wifi/build_wifi.py').read_text()
    if "sheng_pkg / 'WifiAwdl.cpp'" not in bw:
        fail('build_wifi.py does not compile sheng package/WifiAwdl.cpp')
    else:
        ok('build_wifi.py compiles WifiAwdl.cpp from pinned sheng checkout')
    legacy = (ICELAND / 'package/build-iceland-legacy-display.py').read_text()
    if 'WifiAwdlIoucRing.h' not in legacy or 'sheng_pkg' not in legacy:
        fail('build-iceland-legacy-display.py lacks sheng include path for ShengEthernet')
    else:
        ok('legacy build adds sheng include path for ShengEthernet.cpp')
    net = (ICELAND / 'package/wifi/IcelandWifiNet.cpp').read_text()
    expected_net = ('sheng_wifi_awdl_radio_power', 'nw_wifi_tx_packet_ex', 'wifi-hw-csum',
                    'sheng_ethernet_wifi_speed', 'iceland_wifi_net_power_on')
    missing = [n for n in expected_net if n not in net]
    if missing:
        fail(f'IcelandWifiNet.cpp lacks {missing}')
    else:
        ok('IcelandWifiNet.cpp wires AWDL power, wifi-hw-csum, link speed and user power state')
    rt = (ICELAND / 'package/wifi/IcelandWifiRuntime.cpp').read_text()
    expected_rt = ('sheng_wifi_awdl_start', 'icewifi_recover', 'sheng_wifi_awdl_sleep_quiesce',
                   'iceland_wifi_net_power_on', 'awdl start (wifi=%u)')
    missing = [n for n in expected_rt if n not in rt]
    if missing:
        fail(f'IcelandWifiRuntime.cpp lacks {missing}')
    elif 'awdl start (awdl=' in rt:
        fail('IcelandWifiRuntime.cpp still logs the wifi= mode as awdl=')
    else:
        try:
            block = rt.index('if (mode >= 3u) {')
            call = rt.index('sheng_wifi_awdl_start(st.mac)')
            end = rt.index('opd2513_ufs_heartbeat_flush(mode >= 3u', call)
            if not (block < call < end):
                raise ValueError
        except ValueError:
            fail('IcelandWifiRuntime.cpp starts awdl0 outside the mode>=3 en0 block')
        else:
            ok('IcelandWifiRuntime.cpp starts awdl0 only with en0, quiesces AWDL on PCIe stop, and checks user power')
    for name in ('WifiAwdl.cpp', 'WifiAwdlCore.h', 'WifiAwdlIoucRing.h', 'WifiLink.h'):
        if not (SHENG / 'package' / name).is_file():
            fail(f'sheng package missing {name}')
    if not failures:
        ok('pinned sheng package provides WifiAwdl middleware')
    # Source-controlled Ath12kWifi inputs are always required (clean clone before out/ exists).
    source_checks = [
        (ATH12K / 'include/nw_abi.h', 'nw_wifi_awdl_configure', 'AWDL ABI'),
        (ATH12K / 'tools/patches/ath12k-fast-scan-no-11d.patch', 'dwell_time_passive', '70x fast-scan patch'),
        (ATH12K / 'tools/sources.txt', 'src/nw_awdl_bridge.c', 'AWDL bridge source entry'),
        (ATH12K / 'src/nw_mainline.c', 'nw_wifi_tx_packet_ex', 'TX checksum helper'),
    ]
    missing = []
    for path, needle, label in source_checks:
        if not path.is_file():
            missing.append(f'{label} (missing {path.relative_to(WS_ROOT)})')
        elif needle not in path.read_text(errors='ignore'):
            missing.append(f'{label} (no {needle})')
    if missing:
        fail(f'Ath12kWifi source pin lacks: {", ".join(missing)}')
    else:
        ok('Ath12kWifi source-controlled pin carries AWDL + 70x fast scan + checksum helpers')
    # Generated sources (out/) appear only after build-ath12k-tuna.sh; validate strictly when present
    # or when --require-ath12k-out is passed (post-build gate).
    out_checks = [
        (ATH12K / 'out/ath12k-src/mac.c', 'ath12k_mac_op_ampdu_action', 'block-ack (ADDBA) path'),
        (ATH12K / 'out/ath12k-src/wmi.c', 'ath12k_wmi_send_twt_enable_cmd', 'TWT enable path'),
        (ATH12K / 'out/mac80211/he.c', 'ieee80211_', 'HE (802.11ax) helper'),
        (ATH12K / 'out/mac80211/eht.c', 'ieee80211_', 'EHT (802.11be) helper'),
    ]
    out_exists = (ATH12K / 'out/ath12k-src').is_dir() or (ATH12K / 'out/mac80211').is_dir()
    if not out_exists and not REQUIRE_ATH12K_OUT:
        print('  [SKIP] Ath12kWifi/out not generated yet (run ./scripts/build-ath12k-tuna.sh); '
              'post-build --require-ath12k-out validates block-ack/TWT/HE/EHT')
        return
    if not out_exists and REQUIRE_ATH12K_OUT:
        fail('Ath12kWifi/out missing (--require-ath12k-out): run ./scripts/build-ath12k-tuna.sh first')
        return
    missing = []
    for path, needle, label in out_checks:
        if not path.is_file():
            missing.append(f'{label} (missing {path.relative_to(WS_ROOT)})')
        elif needle not in path.read_text(errors='ignore'):
            missing.append(f'{label} (no {needle})')
    if missing:
        fail(f'Ath12kWifi out pin lacks: {", ".join(missing)}')
    else:
        ok('Ath12kWifi/out carries block-ack + TWT + HE/EHT source paths')


def main():
    print('Phase M3 static gate: Wi-Fi 7/AirDrop + Apple Account vmm-hide + AKS first-init')
    if UNKNOWN_ARGS:
        fail(f'unknown arguments: {UNKNOWN_ARGS}')
    check_vmm_patch()
    check_board()
    check_seed_script()
    check_wifi_wiring()
    print('')
    if failures:
        print(f'M3 gate: FAIL ({len(failures)} failure(s))')
        return 1
    if warnings:
        print(f'M3 gate: PASS with {len(warnings)} warning(s)')
    else:
        print('M3 gate: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
