/* Exercise Linux ABI constants against the real Cosmopolitan socket backend. */
#include <arpa/inet.h>
#include <cosmo.h>
#include <errno.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

int done_rs_socket(int,int,int);
int done_rs_bind(int,const struct sockaddr*,unsigned);
int done_rs_connect(int,const struct sockaddr*,unsigned);
int done_rs_listen(int,int);
int done_rs_accept4(int,struct sockaddr*,unsigned*,int);
int done_rs_getsockname(int,struct sockaddr*,unsigned*);
int done_rs_getpeername(int,struct sockaddr*,unsigned*);
int done_rs_getsockopt(int,int,int,void*,unsigned*);
int done_rs_setsockopt(int,int,int,const void*,unsigned);
int done_rs_shutdown(int,int);
ssize_t done_rs_send(int,const void*,size_t,int);
ssize_t done_rs_recv(int,void*,size_t,int);
ssize_t done_rs_read(int,void*,size_t);
int done_rs_socket_errno(int);

static unsigned checks;
#define CHECK(x) do { ++checks; if (!(x)) { fprintf(stderr,"line %d: %s errno=%d\n",__LINE__,#x,errno); exit(1); } } while(0)

static void connection(int family) {
  struct sockaddr_storage address = {0};
  unsigned size;
  if (family == 2) {
    struct sockaddr_in *in = (struct sockaddr_in *)&address;
    in->sin_family = 2;
    in->sin_addr.s_addr = htonl(0x7f000001);
    size = sizeof(*in);
  } else {
    struct sockaddr_in6 *in = (struct sockaddr_in6 *)&address;
    in->sin6_family = 10;
    in->sin6_addr.s6_addr[15] = 1;
    size = sizeof(*in);
  }
  int server = done_rs_socket(family, 1 | 0x800 | 0x80000, 0);
  CHECK(server >= 0);
  int yes = 1;
  CHECK(done_rs_setsockopt(server, 1, 2, &yes, 4) == 0);
  if (family == 10) CHECK(done_rs_setsockopt(server, 41, 26, &yes, 4) == 0);
  CHECK(done_rs_bind(server, (struct sockaddr *)&address, size) == 0);
  CHECK(done_rs_listen(server, 5) == 0);
  struct { struct sockaddr_storage address; unsigned char guard[16]; } local;
  memset(&local, 0xa5, sizeof(local));
  unsigned length = sizeof(local.address);
  CHECK(done_rs_getsockname(server, (struct sockaddr *)&local.address, &length) == 0);
  CHECK(length == size && local.address.ss_family == family);
  for (int i = 0; i < 16; ++i) CHECK(local.guard[i] == 0xa5);
  int type = 0;
  length = sizeof(type);
  CHECK(done_rs_getsockopt(server, 1, 3, &type, &length) == 0 && type == 1 && length == 4);
  int client = done_rs_socket(family, 1 | 0x800 | 0x80000, 0);
  CHECK(client >= 0);
  int rc = done_rs_connect(client, (struct sockaddr *)&local.address, size);
  CHECK(rc == 0 || (rc == -1 && errno == 115));
  struct pollfd ready = {client, POLLOUT, 0};
  CHECK(poll(&ready, 1, 2000) == 1);
  int error = -1;
  length = sizeof(error);
  CHECK(done_rs_getsockopt(client, 1, 4, &error, &length) == 0 && error == 0);
  CHECK(done_rs_setsockopt(client, 6, 1, &yes, 4) == 0);
  ready.fd = server; ready.events = POLLIN;
  CHECK(poll(&ready, 1, 2000) == 1);
  length = sizeof(address);
  int accepted = done_rs_accept4(server, (struct sockaddr *)&address, &length, 0x800 | 0x80000);
  CHECK(accepted >= 0 && address.ss_family == family);
  unsigned char buffer[8] = {0};
  CHECK(done_rs_recv(accepted, buffer, sizeof(buffer), 0) == -1 && errno == 11);
  CHECK(done_rs_read(accepted, buffer, sizeof(buffer)) == -1 && errno == 11);
  CHECK(done_rs_send(client, "done", 4, 0x4000) == 4);
  ready.fd = accepted;
  CHECK(poll(&ready, 1, 2000) == 1);
  CHECK(done_rs_recv(accepted, buffer, sizeof(buffer), 0) == 4 && !memcmp(buffer,"done",4));
  length = sizeof(address);
  CHECK(done_rs_getpeername(client, (struct sockaddr *)&address, &length) == 0 && address.ss_family == family);
  CHECK(done_rs_shutdown(client, 1) == 0);
  close(client); close(accepted); close(server);

  /* The listener's port is now closed: SO_ERROR must return Linux ECONNREFUSED. */
  client = done_rs_socket(family, 1 | 0x800, 0);
  CHECK(client >= 0);
  rc = done_rs_connect(client, (struct sockaddr *)&local.address, size);
  CHECK(rc == -1 && (errno == 115 || errno == 111));
  if (errno == 115) {
    ready.fd = client; ready.events = POLLOUT;
    /* Windows may retry a refused loopback SYN for over two seconds.
     * This checks completion/error translation, not connection latency. */
    CHECK(poll(&ready, 1, 10000) == 1);
    length = sizeof(error); error = 0;
    CHECK(done_rs_getsockopt(client, 1, 4, &error, &length) == 0 && error == 111);
  }
  close(client);
}
int main(void) {
  CHECK(done_rs_socket_errno(EINPROGRESS) == 115);
  CHECK(done_rs_socket_errno(ECONNREFUSED) == 111);
  CHECK(done_rs_socket_errno(EWOULDBLOCK) == 11);
  CHECK(done_rs_socket_errno(ECONNRESET) == 104);
  connection(2);
  connection(10);
  printf("{\"socket_abi_checks\":%u,\"passed\":true}\n",checks);
}
