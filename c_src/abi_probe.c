/* Report Cosmopolitan's layouts independently of the Rust target. */
#include <stddef.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <sys/stat.h>

#if __has_include(<sys/epoll.h>)
#include <sys/epoll.h>
#define EPOLL_SIZE ((ptrdiff_t)sizeof(struct epoll_event))
#else
#define EPOLL_SIZE ((ptrdiff_t)-1)
#endif

int main(void) {
  printf("[%zu,%zu,%zu,%zu,%zu,%zu,%zu,%zd]\n",
         sizeof(struct sigaction), sizeof(sigset_t), sizeof(pthread_attr_t),
         offsetof(struct sigaction, sa_mask), offsetof(struct sigaction, sa_flags),
         offsetof(struct sigaction, sa_restorer), sizeof(struct stat),
         EPOLL_SIZE);
  return 0;
}
