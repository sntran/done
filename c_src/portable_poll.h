#ifndef DONE_PORTABLE_POLL_H_
#define DONE_PORTABLE_POLL_H_

#include <stddef.h>
#include <sys/types.h>

/* Linux-musl ABI at this boundary, including packed 12-byte epoll events.
 * Ordinary descriptors retain Cosmopolitan's ABI. All Rust read/write/close
 * references must use the wrappers when these virtual descriptors are used. */
int done_poll_epoll_create1(int);
int done_poll_epoll_ctl(int, int, int, void *);
int done_poll_epoll_wait(int, void *, int, int);
int done_poll_eventfd(unsigned, int);
ssize_t done_poll_read(int, void *, size_t);
ssize_t done_poll_write(int, const void *, size_t);
int done_poll_close(int);
int done_poll_dupfd(int, int, int);

#endif
