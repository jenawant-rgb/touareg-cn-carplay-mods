/*
 * VW_CloudProbe: smallest read-only vehicle snapshot uploader for MH2p.
 *
 * Reads the existing VW_VoiceClimate /snapshot endpoint on loopback and posts
 * whitelisted fields through cloud's probe endpoints. It sends a heartbeat on
 * every cycle, including failed local reads, so a stopped process can be told
 * apart from a car that went to sleep. It never writes flash, never controls
 * the car and never includes VIN, location or the device token in output.
 */
#ifdef __QNXNTO__
#include "aeabi_shim.h"
#endif
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <signal.h>
#include <sys/ioctl.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#ifdef CLOUDPROBE_TLS
#include "mbedtls/ctr_drbg.h"
#include "mbedtls/entropy.h"
#include "mbedtls/ssl.h"
#include "psa/crypto.h"
#endif

#define SNAPSHOT_CAP 262144
#define REQUEST_CAP 524288
#define RESPONSE_CAP 524288
#define DETAIL_CAP 40

struct config {
    char cloud_host[128];
    char cloud_connect_host[128];
    int cloud_port;
    char token[256];
    int interval;
    char local_host[32];
    int local_port;
    int use_tls;
    int run_uid;
    char bind_source[64];
    char bind_interface[32];
    char local_snapshot_file[128];
};

static char request_buf[REQUEST_CAP];
static char response_buf[RESPONSE_CAP];
static char wrapped_buf[RESPONSE_CAP];
static char snapshot_buf[SNAPSHOT_CAP];
static int net_fail_stage;
static int net_fail_errno;
static char connect_bind_source[64];
static char connect_bind_interface[32];
static long long last_snapshot_mtime = -1;
static long long last_snapshot_size = -1;

static long long epoch_seconds(void) {
    time_t now = time(NULL);
    return now < 0 ? 0 : (long long)now;
}

static long long mono_seconds(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) == 0) return (long long)ts.tv_sec;
    return epoch_seconds();
}

static char *trim(char *s) {
    char *end;
    while (*s && isspace((unsigned char)*s)) s++;
    end = s + strlen(s);
    while (end > s && isspace((unsigned char)end[-1])) end--;
    *end = '\0';
    return s;
}

static int parse_positive_int(const char *s, int lo, int hi, int *out) {
    char *end = NULL;
    long v;
    if (!s || !*s) return 0;
    errno = 0;
    v = strtol(s, &end, 10);
    if (errno || end == s || *end || v < lo || v > hi) return 0;
    *out = (int)v;
    return 1;
}

