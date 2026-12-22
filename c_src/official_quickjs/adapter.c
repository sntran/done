/* dOne's v8x ABI bridge to Fabrice Bellard's QuickJS 2026-06-04.
 * The included core is the checksummed official source with tracked embedder hooks
 * and upstream Bellard correctness backports. No QuickJS-ng engine source is used here. */
#include "hooks.h"
#include "quickjs.c"

_Static_assert(sizeof(JSValue) == 16, "v8x requires 64-bit JSValue ABI");
_Static_assert(sizeof(JSMemoryUsage) == 26 * sizeof(int64_t), "memory usage ABI");

static void done_unsupported(const char *operation)
{
    fprintf(stderr, "dOne official QuickJS: unsupported %s\n", operation);
    abort();
}
static JSValue done_unsupported_value(JSContext *ctx, const char *operation)
{
    return JS_ThrowTypeError(ctx, "official QuickJS does not support %s", operation);
}
static int done_class(JSValue v, int id)
{
    return JS_IsObject(v) && JS_VALUE_GET_OBJ(v)->class_id == id;
}

const char *done_qjs_JS_GetVersion(void) { return "QuickJS 2026-06-04 (Bellard)"; }
JSClassID done_qjs_JS_NewClassID(JSRuntime *rt, JSClassID *id)
{
    (void)rt;
    /* Official IDs are process-global; never reuse an ID across runtimes. */
    static atomic_flag lock = ATOMIC_FLAG_INIT;
    while (atomic_flag_test_and_set(&lock)) {}
    JSClassID result = JS_NewClassID(id);
    atomic_flag_clear(&lock);
    return result;
}
void done_qjs_JS_FreeValue(JSContext *ctx, JSValue v) { JS_FreeValue(ctx, v); }
void done_qjs_JS_FreeValueRT(JSRuntime *rt, JSValue v) { JS_FreeValueRT(rt, v); }
JSValue done_qjs_JS_DupValue(JSContext *ctx, JSValue v) { return JS_DupValue(ctx, v); }
JSValue done_qjs_JS_DupValueRT(JSRuntime *rt, JSValue v) { return JS_DupValueRT(rt, v); }
JSValue done_qjs_JS_GetProperty(JSContext *ctx, JSValue v, JSAtom a) { return JS_GetProperty(ctx, v, a); }
int done_qjs_JS_SetProperty(JSContext *ctx, JSValue v, JSAtom a, JSValue x) { return JS_SetProperty(ctx, v, a, x); }
bool done_qjs_JS_IsFunction(JSContext *ctx, JSValue v) { return JS_IsFunction(ctx, v) != 0; }
bool done_qjs_JS_IsConstructor(JSContext *ctx, JSValue v) { return JS_IsConstructor(ctx, v) != 0; }
bool done_qjs_JS_IsJobPending(JSRuntime *rt) { return JS_IsJobPending(rt) != 0; }
bool done_qjs_JS_HasException(JSContext *ctx) { return JS_HasException(ctx) != 0; }
bool done_qjs_JS_IsError(JSValue v) { return done_class(v, JS_CLASS_ERROR); }
bool done_qjs_JS_IsArray(JSValue v) { return done_class(v, JS_CLASS_ARRAY); }
bool done_qjs_JS_IsRegExp(JSValue v) { return done_class(v, JS_CLASS_REGEXP); }
bool done_qjs_JS_IsPromise(JSValue v) { return done_class(v, JS_CLASS_PROMISE); }
bool done_qjs_JS_IsProxy(JSValue v) { return done_class(v, JS_CLASS_PROXY); }
bool done_qjs_JS_IsWeakMap(JSValue v) { return done_class(v, JS_CLASS_WEAKMAP); }
bool done_qjs_JS_IsWeakSet(JSValue v) { return done_class(v, JS_CLASS_WEAKSET); }
bool done_qjs_JS_IsPlainObject(JSValue v) { return done_class(v, JS_CLASS_OBJECT); }
/* Native brands must not observe prototypes or @@toStringTag getters. */
const char *done_qjs_JS_ClassTag(JSValue value)
{
    if (!JS_IsObject(value)) return NULL;
    switch (JS_VALUE_GET_OBJ(value)->class_id) {
    case JS_CLASS_DATE: return "Date";
    case JS_CLASS_ARGUMENTS:
    case JS_CLASS_MAPPED_ARGUMENTS: return "Arguments";
    case JS_CLASS_BIG_INT: return "BigInt";
    case JS_CLASS_BOOLEAN: return "Boolean";
    case JS_CLASS_NUMBER: return "Number";
    case JS_CLASS_STRING: return "String";
    case JS_CLASS_SYMBOL: return "Symbol";
    case JS_CLASS_REGEXP: return "RegExp";
    case JS_CLASS_MAP: return "Map";
    case JS_CLASS_SET: return "Set";
    case JS_CLASS_MAP_ITERATOR: return "Map Iterator";
    case JS_CLASS_SET_ITERATOR: return "Set Iterator";
    case JS_CLASS_GENERATOR:
    case JS_CLASS_ASYNC_GENERATOR: return "Generator";
    case JS_CLASS_WEAKMAP: return "WeakMap";
    case JS_CLASS_WEAKSET: return "WeakSet";
    case JS_CLASS_MODULE_NS: return "Module";
    case JS_CLASS_ARRAY_BUFFER: return "ArrayBuffer";
    case JS_CLASS_SHARED_ARRAY_BUFFER: return "SharedArrayBuffer";
    case JS_CLASS_DATAVIEW: return "DataView";
    default: return NULL;
    }
}

