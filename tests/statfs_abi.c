#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "libc/calls/struct/statfs.h"
struct rs_statfs {
  int64_t type, bsize;
  uint64_t blocks, bfree, bavail, files, ffree;
  int32_t fsid[2];
  int64_t namelen, frsize, flags, spare[4];
};
extern int done_rs_statfs(const char *, struct rs_statfs *);
extern int done_rs_statfs64(const char *, struct rs_statfs *);
extern int done_rs_fstatfs(int, struct rs_statfs *);
extern int done_rs_fstatfs64(int, struct rs_statfs *);
static int checks, failures;
#define CHECK(value) do { checks++; if (!(value)) { failures++; fprintf(stderr,"failed line %d\n",__LINE__); } } while (0)
int main(void) {
  struct { uint64_t before; struct rs_statfs value; uint64_t after; } guarded;
  struct statfs native;
  int fd = open(".", O_RDONLY);
  CHECK(fd >= 0); CHECK(statfs(".", &native) == 0);
  for (int variant = 0; variant < 4; variant++) {
    memset(&guarded, 0xa5, sizeof(guarded));
    int result = variant == 0 ? done_rs_statfs(".", &guarded.value)
      : variant == 1 ? done_rs_statfs64(".", &guarded.value)
      : variant == 2 ? done_rs_fstatfs(fd, &guarded.value)
      : done_rs_fstatfs64(fd, &guarded.value);
    CHECK(result == 0);
    CHECK(guarded.before == UINT64_C(0xa5a5a5a5a5a5a5a5));
    CHECK(guarded.after == UINT64_C(0xa5a5a5a5a5a5a5a5));
    CHECK(guarded.value.type == native.f_type);
    CHECK(guarded.value.bsize == native.f_bsize);
    CHECK(guarded.value.blocks == (uint64_t)native.f_blocks);
    CHECK(guarded.value.bfree <= guarded.value.blocks);
  }
  CHECK(close(fd) == 0);
  CHECK(done_rs_fstatfs(-1, &guarded.value) == -1 && errno == EBADF);
  CHECK(done_rs_statfs("done-statfs-missing-path", &guarded.value) == -1 && errno == ENOENT);
  CHECK(done_rs_statfs(".", NULL) == -1 && errno == EFAULT);
  CHECK(done_rs_statfs64(".", NULL) == -1 && errno == EFAULT);
  CHECK(done_rs_fstatfs(-1, NULL) == -1 && errno == EFAULT);
  printf("{\"statfs_abi_checks\":%d,\"passed\":%s}\n", checks, failures ? "false" : "true");
  return failures ? 1 : 0;
}
