/* Portable reactor for the Linux-musl Rust boundary, not a libc replacement.
 *
 * Cosmopolitan poll handles Windows sockets and pipes. Epoll descriptors and
 * event counters own real, private nonblocking pipes; public descriptors are
 * duplicates so close can invalidate the public handle while an in-flight
 * operation keeps the private handles alive. One mutex protects the tables and
 * event counter state. Control changes wake any blocked poll operation.
 *
 * Event-counter EPOLLET readiness follows write generations: Mio intentionally
 * does not read its eventfd waker in the epoll backend. Ordinary descriptors
 * use level readiness even with EPOLLET requested. Mio permits spurious
 * readiness; this fallback can consequently perform extra polls under load.
 * Poll descriptors support fcntl duplication for Mio registry clones. Counter
 * aliases, EPOLLEXCLUSIVE, EPOLLWAKEUP and async-signal-safe eventfd writes are
 * unsupported. This is not a complete Linux epoll emulation.
 */
#include "portable_poll.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define RS_NONBLOCK 0x800
#define RS_CLOEXEC 0x80000
#define RS_EFD_SEMAPHORE 1
#define RS_EPOLLIN UINT32_C(1)
#define RS_EPOLLPRI UINT32_C(2)
#define RS_EPOLLOUT UINT32_C(4)
#define RS_EPOLLERR UINT32_C(8)
#define RS_EPOLLHUP UINT32_C(16)
#define RS_EPOLLRDHUP UINT32_C(0x2000)
#define RS_EPOLLONESHOT UINT32_C(0x40000000)
#define RS_EPOLLET UINT32_C(0x80000000)
#define RS_EPOLL_MASK (RS_EPOLLIN | RS_EPOLLPRI | RS_EPOLLOUT | RS_EPOLLERR | \
                       RS_EPOLLHUP | RS_EPOLLRDHUP | RS_EPOLLONESHOT | RS_EPOLLET)

struct rs_event {
  uint32_t events;
  uint64_t data;
} __attribute__((packed));
_Static_assert(sizeof(struct rs_event) == 12, "Linux epoll event ABI");

struct registration {
  int fd;
  uint32_t mask;
  uint64_t data, serial, seen;
  int enabled;
};

enum handle_kind { POLL_HANDLE, COUNTER_HANDLE };
struct descriptor_alias {
  struct descriptor_alias *next;
  int fd;
};
struct handle {
  struct handle *next;
  enum handle_kind kind;
  int fd, pipe[2], closed;
  unsigned references;
  struct descriptor_alias *aliases;
  pthread_cond_t changed;
  union {
    struct {
      struct registration *items;
      size_t count, capacity, cursor;
      uint64_t serial;
    } poll;
    struct {
      uint64_t value, generation;
      int nonblock, semaphore;
    } counter;
  } u;
};

/* Cosmopolitan's default mutex is all-zero; spelling every field through {0}
 * also avoids its partial initializer's -Wmissing-field-initializers warning. */
static pthread_mutex_t handles_mutex = {0};
static struct handle *handles;

static struct handle *find_handle(int fd) {
  for (struct handle *h = handles; h; h = h->next) {
    if (h->fd == fd) return h;
    for (struct descriptor_alias *alias = h->aliases; alias; alias = alias->next)
      if (alias->fd == fd) return h;
  }
  return NULL;
}

static void release_handle(struct handle *h) {
  if (--h->references) return;
  close(h->pipe[0]);
  close(h->pipe[1]);
  if (h->kind == POLL_HANDLE) free(h->u.poll.items);
  pthread_cond_destroy(&h->changed);
  free(h);
}

static void notify(struct handle *h) {
  char byte = 0;
  /* EAGAIN means a notification is already pending. Preserve caller errno. */
  int saved = errno;
  ssize_t result;
  do result = write(h->pipe[1], &byte, 1); while (result == -1 && errno == EINTR);
  errno = saved;
}

static void drain(struct handle *h) {
  char bytes[128];
  int saved = errno;
  ssize_t result;
  do result = read(h->pipe[0], bytes, sizeof(bytes));
  while (result > 0 || (result == -1 && errno == EINTR));
  errno = saved;
}

static void notify_counter(int fd) {
  for (struct handle *h = handles; h; h = h->next) {
    if (h->kind != POLL_HANDLE) continue;
    for (size_t i = 0; i < h->u.poll.count; ++i) {
      if (h->u.poll.items[i].fd == fd) {
        notify(h);
        break;
      }
    }
  }
}