int done_qjs_JS_CollectionType(JSValue v)
{ return done_class(v, JS_CLASS_MAP) ? 1 : done_class(v, JS_CLASS_SET) ? 2 : 0; }
uint32_t done_qjs_JS_CollectionSize(JSValue value)
{
    int type = done_qjs_JS_CollectionType(value);
    if (!type) return 0;
    JSMapState *map = JS_GetOpaque(value, type == 1 ? JS_CLASS_MAP : JS_CLASS_SET);
    return map->record_count;
}
JSValue done_qjs_JS_CollectionEntries(JSContext *ctx, JSValue value)
{
    int type = done_qjs_JS_CollectionType(value);
    if (!type) return JS_ThrowTypeError(ctx, "expected Map or Set");
    JSMapState *map = JS_GetOpaque(value, type == 1 ? JS_CLASS_MAP : JS_CLASS_SET);
    unsigned width = type == 1 ? 2 : 1;
    if (map->record_count > UINT32_MAX / width)
        return JS_ThrowRangeError(ctx, "collection too large to clone");
    JSValue array = JS_NewArray(ctx);
    if (JS_IsException(array)) return array;
    struct list_head *entry;
    uint32_t index = 0;
    list_for_each(entry, &map->records) {
        JSMapRecord *record = list_entry(entry, JSMapRecord, link);
        if (record->empty) continue;
        if (JS_DefinePropertyValueUint32(ctx, array, index++, JS_DupValue(ctx, record->key), JS_PROP_C_W_E) < 0)
            goto fail;
        if (type == 1 && JS_DefinePropertyValueUint32(ctx, array, index++, JS_DupValue(ctx, record->value), JS_PROP_C_W_E) < 0)
            goto fail;
    }
    return array;
 fail:
    JS_FreeValue(ctx, array);
    return JS_EXCEPTION;
}
JSValue done_qjs_JS_NewCloneCollection(JSContext *ctx, int type)
{
    if (type != 1 && type != 2) return JS_ThrowTypeError(ctx, "invalid collection type");
    return js_map_constructor(ctx, JS_UNDEFINED, 0, NULL, type == 2);
}
int done_qjs_JS_AddCloneCollection(JSContext *ctx, JSValue collection, JSValue key, JSValue value)
{
    int type = done_qjs_JS_CollectionType(collection);
    if (!type) return -1;
    JSValueConst args[2] = {key, value};
    JSValue result = js_map_set(ctx, collection, type == 1 ? 2 : 1, args, type == 2);
    int ok = !JS_IsException(result);
    JS_FreeValue(ctx, result);
    return ok ? 0 : -1;
}
double done_qjs_JS_DateValue(JSContext *ctx, JSValue value)
{
    if (!done_class(value, JS_CLASS_DATE)) return NAN;
    double milliseconds;
    return JS_ThisTimeValue(ctx, &milliseconds, value) ? NAN : milliseconds;
}
bool done_qjs_JS_AtomIsArrayIndex(JSContext *ctx, uint32_t *index, JSAtom atom)
{
    return JS_AtomIsArrayIndex(ctx, index, atom) != 0;
}
int done_qjs_JS_OwnEnumerableProperty(JSContext *ctx, JSValue obj, JSAtom atom)
{
    JSPropertyDescriptor descriptor;
    int result = JS_GetOwnProperty(ctx, &descriptor, obj, atom);
    if (result <= 0) return result;
    int enumerable = !!(descriptor.flags & JS_PROP_ENUMERABLE);
    JS_FreeValue(ctx, descriptor.value);
    JS_FreeValue(ctx, descriptor.getter);
    JS_FreeValue(ctx, descriptor.setter);
    return enumerable;
}
int done_qjs_JS_DefineCloneProperty(JSContext *ctx, JSValue obj, JSAtom atom, JSValue value)
{ return JS_DefinePropertyValue(ctx, obj, atom, value, JS_PROP_C_W_E); }
JSValue done_qjs_JS_NewCloneArray(JSContext *ctx, uint32_t length)
{
    JSValue array = JS_NewArray(ctx);
    if (!JS_IsException(array) && JS_SetPropertyStr(ctx, array, "length", JS_NewUint32(ctx, length)) < 0) {
        JS_FreeValue(ctx, array);
        return JS_EXCEPTION;
    }
    return array;
}
int done_qjs_JS_CloneViewInfo(JSContext *ctx, JSValue view, JSValue *buffer,
                            uint32_t *offset, uint32_t *length)
{
    if (!JS_IsObject(view)) return 0;
    JSObject *obj = JS_VALUE_GET_OBJ(view);
    int type;
    if (obj->class_id == JS_CLASS_DATAVIEW) type = 255;
    else if (obj->class_id >= JS_CLASS_UINT8C_ARRAY && obj->class_id <= JS_CLASS_FLOAT64_ARRAY)
        type = obj->class_id - JS_CLASS_UINT8C_ARRAY + 1;
    else return 0;
    JSTypedArray *array = obj->u.typed_array;
    if (array->buffer->u.array_buffer->detached) {
        JS_ThrowTypeErrorDetachedArrayBuffer(ctx);
        return -1;
    }
    *offset = array->offset;
    *length = type == 255 ? array->length : obj->u.array.count;
    *buffer = JS_DupValue(ctx, JS_MKPTR(JS_TAG_OBJECT, array->buffer));
    return type;
}
JSValue done_qjs_JS_NewCloneView(JSContext *ctx, int type, JSValue buffer,
                               uint32_t offset, uint32_t length)
{
    JSValueConst args[3] = {buffer, JS_NewUint32(ctx, offset), JS_NewUint32(ctx, length)};
    if (type == 255) return js_dataview_constructor(ctx, JS_UNDEFINED, 3, args);
    if (type < 1 || type > JS_TYPED_ARRAY_COUNT) return JS_ThrowTypeError(ctx, "invalid view type");
    return js_typed_array_constructor(ctx, JS_UNDEFINED, 3, args, JS_CLASS_UINT8C_ARRAY + type - 1);
}
bool done_qjs_JS_IsStrictEqual(JSContext *ctx, JSValue a, JSValue b) { return js_strict_eq(ctx, a, b) != 0; }
void done_qjs_JS_SetCanBlock(JSRuntime *rt, bool enabled) { JS_SetCanBlock(rt, enabled); }
const char *done_qjs_JS_ToCStringLen2(JSContext *ctx, size_t *len, JSValue v, bool cesu8) { return JS_ToCStringLen2(ctx, len, v, cesu8); }
JSValue done_qjs_JS_NewArrayBuffer(JSContext *ctx, uint8_t *buf, size_t len,
                                 JSFreeArrayBufferDataFunc *free_func, void *opaque, bool shared)
{ return JS_NewArrayBuffer(ctx, buf, len, free_func, opaque, shared); }
/* v8x carries one extra bool after this common prefix. Official always
 * initializes newly allocated SAB memory, so its default satisfies that flag. */
