/* No connection, descriptor transfer or handshake. Only the context builder
 * is linked from the transport. stdin contains disposable test credentials. */
#define main unused_transport_entry
#include "../../shared/native/transport.c"
#undef main

int main(int argc, char **argv) {
    REQUIRE(argc == 4);
    X509 *peer = NULL;
    SSL_CTX *ctx = session_context(argv[1], argv[2], !strcmp(argv[3], "server"),
                                   STDIN_FILENO, &peer);
    SSL *session = SSL_new(ctx);
    REQUIRE(session && peer);
    REQUIRE(SSL_get_verify_mode(session) == (SSL_VERIFY_PEER | SSL_VERIFY_FAIL_IF_NO_PEER_CERT));
    REQUIRE(SSL_get_min_proto_version(session) == SSL_get_max_proto_version(session));
    STACK_OF(SSL_CIPHER) *enabled = SSL_get1_supported_ciphers(session);
    REQUIRE(enabled && sk_SSL_CIPHER_num(enabled) == 1);
    REQUIRE(!strcmp(SSL_CIPHER_get_name(sk_SSL_CIPHER_value(enabled, 0)), argv[1]));
    sk_SSL_CIPHER_free(enabled);
    SSL_free(session);
    SSL_CTX_free(ctx);
    X509_free(peer);
    return 0;
}
