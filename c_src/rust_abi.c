/* Boundary for Rust's x86_64 Linux-musl libc ABI. Native C objects never
 * call these entry points: they already use Cosmopolitan's public ABI.
 * Signal callbacks currently use Linux's numbers and frame format. Reject
 * other operating systems explicitly until callback translation is added. */
#include <cosmo.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "libc/calls/struct/statfs.h"

#ifndef __x86_64__
#error "The Rust ABI bridge currently implements x86_64 only"
#endif

/* Cosmopolitan appends filesystem-owner/type-name fields after the Linux ABI.
 * Rust allocated only the 120-byte musl prefix; passing it straight to statfs
 * lets the native libc overwrite the caller's stack on every host OS. */
struct rs_statfs {
  int64_t type, bsize;
  uint64_t blocks, bfree, bavail, files, ffree;
  int32_t fsid[2];
  int64_t namelen, frsize, flags, spare[4];
};
_Static_assert(sizeof(struct rs_statfs) == 120, "musl statfs size");
_Static_assert(offsetof(struct statfs, f_owner) == sizeof(struct rs_statfs),
               "Cosmopolitan statfs Linux prefix");
_Static_assert(offsetof(struct rs_statfs, flags) == offsetof(struct statfs, f_flags),
               "statfs flags layout");

int done_rs_statfs(const char *path, struct rs_statfs *out) {
  if (!out) { errno = EFAULT; return -1; }
  struct statfs native = {0};
  int result = statfs(path, &native);
  if (!result) memcpy(out, &native, sizeof(*out));
  return result;
}

int done_rs_fstatfs(int fd, struct rs_statfs *out) {
  if (!out) { errno = EFAULT; return -1; }
  struct statfs native = {0};
  int result = fstatfs(fd, &native);
  if (!result) memcpy(out, &native, sizeof(*out));
  return result;
}

int done_rs_statfs64(const char *path, struct rs_statfs *out) {
  return done_rs_statfs(path, out);
}

int done_rs_fstatfs64(int fd, struct rs_statfs *out) {
  return done_rs_fstatfs(fd, out);
}

/* Rust's Linux std declares this symbol with the POSIX int result, whereas
 * Cosmopolitan exports the GNU char* variant under this name. */
int done_rs___xpg_strerror_r(int error, char *buffer, size_t size) {
  return strerror_r(error, buffer, size);
}

struct rs_sigset { uint64_t bits[16]; };
struct rs_sigaction {
  uintptr_t handler;
  struct rs_sigset mask;
  int32_t flags;
  void (*restorer)(void);
};
_Static_assert(sizeof(struct rs_sigaction) == 152, "musl sigaction size");
_Static_assert(offsetof(struct rs_sigaction, flags) == 136, "musl flags offset");
_Static_assert(offsetof(struct rs_sigaction, restorer) == 144, "musl restorer offset");

static int linux_signals(void) {
  if (IsLinux()) return 1;
  errno = ENOSYS;
  return 0;
}

int done_rs_sigaction(int sig, const struct rs_sigaction *act,
                      struct rs_sigaction *old) {
  if (!linux_signals()) return -1;
  struct sigaction native = {0}, previous = {0};
  if (act) {
    native.sa_handler = (sighandler_t)act->handler;
    native.sa_mask = act->mask.bits[0];
    native.sa_flags = (uint32_t)act->flags;
    /* Cosmopolitan supplies its own kernel restorer. */
  }
  int result = sigaction(sig, act ? &native : NULL, old ? &previous : NULL);
  if (!result && old) {
    memset(old, 0, sizeof(*old));
    old->handler = (uintptr_t)previous.sa_handler;
    old->mask.bits[0] = previous.sa_mask;
    old->flags = previous.sa_flags;
    old->restorer = previous.sa_restorer;
  }
  return result;
}

int done_rs_sigemptyset(struct rs_sigset *set) {
  memset(set, 0, sizeof(*set));
  return 0;
}

int done_rs_sigfillset(struct rs_sigset *set) {
  memset(set, 0, sizeof(*set));
  /* musl reserves signal numbers 32 and 33 for its threading runtime. */
  set->bits[0] = UINT64_MAX & ~(UINT64_C(3) << 31);
  return 0;
}

static int valid_signal(int sig) {
  if (sig > 0 && sig <= 64 && sig != 32 && sig != 33) return 1;
  errno = EINVAL;
  return 0;
}

int done_rs_sigaddset(struct rs_sigset *set, int sig) {
  if (!valid_signal(sig)) return -1;
  set->bits[0] |= UINT64_C(1) << (sig - 1);
  return 0;
}

int done_rs_sigdelset(struct rs_sigset *set, int sig) {
  if (!valid_signal(sig)) return -1;
  set->bits[0] &= ~(UINT64_C(1) << (sig - 1));
  return 0;
}

int done_rs_sigismember(const struct rs_sigset *set, int sig) {
  if (!valid_signal(sig)) return -1;
  return (set->bits[0] >> (sig - 1)) & 1;
}

