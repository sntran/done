/* Exercise the fallback itself on every host; do not substitute Linux epoll. */
#include "../c_src/portable_poll.h"

#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#define NONBLOCK 0x800
#define CLOEXEC 0x80000
#define IN UINT32_C(1)
#define OUT UINT32_C(4)
#define ONESHOT UINT32_C(0x40000000)
#define EDGE UINT32_C(0x80000000)

struct event { uint32_t events; uint64_t data; } __attribute__((packed));
_Static_assert(sizeof(struct event) == 12, "packed Rust epoll ABI");
static int checks;
#define CHECK(expression) do { if (!(expression)) { \
  fprintf(stderr, "%s:%d: %s (errno=%d)\n", __FILE__, __LINE__, #expression, errno); \
  assert(expression); } ++checks; } while (0)

static void event_counter(void) {
  int ep = done_poll_epoll_create1(CLOEXEC);
  int fd = done_poll_eventfd(0, NONBLOCK | CLOEXEC);
  CHECK(ep >= 0 && fd >= 0);
  CHECK(fcntl(fd, F_GETFD) & FD_CLOEXEC);
  struct event request = {.events = IN | EDGE, .data = UINT64_C(0x123456789abcdef0)};
  CHECK(done_poll_epoll_ctl(ep, 1, fd, &request) == 0);
  CHECK(done_poll_epoll_ctl(ep, 1, fd, &request) == -1 && errno == EEXIST);
  struct event events[2];
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  uint64_t value = 0;
  CHECK(done_poll_read(fd, &value, 8) == -1 && errno == EAGAIN);
  value = 7;
  CHECK(done_poll_write(fd, &value, 7) == -1 && errno == EINVAL);
  CHECK(done_poll_write(fd, &value, 8) == 8);
  CHECK(done_poll_epoll_wait(ep, events, 2, 100) == 1);
  CHECK(events[0].events == IN && events[0].data == request.data);
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  /* Mio's epoll waker does not read the counter: a second write must wake. */
  value = 2;
  CHECK(done_poll_write(fd, &value, 8) == 8);
  CHECK(done_poll_epoll_wait(ep, events, 2, 100) == 1);
  CHECK(done_poll_read(fd, &value, 8) == 8 && value == 9);
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  value = UINT64_MAX;
  CHECK(done_poll_write(fd, &value, 8) == -1 && errno == EINVAL);
  --value;
  CHECK(done_poll_write(fd, &value, 8) == 8);
  value = 1;
  CHECK(done_poll_write(fd, &value, 8) == -1 && errno == EAGAIN);
  CHECK(done_poll_read(fd, &value, 8) == 8 && value == UINT64_MAX - 1);
  request.events = IN | EDGE | ONESHOT;
  CHECK(done_poll_epoll_ctl(ep, 3, fd, &request) == 0);
  value = 1;
  CHECK(done_poll_write(fd, &value, 8) == 8);
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 1);
  CHECK(done_poll_write(fd, &value, 8) == 8);
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  CHECK(done_poll_epoll_ctl(ep, 3, fd, &request) == 0);
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 1);
  CHECK(done_poll_epoll_ctl(ep, 2, fd, NULL) == 0);
  CHECK(done_poll_epoll_ctl(ep, 2, fd, NULL) == -1 && errno == ENOENT);
  CHECK(done_poll_close(fd) == 0);
  CHECK(done_poll_close(ep) == 0);

  fd = done_poll_eventfd(2, NONBLOCK | 1);
  CHECK(fd >= 0);
  CHECK(done_poll_read(fd, &value, 8) == 8 && value == 1);
  CHECK(done_poll_read(fd, &value, 8) == 8 && value == 1);
  CHECK(done_poll_read(fd, &value, 8) == -1 && errno == EAGAIN);
  CHECK(done_poll_close(fd) == 0);
  CHECK(done_poll_epoll_create1(1) == -1 && errno == EINVAL);
  CHECK(done_poll_eventfd(0, 2) == -1 && errno == EINVAL);
}

struct thread_case {
  int ep, fd, operation, result, error;
  uint64_t value;
  struct event event;
};

static void *waiting(void *opaque) {
  struct thread_case *c = opaque;
  if (c->operation == 0) c->result = done_poll_epoll_wait(c->ep, &c->event, 1, 2000);
  else if (c->operation == 1) c->result = done_poll_read(c->fd, &c->value, 8);
  else c->result = done_poll_write(c->fd, &c->value, 8);
  c->error = errno;
  return NULL;
}

