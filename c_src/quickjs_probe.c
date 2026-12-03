/* Engine-only APE probe; this is not the Deno runtime or CLI. */
#define _COSMO_SOURCE
#include <libc/dce.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "quickjs.h"

int main(int argc, char **argv) {
  int snapshot_probe = argc == 2 && strcmp(argv[1], "--snapshot-closure") == 0;
  if (argc != 1 && !snapshot_probe) return 2;
  JSRuntime *runtime = JS_NewRuntime();
  if (!runtime) return 1;
  JSContext *context = JS_NewContext(runtime);
  if (!context) { JS_FreeRuntime(runtime); return 1; }
  int status = 1;
  if (snapshot_probe) {
    const char *closure = "(() => { const captured = 42; return () => captured; })()";
    JSValue function = JS_Eval(context, closure, strlen(closure), "closure.js", JS_EVAL_TYPE_GLOBAL);
    if (!JS_IsException(function)) {
      size_t size = 0;
      uint8_t *bytes = JS_WriteObject(context, &size, function,
                                     JS_WRITE_OBJ_BYTECODE | JS_WRITE_OBJ_REFERENCE);
      if (!bytes) {
        JSValue exception = JS_GetException(context);
        const char *message = JS_ToCString(context, exception);
        fprintf(stderr, "official QuickJS closure snapshot: %s\n", message ? message : "unknown error");
        JS_FreeCString(context, message);
        JS_FreeValue(context, exception);
        status = 78;
      } else {
        js_free(context, bytes);
        status = 0;
      }
    }
    JS_FreeValue(context, function);
    goto cleanup;
  }
  const char *program = "6 * 7";
  JSValue result = JS_Eval(context, program, strlen(program), "probe.js", JS_EVAL_TYPE_GLOBAL);
  int32_t answer = 0;
  if (JS_IsException(result) || JS_ToInt32(context, &answer, result) || answer != 42) goto done;
  JS_FreeValue(context, result);

  program = "throw new Error('probe-error')";
  result = JS_Eval(context, program, strlen(program), "probe-error.js", JS_EVAL_TYPE_GLOBAL);
  if (!JS_IsException(result)) goto done;
  JS_FreeValue(context, result);
  JSValue exception = JS_GetException(context);
  JSValue message = JS_GetPropertyStr(context, exception, "message");
  const char *text = JS_ToCString(context, message);
  int correct_exception = text && strcmp(text, "probe-error") == 0;
  JS_FreeCString(context, text);
  JS_FreeValue(context, message);
  JS_FreeValue(context, exception);
  if (!correct_exception) goto cleanup;

  JSMemoryUsage before, garbage, after;
  JS_RunGC(runtime);
  JS_ComputeMemoryUsage(runtime, &before);
  for (int i = 0; i < 1000; i++) {
    JSValue object = JS_NewObject(context);
    if (JS_IsException(object)) goto cleanup;
    if (JS_SetPropertyStr(context, object, "self", JS_DupValue(context, object)) < 0) {
      JS_FreeValue(context, object);
      goto cleanup;
    }
    JS_FreeValue(context, object);
  }
  JS_ComputeMemoryUsage(runtime, &garbage);
  JS_RunGC(runtime);
  JS_ComputeMemoryUsage(runtime, &after);
  if (garbage.obj_count <= before.obj_count || after.obj_count != before.obj_count) goto cleanup;
  printf("{\"kind\":\"engine-probe\",\"engine\":\"quickjs\",\"evaluation\":42,"
         "\"exceptions\":true,\"gc\":true,\"os\":\"%s\"}\n",
         IsWindows() ? "windows" : IsLinux() ? "linux" : "unverified");
  status = 0;
  goto cleanup;
done:
  JS_FreeValue(context, result);
cleanup:
  JS_FreeContext(context);
  JS_FreeRuntime(runtime);
  return status;
}
