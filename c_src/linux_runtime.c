/* Backend for Rust's Linux syscall ABI. Randomness and the poll-based reactor
 * use Cosmopolitan on other OSes. Remaining raw syscall paths require Linux. */
#include "portable_poll.h"
#include <cosmo.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>
#include <sys/ioctl.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <unistd.h>

#ifndef __x86_64__
#error "Linux bring-up currently implements the x86_64 syscall ABI only"
#endif

int done_rs_socket_errno(int);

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
ssize_t done_rs_getrandom(void *buffer, size_t length, unsigned flags) {
  if (IsLinux()) return kernel(318, (long)buffer, length, flags, 0, 0, 0);
  if (flags & ~7u) { errno = EINVAL; return -1; }
  /* GRND_INSECURE is a Linux hint allowing an uninitialized pool. Other OSes
   * provide initialized cryptographic randomness through Cosmopolitan. */
  return getrandom(buffer, length, flags & (GRND_NONBLOCK | GRND_RANDOM));
}

/* The musl filetime implementation uses Linux's null-path extension
 * for an open descriptor. Cosmopolitan's public utimensat rejects NULL;
 * use its descriptor API without resolving a potentially renamed path. */
int done_rs_utimensat(int fd, const char *path, const struct timespec times[2],
                      int flags) {
  if (!path && !flags) return futimens(fd, times);
  return utimensat(fd, path, times, flags);
}

long done_rs_syscall(long number, long a, long b, long c, long d, long e, long f) {
  if (number == 318) return done_rs_getrandom((void *)a, b, c);
  /* Rust's Linux mutexes, condition variables and thread parking use private
   * futexes. Translate only the operations whose semantics we implement. */
  if (number == 202 && IsWindows()) {
    int operation = b & ~128;
    if (!(b & 128) || (operation != 0 && operation != 1 && operation != 9)) {
      errno = 38; /* Linux ENOSYS */
      return -1;
    }
    int result;
    if (operation == 1) {
      result = cosmo_futex_wake((atomic_int *)a, c, PTHREAD_PROCESS_PRIVATE);
    } else {
      const struct timespec *timeout = (const struct timespec *)d;
      struct timespec deadline;
      if (operation == 9 && (unsigned)f != UINT32_MAX) {
        errno = 38;
        return -1;
      }
      if (timeout) {
        if (timeout->tv_sec < 0 || timeout->tv_nsec < 0 || timeout->tv_nsec >= 1000000000) {
          errno = 22; /* Linux EINVAL */
          return -1;
        }
        if (operation == 0) {
          if (clock_gettime(CLOCK_MONOTONIC, &deadline)) return -1;
          if (__builtin_add_overflow(deadline.tv_sec, timeout->tv_sec, &deadline.tv_sec)) {
            errno = 22;
            return -1;
          }
          deadline.tv_nsec += timeout->tv_nsec;
          if (deadline.tv_nsec >= 1000000000) {
            if (__builtin_add_overflow(deadline.tv_sec, 1L, &deadline.tv_sec)) {
              errno = 22;
              return -1;
            }
            deadline.tv_nsec -= 1000000000;
          }
          timeout = &deadline;
        }
      }
      result = cosmo_futex_wait((atomic_int *)a, c, PTHREAD_PROCESS_PRIVATE,
                               CLOCK_MONOTONIC, timeout);
    }
    if (result >= 0) return result;
    int error = -result;
    errno = error == EAGAIN ? 11 : error == EINTR ? 4 : error == ETIMEDOUT ? 110 :
            error == EINVAL ? 22 : error == EFAULT ? 14 : error == ECANCELED ? 125 : 38;
    return -1;
  }
  return kernel(number, a, b, c, d, e, f);
}

