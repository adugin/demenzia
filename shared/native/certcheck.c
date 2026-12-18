/* Offline check before persisting a certificate. No socket or TUN access. */
#include <openssl/pem.h>
#include <string.h>
#include "cert_policy.h"

int main(int argc, char **argv) {
    if (argc != 4 || strlen(argv[3]) != 1 || !strchr("1345", argv[3][0]) || (strcmp(argv[1], "hybrid") && strcmp(argv[1], "gost")) ||
        (strcmp(argv[2], "server") && strcmp(argv[2], "client"))) return 2;
    int slot = argv[3][0] - '0';
    if ((slot < 4) != !strcmp(argv[1], "hybrid")) return 2;
    if (!OPENSSL_init_crypto(OPENSSL_INIT_LOAD_CONFIG, NULL)) return 2;
    X509 *cert = PEM_read_X509(stdin, NULL, NULL, NULL);
    bool ok = valid_identity(cert, !strcmp(argv[1], "hybrid"), !strcmp(argv[2], "server"), slot);
    X509_free(cert);
    return ok ? 0 : 1;
}
