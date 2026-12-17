/* Rust process calls must preserve the current APE interpreter on Linux.
 * Trying the kernel first can select WSL's Windows MZ handler, and a machine
 * without a system APE loader cannot otherwise launch another APE reliably. */
#include <cosmo.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <spawn.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include "libc/runtime/stack.h"

/* The Rust target triple is Linux even when the APE is running on Windows. */
int done_host_is_windows(void) { return !!IsWindows(); }
int done_host_is_linux(void) { return !!IsLinux(); }

static int starts_with(const char *path, const char *magic, size_t count) {
  char bytes[6];
  int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY);
  if (fd == -1) return 0;
  ssize_t got = pread(fd, bytes, count, 0);
  close(fd);
  return got == (ssize_t)count && !memcmp(bytes, magic, count);
}

static int select_loader(const char *path, char loader[PATH_MAX], int search) {
  if (!IsLinux()) return 0;
  /* PATH searching and relative paths subject to spawn chdir actions retain
   * native resolution. Deno.execPath() supplies an absolute executable. */
  if (search && path[0] != '/') return 0;
  if (!starts_with(path, "MZqFpD", 6)) return 0;
  ssize_t length = readlink("/proc/self/exe", loader, PATH_MAX - 1);
  if (length <= 0) return 0;
  loader[length] = 0;
  if (!strcmp(loader, GetProgramExecutableName()) || !starts_with(loader, "\177ELF", 4))
    return 0;
  /* The interpreter opens a data file, so enforce the program's execute
   * permission before using it as an explicit interpreter argument. */
  if (faccessat(AT_FDCWD, path, X_OK, AT_EACCESS)) return -1;
  return 1;
}

static size_t argument_bytes(char *const argv[]) {
  size_t count = 0;
  while (argv[count]) {
    if (count >= SIZE_MAX / sizeof(char *) - 4) return 0;
    ++count;
  }
  return (count + 4) * sizeof(char *);
}

static void interpreter_arguments(char **out, char *loader, const char *path, char *const argv[]) {
  out[0] = loader;
  out[1] = "-";
  out[2] = (char *)path;
  size_t i = 0;
  do { out[i + 3] = argv[i]; } while (argv[i++]);
}

/* Keep the argv array in the caller's stack frame: exec may run after fork
 * while another thread held an allocator lock. Bound and probe the stack
 * allocation using the same helpers as Cosmopolitan's exec fallback. */
#define PREPARE_INTERPRETER(path, argv, search, failure) \
  char loader[PATH_MAX]; \
  int selected = select_loader(path, loader, search); \
  if (selected < 0) return failure; \
  char **arguments = NULL; \
  if (selected) { \
    size_t bytes = argument_bytes(argv); \
    if (!bytes || bytes > LONG_MAX || __get_safe_size(bytes, 4096) < (long)bytes) { errno = ENOMEM; return failure; } \
    arguments = __builtin_alloca(bytes); \
    CheckLargeStackAllocation(arguments, bytes); \
    interpreter_arguments(arguments, loader, path, argv); \
  }

int done_rs_execve(const char *path, char *const argv[], char *const envp[]) {
  PREPARE_INTERPRETER(path, argv, 0, -1);
  return execve(selected ? loader : path, selected ? arguments : argv, envp);
}

int done_rs_execvp(const char *path, char *const argv[]) {
  PREPARE_INTERPRETER(path, argv, 1, -1);
  return selected ? execve(loader, arguments, environ) : execvp(path, argv);
}

int done_rs_execvpe(const char *path, char *const argv[], char *const envp[]) {
  PREPARE_INTERPRETER(path, argv, 1, -1);
  return selected ? execve(loader, arguments, envp) : execvpe(path, argv, envp);
}

int done_rs_posix_spawn(int *pid, const char *path, const posix_spawn_file_actions_t *actions,
                        const posix_spawnattr_t *attributes, char *const argv[], char *const envp[]) {
  PREPARE_INTERPRETER(path, argv, 1, errno);
  return posix_spawn(pid, selected ? loader : path, actions, attributes,
                     selected ? arguments : argv, envp);
}

int done_rs_posix_spawnp(int *pid, const char *path, const posix_spawn_file_actions_t *actions,
                         const posix_spawnattr_t *attributes, char *const argv[], char *const envp[]) {
  PREPARE_INTERPRETER(path, argv, 1, errno);
  return selected ? posix_spawn(pid, loader, actions, attributes, arguments, envp) :
                    posix_spawnp(pid, path, actions, attributes, argv, envp);
}