void done_qjs_JS_SetSharedArrayBufferFunctions(JSRuntime *rt, const JSSharedArrayBufferFunctions *sf)
{ JS_SetSharedArrayBufferFunctions(rt, sf); }
size_t done_qjs_JS_GetGCThreshold(JSRuntime *rt) { return rt->malloc_gc_threshold; }
size_t done_qjs_v82jsc_malloc_size(JSRuntime *rt) { return rt->malloc_ctx.malloc_state.malloc_size; }
void done_qjs_JS_SetMemoryLimitHandler(JSRuntime *rt, DoneMemoryLimit *fn, void *opaque)
{ rt->done_memory_limit = fn; rt->done_memory_opaque = opaque; }
void done_qjs_JS_SetUncatchableError(JSContext *ctx, JSValue v)
{
    set_value(ctx, &ctx->rt->done_uncatchable_error, JS_DupValue(ctx, v));
    if (JS_IsObject(v) && JS_IsObject(ctx->rt->current_exception) &&
        JS_VALUE_GET_OBJ(v) == JS_VALUE_GET_OBJ(ctx->rt->current_exception))
        JS_SetUncatchableException(ctx, TRUE);
}
void done_qjs_JS_ResetUncatchableError(JSContext *ctx)
{
    set_value(ctx, &ctx->rt->done_uncatchable_error, JS_UNDEFINED);
    JS_SetUncatchableException(ctx, FALSE);
}
void done_qjs_JS_TriggerInterrupt(JSContext *ctx) { ctx->interrupt_counter = 0; }
JSValue done_qjs_JS_ToObject(JSContext *ctx, JSValue v) { return JS_ToObject(ctx, v); }
int done_qjs_JS_ToBigUint64(JSContext *ctx, uint64_t *out, JSValue v)
{ return JS_ToBigInt64(ctx, (int64_t *)out, v); }
int done_qjs_JS_GetLength(JSContext *ctx, JSValue v, int64_t *out)
{ return js_get_length64(ctx, out, v); }
int done_qjs_JS_GetTypedArrayType(JSValue v)
{
    if (!JS_IsObject(v)) return -1;
    int id = JS_VALUE_GET_OBJ(v)->class_id;
    if (id < JS_CLASS_UINT8C_ARRAY || id > JS_CLASS_FLOAT64_ARRAY) return -1;
    return id - JS_CLASS_UINT8C_ARRAY;
}
JSValue done_qjs_JS_NewSymbol(JSContext *ctx, const char *description, int global)
{
    if (!description && !global) return JS_NewSymbol(ctx, NULL, JS_ATOM_TYPE_SYMBOL);
    if (!description) description = "undefined";
    JSValue text = JS_NewString(ctx, description);
    if (JS_IsException(text)) return text;
    JSValue result = global ? js_symbol_for(ctx, JS_UNDEFINED, 1, &text) :
        JS_NewSymbol(ctx, JS_VALUE_GET_STRING(text), JS_ATOM_TYPE_SYMBOL);
    if (global) JS_FreeValue(ctx, text); /* JS_NewSymbol consumes the string */
    return result;
}
JSValue done_qjs_JS_GetProxyTarget(JSContext *ctx, JSValue v)
{
    JSProxyData *p = JS_GetOpaque(v, JS_CLASS_PROXY);
    return !p ? JS_UNDEFINED : p->is_revoked ? JS_NULL : JS_DupValue(ctx, p->target);
}
JSValue done_qjs_JS_GetProxyHandler(JSContext *ctx, JSValue v)
{
    JSProxyData *p = JS_GetOpaque(v, JS_CLASS_PROXY);
    return !p ? JS_UNDEFINED : p->is_revoked ? JS_NULL : JS_DupValue(ctx, p->handler);
}
JSValue done_qjs_JS_NewProxy(JSContext *ctx, JSValue target, JSValue handler)
{
    JSValue args[2] = {target, handler};
    return js_proxy_constructor(ctx, JS_UNDEFINED, 2, args);
}
JSValue done_qjs_JS_PromiseThen(JSContext *ctx, JSValue p, JSValue ok, JSValue error)
{
    if (!JS_GetOpaque2(ctx, p, JS_CLASS_PROMISE)) return JS_EXCEPTION;
    JSValue handlers[2] = {ok, error}, resolving_funcs[2];
    JSValue parent = ctx->rt->done_promise_parent;
    int active = ctx->rt->done_promise_parent_active;
    ctx->rt->done_promise_parent = p;
    ctx->rt->done_promise_parent_active = 1;
    JSValue result = JS_NewPromiseCapability(ctx, resolving_funcs);
    ctx->rt->done_promise_parent = parent;
    ctx->rt->done_promise_parent_active = active;
    if (JS_IsException(result)) return result;
    int status = perform_promise_then(ctx, p, handlers, resolving_funcs);
    JS_FreeValue(ctx, resolving_funcs[0]);
    JS_FreeValue(ctx, resolving_funcs[1]);
    if (status) { JS_FreeValue(ctx, result); return JS_EXCEPTION; }
    return result;
}
bool done_qjs_JS_PromiseHasHandler(JSValue p)
{
    JSPromiseData *s = JS_GetOpaque(p, JS_CLASS_PROMISE);
    return s && s->is_handled;
}
void done_qjs_JS_PromiseMarkAsHandled(JSContext *ctx, JSValue p)
{
    JSPromiseData *s = JS_GetOpaque(p, JS_CLASS_PROMISE);
    if (s && !s->is_handled) {
        s->is_handled = TRUE;
        if (s->promise_state == JS_PROMISE_REJECTED && ctx->rt->host_promise_rejection_tracker)
            ctx->rt->host_promise_rejection_tracker(ctx, p, s->promise_result, TRUE,
                ctx->rt->host_promise_rejection_tracker_opaque);
    }
}
static void done_promise_hook(JSContext *ctx, int kind, JSValue promise, JSValue parent)
{
    if (ctx->rt->done_promise_hook && !JS_IsUndefined(promise))
        ctx->rt->done_promise_hook(ctx, kind, promise, parent, ctx->rt->done_promise_opaque);
}
void done_qjs_JS_SetPromiseHook(JSRuntime *rt, DonePromiseHook *hook, void *opaque)
{ rt->done_promise_hook = hook; rt->done_promise_opaque = opaque; }
void done_qjs_JS_SetJobContextHooks(JSRuntime *rt, DoneCaptureJob *capture, DoneSetJob *set, void *opaque)
{ rt->done_capture_job = capture; rt->done_set_job = set; rt->done_job_opaque = opaque; }
void done_qjs_JS_SetDynamicImportHook(DoneDynamicImport *fn) { done_dynamic_import = fn; }
void done_qjs_JS_SetImportMetaHook(DoneImportMeta *fn) { done_import_meta = fn; }
static int done_initialize_import_meta(JSContext *ctx, JSModuleDef *m)
{
    if (m->done_meta_initialized || !done_import_meta) return 0;
    JSValue meta = JS_GetImportMeta(ctx, m);
    if (JS_IsException(meta)) return -1;
    m->done_meta_initialized = TRUE;
    int result = done_import_meta(ctx, m, meta);
    JS_FreeValue(ctx, meta);
    return result;
}
void done_qjs_v82jsc_mark_import_meta_initialized(JSModuleDef *m) { m->done_meta_initialized = TRUE; }
int done_qjs_v82jsc_module_is_evaluated(JSModuleDef *m) { return m->status == JS_MODULE_STATUS_EVALUATED; }
int done_qjs_v82jsc_module_eval_started(JSModuleDef *m) { return m->status >= JS_MODULE_STATUS_EVALUATING; }
int done_qjs_v82jsc_module_is_evaluating_async(JSModuleDef *m) { return m->status == JS_MODULE_STATUS_EVALUATING_ASYNC; }
JSValue done_qjs_v82jsc_module_get_exception(JSContext *ctx, JSModuleDef *m)
{ return m->eval_has_exception ? JS_DupValue(ctx, m->eval_exception) : JS_UNDEFINED; }
JSModuleDef *done_qjs_v82jsc_get_loaded_module(JSContext *ctx, const char *name)
{
    JSAtom atom = JS_NewAtom(ctx, name);
    JSModuleDef *m = js_find_loaded_module(ctx, atom);
    JS_FreeAtom(ctx, atom);
    return m;
}
int done_qjs_v82jsc_has_loaded_module(JSContext *ctx, const char *name)
{ return done_qjs_v82jsc_get_loaded_module(ctx, name) != NULL; }
int done_qjs_v82jsc_link_module(JSContext *ctx, JSModuleDef *m)
{
    if (!m) return -1;
    if (m->status == JS_MODULE_STATUS_LINKED ||
        m->status == JS_MODULE_STATUS_EVALUATING ||
        m->status == JS_MODULE_STATUS_EVALUATING_ASYNC ||
        m->status == JS_MODULE_STATUS_EVALUATED)
        return 0;
    JSValue module = JS_MKPTR(JS_TAG_MODULE, m);
    if (JS_ResolveModule(ctx, module) < 0) return -1;
    /* COMPILE_ONLY leaves func_obj tagged as bytecode. Linking needs a real
     * closure and its variable references, recursively including dependencies. */
    if (js_create_module_function(ctx, m) < 0) return -1;
    return js_link_module(ctx, m);
}
JSValue done_qjs_v82jsc_new_module_namespace(JSContext *ctx)
{
    JSValue ns = JS_NewObjectClass(ctx, JS_CLASS_MODULE_NS);
    if (JS_IsException(ns)) return ns;
    if (JS_DefinePropertyValue(ctx, ns, JS_ATOM_Symbol_toStringTag,
                               JS_AtomToString(ctx, JS_ATOM_Module), 0) < 0) {
        JS_FreeValue(ctx, ns); return JS_EXCEPTION;
    }
    return ns;
}
int done_qjs_v82jsc_module_namespace_set(JSContext *ctx, JSValue ns, const char *name, JSValue value)
{
    if (!done_class(ns, JS_CLASS_MODULE_NS)) {
        JS_FreeValue(ctx, value); JS_ThrowTypeError(ctx, "not a module namespace"); return -1;
    }
    JSAtom atom = JS_NewAtom(ctx, name);
    if (atom == JS_ATOM_NULL) { JS_FreeValue(ctx, value); return -1; }
    JSObject *p = JS_VALUE_GET_OBJ(ns);
    JSProperty *property;
    JSShapeProperty *shape = find_own_property(&property, p, atom);
    if (shape && (shape->flags & JS_PROP_TMASK) == JS_PROP_VARREF) {
        set_value(ctx, property->u.var_ref->pvalue, value);
        JS_FreeAtom(ctx, atom); return 0;
    }
    JSVarRef *ref = js_create_var_ref(ctx, FALSE);
    if (!ref) { JS_FreeAtom(ctx, atom); JS_FreeValue(ctx, value); return -1; }
    set_value(ctx, &ref->value, value);
    property = add_property(ctx, p, atom, JS_PROP_ENUMERABLE | JS_PROP_WRITABLE | JS_PROP_VARREF);
    JS_FreeAtom(ctx, atom);
    if (!property) { free_var_ref(ctx->rt, ref); return -1; }
    property->u.var_ref = ref;
    return 0;
}
JSValue done_qjs_v82jsc_global_var_obj(JSContext *ctx) { return JS_DupValue(ctx, ctx->global_var_obj); }
JSValue done_qjs_v82jsc_new_weak_ref(JSContext *ctx, JSValue target)
{
    if (!js_weakref_is_target(target)) return JS_ThrowTypeError(ctx, "invalid weak target");
    JSValue obj = JS_NewObjectClass(ctx, JS_CLASS_WEAK_REF);
    if (JS_IsException(obj)) return obj;
    JSWeakRefData *data = js_mallocz(ctx, sizeof(*data));
    if (!data) { JS_FreeValue(ctx, obj); return JS_EXCEPTION; }
    data->target = js_weakref_new(ctx, target);
    data->weakref_header.weakref_type = JS_WEAKREF_TYPE_WEAKREF;
    list_add_tail(&data->weakref_header.link, &ctx->rt->weakref_list);
    JS_SetOpaque(obj, data);
    return obj;
}
bool done_qjs_v82jsc_weak_ref_is_live(JSValue ref)
{
    JSWeakRefData *data = JS_GetOpaque(ref, JS_CLASS_WEAK_REF);
    return data && !JS_IsUndefined(data->target) && js_weakref_is_live(data->target);
}
JSValue done_qjs_v82jsc_weak_ref_target(JSValue ref)
{
    JSWeakRefData *data = JS_GetOpaque(ref, JS_CLASS_WEAK_REF);
    return data && js_weakref_is_live(data->target) ? JS_DupValueRT(NULL, data->target) : JS_UNDEFINED;
}
static int done_keep_target(JSContext *ctx, JSValue value)
{
    JSRuntime *rt = ctx->rt;
    for (size_t i = 0; i < rt->done_kept_count; i++)
        if (js_strict_eq(ctx, rt->done_kept_objects[i], value)) return 0;
    if (rt->done_kept_count == rt->done_kept_capacity) {
        size_t capacity = rt->done_kept_capacity ? rt->done_kept_capacity * 2 : 16;
        if (capacity > SIZE_MAX / sizeof(JSValue)) { JS_ThrowOutOfMemory(ctx); return -1; }
        JSValue *objects = js_realloc(ctx, rt->done_kept_objects, capacity * sizeof(JSValue));
        if (!objects) return -1;
        rt->done_kept_objects = objects;
        rt->done_kept_capacity = capacity;
    }
    rt->done_kept_objects[rt->done_kept_count++] = JS_DupValue(ctx, value);
    return 0;
}
static void done_clear_kept(JSRuntime *rt)
{
    JSValue *objects = rt->done_kept_objects;
    size_t count = rt->done_kept_count;
    rt->done_kept_objects = NULL;
    rt->done_kept_count = rt->done_kept_capacity = 0;
    for (size_t i = 0; i < count; i++) JS_FreeValueRT(rt, objects[i]);
    js_free_rt(rt, objects);
}
void done_qjs_JS_ClearKeptObjects(JSRuntime *rt) { done_clear_kept(rt); }
bool done_qjs_v82jsc_is_constructor_call(JSContext *ctx) { return ctx->rt->done_constructor_call != 0; }
int done_qjs_js_v82jsc_function_kind(JSValue v)
{
    if (done_class(v, JS_CLASS_ASYNC_FUNCTION)) return 1;
    if (done_class(v, JS_CLASS_GENERATOR_FUNCTION)) return 2;
    if (done_class(v, JS_CLASS_ASYNC_GENERATOR_FUNCTION)) return 3;
    return 0;
}
JSValue done_qjs_v82jsc_eval_repl(JSContext *ctx, const char *s, size_t n, const char *filename, int flags)
{ return JS_Eval(ctx, s, n, filename, flags); }
JSValue done_qjs_v82jsc_eval_no_side_effect(JSContext *ctx, const char *s, size_t n, const char *filename)
{ (void)s; (void)n; (void)filename; return done_unsupported_value(ctx, "side-effect-free inspector evaluation"); }
int done_qjs_v82jsc_live_edit_module(JSContext *ctx, const char *filename, JSValue replacement)
{ (void)filename; (void)replacement; done_unsupported_value(ctx, "module live editing"); return -1; }
/* Inspector-only snapshot: do not turn a weak collection into a cloneable
 * collection. Root the live entries before constructing the result, because
 * allocating array properties can trigger GC and unlink dead records. */