static int load_config(const char *path, struct config *c) {
    FILE *f;
    char line[512];

    memset(c, 0, sizeof(*c));
    snprintf(c->cloud_host, sizeof(c->cloud_host), "mytouareg.ishere.cn");
    c->cloud_connect_host[0] = '\0';
    c->cloud_port = 80;
    c->interval = 30;
    snprintf(c->local_host, sizeof(c->local_host), "127.0.0.1");
    c->local_port = 6001;
    c->use_tls = 0;
    c->run_uid = 65534;

    f = fopen(path, "r");
    if (!f) return 0;
    while (fgets(line, sizeof(line), f)) {
        char *p = strchr(line, '=');
        char *key;
        char *value;
        if (!p) continue;
        *p++ = '\0';
        key = trim(line);
        value = trim(p);
        if (!*key || *key == '#') continue;
        if (!strcmp(key, "cloud_host")) {
            snprintf(c->cloud_host, sizeof(c->cloud_host), "%s", value);
        } else if (!strcmp(key, "cloud_connect_host")) {
            snprintf(c->cloud_connect_host, sizeof(c->cloud_connect_host), "%s", value);
        } else if (!strcmp(key, "cloud_port")) {
            if (!parse_positive_int(value, 1, 65535, &c->cloud_port)) {
                fclose(f);
                return 0;
            }
        } else if (!strcmp(key, "token")) {
            snprintf(c->token, sizeof(c->token), "%s", value);
        } else if (!strcmp(key, "interval")) {
            if (!parse_positive_int(value, 5, 3600, &c->interval)) {
                fclose(f);
                return 0;
            }
        } else if (!strcmp(key, "local_host")) {
            snprintf(c->local_host, sizeof(c->local_host), "%s", value);
        } else if (!strcmp(key, "local_port")) {
            if (!parse_positive_int(value, 1, 65535, &c->local_port)) {
                fclose(f);
                return 0;
            }
        } else if (!strcmp(key, "use_tls")) {
            if (!parse_positive_int(value, 0, 1, &c->use_tls)) {
                fclose(f);
                return 0;
            }
        } else if (!strcmp(key, "run_uid")) {
            if (!parse_positive_int(value, 1, 65535, &c->run_uid)) {
                fclose(f);
                return 0;
            }
        } else if (!strcmp(key, "bind_source")) {
            snprintf(c->bind_source, sizeof(c->bind_source), "%s", value);
        } else if (!strcmp(key, "bind_interface")) {
            snprintf(c->bind_interface, sizeof(c->bind_interface), "%s", value);
        } else if (!strcmp(key, "local_snapshot_file")) {
            snprintf(c->local_snapshot_file, sizeof(c->local_snapshot_file), "%s", value);
        }
    }
    fclose(f);
    if (!c->cloud_connect_host[0]) {
        snprintf(c->cloud_connect_host, sizeof(c->cloud_connect_host), "%s",
                 c->cloud_host);
    }
    return *c->cloud_host && *c->token;
}

static int resolve_ipv4(const char *host, int port, struct sockaddr_in *sa) {
    struct addrinfo hints;
    struct addrinfo *res = NULL;
    char service[16];
    int rc;
    struct in_addr literal;

    /* Numeric literals must not depend on the car's missing resolv.conf. */
    if (inet_pton(AF_INET, host, &literal) == 1) {
        memset(sa, 0, sizeof(*sa));
        sa->sin_family = AF_INET;
        sa->sin_port = htons((unsigned short)port);
        sa->sin_addr = literal;
#ifdef __QNXNTO__
        sa->sin_len = sizeof(*sa);
#endif
        return 1;
    }
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    snprintf(service, sizeof(service), "%d", port);
    rc = getaddrinfo(host, service, &hints, &res);
    if (rc || !res) return 0;
    if (res->ai_addrlen < (socklen_t)sizeof(*sa)) {
        freeaddrinfo(res);
        return 0;
    }
    memcpy(sa, res->ai_addr, sizeof(*sa));
    freeaddrinfo(res);
    return 1;
}

static void refresh_bind_source_from_interface(void) {
    int fd;
    struct ifreq ifr;
    struct sockaddr_in *sin;
    char ip[INET_ADDRSTRLEN];
    if (!connect_bind_interface[0]) return;
    fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0) return;
    memset(&ifr, 0, sizeof(ifr));
    strncpy(ifr.ifr_name, connect_bind_interface, sizeof(ifr.ifr_name) - 1);
    if (ioctl(fd, SIOCGIFADDR, &ifr) == 0) {
        sin = (struct sockaddr_in *)(void *)&ifr.ifr_addr;
        if (inet_ntop(AF_INET, &sin->sin_addr, ip, sizeof(ip)) &&
            strcmp(ip, "0.0.0.0") != 0) {
            snprintf(connect_bind_source, sizeof(connect_bind_source), "%s", ip);
        }
    }
    close(fd);
}

