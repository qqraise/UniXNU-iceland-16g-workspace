/* SPDX-License-Identifier: BSD-2-Clause-Patent */
/* Minimal read-only HTTP log server inside iPadOS 27 (port 8099).
 *
 * Endpoints:
 *   GET /klog          Live 512 KiB kernel/driver ring via sysctl kern.opd2513_log
 *   GET /klog?tail=N   Last N bytes of kern.opd2513_log
 *   GET /status        Kernel uname, uptime, and AF_INET interface addresses
 *   GET /syslog        Output of `/usr/bin/log show --last <1m|2m|5m|10m> --style compact`
 */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <netinet/in.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/sysctl.h>
#include <sys/time.h>
#include <sys/utsname.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

#define LOGD_PORT 8099
#define MAX_KLOG_BYTES (512u * 1024u)
#define MAX_SYSLOG_BYTES (512u * 1024u)

static void send_all(int fd, const void *buf, size_t len) {
    const unsigned char *p = (const unsigned char *)buf;
    while (len > 0) {
        ssize_t n = send(fd, p, len, 0);
        if (n <= 0) {
            if (n < 0 && errno == EINTR) continue;
            break;
        }
        p += (size_t)n;
        len -= (size_t)n;
    }
}

static void send_response(int fd, const char *status, const char *body, size_t body_len) {
    char hdr[256];
    int hlen = snprintf(hdr, sizeof(hdr),
        "HTTP/1.0 %s\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "Content-Length: %zu\r\n"
        "Connection: close\r\n\r\n",
        status, body_len);
    if (hlen > 0) send_all(fd, hdr, (size_t)hlen);
    if (body && body_len > 0) send_all(fd, body, body_len);
}

static void handle_klog(int fd, const char *query) {
    size_t len = 0;
    if (sysctlbyname("kern.opd2513_log", NULL, &len, NULL, 0) != 0) {
        char msg[128];
        int n = snprintf(msg, sizeof(msg), "sysctl kern.opd2513_log failed: errno=%d\n", errno);
        send_response(fd, "500 Internal Server Error", msg, n > 0 ? (size_t)n : 0);
        return;
    }
    if (len == 0) {
        send_response(fd, "200 OK", "", 0);
        return;
    }
    if (len > MAX_KLOG_BYTES) len = MAX_KLOG_BYTES;
    char *buf = (char *)malloc(len);
    if (!buf) {
        send_response(fd, "500 Internal Server Error", "out of memory\n", 14);
        return;
    }
    size_t got = len;
    if (sysctlbyname("kern.opd2513_log", buf, &got, NULL, 0) != 0 && errno != ENOMEM) {
        char msg[128];
        int n = snprintf(msg, sizeof(msg), "sysctl read kern.opd2513_log failed: errno=%d\n", errno);
        free(buf);
        send_response(fd, "500 Internal Server Error", msg, n > 0 ? (size_t)n : 0);
        return;
    }
    if (got > len) got = len;
    size_t off = 0;
    if (query) {
        const char *tp = strstr(query, "tail=");
        if (tp) {
            unsigned long tail = strtoul(tp + 5, NULL, 10);
            if (tail > 0 && tail < got) off = got - tail;
        }
    }
    send_response(fd, "200 OK", buf + off, got - off);
    free(buf);
}

static void handle_status(int fd) {
    char out[4096];
    size_t pos = 0;
    struct utsname u;
    memset(&u, 0, sizeof(u));
    if (uname(&u) == 0) {
        int n = snprintf(out + pos, sizeof(out) - pos,
            "sysname=%s\nrelease=%s\nversion=%s\nmachine=%s\n",
            u.sysname, u.release, u.version, u.machine);
        if (n > 0) pos += (size_t)n < sizeof(out) - pos ? (size_t)n : sizeof(out) - pos - 1;
    }
    struct timeval bt, now;
    size_t btsize = sizeof(bt);
    if (sysctlbyname("kern.boottime", &bt, &btsize, NULL, 0) == 0 && gettimeofday(&now, NULL) == 0) {
        long up = (long)(now.tv_sec - bt.tv_sec);
        int n = snprintf(out + pos, sizeof(out) - pos, "uptime_sec=%ld\n", up);
        if (n > 0) pos += (size_t)n < sizeof(out) - pos ? (size_t)n : sizeof(out) - pos - 1;
    }
    struct ifaddrs *ifap = NULL;
    if (getifaddrs(&ifap) == 0) {
        for (struct ifaddrs *ifa = ifap; ifa && pos + 96 < sizeof(out); ifa = ifa->ifa_next) {
            if (!ifa->ifa_addr || ifa->ifa_addr->sa_family != AF_INET) continue;
            struct sockaddr_in *sin = (struct sockaddr_in *)ifa->ifa_addr;
            char addr[INET_ADDRSTRLEN] = "";
            if (inet_ntop(AF_INET, &sin->sin_addr, addr, sizeof(addr))) {
                int n = snprintf(out + pos, sizeof(out) - pos, "if=%s addr=%s\n", ifa->ifa_name, addr);
                if (n > 0) pos += (size_t)n < sizeof(out) - pos ? (size_t)n : sizeof(out) - pos - 1;
            }
        }
        freeifaddrs(ifap);
    }
    send_response(fd, "200 OK", out, pos);
}

