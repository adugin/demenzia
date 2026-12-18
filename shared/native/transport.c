#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include "cert_policy.h"

#if OPENSSL_VERSION_NUMBER < 0x30500000L
#error OpenSSL 3.5 or later required
#endif

#define MTU 1360
#define REQUIRE(x) do { if (!(x)) { \
    fprintf(stderr, "Transport failure at line %d\n", __LINE__); \
    ERR_print_errors_fp(stderr); exit(1); } } while (0)

static uint16_t length(const unsigned char *p) {
    return ((unsigned)p[0] << 8) | p[1];
}

static time_t now(void) {
    struct timespec t;
    REQUIRE(clock_gettime(CLOCK_BOOTTIME, &t) == 0);
    return t.tv_sec;
}

/* One authenticated IPv4 peer per interface. The inner address is fixed
 * by provisioning, never learned from an incoming packet. */
static bool valid(const unsigned char *p, size_t n, bool from_client, uint32_t ip) {
    if (n < 20 || n > MTU || p[0] >> 4 != 4 || (p[0] & 15) < 5 ||
        (p[0] & 15) * 4u > n || length(p + 2) != n)
        return false;
    return !memcmp(p + (from_client ? 12 : 16), &ip, sizeof(ip));
}

static short retry_event(SSL *ssl, int result) {
    int error = SSL_get_error(ssl, result);
    REQUIRE(error == SSL_ERROR_WANT_READ || error == SSL_ERROR_WANT_WRITE);
    return error == SSL_ERROR_WANT_READ ? POLLIN : POLLOUT;
}

static void relay(SSL *ssl, int tun, bool server, uint32_t ip) {
    int fd = SSL_get_fd(ssl);
    REQUIRE(fcntl(fd, F_SETFL, O_NONBLOCK) == 0);
    REQUIRE(fcntl(tun, F_SETFL, O_NONBLOCK) == 0);
    unsigned char in[MTU+2], out[MTU+3];
    size_t have = 0, want = 2, queued = 0;
    short retry_write = 0;
    bool reading_needs_write = false;
    time_t rx = now(), tx = rx;
    for (;;) {
        time_t t = now();
        REQUIRE(t - rx < 60 && t - tx < 60);
        if (!queued && t - tx >= 15) {
            out[0] = out[1] = 0;
            queued = 2;
        }
        /* A retry keeps its exact buffer, offset and length. Backpressure on
         * TUN stops TLS input until the pending datagram has been written. */
        bool deliver = have == want;
        short interest = (deliver ? 0 : POLLIN) | (queued ? POLLOUT : 0);
        if (retry_write) interest = retry_write;
        if (reading_needs_write) interest = POLLOUT;
        bool buffered = (interest & POLLIN) && !retry_write && SSL_pending(ssl) > 0;
        struct pollfd fds[] = {
            {fd, interest, 0},
            {tun, (queued ? 0 : POLLIN) | (deliver ? POLLOUT : 0), 0},
            {STDIN_FILENO, POLLIN, 0}
        };
        int rc = poll(fds, 3, buffered ? 0 : 1000);
        if (rc < 0 && errno == EINTR) continue;
        REQUIRE(rc >= 0);
        if (fds[2].revents) return;
        REQUIRE(!((fds[0].revents | fds[1].revents) & (POLLHUP | POLLERR | POLLNVAL)));
        if (deliver && (fds[1].revents & POLLOUT)) {
            ssize_t w = write(tun, in+2, want-2);
            if (w < 0) {
                REQUIRE(errno == EAGAIN || errno == EINTR);
            } else {
                REQUIRE(w == (ssize_t)want-2);
                have = 0;
                want = 2;
            }
        }
        if (!queued && (fds[1].revents & POLLIN)) {
            ssize_t n = read(tun, out+2, MTU+1);
            if (n < 0) REQUIRE(errno == EAGAIN || errno == EINTR);
            if (n > 0 && valid(out+2, n, !server, ip)) {
                out[0] = n >> 8;
                out[1] = n & 255;
                queued = 2 + n;
            }
        }
        short socket_events = fds[0].revents;
        if (retry_write && !(socket_events & retry_write)) continue;
        if (!reading_needs_write && queued && (retry_write || (socket_events & POLLOUT))) {
            ERR_clear_error();
            int n = SSL_write(ssl, out, (int)queued);
            if (n <= 0) {
                retry_write = retry_event(ssl, n);
                continue;
            }
            REQUIRE((size_t)n == queued);
            queued = 0;
            retry_write = 0;
            tx = now();
        }
        if (have == want) continue;
        if (reading_needs_write ? !(socket_events & POLLOUT) :
            (!(socket_events & POLLIN) && !SSL_pending(ssl))) continue;
        ERR_clear_error();
        int n = SSL_read(ssl, in + have, (int)(want - have));
        if (n <= 0) {
            if (SSL_get_error(ssl, n) == SSL_ERROR_ZERO_RETURN) {
                REQUIRE(have == 0);
                return;
            }
            reading_needs_write = retry_event(ssl, n) == POLLOUT;
            continue;
        }
        reading_needs_write = false;
        have += n;
        if (have == 2) {
            want = 2 + length(in);
            REQUIRE(want <= sizeof(in));
        }
        if (have == want) {
            if (want == 2) have = 0; /* heartbeat */
            else REQUIRE(valid(in+2, want-2, server, ip));
            rx = now();
        }
    }
}