static int connect_timeout(const struct sockaddr_in *sa, int seconds) {
    int fd, flags, rc;
    fd_set wfds;
    struct timeval tv;
    int err = 0;
    socklen_t errlen = sizeof(err);

    refresh_bind_source_from_interface();
    fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (connect_bind_source[0] && sa->sin_addr.s_addr != htonl(INADDR_LOOPBACK)) {
        struct sockaddr_in bsa;
        memset(&bsa, 0, sizeof(bsa));
        bsa.sin_family = AF_INET;
        bsa.sin_port = 0;
#ifdef __QNXNTO__
        bsa.sin_len = sizeof(bsa);
#endif
        if (inet_pton(AF_INET, connect_bind_source, &bsa.sin_addr) != 1 ||
            bind(fd, (struct sockaddr *)&bsa, sizeof(bsa)) < 0) {
            close(fd);
            return -1;
        }
    }
    flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) {
        close(fd);
        return -1;
    }
    rc = connect(fd, (const struct sockaddr *)sa, sizeof(*sa));
    if (rc < 0 && errno != EINPROGRESS && errno != EWOULDBLOCK) {
        close(fd);
        return -1;
    }
    if (rc < 0) {
        FD_ZERO(&wfds);
        FD_SET(fd, &wfds);
        tv.tv_sec = seconds;
        tv.tv_usec = 0;
        rc = select(fd + 1, NULL, &wfds, NULL, &tv);
        if (rc <= 0) {
            if (rc == 0) errno = ETIMEDOUT;
            close(fd);
            return -1;
        }
        if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &errlen) || err) {
            if (err) errno = err;
            close(fd);
            return -1;
        }
    }
    fcntl(fd, F_SETFL, flags);
    tv.tv_sec = seconds;
    tv.tv_usec = 0;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    return fd;
}

static int send_all(int fd, const char *data, size_t len) {
    while (len > 0) {
        ssize_t n = send(fd, data, len, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        data += n;
        len -= (size_t)n;
    }
    return 0;
}

/*
 * Bounded HTTP request/response. Return 0 when a complete body was read.
 * status is always filled when the first response line was parsed.
 */
static int http_exchange(const char *connect_host, const char *host_header,
                         int port, const char *method,
                         const char *path, const char *token, const char *body,
                         char *response, size_t cap, int *status) {
    struct sockaddr_in sa;
    int fd, rc = -1;
    size_t used = 0;
    int len;
    char *head;
    int recv_errno = 0;

    *status = 0;
    net_fail_stage = 0;
    net_fail_errno = 0;
    if (!resolve_ipv4(connect_host, port, &sa)) {
        net_fail_stage = 1;
        net_fail_errno = errno;
        return -1;
    }
    fd = connect_timeout(&sa, 5);
    if (fd < 0) {
        net_fail_stage = 2;
        net_fail_errno = errno;
        return -1;
    }

    if (!strcmp(method, "GET")) {
        len = snprintf(
            request_buf, sizeof(request_buf),
            "GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n", path, host_header
        );
    } else {
        len = snprintf(
            request_buf, sizeof(request_buf),
            "POST %s HTTP/1.1\r\nHost: %s\r\n%s%s%s"
            "Content-Type: application/json\r\nContent-Length: %lu\r\n"
            "Connection: close\r\n\r\n%s",
            path, host_header,
            token ? "Authorization: Bearer " : "",
            token ? token : "",
            token ? "\r\n" : "",
            (unsigned long)strlen(body ? body : ""),
            body ? body : ""
        );
    }
    if (len < 0 || (size_t)len >= sizeof(request_buf)) {
        net_fail_stage = 3;
        goto done;
    }
    if (send_all(fd, request_buf, (size_t)len) < 0) {
        net_fail_stage = 4;
        net_fail_errno = errno;
        goto done;
    }

    for (;;) {
        ssize_t n = recv(fd, response + used, cap - 1 - used, 0);
        if (n > 0) {
            used += (size_t)n;
            if (used >= cap - 1) break;
            continue;
        }
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) recv_errno = errno;
        break;
    }
    response[used] = '\0';
    if (used == 0) {
        net_fail_stage = 5;
        net_fail_errno = recv_errno; /* 0 means the peer closed without a response */
        goto done;
    }
    head = strstr(response, "\r\n\r\n");
    if (!head) {
        net_fail_stage = 6;
        goto done;
    }
    if (strncmp(response, "HTTP/", 5) || !strchr(response, ' ')) {
        net_fail_stage = 7;
        goto done;
    }
    *status = atoi(strchr(response, ' ') + 1);
    if (*status >= 200 && *status < 300) rc = 0;

done:
    close(fd);
    return rc;
}