static struct handle *new_handle(enum handle_kind kind, int cloexec) {
  struct handle *h = calloc(1, sizeof(*h));
  if (!h) return NULL;
  if (pipe2(h->pipe, O_NONBLOCK | O_CLOEXEC)) {
    free(h);
    return NULL;
  }
  h->fd = fcntl(h->pipe[0], cloexec ? F_DUPFD_CLOEXEC : F_DUPFD, 0);
  if (h->fd == -1) {
    int saved = errno;
    close(h->pipe[0]);
    close(h->pipe[1]);
    free(h);
    errno = saved;
    return NULL;
  }
  int error = pthread_cond_init(&h->changed, NULL);
  if (error) {
    close(h->fd);
    close(h->pipe[0]);
    close(h->pipe[1]);
    free(h);
    errno = error;
    return NULL;
  }
  h->kind = kind;
  h->references = 1;
  return h;
}

static int publish(struct handle *h) {
  pthread_mutex_lock(&handles_mutex);
  h->next = handles;
  handles = h;
  pthread_mutex_unlock(&handles_mutex);
  return h->fd;
}

int done_poll_epoll_create1(int flags) {
  if (flags & ~RS_CLOEXEC) { errno = EINVAL; return -1; }
  struct handle *h = new_handle(POLL_HANDLE, flags & RS_CLOEXEC);
  return h ? publish(h) : -1;
}

int done_poll_eventfd(unsigned initial, int flags) {
  if (flags & ~(RS_CLOEXEC | RS_NONBLOCK | RS_EFD_SEMAPHORE)) {
    errno = EINVAL;
    return -1;
  }
  struct handle *h = new_handle(COUNTER_HANDLE, flags & RS_CLOEXEC);
  if (!h) return -1;
  h->u.counter.value = initial;
  h->u.counter.nonblock = !!(flags & RS_NONBLOCK);
  h->u.counter.semaphore = !!(flags & RS_EFD_SEMAPHORE);
  return publish(h);
}

int done_poll_epoll_ctl(int epfd, int operation, int fd, void *event) {
  if (operation < 1 || operation > 3 || (operation != 2 && !event)) {
    errno = operation != 2 && !event ? EFAULT : EINVAL;
    return -1;
  }
  struct rs_event requested = {0};
  if (operation != 2) {
    memcpy(&requested, event, sizeof(requested));
    if (requested.events & ~RS_EPOLL_MASK) { errno = EINVAL; return -1; }
  }
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(epfd);
  int error = 0;
  if (!h || h->kind != POLL_HANDLE) { error = EBADF; goto done; }
  if (fd == epfd) { error = EINVAL; goto done; }
  struct handle *watched = find_handle(fd);
  if (watched && watched->kind == POLL_HANDLE) { error = EINVAL; goto done; }
  if (fcntl(fd, F_GETFD) == -1) { error = errno; goto done; }
  size_t index;
  for (index = 0; index < h->u.poll.count; ++index)
    if (h->u.poll.items[index].fd == fd) break;
  if (operation == 1 && index != h->u.poll.count) { error = EEXIST; goto done; }
  if (operation != 1 && index == h->u.poll.count) { error = ENOENT; goto done; }
  if (operation == 2) {
    h->u.poll.items[index] = h->u.poll.items[--h->u.poll.count];
  } else {
    if (operation == 1) {
      if (h->u.poll.count == h->u.poll.capacity) {
        size_t capacity = h->u.poll.capacity ? h->u.poll.capacity * 2 : 8;
        if (capacity > SIZE_MAX / sizeof(struct registration)) {
          error = ENOMEM;
          goto done;
        }
        void *items = realloc(h->u.poll.items, capacity * sizeof(struct registration));
        if (!items) { error = ENOMEM; goto done; }
        h->u.poll.items = items;
        h->u.poll.capacity = capacity;
      }
      ++h->u.poll.count;
    }
    h->u.poll.items[index] = (struct registration){
      .fd = fd, .mask = requested.events, .data = requested.data,
      .serial = ++h->u.poll.serial, .seen = UINT64_MAX, .enabled = 1
    };
  }
  notify(h);
done:
  pthread_mutex_unlock(&handles_mutex);
  if (error) { errno = error; return -1; }
  return 0;
}

static int64_t milliseconds(void) {
  struct timespec value;
  if (clock_gettime(CLOCK_MONOTONIC, &value)) return -1;
  return (int64_t)value.tv_sec * 1000 + value.tv_nsec / 1000000;
}

static uint32_t counter_ready(struct registration *r) {
  struct handle *counter = find_handle(r->fd);
  if (!counter || counter->kind != COUNTER_HANDLE || !r->enabled) return 0;
  if ((r->mask & RS_EPOLLET) && r->seen == counter->u.counter.generation) return 0;
  uint32_t ready = 0;
  if ((r->mask & RS_EPOLLIN) && counter->u.counter.value) ready |= RS_EPOLLIN;
  if ((r->mask & RS_EPOLLOUT) && counter->u.counter.value < UINT64_MAX - 1)
    ready |= RS_EPOLLOUT;
  return ready;
}

