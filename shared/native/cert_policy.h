#pragma once
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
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

/* These are dedicated, self-signed end-entity credentials, not general
 * trust anchors. One role and profile per credential, even within a suite family. */
static bool matches_role(X509 *cert, bool server, int slot) {
    char expected[64];
    int len = snprintf(expected, sizeof(expected), "DemenziaVPN-%s-%d",
                       server ? "server" : "client", slot);
    X509_NAME *name = X509_get_subject_name(cert);
    if (len <= 0 || (size_t)len >= sizeof(expected) ||
        X509_NAME_cmp(name, X509_get_issuer_name(cert)) != 0 ||
        X509_NAME_entry_count(name) != 1 ||
        X509_NAME_get_index_by_NID(name, NID_commonName, -1) != 0) return false;
    ASN1_STRING *cn = X509_NAME_ENTRY_get_data(X509_NAME_get_entry(name, 0));
    if (!cn || ASN1_STRING_length(cn) != len ||
        memcmp(ASN1_STRING_get0_data(cn), expected, (size_t)len)) return false;

    int critical = -1;
    BASIC_CONSTRAINTS *bc = X509_get_ext_d2i(cert, NID_basic_constraints, &critical, NULL);
    bool ok = bc && critical == 1 && !bc->ca && !bc->pathlen;
    BASIC_CONSTRAINTS_free(bc);
    EXTENDED_KEY_USAGE *usage = X509_get_ext_d2i(cert, NID_ext_key_usage, NULL, NULL);
    ok = ok && usage && sk_ASN1_OBJECT_num(usage) == 1 &&
         OBJ_obj2nid(sk_ASN1_OBJECT_value(usage, 0)) ==
             (server ? NID_server_auth : NID_client_auth);
    EXTENDED_KEY_USAGE_free(usage);
    return ok;
}

static bool valid_identity(X509 *cert, bool hybrid, bool server, int slot) {
    if (!cert || !matches_role(cert, server, slot) ||
        X509_cmp_current_time(X509_get0_notBefore(cert)) >= 0 ||
        X509_cmp_current_time(X509_get0_notAfter(cert)) <= 0) return false;
    EVP_PKEY *key = X509_get0_pubkey(cert);
    if (!key) return false;
    if (hybrid) {
        char group[64];
        int sig = X509_get_signature_nid(cert);
        if ((sig != NID_ecdsa_with_SHA384 && sig != NID_ecdsa_with_SHA256) ||
            !EVP_PKEY_is_a(key, "EC") ||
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
