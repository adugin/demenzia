/* Exercise relay scheduling without loading keys, opening sockets or TUN. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <openssl/ssl.h>
#include <poll.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>

static int step = -1;
static int tls_error;
static unsigned char packet[20] = {0x45, 0, 0, 20, [12]=10, 247, 4, 2};
static const void *saved;

static int simulate_poll(struct pollfd *fds, nfds_t count, int timeout) {
    assert(count == 3 && timeout == 1000);
    ++step;
    short event = POLLIN;
    int index = 0;
    switch (step) {
    case 0: index = 1; break;
    case 1: case 3: case 5: event = POLLOUT; break;
    case 2: case 4: case 6: case 7: break;
    case 8: case 9: case 10:
        assert(!(fds[0].events & POLLIN));
        index = 1;
        event = POLLOUT;
        break;
    case 11: index = 2; break;
    default: assert(0);
    }
    assert(fds[index].events & event);
    fds[index].revents = event;
    return 1;
}

static int send_tls(const void *p, int n) {
    assert(n == 22 && !memcmp((const unsigned char *)p+2, packet, 20));
    if (step == 1) saved = p;
    assert(p == saved);
    if (step == 3) return n;
    tls_error = step == 1 ? SSL_ERROR_WANT_READ : SSL_ERROR_WANT_WRITE;
    return -1;
}

static int receive_tls(unsigned char *p, int n) {
    if (step == 4) {
        tls_error = SSL_ERROR_WANT_WRITE;
        saved = p;
        return -1;
    }
    if (step == 5) { assert(p == saved && n == 2); *p = 0; return 1; }
    if (step == 6) { assert(n == 1); *p = 20; return 1; }
    assert(step == 7 && n == 20);
    memcpy(p, packet, 20);
    memcpy(p+16, packet+12, 4);
    return 20;
}

static int write_packet(const unsigned char *p, size_t n) {
    assert(n == 20 && !memcmp(p+16, packet+12, 4));
    if (step == 8) saved = p;
    assert(saved == p);
    if (step == 10) return 20;
    errno = step == 8 ? EAGAIN : EINTR;
    return -1;
}

#define main unused_transport_entry
#define fcntl(...) 0
#define poll simulate_poll
#define read(fd,p,n) (memcpy((p), packet, 20), 20)
#define write(fd,p,n) write_packet((const unsigned char *)(p), n)
#define SSL_get_fd(s) 10
#define SSL_pending(s) 0
#define SSL_get_error(s,n) ((void)(s), (void)(n), tls_error)
#define SSL_write(s,p,n) send_tls(p, n)
#define SSL_read(s,p,n) receive_tls((unsigned char *)(p), n)
#include "../../shared/native/transport.c"
#undef main

static void check_datagrams(uint32_t client) {
    unsigned char frame[MTU+1] = {0x45};
    memcpy(frame + 12, &client, sizeof(client));
    for (size_t n = 0; n <= sizeof(frame); ++n) {
        frame[2] = (unsigned char)(n >> 8);
        frame[3] = (unsigned char)n;
        assert(valid(frame, n, true, client) == (n >= 20 && n <= MTU));
        assert(!valid(frame, n, false, client));
        frame[3] ^= 1;
        assert(!valid(frame, n, true, client));
    }
    frame[2] = 0;
    frame[3] = 60;
    for (unsigned header = 0; header <= 255; ++header) {
        frame[0] = (unsigned char)header;
        assert(valid(frame, 60, true, client) == (header >= 0x45 && header <= 0x4f));
    }
    frame[0] = 0x4f;
    frame[3] = 59;
    assert(!valid(frame, 59, true, client));
    frame[3] = 60;
    memcpy(frame + 16, &client, sizeof(client));
    assert(valid(frame, 60, false, client));
    assert(!valid(frame, 60, false, client ^ 1));
}

int main(void) {
    uint32_t ip;
    memcpy(&ip, packet + 12, 4);
    check_datagrams(ip);
    assert(valid(packet, sizeof(packet), true, ip));
    assert(!valid(packet, sizeof(packet), false, ip));
    assert(!valid(packet, 19, true, ip));
    assert(!valid(packet, MTU + 1, true, ip));
    assert(!valid(packet, sizeof(packet), true, ip ^ 1));
    packet[0] = 0x4f;
    assert(!valid(packet, sizeof(packet), true, ip));
    packet[0] = 0x45;
    relay(NULL, 11, false, ip);
    assert(step == 11);
    puts("Relay simulation passed");
    return 0;
}