static void pause_briefly(void) {
  struct timespec delay = {.tv_nsec = 30000000};
  while (nanosleep(&delay, &delay) && errno == EINTR) {}
}

static void concurrency(void) {
  struct thread_case c = {.ep = done_poll_epoll_create1(CLOEXEC)};
  CHECK(c.ep >= 0);
  pthread_t thread;
  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  int fd = done_poll_eventfd(1, NONBLOCK | CLOEXEC);
  CHECK(fd >= 0);
  struct event event = {.events = IN | EDGE, .data = 42};
  CHECK(done_poll_epoll_ctl(c.ep, 1, fd, &event) == 0);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == 1 && c.event.data == 42);
  CHECK(done_poll_close(fd) == 0);

  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  CHECK(done_poll_close(c.ep) == 0);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == -1 && c.error == EBADF);

  c = (struct thread_case){.fd = done_poll_eventfd(0, 0), .operation = 1};
  CHECK(c.fd >= 0);
  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  uint64_t value = 25;
  CHECK(done_poll_write(c.fd, &value, 8) == 8);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == 8 && c.value == 25);
  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  CHECK(done_poll_close(c.fd) == 0);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == -1 && c.error == EBADF);

  c = (struct thread_case){.fd = done_poll_eventfd(0, 0), .operation = 2, .value = 1};
  CHECK(c.fd >= 0);
  value = UINT64_MAX - 1;
  CHECK(done_poll_write(c.fd, &value, 8) == 8);
  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  CHECK(done_poll_read(c.fd, &value, 8) == 8 && value == UINT64_MAX - 1);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == 8);
  CHECK(done_poll_read(c.fd, &value, 8) == 8 && value == 1);
  CHECK(done_poll_close(c.fd) == 0);
}

static void ordinary_descriptors(void) {
  int pair[2];
  CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
  int ep = done_poll_epoll_create1(CLOEXEC);
  CHECK(ep >= 0);
  struct event request = {.events = IN | EDGE, .data = 123};
  CHECK(done_poll_epoll_ctl(ep, 1, pair[0], &request) == 0);
  struct event events[2];
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  const char text[] = "portable socket readiness";
  CHECK(done_poll_write(pair[1], text, sizeof(text)) == sizeof(text));
  CHECK(done_poll_epoll_wait(ep, events, 2, 100) == 1);
  CHECK(events[0].data == 123 && (events[0].events & IN));
  char buffer[sizeof(text)];
  CHECK(done_poll_read(pair[0], buffer, sizeof(buffer)) == sizeof(text));
  CHECK(!memcmp(buffer, text, sizeof(text)));
  CHECK(done_poll_epoll_wait(ep, events, 2, 0) == 0);
  CHECK(done_poll_close(pair[0]) == 0);
  CHECK(done_poll_epoll_ctl(ep, 2, pair[0], NULL) == -1 && errno == EBADF);
  CHECK(done_poll_close(pair[1]) == 0);
  CHECK(done_poll_close(ep) == 0);

  CHECK(pipe(pair) == 0);
  ep = done_poll_epoll_create1(0);
  CHECK(ep >= 0);
  CHECK(done_poll_epoll_ctl(ep, 1, pair[0], &request) == 0);
  CHECK(done_poll_write(pair[1], "p", 1) == 1);
  CHECK(done_poll_epoll_wait(ep, events, 2, 100) == 1);
  CHECK(done_poll_read(pair[0], buffer, 1) == 1 && buffer[0] == 'p');
  CHECK(done_poll_close(pair[0]) == 0);
  CHECK(done_poll_close(pair[1]) == 0);
  CHECK(done_poll_close(ep) == 0);
}

/* A small output buffer must not starve later ordinary or counter handles. */
static void fairness(void) {
  int ep = done_poll_epoll_create1(0), pipefd[2];
  int counter = done_poll_eventfd(1, NONBLOCK);
  CHECK(ep >= 0 && counter >= 0 && pipe(pipefd) == 0);
  struct event request = {.events = IN, .data = 1}, event;
  CHECK(done_poll_epoll_ctl(ep, 1, pipefd[0], &request) == 0);
  request.data = 2;
  CHECK(done_poll_epoll_ctl(ep, 1, counter, &request) == 0);
  CHECK(write(pipefd[1], "x", 1) == 1);
  for (int i = 0; i < 6; ++i) {
    CHECK(done_poll_epoll_wait(ep, &event, 1, 0) == 1);
    CHECK(event.data == (uint64_t)(i % 2 + 1));
  }
  CHECK(done_poll_close(counter) == 0);
  CHECK(done_poll_close(pipefd[0]) == 0);
  CHECK(close(pipefd[1]) == 0);
  CHECK(done_poll_close(ep) == 0);
}