static JSValue done_preview_weak_entries(JSContext *ctx, JSValue collection, int pairs)
{
    JSMapState *map = JS_VALUE_GET_OBJ(collection)->u.map_state;
    if (!map) return JS_NULL;
    const uint32_t width = pairs ? 2 : 1;
    if (map->record_count > UINT32_MAX / width ||
        map->record_count > SIZE_MAX / sizeof(JSValue) / width)
        return JS_ThrowRangeError(ctx, "weak collection too large to inspect");
    if (!map->record_count) return JS_NewArray(ctx);
    JSValue *items = js_malloc(ctx, sizeof(*items) * width * map->record_count);
    if (!items) return JS_EXCEPTION;
    uint32_t count = 0;
    struct list_head *entry;
    list_for_each(entry, &map->records) {
        JSMapRecord *record = list_entry(entry, JSMapRecord, link);
        if (record->empty || !js_weakref_is_live(record->key)) continue;
        items[count++] = JS_DupValue(ctx, record->key);
        if (pairs) items[count++] = JS_DupValue(ctx, record->value);
    }
    JSValue array = JS_NewArray(ctx);
    uint32_t i = 0;
    if (!JS_IsException(array)) {
        while (i < count) {
            uint32_t index = i++;
            if (JS_DefinePropertyValueUint32(ctx, array, index, items[index], JS_PROP_C_W_E) < 0) {
                JS_FreeValue(ctx, array);
                array = JS_EXCEPTION;
                break;
            }
        }
    }
    while (i < count) JS_FreeValue(ctx, items[i++]);
    js_free(ctx, items);
    return array;
}

/* Snapshot the remaining records without advancing the iterator or looking
 * up user-controlled methods. A deleted current record stays linked while
 * the iterator holds it, exactly as in js_map_iterator_next. */
JSValue done_qjs_js_v82jsc_iterator_preview(JSContext *ctx, JSValue iter, int *kv)
{
    if (kv) *kv = 0;
    int weak_map = done_class(iter, JS_CLASS_WEAKMAP);
    if (weak_map || done_class(iter, JS_CLASS_WEAKSET)) {
        if (kv) *kv = weak_map;
        return done_preview_weak_entries(ctx, iter, weak_map);
    }
    int type = done_qjs_JS_CollectionType(iter);
    if (type) {
        if (kv) *kv = type == 1;
        return done_qjs_JS_CollectionEntries(ctx, iter);
    }
    int set = done_class(iter, JS_CLASS_SET_ITERATOR);
    if (!set && !done_class(iter, JS_CLASS_MAP_ITERATOR)) return JS_NULL;
    JSMapIteratorData *it = JS_VALUE_GET_OBJ(iter)->u.map_iterator_data;
    if (!it) return JS_NULL;
    int pairs = it->kind == JS_ITERATOR_KIND_KEY_AND_VALUE;
    if (kv) *kv = pairs;
    if (JS_IsUndefined(it->obj)) return JS_NewArray(ctx);
    JSMapState *map = JS_GetOpaque(it->obj, set ? JS_CLASS_SET : JS_CLASS_MAP);
    if (!map) return JS_NULL;
    if (pairs && map->record_count > UINT32_MAX / 2)
        return JS_ThrowRangeError(ctx, "iterator preview too large");
    JSValue array = JS_NewArray(ctx);
    if (JS_IsException(array)) return array;
    uint32_t index = 0;
    struct list_head *entry = it->cur_record ? it->cur_record->link.next : map->records.next;
    for (; entry != &map->records; entry = entry->next) {
        JSMapRecord *record = list_entry(entry, JSMapRecord, link);
        if (record->empty) continue;
        JSValueConst value = set ? record->key : record->value;
        JSValueConst first = it->kind == JS_ITERATOR_KIND_VALUE ? value : record->key;
        if (JS_DefinePropertyValueUint32(ctx, array, index++, JS_DupValue(ctx, first), JS_PROP_C_W_E) < 0)
            goto fail;
        if (pairs && JS_DefinePropertyValueUint32(ctx, array, index++, JS_DupValue(ctx, value), JS_PROP_C_W_E) < 0)
            goto fail;
    }
    return array;
 fail:
    JS_FreeValue(ctx, array);
    return JS_EXCEPTION;
}
static int done_adjust_bytecode_line(JSFunctionBytecode *b, int delta)
{
    if (b->has_debug && b->debug.pc2line_buf) {
        uint32_t line;
        int prefix = get_leb128(&line, b->debug.pc2line_buf,
                               b->debug.pc2line_buf + b->debug.pc2line_len);
        if (prefix > 0) {
            /* Official pc2line starts with the zero-based absolute function
             * line, followed by relative deltas. Shift only that initial LEB;
             * unsigned wrap also represents definition lines below line one. */
            uint32_t shifted = line + (uint32_t)delta;
            uint8_t encoded[5];
            int length = 0;
            do {
                encoded[length] = shifted & 0x7f;
                shifted >>= 7;
                if (shifted) encoded[length] |= 0x80;
                length++;
            } while (shifted);
            if (length > prefix && b->debug.pc2line_len > INT32_MAX - (length - prefix)) {
                JS_ThrowOutOfMemory(b->realm); return -1;
            }
            int size = b->debug.pc2line_len - prefix + length;
            uint8_t *table = js_malloc(b->realm, size);
            if (!table) return -1;
            memcpy(table, encoded, length);
            memcpy(table + length, b->debug.pc2line_buf + prefix,
                   b->debug.pc2line_len - prefix);
            js_free(b->realm, b->debug.pc2line_buf);
            b->debug.pc2line_buf = table;
            b->debug.pc2line_len = size;
        }
    }
    for (int i = 0; i < b->cpool_count; i++) {
        JSValue value = b->cpool[i];
        JSFunctionBytecode *child = NULL;
        if (JS_VALUE_GET_TAG(value) == JS_TAG_FUNCTION_BYTECODE)
            child = JS_VALUE_GET_PTR(value);
        else if (JS_IsObject(value) && js_class_has_bytecode(JS_VALUE_GET_OBJ(value)->class_id))
            child = JS_VALUE_GET_OBJ(value)->u.func.function_bytecode;
        if (child && done_adjust_bytecode_line(child, delta) < 0) return -1;
    }
    return 0;
}
void done_qjs_v82jsc_adjust_function_line_number(JSValue function, int delta)
{
    if (!delta || !JS_IsObject(function)) return;
    JSObject *p = JS_VALUE_GET_OBJ(function);
    if (js_class_has_bytecode(p->class_id))
        done_adjust_bytecode_line(p->u.func.function_bytecode, delta);
}
JSValue *done_qjs_v82jsc_heap_objects(JSContext *ctx, size_t *count)
{ if (count) *count = 0; done_unsupported_value(ctx, "heap enumeration"); return NULL; }
void done_qjs_v82jsc_free_heap_objects(JSContext *ctx, JSValue *objects, size_t count)
{ for (size_t i = 0; i < count; i++) JS_FreeValue(ctx, objects[i]); js_free(ctx, objects); }
void done_qjs_JS_SetPreciseCoverageEnabled(JSContext *ctx, bool enabled)
{ (void)ctx; if (enabled) done_unsupported("precise coverage"); }
void done_qjs_v82jsc_snapshot_capture_intrinsics(JSContext *ctx, JSValue registry)
{ (void)ctx; (void)registry; done_unsupported("startup snapshot intrinsic capture"); }
/* v8x uses this only to improve asynchronous stack annotation. Preserve the
 * regular official backtrace, which is already captured at throw time. */