/* No device descriptor exists in an unadmitted TLS process. */
static int receive_tun(void) {
    char command;
    union { struct cmsghdr align; char data[CMSG_SPACE(sizeof(int))]; } control;
    struct iovec iov = {.iov_base = &command, .iov_len = 1};
    struct msghdr msg = {.msg_iov = &iov, .msg_iovlen = 1,
                         .msg_control = control.data, .msg_controllen = sizeof(control.data)};
    REQUIRE(recvmsg(STDIN_FILENO, &msg, MSG_CMSG_CLOEXEC) == 1 && command == 'G');
    REQUIRE(!(msg.msg_flags & (MSG_TRUNC | MSG_CTRUNC)));
    struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
    REQUIRE(c && c->cmsg_level == SOL_SOCKET && c->cmsg_type == SCM_RIGHTS &&
            c->cmsg_len == CMSG_LEN(sizeof(int)) && !CMSG_NXTHDR(&msg, c));
    int fd;
    memcpy(&fd, CMSG_DATA(c), sizeof(fd));
    return fd;
}

#define MAX_PEM 16384
static BIO *load_pem(FILE *stream, unsigned char *buf) {
    unsigned char header[2];
    REQUIRE(fread(header, 1, sizeof(header), stream) == sizeof(header));
    size_t size = length(header);
    REQUIRE(size > 0 && size <= MAX_PEM && fread(buf, 1, size, stream) == size);
    BIO *record = BIO_new_mem_buf(buf, (int)size);
    REQUIRE(record);
    return record;
}

/* All credential and suite checks run before any TLS I/O. */
static SSL_CTX *session_context(const char *suite, const char *group, bool server,
                                int credentials, X509 **pinned) {
    bool pq = strcmp(group, "-") != 0;
    int slot = pq ? (!strcmp(group, "SecP384r1MLKEM1024") ? 3 : 1) :
                    (!strcmp(suite, "GOST2012-KUZNYECHIK-KUZNYECHIKOMAC") ? 4 : 5);
    int version = pq ? TLS1_3_VERSION : TLS1_2_VERSION;
    REQUIRE(OPENSSL_init_ssl(OPENSSL_INIT_LOAD_CONFIG, NULL));
    SSL_CTX *ctx = SSL_CTX_new(TLS_method());
    REQUIRE(ctx && SSL_CTX_set_min_proto_version(ctx, version) &&
            SSL_CTX_set_max_proto_version(ctx, version));
    SSL_CTX_set_options(ctx, SSL_OP_NO_COMPRESSION | SSL_OP_NO_RENEGOTIATION | SSL_OP_NO_TICKET);
    SSL_CTX_set_session_cache_mode(ctx, SSL_SESS_CACHE_OFF);
    REQUIRE(SSL_CTX_set_num_tickets(ctx, 0));
    if (pq) {
        REQUIRE(!strcmp(suite, "TLS_AES_256_GCM_SHA384"));
        REQUIRE(!strcmp(group, "SecP384r1MLKEM1024") || !strcmp(group, "X25519MLKEM768"));
        REQUIRE(SSL_CTX_set1_sigalgs_list(ctx, "ecdsa_secp384r1_sha384"));
        REQUIRE(SSL_CTX_set_ciphersuites(ctx, suite));
        REQUIRE(SSL_CTX_set1_groups_list(ctx, group));
    } else {
        REQUIRE(!strcmp(suite, "GOST2012-KUZNYECHIK-KUZNYECHIKOMAC") ||
                !strcmp(suite, "GOST2012-MAGMA-MAGMAOMAC"));
        REQUIRE(SSL_CTX_set_cipher_list(ctx, suite));
    }
    FILE *stream = fdopen(credentials, "rb");
    REQUIRE(stream && setvbuf(stream, NULL, _IONBF, 0) == 0);
    unsigned char buf[MAX_PEM];
    BIO *bio = load_pem(stream, buf);
    X509 *local = PEM_read_bio_X509(bio, NULL, NULL, NULL);
    BIO_free(bio);
    bio = load_pem(stream, buf);
    EVP_PKEY *key = PEM_read_bio_PrivateKey(bio, NULL, NULL, "");
    BIO_free(bio);
    OPENSSL_cleanse(buf, sizeof(buf));
    bio = load_pem(stream, buf);
    X509 *peer = PEM_read_bio_X509(bio, NULL, NULL, NULL);
    BIO_free(bio);
    REQUIRE(fgetc(stream) == EOF && !ferror(stream));
    fclose(stream);
    REQUIRE(valid_identity(local, pq, server, slot) && valid_identity(peer, pq, !server, slot));
    REQUIRE(key && SSL_CTX_use_certificate(ctx, local) &&
            SSL_CTX_use_PrivateKey(ctx, key) && SSL_CTX_check_private_key(ctx));
    EVP_PKEY_free(key);
    X509_free(local);
    REQUIRE(X509_STORE_add_cert(SSL_CTX_get_cert_store(ctx), peer));
    SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT, NULL);
    SSL_CTX_set_verify_depth(ctx, 0);
    *pinned = peer;
    return ctx;
}

