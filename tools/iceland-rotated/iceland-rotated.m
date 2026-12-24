// SPDX-License-Identifier: BSD-2-Clause-Patent
// iceland-rotated: automatic display rotation for OnePlus Pad 3 Pro (OPD2513)
// on macOS 27.3. Adapted from the MonitorPanel runtime technique used by the
// reference sm8750-rotated agent (BSD-2-Clause-Patent), trimmed and wired to
// IcelandTelemetry's orientation-edge/orientation-seq and touch-rotation.
//
// Reads IcelandTelemetry's "orientation-seq" and "orientation-edge" (top, left,
// bottom, right, none), decides a rotation with settle/min-interval hysteresis,
// sets WindowServer's built-in display rotation through MonitorPanel's private
// MPDisplay -setOrientation:, reads it back with public CGDisplayRotation(), and
// writes the shown rotation to the touch driver via "touch-rotation". An optional
// rotation lock follows org.iceland.rotated Locked (inverted by ErhaiStatus).
// It also mirrors the ErhaiStatus charge-limit switch
// (org.iceland.power ChargeLimit80) into IcelandTelemetry "charge-limit-request"
// (80 when on, 0 when off); this sync runs even when rotation is disabled.
//
// Boot arguments (sysctl kern.bootargs):
//   iceland-rotate=0|1|2|3   default 3: 0 off, 1 observe, 2 rotate, 3 rotate+touch
//   iceland-rotate-map=T,L,B,R  degrees per edge (default 0,90,180,270)
//   iceland-rotate-settle=MS    default 600
//   iceland-rotate-interval=MS  default 1000
#import <Foundation/Foundation.h>
#include <CoreGraphics/CoreGraphics.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOMessage.h>
#include <ApplicationServices/ApplicationServices.h>
#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <notify.h>
#include <objc/message.h>
#include <objc/runtime.h>
#include <os/log.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <time.h>

#define APP "org.iceland.rotated"
#define PREFS_NOTIFICATION APP ".prefs"
#define TELEMETRY_CLASS "IcelandTelemetry"
#define EDGE_PROPERTY "orientation-edge"
#define SEQ_PROPERTY "orientation-seq"
#define TOUCH_PROPERTY "touch-rotation"
#define LOCK_DOMAIN "org.iceland.rotated"
#define LOCK_KEY "Locked"
#define CHARGE_DOMAIN "org.iceland.power"
#define CHARGE_KEY "ChargeLimit80"
#define CHARGE_NOTIFY "org.iceland.power.prefs"
#define CHARGE_PROPERTY "charge-limit-request"
#define CHARGE_LEVEL_PROPERTY "charge-limit-percent"
#define CHARGE_LEVEL_PCT 80

static os_log_t gLog;
static int gStderr, gLevel = 3, gRunning;
static int gSettleMs = 600, gIntervalMs = 1000;
static int gMapDeg[4] = {0, 90, 180, 270};
static uint64_t gEdgeSince, gLastChange, gNextAttempt, gBackoffMs = 1000;
static int gLastEdge = -2, gEdge = -1, gLastShown = -2, gAsked = -1;
static uint64_t gAskedAt;
static int gLocked;
static int gChargeSynced = -1;
static long gSeq = -1;

