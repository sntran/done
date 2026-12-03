/* WAMR includes this obsolete header but never uses timeb or ftime.
 * Cosmopolitan provides time interfaces in sys/time.h. Deliberately provide
 * no ftime implementation: code requiring that API must fail to compile. */
#ifndef DONE_COM_COMPAT_SYS_TIMEB_H
#define DONE_COM_COMPAT_SYS_TIMEB_H
#include <sys/time.h>
#endif