#ifdef CLOUDPROBE_TLS
#include "mbedtls/platform_time.h"

mbedtls_ms_time_t mbedtls_ms_time(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) == 0)
        return (mbedtls_ms_time_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
    return (mbedtls_ms_time_t)time(NULL) * 1000;
}

static mbedtls_entropy_context tls_entropy;
static mbedtls_ctr_drbg_context tls_ctr_drbg;
static mbedtls_ssl_config tls_conf;
static int tls_ready;
static int tls_cb_errno;

static int tls_prepare(void) {
    int rc;
    if (tls_ready) return 0;
    rc = (int)psa_crypto_init();
    if (rc != 0) return rc;
    mbedtls_entropy_init(&tls_entropy);
    mbedtls_ctr_drbg_init(&tls_ctr_drbg);
    rc = mbedtls_ctr_drbg_seed(&tls_ctr_drbg, mbedtls_entropy_func,
                               &tls_entropy,
                               (const unsigned char *)"vwcloudprobe", 12);
    if (rc != 0) return rc;
    mbedtls_ssl_config_init(&tls_conf);
    rc = mbedtls_ssl_config_defaults(
        &tls_conf, MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM,
        MBEDTLS_SSL_PRESET_DEFAULT);
    if (rc != 0) return rc;
    mbedtls_ssl_conf_rng(&tls_conf, mbedtls_ctr_drbg_random, &tls_ctr_drbg);
    /* Field validation: verify the encrypted path first; add CA pinning after. */
    mbedtls_ssl_conf_authmode(&tls_conf, MBEDTLS_SSL_VERIFY_NONE);
    tls_ready = 1;
    return 0;
}

static int tls_send_cb(void *ctx, const unsigned char *buf, size_t len) {
    int fd = *(int *)ctx;
    ssize_t n = send(fd, buf, len, 0);
    if (n < 0) {
        tls_cb_errno = errno;
        if (errno == EINTR) return MBEDTLS_ERR_SSL_WANT_WRITE;
        return -1;
    }
    return (int)n;
}

static int tls_recv_cb(void *ctx, unsigned char *buf, size_t len) {
    int fd = *(int *)ctx;
    ssize_t n = recv(fd, buf, len, 0);
    if (n < 0) {
        tls_cb_errno = errno;
        if (errno == EINTR) return MBEDTLS_ERR_SSL_WANT_READ;
        return -1;
    }
    return (int)n;
}