static void note(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void note(const char *fmt, ...)
{
    char line[600];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    os_log(gLog, "%{public}s", line);
    if (gStderr) fprintf(stderr, "iceland-rotated: %s\n", line);
}

static uint64_t nowMs(void)
{
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1000000;
}

static const char *edgeName(int edge)
{
    switch (edge) {
    case 0: return "top";
    case 1: return "left";
    case 2: return "bottom";
    case 3: return "right";
    default: return "none";
    }
}

static int edgeFromName(const char *s)
{
    if (!s) return -1;
    for (int e = 0; e < 4; ++e) if (!strcmp(s, edgeName(e))) return e;
    return -1;
}

static int validDeg(int d) { return d == 0 || d == 90 || d == 180 || d == 270; }

/* ---- boot args ---- */
static char gBootArgs[2048];
static void readBootArgs(void)
{
    size_t n = sizeof gBootArgs - 1;
    if (sysctlbyname("kern.bootargs", gBootArgs, &n, NULL, 0) != 0) n = 0;
    gBootArgs[n < sizeof gBootArgs ? n : sizeof gBootArgs - 1] = 0;
}
static const char *bootArg(const char *name, char *out, size_t cap)
{
    const size_t len = strlen(name);
    for (const char *p = gBootArgs; *p;) {
        while (*p == ' ') ++p;
        const char *word = p;
        while (*p && *p != ' ') ++p;
        const size_t n = (size_t)(p - word);
        if (n == len && !strncmp(word, name, len)) { snprintf(out, cap, "1"); return out; }
        if (n > len && !strncmp(word, name, len) && word[len] == '=') {
            size_t v = n - len - 1;
            if (v >= cap) v = cap - 1;
            memcpy(out, word + len + 1, v);
            out[v] = 0;
            return out;
        }
    }
    return NULL;
}
static long bootNumber(const char *name, long fallback, long lo, long hi)
{
    char v[64];
    if (!bootArg(name, v, sizeof v)) return fallback;
    char *end = NULL;
    const long n = strtol(v, &end, 0);
    if (end == v) return fallback;
    return n < lo ? lo : n > hi ? hi : n;
}
static void configure(void)
{
    char map[64];
    if (bootArg("iceland-rotate-map", map, sizeof map)) {
        int d[4], k = 0;
        for (char *p = map, *end; k < 4; ++k, p = end + 1) {
            d[k] = (int)strtol(p, &end, 10);
            if (end == p || !validDeg(d[k]) || (k < 3 && *end != ',')) break;
        }
        if (k == 4) for (int e = 0; e < 4; ++e) gMapDeg[e] = d[e];
        else note("bad iceland-rotate-map=%s, using 0,90,180,270", map);
    }
    gSettleMs = (int)bootNumber("iceland-rotate-settle", gSettleMs, 0, 10000);
    gIntervalMs = (int)bootNumber("iceland-rotate-interval", gIntervalMs, 0, 60000);
}

/* ---- display + MonitorPanel ---- */
static CGDirectDisplayID gDisplayOverride;
static CGDirectDisplayID panelDisplay(void)
{
    if (gDisplayOverride) return gDisplayOverride;
    CGDirectDisplayID ids[8];
    uint32_t n = 0;
    if (CGGetOnlineDisplayList(8, ids, &n) != kCGErrorSuccess) n = 0;
    for (uint32_t i = 0; i < n; ++i) if (CGDisplayIsBuiltin(ids[i])) return ids[i];
    static int told;
    if (!told++) note("no built-in display among %u online displays", n);
    return kCGNullDirectDisplay;
}
static int degreesShown(CGDirectDisplayID d)
{
    if (!d) return -1;
    const int deg = ((int)(CGDisplayRotation(d) + 0.5) % 360 + 360) % 360;
    return validDeg(deg) ? deg : -1;
}
static int onConsole(void)
{
    CFDictionaryRef s = CGSessionCopyCurrentDictionary();
    if (!s) return 1;
    CFBooleanRef b = (CFBooleanRef)CFDictionaryGetValue(s, kCGSessionOnConsoleKey);
    const int on = b && CFGetTypeID(b) == CFBooleanGetTypeID() && CFBooleanGetValue(b);
    CFRelease(s);
    return on;
}
static struct {
    int ready;
    char why[200];
    Class mgr, display;
    SEL shared, withID, can, get, set, sensor;
} gMp;
static int typesAre(Method m, const char *want)
{
    if (!m) return 0;
    const char *t = method_getTypeEncoding(m);
    char s[64];
    size_t k = 0;
    for (; t && *t && k + 1 < sizeof s; ++t) if (*t < '0' || *t > '9') s[k++] = *t;
    s[k] = 0;
    return !strcmp(s, want);
}
static void backendInit(void)
{
    if (!dlopen("/System/Library/PrivateFrameworks/MonitorPanel.framework/MonitorPanel", RTLD_LAZY)) {
        snprintf(gMp.why, sizeof gMp.why, "MonitorPanel does not load (%s)", dlerror());
        return;
    }
    gMp.mgr = objc_getClass("MPDisplayMgr");
    gMp.display = objc_getClass("MPDisplay");
    gMp.shared = sel_registerName("sharedMgr");
    gMp.withID = sel_registerName("displayWithID:");
    gMp.can = sel_registerName("canChangeOrientation");
    gMp.get = sel_registerName("orientation");
    gMp.set = sel_registerName("setOrientation:");
    gMp.sensor = sel_registerName("hasRotationSensor");
    const char *missing = !gMp.mgr ? "class MPDisplayMgr" : !gMp.display ? "class MPDisplay"
        : !typesAre(class_getClassMethod(gMp.mgr, gMp.shared), "@@:") ? "+[MPDisplayMgr sharedMgr] as @@:"
        : !typesAre(class_getInstanceMethod(gMp.mgr, gMp.withID), "@@:i") ? "-[MPDisplayMgr displayWithID:] as @@:i"
        : !typesAre(class_getInstanceMethod(gMp.display, gMp.can), "B@:") ? "-[MPDisplay canChangeOrientation] as B@:"
        : !typesAre(class_getInstanceMethod(gMp.display, gMp.get), "i@:") ? "-[MPDisplay orientation] as i@:"
        : !typesAre(class_getInstanceMethod(gMp.display, gMp.set), "v@:i") ? "-[MPDisplay setOrientation:] as v@:i"
        : NULL;
    if (missing) { snprintf(gMp.why, sizeof gMp.why, "MonitorPanel has no %s: no rotation", missing); return; }
    gMp.ready = 1;
    snprintf(gMp.why, sizeof gMp.why, "MonitorPanel MPDisplay -setOrientation:");
}
static id mpDisplay(CGDirectDisplayID d)
{
    if (!gMp.ready) return nil;
    id mgr = ((id (*)(Class, SEL))objc_msgSend)(gMp.mgr, gMp.shared);
    return mgr ? ((id (*)(id, SEL, int))objc_msgSend)(mgr, gMp.withID, (int)d) : nil;
}
static int mpBool(id display, SEL sel, int fallback)
{
    if (!display || !class_getInstanceMethod(object_getClass(display), sel) ||
        !typesAre(class_getInstanceMethod(object_getClass(display), sel), "B@:")) return fallback;
    return ((BOOL (*)(id, SEL))objc_msgSend)(display, sel) ? 1 : 0;
}
static int applyRotation(CGDirectDisplayID d, int degrees, char *why, size_t cap)
{
    if (!gMp.ready) { snprintf(why, cap, "%s", gMp.why); return 0; }
    id display = mpDisplay(d);
    if (!display) { snprintf(why, cap, "MonitorPanel has no display %#x", d); return 0; }
    if (!mpBool(display, gMp.can, 0)) { snprintf(why, cap, "canChangeOrientation NO"); return 0; }
    ((void (*)(id, SEL, int))objc_msgSend)(display, gMp.set, degrees);
    snprintf(why, cap, "asked");
    return 1;
}

/* ---- IOKit: IcelandTelemetry ---- */
static io_service_t gTelService;
static io_object_t gTelInterest;
static IONotificationPortRef gPort;
static io_iterator_t gTelMatch;

static int readNumber(io_service_t s, const char *key, long *out)
{
    if (!s) return 0;
    CFStringRef k = CFStringCreateWithCString(NULL, key, kCFStringEncodingUTF8);
    CFTypeRef v = k ? IORegistryEntryCreateCFProperty(s, k, kCFAllocatorDefault, 0) : NULL;
    int ok = 0;
    if (v && CFGetTypeID(v) == CFNumberGetTypeID()) ok = CFNumberGetValue((CFNumberRef)v, kCFNumberLongType, out);
    else if (v && CFGetTypeID(v) == CFBooleanGetTypeID()) *out = CFBooleanGetValue((CFBooleanRef)v), ok = 1;
    if (v) CFRelease(v);
    if (k) CFRelease(k);
    return ok;
}
static int readEdge(io_service_t s)
{
    if (!s) return -1;
    CFTypeRef v = IORegistryEntryCreateCFProperty(s, CFSTR(EDGE_PROPERTY), kCFAllocatorDefault, 0);
    int edge = -1;
    if (v && CFGetTypeID(v) == CFStringGetTypeID()) {
        char name[16];
        if (CFStringGetCString((CFStringRef)v, name, sizeof name, kCFStringEncodingUTF8)) edge = edgeFromName(name);
    }
    if (v) CFRelease(v);
    return edge;
}
static int pushTouch(int degrees)
{
    if (!gTelService) return 0;
    CFNumberRef n = CFNumberCreate(NULL, kCFNumberIntType, &degrees);
    kern_return_t kr = IORegistryEntrySetCFProperty(gTelService, CFSTR(TOUCH_PROPERTY), n);
    CFRelease(n);
    if (kr == KERN_SUCCESS) { note("touch rotation -> %d degrees", degrees); return 1; }
    note("touch rotation %d refused: %#x", degrees, kr);
    return 0;
}

static int pushChargeLimit(int pct)
{
    if (!gTelService) return 0;
    CFNumberRef n = CFNumberCreate(NULL, kCFNumberIntType, &pct);
    kern_return_t kr = IORegistryEntrySetCFProperty(gTelService, CFSTR(CHARGE_PROPERTY), n);
    CFRelease(n);
    if (kr == KERN_SUCCESS) { note("charge limit -> %d%%", pct); return 1; }
    note("charge limit %d refused: %#x", pct, kr);
    return 0;
}

/* Synchronize the ErhaiStatus ChargeLimit80 preference with IcelandTelemetry.
 * If the preference is unset, adopt the kernel's current charge-limit-percent
 * (for example from the charge-limit boot argument) so the UI matches boot state. */
static void syncChargeLimit(void)
{
    if (!gTelService) return;
    CFPreferencesAppSynchronize(CFSTR(CHARGE_DOMAIN));
    Boolean valid = false;
    int on = CFPreferencesGetAppBooleanValue(CFSTR(CHARGE_KEY), CFSTR(CHARGE_DOMAIN), &valid) && valid;
    if (!valid) {
        long current = 0;
        if (readNumber(gTelService, CHARGE_LEVEL_PROPERTY, &current) && current > 0) on = 1;
        CFPreferencesSetAppValue(CFSTR(CHARGE_KEY), on ? kCFBooleanTrue : kCFBooleanFalse, CFSTR(CHARGE_DOMAIN));
        CFPreferencesAppSynchronize(CFSTR(CHARGE_DOMAIN));
    }
    const int desired = on ? CHARGE_LEVEL_PCT : 0;
    long current = -1;
    const int have = readNumber(gTelService, CHARGE_LEVEL_PROPERTY, &current);
    if (desired == gChargeSynced && (!have || (int)current == desired)) return;
    if (pushChargeLimit(desired)) gChargeSynced = desired;
}

static void reloadPrefs(void)
{
    CFPreferencesAppSynchronize(CFSTR(LOCK_DOMAIN));
    Boolean valid = false;
    const int locked = CFPreferencesGetAppBooleanValue(CFSTR(LOCK_KEY), CFSTR(LOCK_DOMAIN), &valid) && valid;
    if (locked != gLocked) note("rotation lock %s", locked ? "on" : "off");
    gLocked = locked;
    syncChargeLimit();
}

static void policyTick(void)
{
    const uint64_t now = nowMs();
    if (gTelService) {
        long seq = -1;
        if (readNumber(gTelService, SEQ_PROPERTY, &seq) && seq != gSeq) {
            gSeq = seq;
            gEdge = readEdge(gTelService);
            if (gEdge != gLastEdge) {
                note("edge up: %s", edgeName(gEdge));
                gLastEdge = gEdge;
                gEdgeSince = now;
            }
        }
    }
    const CGDirectDisplayID d = panelDisplay();
    const int shown = degreesShown(d);
    if (shown != gLastShown && shown >= 0) {
        note("display %#x shows %d degrees", d, shown);
        gLastShown = shown;
        if (gLevel >= 3 && gAsked < 0) pushTouch(shown);
    }
    if (gAsked >= 0) {
        if (shown == gAsked) {
            gLastChange = now;
            gBackoffMs = 1000;
            if (gLevel >= 3) pushTouch(shown);
            gAsked = -1;
        } else if (now - gAskedAt > 3000) {
            note("rotation %d did not show in 3 s (shown %d)", gAsked, shown);
            gAsked = -1;
            gNextAttempt = now + gBackoffMs;
            if (gBackoffMs < 60000) gBackoffMs *= 2;
        }
    }
    const int awake = d && !CGDisplayIsAsleep(d);
    if (gLevel >= 2 && awake && onConsole() && !gLocked && gEdge >= 0 && gEdge == gLastEdge &&
        gAsked < 0 && shown >= 0 && now >= gNextAttempt && now >= gEdgeSince + (uint64_t)gSettleMs &&
        now >= gLastChange + (uint64_t)gIntervalMs) {
        const int want = gMapDeg[gEdge];
        if (want != shown) {
            char why[240];
            if (applyRotation(d, want, why, sizeof why)) {
                note("rotate %d -> %d degrees (%s): %s", shown, want, edgeName(gEdge), why);
                gAsked = want;
                gAskedAt = now;
            } else {
                note("rotate %d -> %d: %s", shown, want, why);
                gNextAttempt = now + gBackoffMs;
                if (gBackoffMs < 60000) gBackoffMs *= 2;
            }
        }
    }
}

static void telChanged(void)
{
    if (!gRunning) return;
    syncChargeLimit();
    policyTick();
}

static void telInterest(void *ctx, io_service_t service, natural_t type, void *argument)
{
    (void)service; (void)argument; (void)ctx;
    if (type == kIOMessageServiceIsTerminated) {
        if (gTelInterest) { IOObjectRelease(gTelInterest); gTelInterest = 0; }
        if (gTelService) { IOObjectRelease(gTelService); gTelService = 0; }
        note("%s went away", TELEMETRY_CLASS);
        return;
    }
    if (type == kIOMessageServicePropertyChange) telChanged();
}

static void telMatched(void *ctx, io_iterator_t iterator)
{
    (void)ctx;
    for (io_service_t s; (s = IOIteratorNext(iterator));) {
        if (gTelService) { IOObjectRelease(s); continue; }
        gTelService = s;
        IOServiceAddInterestNotification(gPort, s, kIOGeneralInterest, telInterest, NULL, &gTelInterest);
        note("found %s", TELEMETRY_CLASS);
        if (gRunning) telChanged();
    }
}

static void reconfigured(CGDirectDisplayID display, CGDisplayChangeSummaryFlags flags, void *ctx)
{
    (void)display; (void)ctx;
    if (!(flags & kCGDisplayBeginConfigurationFlag) && gRunning) policyTick();
}

/* ---- one-shot modes ---- */
static void probe(void)
{
    CGDirectDisplayID ids[8];
    uint32_t n = 0;
    if (CGGetOnlineDisplayList(8, ids, &n) != kCGErrorSuccess) n = 0;
    printf("iceland-rotated --probe: level %d (boot iceland-rotate=%ld), map %d/%d/%d/%d, settle %d ms, interval %d ms\n",
           gLevel, bootNumber("iceland-rotate", 3, 0, 3), gMapDeg[0], gMapDeg[1], gMapDeg[2], gMapDeg[3],
           gSettleMs, gIntervalMs);
    for (uint32_t i = 0; i < n; ++i) {
        const CGRect b = CGDisplayBounds(ids[i]);
        printf("  display %#x: vendor %#x model %#x%s, %.0fx%.0f points, rotation %.0f degrees, %s%s\n",
               ids[i], CGDisplayVendorNumber(ids[i]), CGDisplayModelNumber(ids[i]),
               CGDisplayIsBuiltin(ids[i]) ? " (built in)" : "", b.size.width, b.size.height,
               CGDisplayRotation(ids[i]), CGDisplayIsAsleep(ids[i]) ? "asleep" : "awake",
               ids[i] == CGMainDisplayID() ? ", main" : "");
    }
    const CGDirectDisplayID d = panelDisplay();
    printf("  panel display: %#x; backend: %s\n", d, gMp.why);
    long seq = -1;
    printf("  %s: %s, %s %s, %s %ld; lock %d\n", TELEMETRY_CLASS, gTelService ? "found" : "not found",
           EDGE_PROPERTY, edgeName(readEdge(gTelService)),
           SEQ_PROPERTY, readNumber(gTelService, SEQ_PROPERTY, &seq) ? seq : -1L, gLocked);
    printf("  session on console: %d\n", onConsole());
}

static int setOnce(int degrees, int touch)
{
    const CGDirectDisplayID d = panelDisplay();
    char why[240];
    const int before = degreesShown(d);
    if (!applyRotation(d, degrees, why, sizeof why)) {
        printf("iceland-rotated --set %d: display %#x at %d degrees: NOT asked: %s\n", degrees, d, before, why);
        return 1;
    }
    int shown = before;
    for (int i = 0; i < 30 && shown != degrees; ++i) {
        CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.1, false);
        shown = degreesShown(d);
    }
    printf("iceland-rotated --set %d: display %#x %d -> %d degrees: %s\n", degrees, d, before, shown,
           shown == degrees ? "shown" : "NOT shown in 3 s");
    if (touch) pushTouch(shown);
    return shown == degrees ? 0 : 1;
}