static const char *pick_last_window(const char *query) {
    if (!query) return "2m";
    const char *lp = strstr(query, "last=");
    if (!lp) return "2m";
    lp += 5;
    if (strncmp(lp, "10m", 3) == 0 && (lp[3] == '\0' || lp[3] == '&')) return "10m";
    if (strncmp(lp, "5m", 2) == 0 && (lp[2] == '\0' || lp[2] == '&')) return "5m";
    if (strncmp(lp, "2m", 2) == 0 && (lp[2] == '\0' || lp[2] == '&')) return "2m";
    if (strncmp(lp, "1m", 2) == 0 && (lp[2] == '\0' || lp[2] == '&')) return "1m";
    return "2m";
}

static void handle_syslog(int fd, const char *query) {
    const char *last = pick_last_window(query);
    int pfd[2];
    if (pipe(pfd) != 0) {
        send_response(fd, "500 Internal Server Error", "pipe failed\n", 12);
        return;
    }
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_adddup2(&fa, pfd[1], STDOUT_FILENO);
    posix_spawn_file_actions_adddup2(&fa, pfd[1], STDERR_FILENO);
    posix_spawn_file_actions_addclose(&fa, pfd[0]);
    posix_spawn_file_actions_addclose(&fa, pfd[1]);
    int devnull = open("/dev/null", O_RDONLY);
    if (devnull >= 0) {
        posix_spawn_file_actions_adddup2(&fa, devnull, STDIN_FILENO);
        posix_spawn_file_actions_addclose(&fa, devnull);
    }

    char *argv[] = {
        (char *)"/usr/bin/log",
        (char *)"show",
        (char *)"--last",
        (char *)last,
        (char *)"--style",
        (char *)"compact",
        NULL
    };
    pid_t pid = -1;
    int rc = posix_spawn(&pid, "/usr/bin/log", &fa, NULL, argv, environ);
    posix_spawn_file_actions_destroy(&fa);
    if (devnull >= 0) close(devnull);
    close(pfd[1]);
    if (rc != 0) {
        close(pfd[0]);
        char msg[128];
        int n = snprintf(msg, sizeof(msg), "/usr/bin/log unavailable: rc=%d\n", rc);
        send_response(fd, "503 Service Unavailable", msg, n > 0 ? (size_t)n : 0);
        return;
    }

    char *buf = (char *)malloc(MAX_SYSLOG_BYTES);
    if (!buf) {
        close(pfd[0]);
        int st = 0;
        waitpid(pid, &st, 0);
        send_response(fd, "500 Internal Server Error", "out of memory\n", 14);
        return;
    }
    size_t used = 0;
    while (used < MAX_SYSLOG_BYTES) {
        ssize_t n = read(pfd[0], buf + used, MAX_SYSLOG_BYTES - used);
        if (n <= 0) {
            if (n < 0 && errno == EINTR) continue;
            break;
        }
        used += (size_t)n;
    }
    close(pfd[0]);
    int st = 0;
    waitpid(pid, &st, 0);
    send_response(fd, "200 OK", buf, used);
    free(buf);
}

static void handle_client(int fd) {
    struct timeval tv = { 5, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));

    char req[1024];
    ssize_t n = recv(fd, req, sizeof(req) - 1, 0);
    if (n <= 0) return;
    req[n] = '\0';

    if (strncmp(req, "GET ", 4) != 0) {
        send_response(fd, "405 Method Not Allowed", "only GET supported\n", 19);
        return;
    }
    char *target = req + 4;
    char *sp = strchr(target, ' ');
    if (sp) *sp = '\0';
    char *query = strchr(target, '?');
    if (query) {
        *query = '\0';
        query++;
    }

    if (strcmp(target, "/klog") == 0) {
        handle_klog(fd, query);
    } else if (strcmp(target, "/status") == 0) {
        handle_status(fd);
    } else if (strcmp(target, "/syslog") == 0) {
        handle_syslog(fd, query);
    } else {
        send_response(fd, "404 Not Found", "endpoints: /klog /klog?tail=N /status /syslog?last=2m\n", 54);
    }
}

int main(void) {
    signal(SIGPIPE, SIG_IGN);
    int srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv < 0) return 1;
    int yes = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(LOGD_PORT);

    if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) != 0) return 2;
    if (listen(srv, 8) != 0) return 3;

    for (;;) {
        int cfd = accept(srv, NULL, NULL);
        if (cfd < 0) {
            if (errno == EINTR) continue;
            usleep(100000);
            continue;
        }
        handle_client(cfd);
        close(cfd);
    }
}
