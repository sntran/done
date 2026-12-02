/* Linux bring-up backend for Rust's Linux ABI. Every operation below invokes
 * the real kernel API. These entry points explicitly reject other OSes;
 * portable reactor, watcher and process backends must replace those paths. */
#include <cosmo.h>
#include <errno.h>
#include <net/if.h>
#include <signal.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <unistd.h>

#ifndef __x86_64__
#error "Linux bring-up currently implements the x86_64 syscall ABI only"
#endif

static long kernel(long number, long a, long b, long c, long d, long e, long f) {
  if (!IsLinux()) { errno = ENOSYS; return -1; }
  register long r10 asm("r10") = d;
  register long r8 asm("r8") = e;
  register long r9 asm("r9") = f;
  long result;
  asm volatile("syscall" : "=a"(result)
               : "a"(number), "D"(a), "S"(b), "d"(c),
                 "r"(r10), "r"(r8), "r"(r9)
               : "rcx", "r11", "memory");
  if ((unsigned long)result >= (unsigned long)-4095) {
    errno = -result;
    return -1;
  }
  return result;
}

/* As in a libc syscall assembly entry, unused argument registers are ignored
 * by the kernel. The Rust caller supplies arguments according to its syscall. */
long deno_rs_syscall(long number, long a, long b, long c, long d, long e, long f) {
  return kernel(number, a, b, c, d, e, f);
}

int deno_rs_epoll_create1(int flags) {
  return kernel(291, flags, 0, 0, 0, 0, 0);
}
int deno_rs_epoll_ctl(int epfd, int operation, int fd, void *event) {
  return kernel(233, epfd, operation, fd, (long)event, 0, 0);
}
int deno_rs_epoll_wait(int epfd, void *events, int count, int timeout) {
  return kernel(232, epfd, (long)events, count, timeout, 0, 0);
}
int deno_rs_eventfd(unsigned initial, int flags) {
  return kernel(290, initial, flags, 0, 0, 0, 0);
}
int deno_rs_inotify_init1(int flags) {
  return kernel(294, flags, 0, 0, 0, 0, 0);
}
int deno_rs_inotify_add_watch(int fd, const char *path, unsigned mask) {
  return kernel(254, fd, (long)path, mask, 0, 0, 0);
}
int deno_rs_inotify_rm_watch(int fd, int watch) {
  return kernel(255, fd, watch, 0, 0, 0, 0);
}
int deno_rs_waitid(unsigned kind, unsigned id, void *info, int flags) {
  return kernel(247, kind, id, (long)info, flags, 0, 0);
}
int deno_rs_recvmmsg(int fd, void *messages, unsigned count, int flags, void *timeout) {
  return kernel(299, fd, (long)messages, count, flags, (long)timeout, 0);
}
int deno_rs_setxattr(const char *path, const char *name, const void *value, size_t size, int flags) {
  return kernel(188, (long)path, (long)name, (long)value, size, flags, 0);
}
int deno_rs_lsetxattr(const char *path, const char *name, const void *value, size_t size, int flags) {
  return kernel(189, (long)path, (long)name, (long)value, size, flags, 0);
}
int deno_rs___libc_current_sigrtmax(void) {
  if (!IsLinux()) { errno = ENOSYS; return -1; }
  return SIGRTMAX;
}

unsigned deno_rs_if_nametoindex(const char *name) {
  if (!IsLinux()) { errno = ENOSYS; return 0; }
  struct ifreq request = {0};
  size_t length = strnlen(name, IFNAMSIZ);
  if (length == IFNAMSIZ) { errno = ENODEV; return 0; }
  memcpy(request.ifr_name, name, length + 1);
  int fd = socket(AF_INET, SOCK_DGRAM, 0);
  if (fd == -1) return 0;
  int result = ioctl(fd, SIOCGIFINDEX, &request);
  int error = errno;
  close(fd);
  errno = error;
  return result ? 0 : request.ifr_ifindex;
}