int main(int argc, char **argv)
{
    @autoreleasepool {
        gLog = os_log_create(APP, "agent");
        int doProbe = 0, set = -1, touch = 0, level = -1;
        for (int i = 1; i < argc; ++i) {
            if (!strcmp(argv[i], "--probe")) doProbe = 1;
            else if (!strcmp(argv[i], "--set") && i + 1 < argc) set = atoi(argv[++i]);
            else if (!strcmp(argv[i], "--touch")) touch = 1;
            else if (!strcmp(argv[i], "--level") && i + 1 < argc) level = atoi(argv[++i]);
            else if (!strcmp(argv[i], "--display") && i + 1 < argc) gDisplayOverride = (CGDirectDisplayID)strtoul(argv[++i], NULL, 0);
            else if (!strcmp(argv[i], "--stderr")) gStderr = 1;
            else {
                fprintf(stderr, "usage: iceland-rotated [--probe | --set DEGREES [--touch]] [--level N] [--display ID] [--stderr]\n");
                return 2;
            }
        }
        readBootArgs();
        gLevel = level >= 0 ? (level > 3 ? 3 : level) : (int)bootNumber("iceland-rotate", 3, 0, 3);
        configure();
        backendInit();
        gPort = IONotificationPortCreate(kIOMainPortDefault);
        CFRunLoopAddSource(CFRunLoopGetMain(), IONotificationPortGetRunLoopSource(gPort), kCFRunLoopDefaultMode);
        if (IOServiceAddMatchingNotification(gPort, kIOFirstMatchNotification, IOServiceMatching(TELEMETRY_CLASS),
                                             telMatched, NULL, &gTelMatch) == KERN_SUCCESS) {
            for (io_service_t s; (s = IOIteratorNext(gTelMatch));) {
                if (gTelService) { IOObjectRelease(s); continue; }
                gTelService = s;
                IOServiceAddInterestNotification(gPort, s, kIOGeneralInterest, telInterest, NULL, &gTelInterest);
            }
        }
        reloadPrefs();
        if (doProbe) { probe(); return 0; }
        if (set >= 0) {
            if (!validDeg(set)) { fprintf(stderr, "iceland-rotated: --set takes 0, 90, 180 or 270\n"); return 2; }
            return setOnce(set, touch);
        }
        if (!gLevel) note("iceland-rotate=0: rotation disabled, charge-limit preference sync active");
        const CGDirectDisplayID d = panelDisplay();
        id display = mpDisplay(d);
        note("start: level %d, map %d/%d/%d/%d, settle %d ms, interval %d ms; display %#x at %d degrees; backend %s (canChange %d); %s %s",
             gLevel, gMapDeg[0], gMapDeg[1], gMapDeg[2], gMapDeg[3], gSettleMs, gIntervalMs,
             d, degreesShown(d), gMp.why, mpBool(display, gMp.can, -1), TELEMETRY_CLASS,
             gTelService ? "found" : "not found");
        CFRunLoopTimerRef timer = CFRunLoopTimerCreateWithHandler(NULL, CFAbsoluteTimeGetCurrent() + 0.25, 0.25, 0, 0,
                                                                 ^(CFRunLoopTimerRef t) { (void)t; policyTick(); });
        CFRunLoopAddTimer(CFRunLoopGetMain(), timer, kCFRunLoopDefaultMode);
        CGDisplayRegisterReconfigurationCallback(reconfigured, NULL);
        signal(SIGHUP, SIG_IGN);
        dispatch_source_t hup = dispatch_source_create(DISPATCH_SOURCE_TYPE_SIGNAL, SIGHUP, 0, dispatch_get_main_queue());
        dispatch_source_set_event_handler(hup, ^{ reloadPrefs(); policyTick(); });
        dispatch_resume(hup);
        int token = 0;
        notify_register_dispatch(PREFS_NOTIFICATION, &token, dispatch_get_main_queue(), ^(int t) {
            (void)t; reloadPrefs(); policyTick();
        });
        int chargeToken = 0;
        notify_register_dispatch(CHARGE_NOTIFY, &chargeToken, dispatch_get_main_queue(), ^(int t) {
            (void)t; syncChargeLimit(); policyTick();
        });
        gRunning = 1;
        syncChargeLimit();
        policyTick();
        CFRunLoopRun();
    }
    return 0;
}
