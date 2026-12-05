/* Rust x86_64 Linux socket constants at the Cosmopolitan C boundary.
 * Native C libraries retain their native ABI. Linux calls pass through. */
#include <cosmo.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <unistd.h>

int done_rs_socket_errno(int error) {
  if (!IsWindows()) return error;
#define ERROR(name, number) if (error == name) return number
  ERROR(EPERM, 1); ERROR(ENOENT, 2); ERROR(EIO, 5); ERROR(ENOEXEC, 8);
  ERROR(EBADF, 9); ERROR(ENOMEM, 12); ERROR(EBUSY, 16); ERROR(EEXIST, 17);
  ERROR(ENOTDIR, 20); ERROR(EISDIR, 21); ERROR(ENOSPC, 28); ERROR(EROFS, 30);
  ERROR(ENOTEMPTY, 39);
  ERROR(EINTR, 4); ERROR(EAGAIN, 11); ERROR(EWOULDBLOCK, 11);
  ERROR(EACCES, 13); ERROR(EFAULT, 14); ERROR(EINVAL, 22); ERROR(EMFILE, 24);
  ERROR(EPIPE, 32); ERROR(ENOSYS, 38); ERROR(ENOTSOCK, 88);
  ERROR(EDESTADDRREQ, 89); ERROR(EMSGSIZE, 90); ERROR(EPROTOTYPE, 91);
  ERROR(ENOPROTOOPT, 92); ERROR(EPROTONOSUPPORT, 93); ERROR(EOPNOTSUPP, 95);
  ERROR(EAFNOSUPPORT, 97); ERROR(EADDRINUSE, 98); ERROR(EADDRNOTAVAIL, 99);
  ERROR(ENETDOWN, 100); ERROR(ENETUNREACH, 101); ERROR(ENETRESET, 102);
  ERROR(ECONNABORTED, 103); ERROR(ECONNRESET, 104); ERROR(ENOBUFS, 105);
  ERROR(EISCONN, 106); ERROR(ENOTCONN, 107); ERROR(ETIMEDOUT, 110);
  ERROR(ECONNREFUSED, 111); ERROR(EHOSTUNREACH, 113); ERROR(EALREADY, 114);
  ERROR(EINPROGRESS, 115);
#undef ERROR
  return error;
}