int done_rs_sigprocmask(int how, const struct rs_sigset *set, struct rs_sigset *old) {
  if (!linux_signals()) return -1;
  sigset_t native = set ? set->bits[0] : 0, previous = 0;
  int result = sigprocmask(how, set ? &native : NULL, old ? &previous : NULL);
  if (!result && old) {
    memset(old, 0, sizeof(*old));
    old->bits[0] = previous;
  }
  return result;
}

int done_rs_pthread_sigmask(int how, const struct rs_sigset *set, struct rs_sigset *old) {
  int previous = errno;
  int result = done_rs_sigprocmask(how, set, old) ? errno : 0;
  errno = previous;
  return result;
}

int done_rs_sigpending(struct rs_sigset *set) {
  if (!linux_signals()) return -1;
  sigset_t native;
  int result = sigpending(&native);
  if (!result) {
    memset(set, 0, sizeof(*set));
    set->bits[0] = native;
  }
  return result;
}

int done_rs_sigsuspend(const struct rs_sigset *set) {
  if (!linux_signals()) return -1;
  sigset_t native = set->bits[0];
  return sigsuspend(&native);
}

/* A 56-byte musl attribute owns a separate, correctly sized native value.
 * Store through memcpy to avoid imposing a C effective type on Rust memory. */
struct rs_attr { uint64_t magic; pthread_attr_t *value; };
#define RS_ATTR_MAGIC UINT64_C(0x64656e6f61747472)

static pthread_attr_t *attribute(const void *opaque) {
  if (!opaque) return NULL;
  struct rs_attr box;
  memcpy(&box, opaque, sizeof(box));
  return box.magic == RS_ATTR_MAGIC ? box.value : NULL;
}

int done_rs_pthread_attr_init(void *opaque) {
  pthread_attr_t *value = malloc(sizeof(*value));
  if (!value) return ENOMEM;
  int result = pthread_attr_init(value);
  if (result) { free(value); return result; }
  struct rs_attr box = {RS_ATTR_MAGIC, value};
  memset(opaque, 0, 56);
  memcpy(opaque, &box, sizeof(box));
  return 0;
}

int done_rs_pthread_attr_destroy(void *opaque) {
  pthread_attr_t *value = attribute(opaque);
  if (!value) return EINVAL;
  int result = pthread_attr_destroy(value);
  if (!result) { free(value); memset(opaque, 0, 56); }
  return result;
}

#define ATTR_GET(name, type) \
int done_rs_pthread_attr_get##name(const void *opaque, type *out) { \
  pthread_attr_t *value = attribute(opaque); \
  return value ? pthread_attr_get##name(value, out) : EINVAL; \
}
#define ATTR_SET(name, type) \
int done_rs_pthread_attr_set##name(void *opaque, type input) { \
  pthread_attr_t *value = attribute(opaque); \
  return value ? pthread_attr_set##name(value, input) : EINVAL; \
}
ATTR_GET(stacksize, size_t)
ATTR_GET(guardsize, size_t)
ATTR_SET(stacksize, size_t)
ATTR_SET(guardsize, size_t)

int done_rs_pthread_attr_getstack(const void *opaque, void **address, size_t *size) {
  pthread_attr_t *value = attribute(opaque);
  return value ? pthread_attr_getstack(value, address, size) : EINVAL;
}

int done_rs_pthread_attr_setstack(void *opaque, void *address, size_t size) {
  pthread_attr_t *value = attribute(opaque);
  return value ? pthread_attr_setstack(value, address, size) : EINVAL;
}

int done_rs_pthread_getattr_np(pthread_t thread, void *opaque) {
  int result = done_rs_pthread_attr_init(opaque);
  if (result) return result;
  result = pthread_getattr_np(thread, attribute(opaque));
  if (result) done_rs_pthread_attr_destroy(opaque);
  return result;
}

int done_rs_pthread_create(pthread_t *thread, const void *opaque,
                           void *(*entry)(void *), void *argument) {
  pthread_attr_t *value = attribute(opaque);
  if (opaque && !value) return EINVAL;
  return pthread_create(thread, value, entry, argument);
}

/* /proc/self/exe names the external APE loader. Cosmopolitan keeps the
 * loaded program's actual path, including when the loader is explicit. */
static ssize_t executable_link(char *buffer, size_t size) {
  if (!size) { errno = EINVAL; return -1; }
  const char *name = GetProgramExecutableName();
  if (!name || !*name) { errno = ENOENT; return -1; }
  size_t length = strlen(name);
  if (length > size) length = size;
  memcpy(buffer, name, length);
  return length; /* readlink does not append a NUL byte */
}

static int executable_path(const char *path) {
  return !strcmp(path, "/proc/self/exe") || !strcmp(path, "/proc/thread-self/exe");
}

ssize_t done_rs_readlink(const char *path, char *buffer, size_t size) {
  return executable_path(path) ? executable_link(buffer, size) : readlink(path, buffer, size);
}

ssize_t done_rs_readlinkat(int dir, const char *path, char *buffer, size_t size) {
  return executable_path(path) ? executable_link(buffer, size) :
      readlinkat(dir == -100 ? AT_FDCWD : dir, path, buffer, size);
}