static void poll_aliases(void) {
  int ep = done_poll_epoll_create1(CLOEXEC);
  int clone = done_poll_dupfd(ep, 20, 1);
  int other = done_poll_dupfd(clone, 0, 0);
  CHECK(ep >= 0 && clone >= 20 && other >= 0);
  CHECK(fcntl(clone, F_GETFD) & FD_CLOEXEC);
  CHECK(!(fcntl(other, F_GETFD) & FD_CLOEXEC));
  int counter = done_poll_eventfd(1, NONBLOCK);
  CHECK(counter >= 0);
  CHECK(done_poll_dupfd(counter, 0, 1) == -1 && errno == ENOTSUP);
  struct event interest = {.events = IN, .data = 321}, event;
  CHECK(done_poll_epoll_ctl(clone, 1, counter, &interest) == 0);
  CHECK(done_poll_epoll_wait(other, &event, 1, 0) == 1 && event.data == 321);
  CHECK(done_poll_close(ep) == 0);
  CHECK(done_poll_close(clone) == 0);
  uint64_t value;
  CHECK(done_poll_read(counter, &value, 8) == 8);
  struct thread_case c = {.ep = other};
  pthread_t thread;
  CHECK(pthread_create(&thread, NULL, waiting, &c) == 0);
  pause_briefly();
  clone = done_poll_dupfd(other, 0, 1);
  CHECK(clone >= 0);
  CHECK(done_poll_close(other) == 0);
  value = 1;
  CHECK(done_poll_write(counter, &value, 8) == 8);
  CHECK(pthread_join(thread, NULL) == 0);
  CHECK(c.result == 1 && c.event.data == 321);
  CHECK(done_poll_close(clone) == 0);
  CHECK(done_poll_close(counter) == 0);
  CHECK(done_poll_dupfd(-1, 0, 1) == -1 && errno == EBADF);
}

#ifndef DONE_POLL_ONLY
extern int done_rs_socketpair(int, int, int, int[2]);
extern int done_rs_epoll_create1(int);
extern int done_rs_epoll_ctl(int, int, int, void *);
extern int done_rs_epoll_wait(int, void *, int, int);
extern int done_rs_eventfd(unsigned, int);
extern int done_rs_fcntl(int, int, ...);
extern int done_rs_close(int);
extern ssize_t done_rs_write(int, const void *, size_t);

static void rust_registry_clone(void) {
  int ep = done_rs_epoll_create1(CLOEXEC);
  int clone = done_rs_fcntl(ep, 1030, (uintptr_t)0);
  int counter = done_rs_eventfd(0, NONBLOCK | CLOEXEC);
  CHECK(ep >= 0 && clone >= 0 && counter >= 0);
  struct event interest = {.events = IN | EDGE, .data = 987}, event;
  CHECK(done_rs_epoll_ctl(clone, 1, counter, &interest) == 0);
  CHECK(done_rs_close(ep) == 0);
  uint64_t value = 1;
  CHECK(done_rs_write(counter, &value, 8) == 8);
  CHECK(done_rs_epoll_wait(clone, &event, 1, 100) == 1 && event.data == 987);
  CHECK(done_rs_close(counter) == 0);
  CHECK(done_rs_close(clone) == 0);
}

static void rust_socketpair(void) {
  int pair[2];
  CHECK(done_rs_socketpair(1, 1 | NONBLOCK | CLOEXEC, 0, pair) == 0);
  for (int i = 0; i < 2; ++i) {
    CHECK(fcntl(pair[i], F_GETFL) & O_NONBLOCK);
    CHECK(fcntl(pair[i], F_GETFD) & FD_CLOEXEC);
  }
  char byte;
  CHECK(read(pair[0], &byte, 1) == -1 && errno == EAGAIN);
  CHECK(write(pair[1], "x", 1) == 1);
  CHECK(read(pair[0], &byte, 1) == 1 && byte == 'x');
  CHECK(close(pair[0]) == 0);
  CHECK(close(pair[1]) == 0);
}
#endif

int main(void) {
  event_counter();
  concurrency();
  ordinary_descriptors();
  fairness();
  poll_aliases();
#ifndef DONE_POLL_ONLY
  rust_socketpair();
  rust_registry_clone();
#endif
  printf("{\"portable_poll_checks\":%d,\"passed\":true}\n", checks);
  return 0;
}