static void store_event(void *events, int index, struct registration *r, uint32_t ready) {
  struct rs_event event = {.events = ready, .data = r->data};
  memcpy((char *)events + index * sizeof(event), &event, sizeof(event));
  struct handle *counter = find_handle(r->fd);
  if (counter && counter->kind == COUNTER_HANDLE) r->seen = counter->u.counter.generation;
  if (r->mask & RS_EPOLLONESHOT) r->enabled = 0;
}

struct snapshot { int fd; uint64_t serial; };

int done_poll_epoll_wait(int epfd, void *events, int count, int timeout) {
  if (count <= 0 || timeout < -1) { errno = EINVAL; return -1; }
  if (!events) { errno = EFAULT; return -1; }
  int64_t start = milliseconds();
  if (start < 0) return -1;
  int64_t deadline = timeout < 0 ? INT64_MAX : start + timeout;
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(epfd);
  if (!h || h->kind != POLL_HANDLE) {
    pthread_mutex_unlock(&handles_mutex);
    errno = EBADF;
    return -1;
  }
  ++h->references;
  struct pollfd *fds = NULL;
  struct snapshot *snapshots = NULL;
  int result = -1, error = 0;
  for (;;) {
    if (h->closed) { error = EBADF; break; }
    size_t length = h->u.poll.count + 1;
    free(fds);
    free(snapshots);
    fds = calloc(length, sizeof(*fds));
    snapshots = calloc(length, sizeof(*snapshots));
    if (!fds || !snapshots) { error = ENOMEM; break; }
    drain(h);
    fds[0] = (struct pollfd){.fd = h->pipe[0], .events = POLLIN};
    int pending = 0;
    for (size_t i = 1; i < length; ++i) {
      struct registration *r = &h->u.poll.items[i - 1];
      snapshots[i] = (struct snapshot){.fd = r->fd, .serial = r->serial};
      fds[i].fd = -1;
      if (!r->enabled) continue;
      struct handle *watched = find_handle(r->fd);
      if (watched && watched->kind == COUNTER_HANDLE) {
        pending |= !!counter_ready(r);
      } else {
        fds[i].fd = r->fd;
        if (r->mask & RS_EPOLLIN) fds[i].events |= POLLIN;
        if (r->mask & RS_EPOLLPRI) fds[i].events |= POLLPRI;
        if (r->mask & RS_EPOLLOUT) fds[i].events |= POLLOUT;
      }
    }
    int64_t now = milliseconds();
    if (now < 0) { error = errno; break; }
    int wait = pending ? 0 : timeout < 0 ? -1 : now >= deadline ? 0 : (int)(deadline - now);
    pthread_mutex_unlock(&handles_mutex);
    int polled = poll(fds, length, wait);
    int poll_error = errno;
    pthread_mutex_lock(&handles_mutex);
    if (polled == -1) { error = poll_error; break; }
    if (h->closed) { error = EBADF; break; }
    result = 0;
    size_t registrations = h->u.poll.count;
    size_t first = registrations ? h->u.poll.cursor % registrations : 0;
    for (size_t step = 0; step < registrations && result < count; ++step) {
      size_t index = (first + step) % registrations;
      struct registration *r = &h->u.poll.items[index];
      if (!r->enabled) continue;
      uint32_t ready = counter_ready(r);
      for (size_t i = 1; !ready && i < length; ++i) {
        if (snapshots[i].fd != r->fd || snapshots[i].serial != r->serial) continue;
        if (fds[i].revents & POLLIN) ready |= RS_EPOLLIN;
        if (fds[i].revents & POLLPRI) ready |= RS_EPOLLPRI;
        if (fds[i].revents & POLLOUT) ready |= RS_EPOLLOUT;
        if (fds[i].revents & POLLERR) ready |= RS_EPOLLERR;
        if (fds[i].revents & (POLLHUP | POLLNVAL)) {
          ready |= RS_EPOLLHUP;
          if (r->mask & RS_EPOLLRDHUP) ready |= RS_EPOLLRDHUP;
        }
      }
      if (ready) {
        store_event(events, result++, r, ready);
        h->u.poll.cursor = index + 1;
      }
    }
    if (result) break;
    now = milliseconds();
    if (now < 0) { result = -1; error = errno; break; }
    if (timeout >= 0 && now >= deadline) break;
  }
  free(fds);
  free(snapshots);
  release_handle(h);
  pthread_mutex_unlock(&handles_mutex);
  if (error) { errno = error; return -1; }
  return result;
}