void done_qjs_v82jsc_ensure_error_backtrace(JSContext *ctx, JSValue error)
{ if (is_backtrace_needed(ctx, error)) build_backtrace(ctx, error, NULL, 0, 0, 0); }
void done_qjs_v82jsc_clear_error_backtrace(JSContext *ctx, JSValue error)
{ JS_DeleteProperty(ctx, error, JS_ATOM_stack, 0); }
void done_qjs_v82jsc_set_module_error_backtrace(JSContext *ctx, JSValue error, const char *filename, int line, int column)
{ build_backtrace(ctx, error, filename, line, column, 0); }
void done_qjs_v82jsc_mark_skip_next_async_frame(JSContext *ctx, JSValue error, JSValue filename)
{ (void)ctx; (void)error; (void)filename; /* no synthetic asynchronous frames in official QuickJS */ }
int done_qjs_v82jsc_module_stalled_location(JSModuleDef *m, int *line, int *column)
{ (void)m; if (line) *line = 0; if (column) *column = 0; return 0; }

/* Official stack frames exposed through the same callback ABI as the facade. */
typedef void DoneStackVisitor(void *, const char *, const char *, int, int);
void done_qjs_JS_VisitStackFrames(JSRuntime *rt, DoneStackVisitor *visitor, void *opaque)
{
    if (!rt || !visitor) return;
    for (JSStackFrame *sf = rt->current_stack_frame; sf; sf = sf->prev_frame) {
        if (!JS_IsObject(sf->cur_func)) continue;
        JSObject *p = JS_VALUE_GET_OBJ(sf->cur_func);
        if (!js_class_has_bytecode(p->class_id)) continue;
        JSFunctionBytecode *b = p->u.func.function_bytecode;
        if (!b->has_debug) continue;
        const char *name = JS_AtomToCString(b->realm, b->func_name);
        const char *file = JS_AtomToCString(b->realm, b->debug.filename);
        int column = 0;
        int line = find_line_num(b->realm, b,
            sf->cur_pc ? sf->cur_pc - b->byte_code_buf - 1 : 0, &column);
        visitor(opaque, name ? name : "", file ? file : "", line, column);
        JS_FreeCString(b->realm, name);
        JS_FreeCString(b->realm, file);
    }
}
void done_qjs_JS_SetPrepareStackTraceCallback(JSContext *ctx, JSValue callback)
{ set_value(ctx, &ctx->done_prepare_stack, JS_DupValue(ctx, callback)); }
JSValue done_qjs_JS_GetPrepareStackTraceCallback(JSContext *ctx)
{ return JS_DupValue(ctx, ctx->done_prepare_stack); }
static JSValue done_site_value(JSContext *ctx, JSValue this_val, int argc,
                               JSValue *argv, int magic, JSValue *data)
{ (void)this_val; (void)argc; (void)argv; (void)magic; return JS_DupValue(ctx, data[0]); }
static void done_site_method(JSContext *ctx, JSValue site, const char *name, JSValue value)
{
    JSValue fn = JS_NewCFunctionData(ctx, done_site_value, 0, 0, 1, &value);
    JS_SetPropertyStr(ctx, site, name, fn);
    JS_FreeValue(ctx, value);
}
static JSValueConst done_own_data_property(JSObject *object, JSAtom atom)
{
    JSProperty *property;
    JSShapeProperty *shape = find_own_property(&property, object, atom);
    return shape && (shape->flags & JS_PROP_TMASK) == JS_PROP_NORMAL ?
        property->u.value : JS_UNDEFINED;
}
/* Low-stack inspection must not enumerate an arbitrary number of keys, run
 * property hooks, or call mutable JS intrinsics. Only follow ordinary own
 * data links. Return 0 to stop, 1 for an empty record, 2 for an owned pair. */
int done_qjs_JS_InspectRecord(JSContext *ctx, JSValue value, JSValue *key, JSValue *child)
{
    if (!done_class(value, JS_CLASS_OBJECT)) return 0;
    JSObject *obj = JS_VALUE_GET_OBJ(value);
    JSShape *shape = obj->shape;
    if (obj->is_exotic || shape->proto != JS_VALUE_GET_OBJ(ctx->class_proto[JS_CLASS_OBJECT]))
        return 0;
    if (shape->prop_count == 0) return 1;
    if (shape->prop_count != 1) return 0;
    JSShapeProperty *prop = get_shape_prop(shape);
    if (prop->atom == JS_ATOM_NULL || __JS_AtomIsTaggedInt(prop->atom) ||
        (prop->flags & JS_PROP_TMASK) != JS_PROP_NORMAL ||
        !(prop->flags & JS_PROP_ENUMERABLE) || !JS_AtomIsString(ctx, prop->atom))
        return 0;
    JSValue name = JS_AtomToString(ctx, prop->atom);
    if (!JS_IsString(name) || JS_VALUE_GET_STRING(name)->len > 256) {
        JS_FreeValue(ctx, name);
        return 0;
    }
    *key = name;
    *child = JS_DupValue(ctx, obj->prop[0].u.value);
    return 2;
}

/* Unlike JS_GetProperty, this lookup never invokes accessors, proxy traps
   or lazy properties. An accessor shadows an inherited data property. */
static JSValueConst done_constructor_data_name(JSObject *ctor)
{
    for (JSObject *p = ctor; p && p->class_id != JS_CLASS_PROXY; p = p->shape->proto) {
        JSProperty *property;
        JSShapeProperty *shape = find_own_property(&property, p, JS_ATOM_name);
        if (shape)
            return (shape->flags & JS_PROP_TMASK) == JS_PROP_NORMAL ?
                property->u.value : JS_UNDEFINED;
    }
    return JS_UNDEFINED;
}

static JSValue done_constructor_debug_name(JSContext *ctx, JSObject *ctor)
{
    JSObject *home = ctor->u.func.home_object;
    if (home && home->class_id == JS_CLASS_OBJECT && home->u.object.done_class_debug_name) {
        return JS_DupValue(ctx, JS_MKPTR(JS_TAG_STRING, home->u.object.done_class_debug_name));
    }
    return JS_AtomToString(ctx, ctor->u.func.function_bytecode->func_name);
}

JSValue done_qjs_v82jsc_get_null_proto_constructor_name(JSContext *ctx, JSValue value)
{
    if (!JS_IsObject(value))
        return JS_UNDEFINED;
    JSObject *obj = JS_VALUE_GET_OBJ(value);
    if (obj->shape->proto) {
        /* A replacement prototype chain can end without any constructor.
         * Only use allocation metadata when ordinary lookup has no candidate.
         * Never cross a proxy or invoke an accessor to make that decision. */
        if (obj->class_id != JS_CLASS_ARRAY &&
            (obj->class_id != JS_CLASS_OBJECT || !obj->u.object.done_base_constructor))
            return JS_UNDEFINED;
        for (JSObject *p = obj->shape->proto; p; p = p->shape->proto) {
            JSProperty *property;
            if (p->is_exotic || find_own_property(&property, p, JS_ATOM_constructor))
                return JS_UNDEFINED;
        }
        if (obj->class_id == JS_CLASS_ARRAY)
            return JS_AtomToString(ctx, JS_ATOM_Array);
    }
    if (obj->class_id >= JS_CLASS_UINT8C_ARRAY && obj->class_id <= JS_CLASS_FLOAT64_ARRAY)
        return JS_AtomToString(ctx, ctx->rt->class_array[obj->class_id].class_name);
    if (obj->class_id != JS_CLASS_OBJECT)
        return JS_UNDEFINED;

    JSValue object_name = JS_AtomToString(ctx, JS_ATOM_Object);
    JSObject *ctor = obj->u.object.done_base_constructor;
    if (ctor) {
        JSValueConst data_name = done_constructor_data_name(ctor);
        JSValue name = JS_IsString(data_name) ? JS_DupValue(ctx, data_name) :
            done_constructor_debug_name(ctx, ctor);
        if (JS_IsException(name)) {
            JS_FreeValue(ctx, object_name);
            return name;
        }
        if (JS_IsString(name) && JS_VALUE_GET_STRING(name)->len &&
            !js_strict_eq(ctx, name, object_name)) {
            JS_FreeValue(ctx, object_name);
            return name;
        }
        JS_FreeValue(ctx, name);
    }
    JSValueConst tag = done_own_data_property(obj, JS_ATOM_Symbol_toStringTag);
    if (JS_IsString(tag)) {
        JS_FreeValue(ctx, object_name);
        return JS_DupValue(ctx, tag);
    }
    return object_name;
}