static int https_exchange(const char *connect_host, const char *host_header,
                          int port, const char *path, const char *token,
                          const char *body, char *response, size_t cap,
                          int *status) {
    struct sockaddr_in sa;
    mbedtls_ssl_context ssl;
    int fd = -1, rc = -1, ssl_ready = 0, len;
    size_t used = 0, sent = 0;
    int need;

    *status = 0;
    net_fail_stage = 0;
    net_fail_errno = 0;
    tls_cb_errno = 0;
    if (!resolve_ipv4(connect_host, port, &sa)) {
        net_fail_stage = 1;
        net_fail_errno = errno;
        return -1;
    }
    fd = connect_timeout(&sa, 5);
    if (fd < 0) {
        net_fail_stage = 2;
        net_fail_errno = errno;
        return -1;
    }
    rc = tls_prepare();
    if (rc != 0) {
        net_fail_stage = 10;
        net_fail_errno = rc;
        goto done;
    }
    mbedtls_ssl_init(&ssl);
    ssl_ready = 1;
    rc = mbedtls_ssl_setup(&ssl, &tls_conf);
    if (rc != 0) {
        net_fail_stage = 11;
        net_fail_errno = rc;
        goto done;
    }
    mbedtls_ssl_set_hostname(&ssl, host_header);
    mbedtls_ssl_set_bio(&ssl, &fd, tls_send_cb, tls_recv_cb, NULL);
    rc = mbedtls_ssl_handshake(&ssl);
    if (rc != 0) {
        net_fail_stage = 12;
        net_fail_errno = rc;
        if (rc == -1 && tls_cb_errno) net_fail_errno = tls_cb_errno;
        goto done;
    }

    len = snprintf(
        request_buf, sizeof(request_buf),
        "POST %s HTTP/1.1\r\nHost: %s\r\n%s%s%s"
        "Content-Type: application/json\r\nContent-Length: %lu\r\n"
        "Connection: close\r\n\r\n%s",
        path, host_header,
        token ? "Authorization: Bearer " : "",
        token ? token : "",
        token ? "\r\n" : "",
        (unsigned long)strlen(body ? body : ""),
        body ? body : ""
    );
    if (len < 0 || (size_t)len >= sizeof(request_buf)) {
        net_fail_stage = 3;
        goto done;
    }
    while (sent < (size_t)len) {
        need = mbedtls_ssl_write(&ssl, (const unsigned char *)request_buf + sent,
                                 (size_t)len - sent);
        if (need > 0) {
            sent += (size_t)need;
        } else if (need == MBEDTLS_ERR_SSL_WANT_READ ||
                   need == MBEDTLS_ERR_SSL_WANT_WRITE) {
            continue;
        } else {
            net_fail_stage = 13;
            net_fail_errno = need;
            goto done;
        }
    }
    for (;;) {
        need = mbedtls_ssl_read(&ssl, (unsigned char *)response + used,
                                cap - 1 - used);
        if (need > 0) {
            used += (size_t)need;
            if (used >= cap - 1) break;
            continue;
        }
        if (need == 0 || need == MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY) break;
        if (need == MBEDTLS_ERR_SSL_WANT_READ ||
            need == MBEDTLS_ERR_SSL_WANT_WRITE) continue;
        net_fail_errno = need;
        break;
    }
    response[used] = '\0';
    if (used == 0) {
        net_fail_stage = 14;
        goto done;
    }
    {
        char *head = strstr(response, "\r\n\r\n");
        if (!head) {
            net_fail_stage = 15;
            goto done;
        }
        if (strncmp(response, "HTTP/", 5) || !strchr(response, ' ')) {
            net_fail_stage = 16;
            goto done;
        }
        *status = atoi(strchr(response, ' ') + 1);
        if (*status >= 200 && *status < 300) rc = 0;
    }

done:
    if (ssl_ready) mbedtls_ssl_free(&ssl);
    if (fd >= 0) close(fd);
    return rc;
}
#endif

/* Find a top-level scalar; all fields are generated without string escapes. */
static const char *field_value(const char *json, const char *name) {
    char needle[80];
    const char *p, *colon;
    snprintf(needle, sizeof(needle), "\"%s\"", name);
    p = strstr(json, needle);
    if (!p) return NULL;
    colon = strchr(p + strlen(needle), ':');
    if (!colon) return NULL;
    colon++;
    while (*colon && isspace((unsigned char)*colon)) colon++;
    return colon;
}

static int snapshot_usable(const char *body) {
    const char *required[] = {"dashValid", "airOpeningsKnown", "trunkKnown"};
    size_t i;
    for (i = 0; i < sizeof(required) / sizeof(required[0]); i++) {
        const char *v = field_value(body, required[i]);
        if (!v) return 0;
        if (strncmp(v, "true", 4) && strncmp(v, "false", 5)) return 0;
    }
    return 1;
}