ssize_t done_poll_read(int fd, void *buffer, size_t size) {
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(fd);
  if (!h || h->kind != COUNTER_HANDLE) {
    pthread_mutex_unlock(&handles_mutex);
    return read(fd, buffer, size);
  }
  if (size < 8) { pthread_mutex_unlock(&handles_mutex); errno = EINVAL; return -1; }
  if (!buffer) { pthread_mutex_unlock(&handles_mutex); errno = EFAULT; return -1; }
  ++h->references;
  int error = 0;
  while (!h->u.counter.value && !h->closed) {
    if (h->u.counter.nonblock) { error = EAGAIN; break; }
    error = pthread_cond_wait(&h->changed, &handles_mutex);
    if (error) break;
  }
  if (h->closed) error = EBADF;
  if (!error) {
    uint64_t value = h->u.counter.semaphore ? 1 : h->u.counter.value;
    memcpy(buffer, &value, 8);
    h->u.counter.value -= value;
    ++h->u.counter.generation;
    pthread_cond_broadcast(&h->changed);
    notify_counter(fd);
  }
  release_handle(h);
  pthread_mutex_unlock(&handles_mutex);
  if (error) { errno = error; return -1; }
  return 8;
}

ssize_t done_poll_write(int fd, const void *buffer, size_t size) {
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(fd);
  if (!h || h->kind != COUNTER_HANDLE) {
    pthread_mutex_unlock(&handles_mutex);
    return write(fd, buffer, size);
  }
  if (size < 8) { pthread_mutex_unlock(&handles_mutex); errno = EINVAL; return -1; }
  if (!buffer) { pthread_mutex_unlock(&handles_mutex); errno = EFAULT; return -1; }
  uint64_t value;
  memcpy(&value, buffer, 8);
  if (value == UINT64_MAX) { pthread_mutex_unlock(&handles_mutex); errno = EINVAL; return -1; }
  ++h->references;
  int error = 0;
  while (value > UINT64_MAX - 1 - h->u.counter.value && !h->closed) {
    if (h->u.counter.nonblock) { error = EAGAIN; break; }
    error = pthread_cond_wait(&h->changed, &handles_mutex);
    if (error) break;
  }
  if (h->closed) error = EBADF;
  if (!error) {
    h->u.counter.value += value;
    ++h->u.counter.generation;
    pthread_cond_broadcast(&h->changed);
    notify_counter(fd);
  }
  release_handle(h);
  pthread_mutex_unlock(&handles_mutex);
  if (error) { errno = error; return -1; }
  return 8;
}

int done_poll_close(int fd) {
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(fd);
  if (h) {
    if (h->fd == fd && h->aliases) {
      struct descriptor_alias *alias = h->aliases;
      h->fd = alias->fd;
      h->aliases = alias->next;
      free(alias);
    } else if (h->fd != fd) {
      struct descriptor_alias **previous = &h->aliases;
      while ((*previous)->fd != fd) previous = &(*previous)->next;
      struct descriptor_alias *alias = *previous;
      *previous = alias->next;
      free(alias);
    } else {
      struct handle **previous = &handles;
      while (*previous != h) previous = &(*previous)->next;
      *previous = h->next;
      h->closed = 1;
      pthread_cond_broadcast(&h->changed);
      if (h->kind == POLL_HANDLE) notify(h);
    }
  }
  for (struct handle *ep = handles; ep; ep = ep->next) {
    if (ep->kind != POLL_HANDLE) continue;
    for (size_t i = 0; i < ep->u.poll.count; ++i) {
      if (ep->u.poll.items[i].fd != fd) continue;
      ep->u.poll.items[i] = ep->u.poll.items[--ep->u.poll.count];
      notify(ep);
      break;
    }
  }
  int result = close(fd), error = errno;
  if (h) release_handle(h);
  pthread_mutex_unlock(&handles_mutex);
  errno = error;
  return result;
}

/* OwnedFd::try_clone uses this operation for Mio's shared registry. Each
 * public descriptor owns a reference; in-flight waits own separate references.
 * Closing one alias must leave the poll instance alive through the others. */
int done_poll_dupfd(int fd, int minimum, int cloexec) {
  pthread_mutex_lock(&handles_mutex);
  struct handle *h = find_handle(fd);
  if (h && h->kind != POLL_HANDLE) {
    pthread_mutex_unlock(&handles_mutex);
    errno = ENOTSUP;
    return -1;
  }
  struct descriptor_alias *alias = h ? malloc(sizeof(*alias)) : NULL;
  if (h && !alias) {
    pthread_mutex_unlock(&handles_mutex);
    return -1;
  }
  int result = fcntl(fd, cloexec ? F_DUPFD_CLOEXEC : F_DUPFD, minimum);
  if (result != -1 && h) {
    alias->fd = result;
    alias->next = h->aliases;
    h->aliases = alias;
    ++h->references;
  } else {
    free(alias);
  }
  pthread_mutex_unlock(&handles_mutex);
  return result;
}