static void done_await_frame_names(JSContext *ctx, DoneAwaitFrame *frame,
                                   JSValueConst receiver, JSAtom name)
{
    JSValueConst function_name = done_own_data_property(JS_VALUE_GET_OBJ(frame->function),
                                                          JS_ATOM_name);
    frame->function_name = JS_IsString(function_name) ? JS_DupValue(ctx, function_name) : JS_NULL;
    frame->owner_name = JS_NULL;
    if (name == JS_ATOM_NULL || name == JS_ATOM_empty_string || __JS_AtomIsTaggedInt(name))
        return;
    JSValue declared_name = JS_AtomToString(ctx, name);
    if (!JS_IsString(function_name))
        frame->function_name = JS_DupValue(ctx, declared_name);

    /* A real receiver can own the currently executing named method.
     * Use only direct data properties; do not run getters or inspect proxies.
     * In strict mode the receiver itself must not survive into the CallSite. */
    if (JS_IsObject(receiver)) {
        JSObject *owner = JS_VALUE_GET_OBJ(receiver);
        if (!owner->is_exotic &&
            js_strict_eq(ctx, done_own_data_property(owner, name), frame->function) &&
            js_strict_eq(ctx, frame->function_name, declared_name)) {
            if (JS_IsFunction(ctx, receiver)) {
                JSValueConst owner_name = done_own_data_property(owner, JS_ATOM_name);
                if (JS_IsString(owner_name) && !JS_IsEmptyString(owner_name))
                    frame->owner_name = JS_DupValue(ctx, owner_name);
            } else if (owner->class_id == JS_CLASS_OBJECT &&
                       (!owner->shape->proto || owner->shape->proto == JS_VALUE_GET_OBJ(ctx->class_proto[JS_CLASS_OBJECT]))) {
                frame->owner_name = JS_AtomToString(ctx, JS_ATOM_Object);
            }
        }
    }
    JS_FreeValue(ctx, declared_name);
}
/* A strict call still has a receiver type even though getThis() must not
 * expose the object. Inspect only live ordinary call frames and direct data
 * properties. A matching prototype back-link distinguishes an instance from
 * an object that merely has a property named constructor. */
static JSValue done_frame_type_name(JSContext *ctx, JSStackFrame *frame)
{
    if (!frame || frame->done_constructor_frame || (frame->js_mode & JS_MODE_ASYNC) ||
        !done_class(frame->done_this_val, JS_CLASS_OBJECT))
        return JS_NULL;
    JSObject *proto = JS_VALUE_GET_OBJ(frame->done_this_val)->shape->proto;
    if (!proto || proto->class_id != JS_CLASS_OBJECT ||
        proto == JS_VALUE_GET_OBJ(ctx->class_proto[JS_CLASS_OBJECT]))
        return JS_NULL;
    JSValueConst ctor = done_own_data_property(proto, JS_ATOM_constructor);
    if (!done_class(ctor, JS_CLASS_BYTECODE_FUNCTION))
        return JS_NULL;
    JSObject *fn = JS_VALUE_GET_OBJ(ctor);
    JSValueConst prototype = done_own_data_property(fn, JS_ATOM_prototype);
    if (!JS_IsObject(prototype) || JS_VALUE_GET_OBJ(prototype) != proto)
        return JS_NULL;
    JSValueConst name = done_own_data_property(fn, JS_ATOM_name);
    return JS_IsString(name) && !JS_IsEmptyString(name) ? JS_DupValue(ctx, name) : JS_NULL;
}

static JSValue done_call_site(JSContext *ctx, JSValue function,
                             const char *filename, int line, int column,
                             JSStackFrame *frame, const DoneAwaitFrame *awaiter)
{
    JSValue site = JS_NewObject(ctx);
    JSFunctionBytecode *bytecode = NULL;
    if (JS_IsObject(function) && js_class_has_bytecode(JS_VALUE_GET_OBJ(function)->class_id))
        bytecode = JS_VALUE_GET_OBJ(function)->u.func.function_bytecode;
    done_site_method(ctx, site, "getFileName", filename ? JS_NewString(ctx, filename) : JS_NULL);
    done_site_method(ctx, site, "getScriptNameOrSourceURL", filename ? JS_NewString(ctx, filename) : JS_NULL);
    done_site_method(ctx, site, "getLineNumber", line > 0 ? JS_NewInt32(ctx, line) : JS_NULL);
    done_site_method(ctx, site, "getColumnNumber", column > 0 ? JS_NewInt32(ctx, column) : JS_NULL);
    done_site_method(ctx, site, "getFunctionName", awaiter ? JS_DupValue(ctx, awaiter->function_name) :
                     JS_IsObject(function) ? JS_GetPropertyStr(ctx, function, "name") : JS_NULL);
    done_site_method(ctx, site, "getFunction",
                     (awaiter && (bytecode->js_mode & JS_MODE_STRICT)) ||
                     (frame && (frame->js_mode & JS_MODE_STRICT)) ?
                     JS_UNDEFINED : JS_DupValue(ctx, function));
    JSValue receiver = awaiter ? awaiter->receiver :
        frame && !(frame->js_mode & JS_MODE_STRICT) ? frame->done_this_val : JS_UNDEFINED;
    done_site_method(ctx, site, "getThis", JS_DupValue(ctx, receiver));
    done_site_method(ctx, site, "getTypeName", awaiter ? JS_DupValue(ctx, awaiter->owner_name) :
                     bytecode ? done_frame_type_name(ctx, frame) : JS_NULL);
    done_site_method(ctx, site, "getMethodName", awaiter && JS_IsString(awaiter->owner_name) ?
                     JS_DupValue(ctx, awaiter->function_name) : JS_NULL);
    done_site_method(ctx, site, "getEvalOrigin", JS_UNDEFINED);
    done_site_method(ctx, site, "isToplevel", JS_NewBool(ctx, !bytecode || bytecode->func_name == JS_ATOM__eval_));
    done_site_method(ctx, site, "isConstructor", JS_NewBool(ctx, frame && frame->done_constructor_frame));
    done_site_method(ctx, site, "isAsync", JS_NewBool(ctx, awaiter != NULL));
    done_site_method(ctx, site, "isEval", JS_NewBool(ctx, bytecode && bytecode->is_direct_or_indirect_eval));
    done_site_method(ctx, site, "isNative", JS_NewBool(ctx, !filename));
    done_site_method(ctx, site, "isPromiseAll", JS_FALSE);
    done_site_method(ctx, site, "getPromiseIndex", JS_NULL);
    return site;
}
static JSValue done_lazy_stack(JSContext *ctx, JSValue this_val, int argc,
                               JSValue *argv, int magic, JSValue *data)
{
    (void)argc; (void)argv; (void)magic;
    JSValue callback = JS_DupValue(ctx, ctx->done_prepare_stack);
    if (!JS_IsFunction(ctx, callback)) {
        JS_FreeValue(ctx, callback);
        JSValue global = JS_GetGlobalObject(ctx);
        JSValue ctor = JS_GetPropertyStr(ctx, global, "Error");
        callback = JS_GetPropertyStr(ctx, ctor, "prepareStackTrace");
        JS_FreeValue(ctx, ctor); JS_FreeValue(ctx, global);
    }
    JSValue result;
    if (ctx->rt->done_building_stack || !JS_IsFunction(ctx, callback)) {
        JSValue header = js_error_toString(ctx, this_val, 0, NULL);
        if (JS_IsException(header)) result = header;
        else if (JS_IsEmptyString(data[1])) result = header;
        else result = JS_ConcatString(ctx, JS_ConcatString3(ctx, "", header, "\n"),
                                      JS_DupValue(ctx, data[1]));
    } else {
        ctx->rt->done_building_stack = 1;
        JSValue args[2] = {this_val, data[0]};
        result = JS_Call(ctx, callback, JS_UNDEFINED, 2, args);
        ctx->rt->done_building_stack = 0;
    }
    JS_FreeValue(ctx, callback);
    if (!JS_IsException(result))
        JS_DefinePropertyValue(ctx, this_val, JS_ATOM_stack, JS_DupValue(ctx, result), JS_PROP_WRITABLE | JS_PROP_CONFIGURABLE);
    return result;
}
static JSValue done_set_stack(JSContext *ctx, JSValue this_val, int argc, JSValue *argv)
{
    JSValue value = argc ? argv[0] : JS_UNDEFINED;
    if (JS_DefinePropertyValue(ctx, this_val, JS_ATOM_stack, JS_DupValue(ctx, value),
                               JS_PROP_WRITABLE | JS_PROP_CONFIGURABLE) < 0)
        return JS_EXCEPTION;
    return JS_UNDEFINED;
}
static int done_call_forwarder(JSContext *ctx, JSValue function)
{
    if (done_class(function, JS_CLASS_BOUND_FUNCTION)) return 1;
    JSCFunctionType apply = {.generic_magic = js_function_apply};
    return JS_IsCFunction(ctx, function, apply.generic, 0) ||
           JS_IsCFunction(ctx, function, js_function_call, 0) ||
           JS_IsCFunction(ctx, function, js_reflect_apply, 0) ||
           JS_IsCFunction(ctx, function, js_reflect_construct, 0);
}
/* Native eval sources stay private and weakly associated with their errors.
 * Never publish source text on a JavaScript-visible property. */