static long result(long value) {
  if (value == -1) errno = done_rs_socket_errno(errno);
  return value;
}
static int unsupported(void) { errno = 92; return -1; }
static int family(int value) {
  if (value == 0) return AF_UNSPEC;
  if (value == 1) return AF_UNIX;
  if (value == 2) return AF_INET;
  if (value == 10) return AF_INET6;
  errno = 97;
  return -1;
}
static const struct sockaddr *address(const struct sockaddr *input, uint32_t size,
                                      struct sockaddr_storage *storage) {
  if (!input) { errno = 14; return NULL; }
  if (size < 2 || size > sizeof(*storage)) { errno = 22; return NULL; }
  int native = family(input->sa_family);
  if (native == -1) return NULL;
  memcpy(storage, input, size);
  storage->ss_family = native;
  return (const struct sockaddr *)storage;
}
static void output_family(struct sockaddr *output, uint32_t capacity, uint32_t length) {
  if (output && capacity >= 2 && length >= 2 && output->sa_family == AF_INET6)
    output->sa_family = 10;
}
static int flags(int value) {
  int native = 0;
#define FLAG(linux, cosmo) if (value & (linux)) { native |= (cosmo); value &= ~(linux); }
  FLAG(1, MSG_OOB); FLAG(2, MSG_PEEK); FLAG(4, MSG_DONTROUTE);
  FLAG(0x40, MSG_DONTWAIT); FLAG(0x100, MSG_WAITALL); FLAG(0x4000, MSG_NOSIGNAL);
#undef FLAG
  if (value) { errno = 95; return -1; }
  return native;
}
static int option(int level, int name, int *native_level) {
  *native_level = level;
  if (level == 1) {
    *native_level = SOL_SOCKET;
    switch (name) {
      case 1: return SO_DEBUG; case 2: return SO_REUSEADDR;
      case 3: return SO_TYPE; case 4: return SO_ERROR;
      case 5: return SO_DONTROUTE; case 6: return SO_BROADCAST;
      case 7: return SO_SNDBUF; case 8: return SO_RCVBUF;
      case 9: return SO_KEEPALIVE; case 10: return SO_OOBINLINE;
      case 13: return SO_LINGER; case 18: return SO_RCVLOWAT;
      case 19: return SO_SNDLOWAT; case 20: return SO_RCVTIMEO;
      case 21: return SO_SNDTIMEO; case 30: return SO_ACCEPTCONN;
      default: return unsupported();
    }
  }
  if (level == 6 && name == 1) return TCP_NODELAY;
  if (level == 41 && name == 26) return IPV6_V6ONLY;
  if (level == 0 && name == 2) return IP_TTL;
  return unsupported();
}
int done_rs_socket(int domain, int type, int protocol) {
  if (!IsWindows()) return socket(domain, type, protocol);
  int native = family(domain);
  return native == -1 ? -1 : result(socket(native, type, protocol));
}
int done_rs_connect(int fd, const struct sockaddr *input, uint32_t size) {
  if (!IsWindows()) return connect(fd, input, size);
  struct sockaddr_storage storage;
  const struct sockaddr *native = address(input, size, &storage);
  return native ? result(connect(fd, native, size)) : -1;
}
int done_rs_bind(int fd, const struct sockaddr *input, uint32_t size) {
  if (!IsWindows()) return bind(fd, input, size);
  struct sockaddr_storage storage;
  const struct sockaddr *native = address(input, size, &storage);
  return native ? result(bind(fd, native, size)) : -1;
}
int done_rs_listen(int fd, int backlog) { return result(listen(fd, backlog)); }
int done_rs_accept4(int fd, struct sockaddr *output, uint32_t *length, int creation_flags) {
  uint32_t capacity = length ? *length : 0;
  int accepted = accept4(fd, output, length, creation_flags);
  if (accepted != -1 && IsWindows() && length) output_family(output, capacity, *length);
  return result(accepted);
}
int done_rs_accept(int fd, struct sockaddr *output, uint32_t *length) {
  return done_rs_accept4(fd, output, length, 0);
}
int done_rs_getsockname(int fd, struct sockaddr *output, uint32_t *length) {
  uint32_t capacity = length ? *length : 0;
  int rc = getsockname(fd, output, length);
  if (!rc && IsWindows() && length) output_family(output, capacity, *length);
  return result(rc);
}
int done_rs_getpeername(int fd, struct sockaddr *output, uint32_t *length) {
  uint32_t capacity = length ? *length : 0;
  int rc = getpeername(fd, output, length);
  if (!rc && IsWindows() && length) output_family(output, capacity, *length);
  return result(rc);
}
int done_rs_getsockopt(int fd, int level, int name, void *value, uint32_t *length) {
  if (!IsWindows()) return getsockopt(fd, level, name, value, length);
  uint32_t capacity = length ? *length : 0;
  int native_level, native_name = option(level, name, &native_level);
  if (native_name == -1) return -1;
  int rc = getsockopt(fd, native_level, native_name, value, length);
  if (!rc && level == 1 && name == 4 && value && length &&
      capacity >= sizeof(int) && *length >= sizeof(int)) {
    int error;
    memcpy(&error, value, sizeof(error));
    error = done_rs_socket_errno(error);
    memcpy(value, &error, sizeof(error));
  }
  return result(rc);
}
int done_rs_setsockopt(int fd, int level, int name, const void *value, uint32_t length) {
  if (!IsWindows()) return setsockopt(fd, level, name, value, length);
  int native_level, native_name = option(level, name, &native_level);
  return native_name == -1 ? -1 : result(setsockopt(fd, native_level, native_name, value, length));
}
int done_rs_shutdown(int fd, int how) { return result(shutdown(fd, how)); }
ssize_t done_rs_send(int fd, const void *buffer, size_t size, int f) {
  if (!IsWindows()) return send(fd, buffer, size, f);
  int native = flags(f);
  return native == -1 ? -1 : result(send(fd, buffer, size, native));
}
ssize_t done_rs_recv(int fd, void *buffer, size_t size, int f) {
  if (!IsWindows()) return recv(fd, buffer, size, f);
  int native = flags(f);
  return native == -1 ? -1 : result(recv(fd, buffer, size, native));
}
ssize_t done_rs_readv(int fd, const struct iovec *vectors, int count) {
  return result(readv(fd, vectors, count));
}
ssize_t done_rs_writev(int fd, const struct iovec *vectors, int count) {
  return result(writev(fd, vectors, count));
}
