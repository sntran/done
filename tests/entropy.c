/* Test the patched AWS-LC system-entropy backend, including its failure path. */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/random.h>

#ifndef DONE_CRYPTO_SYSRAND
#define DONE_CRYPTO_SYSRAND aws_lc_0_40_0_CRYPTO_sysrand
#endif
void DONE_CRYPTO_SYSRAND(unsigned char *, size_t);

#ifdef TEST_ENTROPY_FAILURE
int getentropy(void *buffer, size_t size) {
  (void)buffer;
  (void)size;
  errno = EIO;
  return -1;
}
#endif

int main(void) {
  unsigned char buffer[514];
  memset(buffer, 0xaa, sizeof(buffer));
  DONE_CRYPTO_SYSRAND(buffer + 1, 512);
  if (buffer[0] != 0xaa || buffer[513] != 0xaa) return 1;
  size_t changed = 0;
  for (size_t i = 1; i <= 512; i++) changed += buffer[i] != 0xaa;
  if (changed == 0) return 1;
  puts("{\"kind\":\"entropy-probe\",\"filled\":512,\"guards\":true}");
  return 0;
}