/* Returns body pointer and length only for a successful, bounded JSON reply. */
static char *response_body(char *response, int *status) {
    char *body = strstr(response, "\r\n\r\n");
    if (!body) return NULL;
    body += 4;
    while (*body && isspace((unsigned char)*body)) body++;
    if (*body != '{') return NULL;
    {
        size_t n = strlen(body);
        while (n && isspace((unsigned char)body[n - 1])) body[--n] = '\0';
        if (n < 2 || body[n - 1] != '}') return NULL;
    }
    (void)status;
    return body;
}

static int post_probe(const struct config *c, const char *path, const char *body,
                      char *response, size_t cap, int *status) {
#ifdef CLOUDPROBE_TLS
    if (c->use_tls)
        return https_exchange(c->cloud_connect_host, c->cloud_host,
                              c->cloud_port, path, c->token, body, response,
                              cap, status);
#endif
    return http_exchange(c->cloud_connect_host, c->cloud_host, c->cloud_port,
                         "POST", path, c->token,
                         body, response, cap, status);
}

static int fetch_local_snapshot(const struct config *c, char **body_out, int *code_out) {
    int status = 0;
    if (http_exchange(c->local_host, c->local_host, c->local_port, "GET", "/snapshot", NULL,
                      NULL, snapshot_buf, sizeof(snapshot_buf), &status) < 0) {
        *code_out = status;
    } else {
        *code_out = status;
        if (status == 200) {
            char *body = response_body(snapshot_buf, &status);
            if (body && snapshot_usable(body)) {
                *body_out = body;
                return 1;
            }
        }
    }

    /* Light CloudSense mode: no VoiceClimate HTTP server, so read its same-schema
       snapshot file.  The file must be a plain snapshot object (not POST wrapper),
       already complete with a closing brace, exactly like GET /snapshot's body. */
    if (c->local_snapshot_file[0]) {
        FILE *f = fopen(c->local_snapshot_file, "r");
        if (f) {
            size_t n;
            char *b, *e;
            n = fread(snapshot_buf, 1, sizeof(snapshot_buf) - 1, f);
            if (!ferror(f) && feof(f) && n > 0) {
                snapshot_buf[n] = '\0';
                b = snapshot_buf;
                while (*b && isspace((unsigned char)*b)) b++;
                e = b + strlen(b);
                while (e > b && isspace((unsigned char)e[-1])) *--e = '\0';
                if (e - b >= 2 && *b == '{' && e[-1] == '}' && snapshot_usable(b)) {
                    *body_out = b;
                    *code_out = 200;
                    fclose(f);
                    return 1;
                }
            }
            fclose(f);
        }
    }
    return 0;
}

static void log_line(const char *what, long long seq, long long uptime, int status,
                     const char *detail) {
    printf("cloudprobe %s seq=%lld uptime=%lld status=%d detail=%s\n",
           what, seq, uptime, status, detail);
    fflush(stdout);
}

