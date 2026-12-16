/* Embedder hooks for the official Bellard runtime, applied by the tracked
 * embedder-hook patch. This is not a QuickJS-ng header. */
#ifndef DONE_QJS_HOOKS_H
#define DONE_QJS_HOOKS_H
#include "quickjs.h"
#include <stdbool.h>
typedef void DonePromiseHook(JSContext *, int, JSValue, JSValue, void *);
typedef JSValue DoneCaptureJob(JSContext *, void *);
typedef void DoneSetJob(JSContext *, JSValue, void *);
typedef void DoneMemoryLimit(JSRuntime *, void *);
typedef void DoneDynamicImport(JSContext *, JSValue, JSValue, JSValue, JSValue, const JSValue *);
typedef int DoneImportMeta(JSContext *, JSModuleDef *, JSValue);
static DoneDynamicImport *done_dynamic_import;
static DoneImportMeta *done_import_meta;
static int done_initialize_import_meta(JSContext *, JSModuleDef *);
static void done_promise_hook(JSContext *, int, JSValue, JSValue);
static int done_keep_target(JSContext *, JSValue);
static void done_clear_kept(JSRuntime *);
typedef struct DoneAwaitFrame {
    JSValue function;
    JSValue receiver;
    JSValue function_name;
    JSValue owner_name;
    int pc_offset;
} DoneAwaitFrame;
static void done_await_frame_names(JSContext *, DoneAwaitFrame *, JSValueConst, JSAtom);
static void done_build_async_backtrace(JSContext *, JSValue, const char *, int, int, int);
static void done_prepare_backtrace(JSContext *, JSValue, const char *, int, int, int,
                                   const DoneAwaitFrame *, int);
#endif