int done_rs_epoll_create1(int flags) {
  if (!IsLinux()) return done_poll_epoll_create1(flags);
  return kernel(291, flags, 0, 0, 0, 0, 0);
}
int done_rs_epoll_ctl(int epfd, int operation, int fd, void *event) {
  if (!IsLinux()) return done_poll_epoll_ctl(epfd, operation, fd, event);
  return kernel(233, epfd, operation, fd, (long)event, 0, 0);
}
int done_rs_epoll_wait(int epfd, void *events, int count, int timeout) {
  if (!IsLinux()) return done_poll_epoll_wait(epfd, events, count, timeout);
  return kernel(232, epfd, (long)events, count, timeout, 0, 0);
}
int done_rs_eventfd(unsigned initial, int flags) {
  if (!IsLinux()) return done_poll_eventfd(initial, flags);
  return kernel(290, initial, flags, 0, 0, 0, 0);
}

ssize_t done_rs_read(int fd, void *buffer, size_t size) {
  ssize_t result = IsLinux() ? read(fd, buffer, size) : done_poll_read(fd, buffer, size);
  if (result == -1) errno = done_rs_socket_errno(errno);
  return result;
}
ssize_t done_rs_write(int fd, const void *buffer, size_t size) {
  ssize_t result = IsLinux() ? write(fd, buffer, size) : done_poll_write(fd, buffer, size);
  if (result == -1) errno = done_rs_socket_errno(errno);
  return result;
}
int done_rs_close(int fd) {
  return IsLinux() ? close(fd) : done_poll_close(fd);
}

/* The optional argument occupies one SysV integer register slot, as in
 * Cosmopolitan's own fcntl implementation. No-argument commands ignore it. */
int done_rs_fcntl(int fd, int command, ...) {
  va_list arguments;
  va_start(arguments, command);
  uintptr_t argument = va_arg(arguments, uintptr_t);
  va_end(arguments);
  if (!IsLinux() && (command == 0 || command == 1030)) {
    return done_poll_dupfd(fd, (int)argument, command == 1030);
  }
  return fcntl(fd, command, argument);
}

/* The pinned Windows socketpair backend handles CLOEXEC but rejects the
 * NONBLOCK creation flag. Apply that flag through its supported fcntl path. */
int done_rs_socketpair(int family, int type, int protocol, int pair[2]) {
  if (IsLinux()) return socketpair(family, type, protocol, pair);
  if (family != 0 && family != 1) { errno = EAFNOSUPPORT; return -1; }
  int nonblock = type & 0x800;
  int native = type & ~(0x800 | 0x80000);
  if (type & 0x80000) native |= SOCK_CLOEXEC;
  if (socketpair(AF_UNIX, native, protocol, pair)) return -1;
  if (nonblock) {
    for (int i = 0; i < 2; ++i) {
      int flags = fcntl(pair[i], F_GETFL);
      if (flags == -1 || fcntl(pair[i], F_SETFL, flags | O_NONBLOCK) == -1) {
        int error = errno;
        close(pair[0]);
        close(pair[1]);
        errno = error;
        return -1;
      }
    }
  }
  return 0;
}
int done_rs_inotify_init1(int flags) {
  return kernel(294, flags, 0, 0, 0, 0, 0);
}
int done_rs_inotify_add_watch(int fd, const char *path, unsigned mask) {
  return kernel(254, fd, (long)path, mask, 0, 0, 0);
}
int done_rs_inotify_rm_watch(int fd, int watch) {
  return kernel(255, fd, watch, 0, 0, 0, 0);
}
int done_rs_waitid(unsigned kind, unsigned id, void *info, int flags) {
  return kernel(247, kind, id, (long)info, flags, 0, 0);
}
int done_rs_recvmmsg(int fd, void *messages, unsigned count, int flags, void *timeout) {
  return kernel(299, fd, (long)messages, count, flags, (long)timeout, 0);
}
int done_rs_setxattr(const char *path, const char *name, const void *value, size_t size, int flags) {
  return kernel(188, (long)path, (long)name, (long)value, size, flags, 0);
}
int done_rs_lsetxattr(const char *path, const char *name, const void *value, size_t size, int flags) {
  return kernel(189, (long)path, (long)name, (long)value, size, flags, 0);
}
int done_rs___libc_current_sigrtmax(void) {
  if (!IsLinux()) { errno = ENOSYS; return -1; }
  return SIGRTMAX;
}

unsigned done_rs_if_nametoindex(const char *name) {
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