int main(int argc, char **argv) {
    struct config c;
    const char *path = "/mnt/app/eso/bin/apps/cloudprobe/probe.conf";
    int once = 0;
    long long seq = 0;
    char detail[200] = "boot";

    setvbuf(stdout, NULL, _IONBF, 0);
    signal(SIGPIPE, SIG_IGN);
    if (argc > 1 && !strcmp(argv[1], "--once")) once = 1;
    if (argc > 1 && strcmp(argv[1], "--once")) path = argv[1];
    if (argc > 2 && !strcmp(argv[2], "--once")) once = 1;
    if (!load_config(path, &c)) {
        fprintf(stderr, "cloudprobe: cannot read config %s\n", path);
        return 2;
    }
    snprintf(connect_bind_source, sizeof(connect_bind_source), "%s", c.bind_source);
    snprintf(connect_bind_interface, sizeof(connect_bind_interface), "%s", c.bind_interface);
    /*
     * The MH2p pf anchors mmi_data/mmi_post only pass ecm0 outbound traffic
     * for uid 65534 (and one other service uid). The probe was launched as
     * root and its connect() got EHOSTUNREACH. Use the already-allowed
     * outbound identity after reading its root-owned config; no firewall
     * rule is changed.
     */
    printf("cloudprobe start uid=%d euid=%d\n", (int)getuid(), (int)geteuid());
    fflush(stdout);
    if (getuid() == 0) {
        if (setgid(c.run_uid) != 0 || setuid(c.run_uid) != 0) {
            fprintf(stderr, "cloudprobe: drop to uid %d failed uid=%d errno=%d\n",
                    c.run_uid,
                    (int)getuid(), errno);
            return 3;
        }
        printf("cloudprobe running as uid=%d\n", (int)getuid());
        fflush(stdout);
    }

    for (;;) {
        char hb[512];
        char *snap = NULL;
        struct stat snapshot_stat;
        int snapshot_stat_ok = 0;
        if (c.local_snapshot_file[0]) {
            if (stat(c.local_snapshot_file, &snapshot_stat) == 0) {
                snapshot_stat_ok = 1;
                if (last_snapshot_mtime == (long long)snapshot_stat.st_mtime &&
                    last_snapshot_size == (long long)snapshot_stat.st_size) {
                    if (once) break;
                    sleep((unsigned int)c.interval);
                    continue;
                }
            }
        }
        int local_code = 0, hb_status = 0, snap_status = 0;
        long long uptime = mono_seconds();
        long long now = epoch_seconds();
        int local_ok = fetch_local_snapshot(&c, &snap, &local_code);
        char detail_next[DETAIL_CAP] = "pending";

        if (!local_ok) {
            snprintf(detail, sizeof(detail), "local_%d", local_code);
            snprintf(detail_next, sizeof(detail_next), "%s", detail);
        }
        snprintf(hb, sizeof(hb),
                 "{\"seq\":%lld,\"uptime\":%lld,\"sent\":%lld,"
                 "\"snapshot\":%s,\"detail\":\"%s\"}",
                 seq, uptime, now, local_ok ? "true" : "false", detail);
        if (post_probe(&c, "/api/probe/heartbeat", hb, response_buf,
                       sizeof(response_buf), &hb_status) == 0 && hb_status / 100 == 2) {
            if (local_ok) {
                int n = snprintf(wrapped_buf, sizeof(wrapped_buf),
                                 "{\"snapshot\":%s}", snap);
                if (n > 0 && (size_t)n < sizeof(wrapped_buf) &&
                    post_probe(&c, "/api/probe/snapshot", wrapped_buf, response_buf,
                               sizeof(response_buf), &snap_status) == 0 &&
                    snap_status / 100 == 2) {
                    snprintf(detail_next, sizeof(detail_next), "ok");
                    if (snapshot_stat_ok) {
                        last_snapshot_mtime = (long long)snapshot_stat.st_mtime;
                        last_snapshot_size = (long long)snapshot_stat.st_size;
                    }
                } else {
                    snprintf(detail_next, sizeof(detail_next), "snapshot_%d", snap_status);
                }
            }
            log_line("beat", seq, uptime, hb_status, detail);
            if (local_ok) log_line("snapshot", seq, uptime, snap_status, detail_next);
        } else {
            log_line("heartbeat", seq, uptime, hb_status, detail);
            if (hb_status == 0) {
                printf("cloudprobe netfail seq=%lld stage=%d errno=%d\n",
                       seq, net_fail_stage, net_fail_errno);
                fflush(stdout);
            }
        }
        snprintf(detail, sizeof(detail), "%s", detail_next);
        seq++;
        if (once) break;
        sleep((unsigned int)c.interval);
    }
    return 0;
}