static JSValue done_source_line(JSContext *ctx, JSValue source, int line)
{
    JSString *text = JS_VALUE_GET_STRING(source);
    int start = 0, current = 1;
    for (int i = 0; i <= text->len; i++) {
        int c = i == text->len ? '\n' : string_get(text, i);
        if (c == '\n' || c == '\r' || c == 0x2028 || c == 0x2029) {
            if (current == line) return js_sub_string(ctx, text, start, i);
            if (c == '\r' && i + 1 < text->len && string_get(text, i + 1) == '\n') i++;
            start = i + 1;
            current++;
        }
    }
    return JS_UNDEFINED;
}
static void done_record_source(JSContext *ctx, JSValue error, JSValue source,
                               int line, int column)
{
    if (!JS_IsString(source) || !JS_IsObject(ctx->rt->done_stack_sources)) return;
    JSValue text = done_source_line(ctx, source, line);
    if (!JS_IsString(text)) { JS_FreeValue(ctx, text); return; }
    JSValue record = JS_NewObjectProto(ctx, JS_NULL);
    if (JS_IsException(record)) { JS_FreeValue(ctx, text); return; }
    JS_DefinePropertyValueStr(ctx, record, "source", text, 0);
    JS_DefinePropertyValueStr(ctx, record, "column", JS_NewInt32(ctx, column > 0 ? column - 1 : 0), 0);
    JSValue args[] = {error, record};
    JSValue result = js_map_set(ctx, ctx->rt->done_stack_sources, 2, args, MAGIC_WEAK);
    JS_FreeValue(ctx, result);
    JS_FreeValue(ctx, record);
}
static JSValue done_captured_property(JSContext *ctx, JSValue error, const char *name)
{
    if (!JS_IsObject(error) || !JS_IsObject(ctx->rt->done_stack_sources)) return JS_UNDEFINED;
    JSValue record = js_map_get(ctx, ctx->rt->done_stack_sources, 1, &error, MAGIC_WEAK);
    if (JS_IsUndefined(record) || JS_IsException(record)) return record;
    JSValue result = JS_GetPropertyStr(ctx, record, name);
    JS_FreeValue(ctx, record);
    return result;
}
JSValue done_qjs_JS_GetCapturedSourceLine(JSContext *ctx, JSValue error)
{
    return done_captured_property(ctx, error, "source");
}
int done_qjs_JS_GetCapturedSourceColumn(JSContext *ctx, JSValue error)
{
    JSValue value = done_captured_property(ctx, error, "column");
    int column = JS_IsNumber(value) ? JS_VALUE_GET_INT(value) : -1;
    JS_FreeValue(ctx, value);
    return column;
}
/* Use the same selected frames for the plain stack and custom CallSites when
 * async ancestry is available. Other captures keep the original Bellard text. */
static void done_write_stack_frame(JSContext *ctx, DynBuf *stack, JSValue function,
                                   const char *file, int line, int column, const DoneAwaitFrame *awaiter)
{
    if (!JS_IsObject(function)) {
        dbuf_printf(stack, "    at %s", file);
        if (line != -1)
            dbuf_printf(stack, ":%d:%d", line, column);
    } else {
        const char *name = awaiter ?
            (JS_IsString(awaiter->function_name) ? JS_ToCString(ctx, awaiter->function_name) : NULL) :
            get_prop_string(ctx, function, JS_ATOM_name);
        dbuf_putstr(stack, "    at ");
        if (awaiter) {
            dbuf_putstr(stack, "async ");
            if (JS_IsString(awaiter->owner_name)) {
                const char *owner = JS_ToCString(ctx, awaiter->owner_name);
                if (owner)
                    dbuf_printf(stack, "%s.", owner);
                JS_FreeCString(ctx, owner);
            }
        }
        dbuf_putstr(stack, name && name[0] ? name : "<anonymous>");
        JS_FreeCString(ctx, name);
        if (file) {
            dbuf_printf(stack, " (%s", file);
            if (line)
                dbuf_printf(stack, ":%d:%d", line, column);
            dbuf_putc(stack, ')');
        } else if (!js_class_has_bytecode(JS_VALUE_GET_OBJ(function)->class_id)) {
            dbuf_printf(stack, " (native)");
        }
    }
    dbuf_putc(stack, '\n');
}
static void done_prepare_backtrace(JSContext *ctx, JSValue error,
                                   const char *filename, int line, int column, int flags,
                                   const DoneAwaitFrame *awaiters, int await_count)
{
    JSRuntime *rt = ctx->rt;
    if (rt->done_building_stack) return;
    rt->done_building_stack = 1;
    int saved_uncatchable = rt->current_exception_is_uncatchable;
    JSValue saved = JS_GetException(ctx);
    JSValue baseline = await_count ? JS_UNDEFINED : JS_GetPropertyStr(ctx, error, "stack");
    DynBuf async_baseline;
    if (await_count)
        js_dbuf_init(ctx, &async_baseline);
    JSValue sites = JS_NewArray(ctx);
    JSValue global = JS_GetGlobalObject(ctx);
    JSValue ctor = JS_GetPropertyStr(ctx, global, "Error");
    JSValue limit_value = JS_GetPropertyStr(ctx, ctor, "stackTraceLimit");
    double number = 10;
    if (!JS_IsUndefined(limit_value)) JS_ToFloat64(ctx, &number, limit_value);
    int limit = isnan(number) || number < 0 ? 0 : number > 10000 ? 10000 : (int)number;
    JS_FreeValue(ctx, limit_value); JS_FreeValue(ctx, ctor); JS_FreeValue(ctx, global);
    uint32_t index = 0;
    int skipping = rt->done_stack_skip_active;
    if (filename && !skipping && limit > 0) {
        JS_SetPropertyUint32(ctx, sites, index++,
                            done_call_site(ctx, JS_UNDEFINED, filename, line, column, NULL, NULL));
        if (await_count)
            done_write_stack_frame(ctx, &async_baseline, JS_UNDEFINED, filename, line, column, NULL);
    }
    /* A resumed function is the bottom of the synchronous continuation.
     * The native Promise reaction and the host's microtask drain below it
     * are not callers and must not consume slots needed by real awaiters. */
    JSStackFrame *resume_boundary = await_count ? &rt->done_resuming_async->frame : NULL;
    for (JSStackFrame *sf = rt->current_stack_frame; sf && index < (uint32_t)limit;
         sf = sf == resume_boundary ? NULL : sf->prev_frame) {
        if (sf->js_mode & JS_MODE_BACKTRACE_BARRIER) break;
        if (skipping) {
            if (js_strict_eq(ctx, sf->cur_func, rt->done_stack_skip)) skipping = 0;
            continue;
        }
        if (flags & JS_BACKTRACE_FLAG_SKIP_FIRST_LEVEL) {
            flags &= ~JS_BACKTRACE_FLAG_SKIP_FIRST_LEVEL; continue;
        }
        if (!JS_IsObject(sf->cur_func)) continue;
        /* Transparent call/apply/construct intrinsics are not user frames.
         * In particular they must not consume a one-frame assertion trace. */
        if (done_call_forwarder(ctx, sf->cur_func)) continue;
        JSObject *p = JS_VALUE_GET_OBJ(sf->cur_func);
        const char *file = NULL;
        int frame_line = 0, frame_column = 0;
        if (js_class_has_bytecode(p->class_id)) {
            JSFunctionBytecode *b = p->u.func.function_bytecode;
            if (b->has_debug) {
                file = JS_AtomToCString(ctx, b->debug.filename);
                frame_line = find_line_num(ctx, b, sf->cur_pc ? sf->cur_pc - b->byte_code_buf - 1 : 0, &frame_column);
                if (index == 0)
                    done_record_source(ctx, error, b->debug.done_eval_source, frame_line, frame_column);
            }
        }
        if (await_count)
            done_write_stack_frame(ctx, &async_baseline, sf->cur_func, file,
                                   frame_line, frame_column, NULL);
        JS_SetPropertyUint32(ctx, sites, index++,
                            done_call_site(ctx, sf->cur_func, file, frame_line, frame_column, sf, NULL));
        JS_FreeCString(ctx, file);
    }
    for (int i = 0; !skipping && i < await_count && index < (uint32_t)limit; i++) {
        JSValue function = awaiters[i].function;
        JSFunctionBytecode *bytecode = JS_VALUE_GET_OBJ(function)->u.func.function_bytecode;
        const char *file = NULL;
        int frame_line = 0, frame_column = 0;
        if (bytecode->has_debug) {
            file = JS_AtomToCString(ctx, bytecode->debug.filename);
            frame_line = find_line_num(ctx, bytecode, awaiters[i].pc_offset, &frame_column);
        }
        done_write_stack_frame(ctx, &async_baseline, function, file, frame_line, frame_column, &awaiters[i]);
        JS_SetPropertyUint32(ctx, sites, index++,
                            done_call_site(ctx, function, file, frame_line, frame_column, NULL, &awaiters[i]));
        JS_FreeCString(ctx, file);
    }
    if (await_count) {
        const char *bytes = async_baseline.buf ? (const char *)async_baseline.buf : "";
        baseline = dbuf_error(&async_baseline) ? JS_NULL :
            JS_NewStringLen(ctx, bytes, async_baseline.size);
        dbuf_free(&async_baseline);
    }
    JSValue data[2] = {sites, baseline};
    JSValue getter = JS_NewCFunctionData(ctx, done_lazy_stack, 0, 0, 2, data);
    JS_DefinePropertyGetSet(ctx, error, JS_ATOM_stack, getter,
        JS_NewCFunction(ctx, done_set_stack, "set stack", 1), JS_PROP_CONFIGURABLE);
    JS_FreeValue(ctx, sites); JS_FreeValue(ctx, baseline);
    JSValue temporary = JS_GetException(ctx);
    JS_FreeValue(ctx, temporary);
    JS_Throw(ctx, saved);
    rt->current_exception_is_uncatchable = saved_uncatchable;
    rt->done_building_stack = 0;
}
static JSValue done_capture_stack(JSContext *ctx, JSValue this_val, int argc, JSValue *argv)
{
    (void)this_val;
    if (argc < 1 || !JS_IsObject(argv[0])) return JS_ThrowTypeError(ctx, "invalid captureStackTrace target");
    JSRuntime *rt = ctx->rt;
    int active = rt->done_stack_skip_active;
    JSValue skip = rt->done_stack_skip;
    rt->done_stack_skip_active = argc > 1 && JS_IsFunction(ctx, argv[1]);
    rt->done_stack_skip = argc > 1 ? argv[1] : JS_UNDEFINED;
    build_backtrace(ctx, argv[0], NULL, 0, 0,
                    rt->done_stack_skip_active ? 0 : JS_BACKTRACE_FLAG_SKIP_FIRST_LEVEL);
    rt->done_stack_skip_active = active;
    rt->done_stack_skip = skip;
    return JS_UNDEFINED;
}
/* Install the host queue before Deno captures its native scheduling function.
 * JS_EnqueueJob owns duplicates of its arguments and preserves Promise FIFO. */
