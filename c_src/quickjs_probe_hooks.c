/* The locked QuickJS source contains integration hooks implemented by v8x's
 * Rust facade. This C-only engine probe does not implement that facade.
 * Every such hook exits if reached, so a passing probe cannot silently depend
 * on fake snapshots, debugger/coverage, ICU collation, or V8 error formatting.
 * These functions must never be linked into the Deno runtime experiment. */
#include <stdio.h>
#include <stdlib.h>
#include "quickjs.h"

_Noreturn void deno_com_probe_host_hook_unavailable(const char *name) {
  fprintf(stderr, "engine-probe: unavailable v8x host integration: %s\n", name);
  exit(70);
}

#define UNAVAILABLE() deno_com_probe_host_hook_unavailable(__func__)

void v82jsc_coverage_function(const void *key, const char *function_name,
    const char *filename, const char *source, size_t source_len, int line, int column) {
  UNAVAILABLE();
}
void v82jsc_coverage_location(const void *key, int line, int column) { UNAVAILABLE(); }
void v82jsc_coverage_hit(const void *key, uint32_t pc, int line, int column) { UNAVAILABLE(); }
void v82jsc_coverage_range(const void *key, uint32_t start, uint32_t end) { UNAVAILABLE(); }
void v82jsc_coverage_range_hit(const void *key, uint32_t start, uint32_t end) { UNAVAILABLE(); }
void v82jsc_coverage_function_hit(const void *key) { UNAVAILABLE(); }
void v82jsc_debugger_statement(void) { UNAVAILABLE(); }
JSValue v82jsc_throw_type_error_not_a_function_at(JSContext *ctx,
    const char *filename, int line, int column) { UNAVAILABLE(); }
int v82jsc_snapshot_write_host_object(JSContext *ctx, JSValueConst obj,
    uint8_t *buffer, size_t *size) { UNAVAILABLE(); }
int v82jsc_snapshot_read_host_object(JSContext *ctx, const uint8_t *buffer,
    size_t size, JSValue *obj) { UNAVAILABLE(); }
bool v82jsc_snapshot_host_object_has_prototype(JSValueConst obj) { UNAVAILABLE(); }
int v82jsc_locale_compare_utf32(const uint32_t *left, int left_len,
    const uint32_t *right, int right_len, int numeric) { UNAVAILABLE(); }