int main(int argc, char **argv) {
    /* Supervisor supplies mode, TCP descriptor, sealed credentials,
     * inner client IP, suite and group. No file names or private keys in argv. */
    REQUIRE(argc == 7 && geteuid() != 0);
    REQUIRE(prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0);
    REQUIRE(prctl(PR_SET_DUMPABLE, 0) == 0);
    signal(SIGPIPE, SIG_IGN);
    alarm(15);
    bool server = !strcmp(argv[1], "server");
    REQUIRE(server || !strcmp(argv[1], "client"));
    int tcp = atoi(argv[2]);
    uint32_t ip;
    REQUIRE(inet_pton(AF_INET, argv[4], &ip) == 1);
    const char *suite = argv[5], *group = argv[6];
    bool pq = strcmp(group, "-") != 0;
    X509 *peer = NULL;
    SSL_CTX *ctx = session_context(suite, group, server, atoi(argv[3]), &peer);
    int version = pq ? TLS1_3_VERSION : TLS1_2_VERSION;
    SSL *ssl = SSL_new(ctx);
    REQUIRE(ssl && SSL_set_fd(ssl, tcp));
    REQUIRE((server ? SSL_accept(ssl) : SSL_connect(ssl)) == 1);
    REQUIRE(SSL_version(ssl) == version && !strcmp(SSL_get_cipher_name(ssl), suite));
    REQUIRE(SSL_get_verify_result(ssl) == X509_V_OK && SSL_get0_peer_certificate(ssl) &&
            X509_cmp(SSL_get0_peer_certificate(ssl), peer) == 0);
    if (pq) {
        const char *agreed = SSL_get0_group_name(ssl);
        REQUIRE(agreed && !strcasecmp(agreed, group));
    } else {
        REQUIRE(SSL_get_extms_support(ssl) == 1);
    }
    X509_free(peer);
    /* A TLS 1.3 client can finish before the server has verified its
     * certificate. Wait for explicit, authenticated slot admission. */
    static const char accepted[] = "DemenziaVPN/1";
    if (!server) {
        char ack[sizeof(accepted)];
        size_t received = 0;
        while (received < sizeof(ack)) {
            int n = SSL_read(ssl, ack + received, (int)(sizeof(ack) - received));
            REQUIRE(n > 0);
            received += n;
        }
        REQUIRE(!memcmp(ack, accepted, sizeof(ack)));
    }
    REQUIRE(write(STDIN_FILENO, "R", 1) == 1);
    alarm(45);
    int tun = receive_tun();
    if (server)
        REQUIRE(SSL_write(ssl, accepted, sizeof(accepted)) == (int)sizeof(accepted));
    else
        REQUIRE(write(STDIN_FILENO, "A", 1) == 1);
    alarm(0);
    relay(ssl, tun, server, ip);
    /* Send close_notify without waiting for the peer on this nonblocking socket. */
    SSL_shutdown(ssl);
    SSL_free(ssl);
    SSL_CTX_free(ctx);
    return 0;
}
