/* Known vectors and authentication failures for each actually linked AWS-LC. */
#include <stdio.h>
#include <string.h>
#include <openssl/aead.h>
#include <openssl/aes.h>
#include <openssl/bn.h>
#include <openssl/ec.h>
#include <openssl/ecdh.h>
#include <openssl/ecdsa.h>
#include <openssl/hmac.h>
#include <openssl/nid.h>
#include <openssl/sha.h>

static int checks;
#define CHECK(test) do { \
  if (!(test)) { fprintf(stderr, "crypto check failed at line %d\n", __LINE__); return 1; } \
  ++checks; \
} while (0)

static int hex_equal(const unsigned char *bytes, size_t length, const char *hex) {
  static const char digits[] = "0123456789abcdef";
  if (strlen(hex) != length * 2) return 0;
  for (size_t i = 0; i < length; ++i)
    if (digits[bytes[i] >> 4] != hex[2 * i] || digits[bytes[i] & 15] != hex[2 * i + 1]) return 0;
  return 1;
}

int main(void) {
  unsigned char digest[32], mac[32], hmac_key[20];
  unsigned int mac_length = 0;
  CHECK(SHA256((const unsigned char *)"abc", 3, digest) != NULL);
  CHECK(hex_equal(digest, 32, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"));
  memset(hmac_key, 0x0b, sizeof(hmac_key));
  CHECK(HMAC(EVP_sha256(), hmac_key, sizeof(hmac_key),
             (const unsigned char *)"Hi There", 8, mac, &mac_length) != NULL);
  CHECK(mac_length == 32 && hex_equal(mac, 32,
      "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"));

  /* FIPS-197 AES-128 block vector. */
  unsigned char key[16], plain[16], encrypted[16], decrypted[16];
  for (int i = 0; i < 16; ++i) { key[i] = i; plain[i] = i * 0x11; }
  AES_KEY aes;
  CHECK(AES_set_encrypt_key(key, 128, &aes) == 0);
  AES_encrypt(plain, encrypted, &aes);
  CHECK(hex_equal(encrypted, 16, "69c4e0d86a7b0430d8cdb78070b4c55a"));
  CHECK(AES_set_decrypt_key(key, 128, &aes) == 0);
  AES_decrypt(encrypted, decrypted, &aes);
  CHECK(memcmp(decrypted, plain, 16) == 0);

  /* NIST GCM: zero key, 96-bit zero nonce, one zero plaintext block. */
  unsigned char zero[16] = {0}, nonce[12] = {0}, sealed[32], opened[32];
  size_t sealed_length = 0, opened_length = 0;
  EVP_AEAD_CTX *aead = EVP_AEAD_CTX_new(EVP_aead_aes_128_gcm(), zero, 16, 16);
  CHECK(aead != NULL);
  CHECK(EVP_AEAD_CTX_seal(aead, sealed, &sealed_length, sizeof(sealed),
                         nonce, sizeof(nonce), zero, sizeof(zero), NULL, 0));
  CHECK(sealed_length == 32 && hex_equal(sealed, 32,
      "0388dace60b6a392f328c2b971b2fe78ab6e47d42cec13bdf53a67b21257bddf"));
  CHECK(EVP_AEAD_CTX_open(aead, opened, &opened_length, sizeof(opened),
                         nonce, sizeof(nonce), sealed, sealed_length, NULL, 0));
  CHECK(opened_length == 16 && memcmp(opened, zero, 16) == 0);
  sealed[31] ^= 1;
  CHECK(!EVP_AEAD_CTX_open(aead, opened, &opened_length, sizeof(opened),
                          nonce, sizeof(nonce), sealed, sealed_length, NULL, 0));
  EVP_AEAD_CTX_free(aead);

  /* P-256 ECDH with scalars 1 and 2 gives the x coordinate of 2*G. */
  EC_KEY *one = EC_KEY_new_by_curve_name(NID_X9_62_prime256v1);
  EC_KEY *two = EC_KEY_new_by_curve_name(NID_X9_62_prime256v1);
  BIGNUM *scalar = BN_new();
  CHECK(one && two && scalar);
  const EC_GROUP *group = EC_KEY_get0_group(one);
  EC_POINT *point = EC_POINT_new(group);
  CHECK(point && BN_set_word(scalar, 1));
  CHECK(EC_KEY_set_private_key(one, scalar) &&
        EC_POINT_mul(group, point, scalar, NULL, NULL, NULL) && EC_KEY_set_public_key(one, point));
  CHECK(BN_set_word(scalar, 2) && EC_KEY_set_private_key(two, scalar) &&
        EC_POINT_mul(group, point, scalar, NULL, NULL, NULL) && EC_KEY_set_public_key(two, point));
  unsigned char secret[32], peer_secret[32];
  CHECK(ECDH_compute_key(secret, sizeof(secret), EC_KEY_get0_public_key(two), one, NULL) == 32);
  CHECK(ECDH_compute_key(peer_secret, sizeof(peer_secret), EC_KEY_get0_public_key(one), two, NULL) == 32);
  CHECK(memcmp(secret, peer_secret, 32) == 0 && hex_equal(secret, 32,
      "7cf27b188d034f7e8a52380304b51ac3c08969e277f21b35a60b48fc47669978"));

  unsigned char signature[128];
  unsigned int signature_length = 0;
  CHECK(ECDSA_sign(0, digest, 32, signature, &signature_length, one));
  CHECK(ECDSA_verify(0, digest, 32, signature, signature_length, one) == 1);
  digest[0] ^= 1;
  CHECK(ECDSA_verify(0, digest, 32, signature, signature_length, one) == 0);
  EC_POINT_free(point);
  BN_free(scalar);
  EC_KEY_free(one);
  EC_KEY_free(two);
  printf("{\"kind\":\"crypto-vector-probe\",\"checks\":%d,\"passed\":true}\n", checks);
  return 0;
}
