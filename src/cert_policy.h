#pragma once
#include <stdbool.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>

/* The first parameter in the GOST SubjectPublicKeyInfo identifies the curve.
 * Check its OID, independent of textual OpenSSL names and locale. */
static bool gost_512a(X509 *cert) {
    X509_ALGOR *alg = NULL;
    if (!X509_PUBKEY_get0_param(NULL, NULL, NULL, &alg, X509_get_X509_PUBKEY(cert)))
        return false;
    int type = 0;
    const void *data = NULL;
    X509_ALGOR_get0(NULL, &type, &data, alg);
    if (type != V_ASN1_SEQUENCE || !data) return false;
    const ASN1_STRING *params = data;
    const unsigned char *p = ASN1_STRING_get0_data(params);
    STACK_OF(ASN1_TYPE) *seq = d2i_ASN1_SEQUENCE_ANY(NULL, &p, ASN1_STRING_length(params));
    ASN1_TYPE *curve = seq ? sk_ASN1_TYPE_value(seq, 0) : NULL;
    bool ok = curve && ASN1_TYPE_get(curve) == V_ASN1_OBJECT &&
              OBJ_obj2nid(curve->value.object) == NID_id_tc26_gost_3410_2012_512_paramSetA;
    sk_ASN1_TYPE_pop_free(seq, ASN1_TYPE_free);
    return ok;
}

static bool valid_identity(X509 *cert, bool hybrid, bool server) {
    if (!cert || X509_cmp_current_time(X509_get0_notBefore(cert)) >= 0 ||
        X509_cmp_current_time(X509_get0_notAfter(cert)) <= 0) return false;
    EVP_PKEY *key = X509_get0_pubkey(cert);
    if (!key) return false;
    if (hybrid) {
        char group[64];
        if (!EVP_PKEY_is_a(key, "EC") ||
            !EVP_PKEY_get_group_name(key, group, sizeof(group), NULL) ||
            OBJ_txt2nid(group) != NID_secp384r1) return false;
    } else if (EVP_PKEY_get_id(key) != NID_id_GostR3410_2012_512 ||
               X509_get_signature_nid(cert) != NID_id_tc26_signwithdigest_gost3410_2012_512 ||
               !gost_512a(cert)) {
        return false;
    }
    return X509_check_purpose(cert, server ? X509_PURPOSE_SSL_SERVER :
                                             X509_PURPOSE_SSL_CLIENT, 0) == 1 &&
           X509_verify(cert, key) == 1;
}