static JSValue done_microtask_job(JSContext *ctx, int argc, JSValueConst *argv)
{
    return JS_Call(ctx, argv[0], JS_UNDEFINED, 0, NULL);
}
static JSValue done_queue_microtask(JSContext *ctx, JSValueConst receiver,
                                    int argc, JSValueConst *argv)
{
    if (argc < 1 || !JS_IsFunction(ctx, argv[0]))
        return JS_ThrowTypeError(ctx, "expected a function");
    if (JS_EnqueueJob(ctx, done_microtask_job, 1, argv) < 0)
        return JS_EXCEPTION;
    return JS_UNDEFINED;
}
JSContext *done_qjs_JS_NewContext(JSRuntime *rt)
{
    JSContext *ctx = JS_NewContext(rt);
    if (!ctx) return NULL;
    if (JS_IsUndefined(rt->done_stack_sources)) {
        rt->done_stack_sources = js_map_constructor(ctx, JS_UNDEFINED, 0, NULL, MAGIC_WEAK);
        if (JS_IsException(rt->done_stack_sources)) {
            rt->done_stack_sources = JS_UNDEFINED;
            JS_FreeContext(ctx);
            return NULL;
        }
    }
    JSValue global = JS_GetGlobalObject(ctx);
    /* These are real well-known atoms shared by every context in the runtime.
     * Install before Deno captures primordials and FileHandle disposal methods. */
    JSValue symbol = JS_GetPropertyStr(ctx, global, "Symbol");
    int dispose_status = JS_DefinePropertyValueStr(ctx, symbol, "dispose",
        JS_AtomToValue(ctx, JS_ATOM_Symbol_dispose), 0);
    int async_dispose_status = JS_DefinePropertyValueStr(ctx, symbol, "asyncDispose",
        JS_AtomToValue(ctx, JS_ATOM_Symbol_asyncDispose), 0);
    JS_FreeValue(ctx, symbol);
    if (dispose_status < 0 || async_dispose_status < 0) {
        JS_FreeValue(ctx, global);
        JS_FreeContext(ctx);
        return NULL;
    }
    JS_SetPropertyStr(ctx, global, "queueMicrotask",
        JS_NewCFunction(ctx, done_queue_microtask, "queueMicrotask", 1));
    JSValue ctor = JS_GetPropertyStr(ctx, global, "Error");
    JS_DefinePropertyValueStr(ctx, ctor, "captureStackTrace",
        JS_NewCFunction(ctx, done_capture_stack, "captureStackTrace", 2), JS_PROP_WRITABLE | JS_PROP_CONFIGURABLE);
    JS_DefinePropertyValueStr(ctx, ctor, "stackTraceLimit", JS_NewInt32(ctx, 10), JS_PROP_WRITABLE | JS_PROP_CONFIGURABLE);
    JS_FreeValue(ctx, ctor); JS_FreeValue(ctx, global);
    return ctx;
}

/* Detach state belongs to native slots, never user-visible properties. */
void done_qjs_JS_SetArrayBufferDetachKey(JSContext *ctx, JSValue buffer, JSValue key)
{
    JSArrayBuffer *abuf = JS_GetOpaque(buffer, JS_CLASS_ARRAY_BUFFER);
    if (!abuf) return;
    JSValue previous = abuf->done_detach_key;
    abuf->done_detach_key = JS_DupValue(ctx, key);
    JS_FreeValue(ctx, previous);
}
bool done_qjs_JS_ArrayBufferDetachKeyMatches(JSContext *ctx, JSValue buffer, JSValue key)
{
    JSArrayBuffer *abuf = JS_GetOpaque(buffer, JS_CLASS_ARRAY_BUFFER);
    return abuf && js_same_value(ctx, abuf->done_detach_key, key);
}
void done_qjs_JS_MarkArrayBufferNonDetachable(JSValue buffer)
{
    JSArrayBuffer *abuf = JS_GetOpaque(buffer, JS_CLASS_ARRAY_BUFFER);
    if (abuf) abuf->done_nondetachable = 1;
}
bool done_qjs_JS_ArrayBufferIsDetachable(JSValue buffer)
{
    JSArrayBuffer *abuf = JS_GetOpaque(buffer, JS_CLASS_ARRAY_BUFFER);
    return abuf && !abuf->done_nondetachable;
}

/* Preserve JavaScript code units, including lone UTF-16 surrogates. */
JSValue done_qjs_JS_NewString16(JSContext *ctx, const uint16_t *data, size_t length)
{
    if (length > JS_STRING_LEN_MAX)
        return JS_ThrowRangeError(ctx, "Invalid string length");
    if (!length) return JS_AtomToString(ctx, JS_ATOM_empty_string);
    if (!data) return JS_ThrowTypeError(ctx, "missing UTF-16 string data");
    BOOL narrow = TRUE;
    for (size_t i = 0; i < length; i++) {
        if (data[i] > 0xff) { narrow = FALSE; break; }
    }
    if (!narrow) return js_new_string16_len(ctx, data, (int)length);
    JSString *text = js_alloc_string(ctx, (int)length, 0);
    if (!text) return JS_EXCEPTION;
    for (size_t i = 0; i < length; i++) text->u.str8[i] = data[i];
    text->u.str8[length] = 0;
    return JS_MKPTR(JS_TAG_STRING, text);
}
size_t done_qjs_JS_StringLength(JSValue value)
{
    return JS_IsString(value) ? JS_VALUE_GET_STRING(value)->len : 0;
}
size_t done_qjs_JS_CopyString16(JSValue value, uint16_t *data, size_t capacity)
{
    if (!JS_IsString(value) || !data) return 0;
    JSString *text = JS_VALUE_GET_STRING(value);
    size_t length = (size_t)text->len < capacity ? (size_t)text->len : capacity;
    if (text->is_wide_char) memcpy(data, text->u.str16, length * sizeof(*data));
    else for (size_t i = 0; i < length; i++) data[i] = text->u.str8[i];
    return length;
}
bool done_qjs_JS_StringIsOneByte(JSValue value)
{
    return JS_IsString(value) && !JS_VALUE_GET_STRING(value)->is_wide_char;
}
