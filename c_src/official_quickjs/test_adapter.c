/* Focused bridge regressions; compile against PREPARED official sources:
 * cc -O0 -g -fwrapv -D_GNU_SOURCE '-DCONFIG_VERSION="2026-06-04"' \
 *   -I "$DONE_QUICKJS_SOURCE_DIR" c_src/official_quickjs/test_adapter.c \
 *   "$DONE_QUICKJS_SOURCE_DIR"/{libregexp,libunicode,cutils,dtoa}.c \
 *   -lm -lpthread -o build/test-official-adapter
 * build/test-official-adapter
 *
 * Including the adapter keeps this independent of Cargo and tests the exact
 * C implementation selected by the Rust facade. No NG source is compiled.
 */
#include "adapter.c"
#include <stddef.h>

static int failures, current_context, observed_context;
static int hook_init, hook_before, hook_after, limit_calls, prepare_calls;
static JSValue expected_parent, expected_child, native_receiver;

static void check(int ok, const char *name)
{
    printf("%s %s\n", ok ? "PASS" : "FAIL", name);
    if (!ok)
        failures++;
}

static JSValue evaluate(JSContext *ctx, const char *source)
{
    JSValue result = JS_Eval(ctx, source, strlen(source), "adapter-test.js", 0);
    if (JS_IsException(result)) {
        JSValue error = JS_GetException(ctx);
        const char *message = JS_ToCString(ctx, error);
        fprintf(stderr, "Unexpected exception: %s\n", message ? message : "");
        JS_FreeCString(ctx, message);
        JS_FreeValue(ctx, error);
        failures++;
    }
    return result;
}

static void run(JSContext *ctx, const char *source)
{
    JS_FreeValue(ctx, evaluate(ctx, source));
}

static void test_boolean(JSContext *ctx, const char *source, const char *name)
{
    JSValue result = evaluate(ctx, source);
    check(!JS_IsException(result) && JS_ToBool(ctx, result) == 1, name);
    JS_FreeValue(ctx, result);
}

static void test_text(JSContext *ctx, const char *source,
                      const char *expected, const char *name)
{
    JSValue result = evaluate(ctx, source);
    const char *text = JS_IsException(result) ? NULL : JS_ToCString(ctx, result);
    check(text && !strcmp(text, expected), name);
    JS_FreeCString(ctx, text);
    JS_FreeValue(ctx, result);
}

static void drain(JSRuntime *rt)
{
    int status;
    do {
        status = JS_ExecutePendingJob(rt, NULL);
    } while (status > 0);
    if (status < 0)
        check(0, "pending job completed without exception");
}

struct CycleModule {const char *name; const char *source;};
static struct CycleModule cycle_modules[] = {
 {"named:a", "import {value,set} from 'named:d'; import {read} from 'named:b'; export {value,set}; globalThis.namedOK=read()===42;set(43);globalThis.liveOK=read()===43;"},
 {"named:b", "import {value} from 'named:a'; export function read(){return value}"},
 {"named:d", "export let value=42; export function set(v){value=v}"},
 {"default:a", "import Duplex from 'default:d'; import pair from 'default:b'; export {Duplex}; globalThis.defaultOK=Duplex===pair();"},
 {"default:b", "import {Duplex} from 'default:a';export default function pair(){return Duplex}"},
 {"default:d", "export default function Duplex(){}"},
 {"namespace:a", "import * as ns from 'namespace:d';import {read} from 'namespace:b';export {ns};globalThis.namespaceOK=read()===ns&&ns.value===42;"},
 {"namespace:b", "import {ns} from 'namespace:a';export function read(){return ns}"},
 {"namespace:d", "export const value=42"},
 {"plain:a", "import {value} from 'plain:d';export const answer=value+2;globalThis.plainOK=answer===42;"},
 {"plain:d", "export const value=40"},
 {"star:a", "import {value} from 'star:d';export {value};"},
 {"star:b", "export {value} from 'star:d'"},
 {"star:c", "export * from 'star:a';export * from 'star:b';"},
 {"star:d", "export const value=42"},
 {"star:main", "import {value} from 'star:c';globalThis.starOK=value===42;"},
 {"alias:a", "import {value as renamed} from 'alias:d'; import {read} from 'alias:b';export {renamed as result};globalThis.aliasOK=read()===42;"},
 {"alias:b", "import {result} from 'alias:a';export function read(){return result}"},
 {"alias:d", "export const value=42"}
};
static JSModuleDef *cycle_load(JSContext *ctx,const char *name, void *opaque){
 (void)opaque;
 for(size_t i=0;i<sizeof(cycle_modules)/sizeof(*cycle_modules);i++) if(!strcmp(name,cycle_modules[i].name)){
  JSValue v=JS_Eval(ctx,cycle_modules[i].source,strlen(cycle_modules[i].source),name,JS_EVAL_TYPE_MODULE|JS_EVAL_FLAG_COMPILE_ONLY);
  if(JS_IsException(v)) return NULL;
  JSModuleDef *m=JS_VALUE_GET_PTR(v);JS_FreeValue(ctx,v);return m;
 }
 JS_ThrowReferenceError(ctx,"missing module %s",name);return NULL;
}
static void test_import_export_cycles(void) {
 const char *entries[]={"named:a","default:a","namespace:a","plain:a","star:main","alias:a"};
 const char *checks[]={"namedOK && liveOK","defaultOK","namespaceOK","plainOK","starOK","aliasOK"};
 JSRuntime *rt=JS_NewRuntime(); JSContext *ctx=JS_NewContext(rt);
 JS_SetModuleLoaderFunc(rt,NULL,cycle_load,NULL);
 for(size_t i=0;i<sizeof(entries)/sizeof(*entries);i++){
  char src[100];snprintf(src,sizeof(src),"import '%s'",entries[i]);
  JSValue v=JS_Eval(ctx,src,strlen(src),"main",JS_EVAL_TYPE_MODULE);
  if(JS_IsException(v)){check(0,entries[i]);JS_FreeValue(ctx,JS_GetException(ctx));break;}
  if(JS_PromiseState(ctx,v)==JS_PROMISE_REJECTED){check(0,entries[i]);JS_FreeValue(ctx,v);break;}
  JS_FreeValue(ctx,v);
  drain(rt);
  JSValue ok=JS_Eval(ctx,checks[i],strlen(checks[i]),"check",JS_EVAL_TYPE_GLOBAL);
  check(!JS_IsException(ok)&&JS_ToBool(ctx,ok)==1,entries[i]);
  JS_FreeValue(ctx,ok);
 }
 JS_FreeContext(ctx);JS_FreeRuntime(rt);
}

static JSValue capture_context(JSContext *ctx, void *opaque)
{
    (void)opaque;
    return JS_NewInt32(ctx, current_context);
}

static void restore_context(JSContext *ctx, JSValue value, void *opaque)
{
    (void)opaque;
    JS_ToInt32(ctx, &current_context, value);
}

static JSValue observe(JSContext *ctx, JSValue receiver, int argc, JSValue *argv)
{
    (void)ctx; (void)receiver; (void)argc; (void)argv;
    observed_context = current_context;
    return JS_UNDEFINED;
}

static JSValue prepare_stack(JSContext *ctx, JSValue receiver,
                              int argc, JSValue *argv)
{
    (void)receiver; (void)argc; (void)argv;
    prepare_calls++;
    return JS_NewString(ctx, "prepared");
}

static void promise_hook(JSContext *ctx, int kind, JSValue promise,
                         JSValue parent, void *opaque)
{
    (void)opaque;
    if (kind == 0 && js_strict_eq(ctx, parent, expected_parent)) {
        hook_init++;
        expected_child = promise;
    }
    if (kind == 1 && js_strict_eq(ctx, promise, expected_child))
        hook_before++;
    if (kind == 2 && js_strict_eq(ctx, promise, expected_child))
        hook_after++;
}

static void raise_memory_limit(JSRuntime *rt, void *opaque)
{
    (void)opaque;
    limit_calls++;
    JS_SetMemoryLimit(rt, SIZE_MAX);
}

static JSValue native_constructor(JSContext *ctx, JSValue receiver,
                                   int argc, JSValue *argv, int magic)
{
    (void)argc; (void)argv; (void)magic;
    if (!done_qjs_v82jsc_is_constructor_call(ctx))
        return JS_NewBool(ctx, js_strict_eq(ctx, receiver, native_receiver));
    JSValue result = JS_NewObject(ctx);
    JS_SetPropertyStr(ctx, result, "newTargetName",
                      JS_GetPropertyStr(ctx, receiver, "name"));
    return result;
}

static JSValue terminate_from_native(JSContext *ctx, JSValue receiver,
                                      int argc, JSValue *argv)
{
    (void)receiver; (void)argc; (void)argv;
    JS_ThrowTypeError(ctx, "native termination");
    JSValue error = JS_GetException(ctx);
    done_qjs_JS_SetUncatchableError(ctx, error);
    return JS_Throw(ctx, error);
}

static void test_function_line_adjustment(JSContext *ctx, int delta, int expected)
{
    const char *source = "(function outer(){\n return function inner(){\n return new Error('line');\n };\n})";
    JSValue outer = JS_Eval(ctx, source, strlen(source), "line-adjust.js", JS_EVAL_TYPE_GLOBAL);
    done_qjs_v82jsc_adjust_function_line_number(outer, delta);
    JSValue inner = JS_Call(ctx, outer, JS_UNDEFINED, 0, NULL);
    JSValue error = JS_Call(ctx, inner, JS_UNDEFINED, 0, NULL);
    JSValue stack = JS_GetPropertyStr(ctx, error, "stack");
    const char *text = JS_ToCString(ctx, stack);
    char location[64];
    snprintf(location, sizeof(location), "line-adjust.js:%d:", expected);
    check(text && strstr(text, location), delta < 0 ?
          "negative function line offset preserves nested filename and line" :
          "positive function line offset preserves nested filename and line");
    JS_FreeCString(ctx, text);
    JS_FreeValue(ctx, stack); JS_FreeValue(ctx, error);
    JS_FreeValue(ctx, inner); JS_FreeValue(ctx, outer);
}

static void test_module_bindings(JSContext *ctx, JSValue global)
{
    /* Regression for Bellard commit ef661c39dba9158b4464b19323fe3da72b360daa. */
    const char *source =
        "export const [libPrefix,libSuffix,...others]=['lib','dylib',1,2];"
        "export let [{nested},[deep=9]]=[{nested:'yes'},[]];"
        "export var [,last]=[0,42];"
        "export const {objectName}={objectName:'object'};";
    JSValue module = JS_Eval(ctx, source, strlen(source), "adapter-bindings.js",
                              JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    check(JS_VALUE_GET_TAG(module) == JS_TAG_MODULE, "destructured module compiles");
    if (JS_VALUE_GET_TAG(module) != JS_TAG_MODULE) {
        JS_FreeValue(ctx, module);
        return;
    }
    JSModuleDef *definition = JS_VALUE_GET_PTR(module);
    check(done_qjs_v82jsc_link_module(ctx, definition) == 0 &&
          definition->status == JS_MODULE_STATUS_LINKED,
          "compiled module links before evaluation");
    check(done_qjs_v82jsc_link_module(ctx, definition) == 0,
          "linking an already linked module is idempotent");
    JSValue result = JS_EvalFunction(ctx, JS_DupValue(ctx, module));
    check(!JS_IsException(result) && JS_PromiseState(ctx, result) == JS_PROMISE_FULFILLED,
          "destructured module evaluates synchronously");
    JSValue namespace = JS_GetModuleNamespace(ctx, definition);
    JS_SetPropertyStr(ctx, global, "bindingsNamespace", namespace);
    test_boolean(ctx,
        "bindingsNamespace.libPrefix==='lib'&&bindingsNamespace.libSuffix==='dylib'"
        "&&bindingsNamespace.others.join(',')==='1,2'&&bindingsNamespace.nested==='yes'"
        "&&bindingsNamespace.deep===9&&bindingsNamespace.last===42"
        "&&bindingsNamespace.objectName==='object'",
        "array, rest, nested, default and object bindings are exported");
    const char *consumer =
        "import {libPrefix,libSuffix,deep,last} from 'adapter-bindings.js';"
        "globalThis.importedBindings=[libPrefix,libSuffix,deep,last].join(',')";
    JSValue consumer_module = JS_Eval(ctx, consumer, strlen(consumer), "adapter-consumer.js",
                                       JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    check(JS_VALUE_GET_TAG(consumer_module) == JS_TAG_MODULE &&
          done_qjs_v82jsc_link_module(ctx, JS_VALUE_GET_PTR(consumer_module)) == 0,
          "compiled named importer links before evaluation");
    JSValue imported = JS_EvalFunction(ctx, consumer_module);
    check(!JS_IsException(imported) && JS_PromiseState(ctx, imported) == JS_PROMISE_FULFILLED,
          "named imports resolve destructured exports");
    test_text(ctx, "globalThis.importedBindings", "lib,dylib,9,42",
               "named imports read initialized bindings");
    JS_FreeValue(ctx, imported);
    JS_FreeValue(ctx, result);
    JS_FreeValue(ctx, module);
}

static JSModuleDef *reentrant_parent;
static JSModuleDef *reentrant_loader(JSContext *ctx, const char *name, void *opaque)
{
    if (!strcmp(name, "reentrant-parent.js")) return reentrant_parent;
    JS_ThrowReferenceError(ctx, "unknown test module");
    return NULL;
}
static JSValue link_during_evaluation(JSContext *ctx, JSValueConst receiver,
                                      int argc, JSValueConst *argv)
{
    check(reentrant_parent->status == JS_MODULE_STATUS_EVALUATING,
          "parent is synchronously evaluating during require-like callback");
    const char *source = "import {answer} from 'reentrant-parent.js';"
                         "globalThis.reentrantAnswer=answer;";
    JSValue child = JS_Eval(ctx, source, strlen(source), "reentrant-child.js",
                           JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    if (JS_IsException(child)) return child;
    if (done_qjs_v82jsc_link_module(ctx, JS_VALUE_GET_PTR(child)) < 0) {
        JS_FreeValue(ctx, child);
        return JS_EXCEPTION;
    }
    return JS_EvalFunction(ctx, child);
}
static void test_reentrant_module_link(JSContext *ctx, JSValue global)
{
    JS_SetPropertyStr(ctx, global, "linkDuringEvaluation",
        JS_NewCFunction(ctx, link_during_evaluation, "linkDuringEvaluation", 0));
    JS_SetModuleLoaderFunc(JS_GetRuntime(ctx), NULL, reentrant_loader, NULL);
    const char *source = "export const answer=42; linkDuringEvaluation();";
    JSValue parent = JS_Eval(ctx, source, strlen(source), "reentrant-parent.js",
                            JS_EVAL_TYPE_MODULE | JS_EVAL_FLAG_COMPILE_ONLY);
    check(JS_VALUE_GET_TAG(parent) == JS_TAG_MODULE, "reentrant parent compiles");
    if (JS_VALUE_GET_TAG(parent) != JS_TAG_MODULE) { JS_FreeValue(ctx, parent); return; }
    reentrant_parent = JS_VALUE_GET_PTR(parent);
    JSValue result = JS_EvalFunction(ctx, parent);
    check(!JS_IsException(result) && JS_PromiseState(ctx, result) == JS_PROMISE_FULFILLED,
          "require-like module links and evaluates during parent evaluation");
    JS_FreeValue(ctx, result);
    test_boolean(ctx, "globalThis.reentrantAnswer===42", "reentrant importer reads live export");
    JS_SetModuleLoaderFunc(JS_GetRuntime(ctx), NULL, NULL, NULL);
}
static void test_native_microtasks(JSContext *ctx)
{
    test_boolean(ctx, "typeof queueMicrotask==='function'", "host queueMicrotask exists before bootstrap");
    test_boolean(ctx,
        "globalThis.microtasks=[];"
        "Promise.resolve().then(()=>microtasks.push(1));"
        "queueMicrotask(()=>microtasks.push(2))===undefined &&"
        "(Promise.resolve().then(()=>microtasks.push(3)),microtasks.length===0)",
        "queueMicrotask returns undefined and defers callbacks");
    drain(JS_GetRuntime(ctx));
    test_boolean(ctx, "microtasks.join(',')==='1,2,3'", "host and Promise microtasks preserve FIFO order");
    test_boolean(ctx, "(()=>{try{queueMicrotask(42)}catch(e){return e instanceof TypeError}})()",
                 "queueMicrotask rejects non-callable arguments");
}

static JSValue clone_for_test(JSContext *ctx, JSValueConst receiver,
                             int argc, JSValueConst *argv)
{
    (void)receiver;
    size_t length;
    uint8_t *bytes = JS_WriteObject(ctx, &length, argc ? argv[0] : JS_UNDEFINED,
                                    JS_WRITE_OBJ_REFERENCE);
    if (!bytes) return JS_EXCEPTION;
    JSValue result = JS_ReadObject(ctx, bytes, length, JS_READ_OBJ_REFERENCE);
    js_free(ctx, bytes);
    return result;
}

static JSValue view_for_test(JSContext *ctx, JSValueConst receiver,
                            int argc, JSValueConst *argv)
{
    (void)receiver;
    JSValue buffer = JS_UNDEFINED;
    uint32_t offset, length;
    int type = done_qjs_JS_CloneViewInfo(ctx, argc ? argv[0] : JS_UNDEFINED,
                                       &buffer, &offset, &length);
    if (type < 0) return JS_EXCEPTION;
    if (!type) return JS_ThrowTypeError(ctx, "expected an ArrayBuffer view");
    JSValue result = done_qjs_JS_NewCloneView(ctx, type, buffer, offset, length);
    JS_FreeValue(ctx, buffer);
    return result;
}

static JSValue collection_for_test(JSContext *ctx, JSValueConst receiver,
                                  int argc, JSValueConst *argv)
{
    (void)receiver;
    JSValue source = argc ? argv[0] : JS_UNDEFINED;
    int type = done_qjs_JS_CollectionType(source);
    JSValue entries = done_qjs_JS_CollectionEntries(ctx, source);
    if (JS_IsException(entries)) return entries;
    JSValue result = done_qjs_JS_NewCloneCollection(ctx, type);
    if (!JS_IsException(result)) {
        JSValue size = JS_GetPropertyStr(ctx, entries, "length");
        uint32_t count;
        JS_ToUint32(ctx, &count, size);
        JS_FreeValue(ctx, size);
        for (uint32_t i = 0; i < count; i += type == 1 ? 2 : 1) {
            JSValue key = JS_GetPropertyUint32(ctx, entries, i);
            JSValue value = type == 1 ? JS_GetPropertyUint32(ctx, entries, i + 1) : JS_UNDEFINED;
            int code = done_qjs_JS_AddCloneCollection(ctx, result, key, value);
            JS_FreeValue(ctx, key); JS_FreeValue(ctx, value);
            if (code < 0) { JS_FreeValue(ctx, result); result = JS_EXCEPTION; break; }
        }
    }
    JS_FreeValue(ctx, entries);
    return result;
}

static void test_weak_preview(JSContext *ctx)
{
    run(ctx, "globalThis.weakPreviewKey={};globalThis.weakPreviewMap="
             "new WeakMap([[weakPreviewKey,37]]);"
             "globalThis.weakPreviewSet=new WeakSet([weakPreviewKey])");
    JSValue map = evaluate(ctx, "weakPreviewMap");
    JSValue set = evaluate(ctx, "weakPreviewSet");
    int pairs = 0;
    JSValue owned = done_qjs_js_v82jsc_iterator_preview(ctx, map, &pairs);
    JSValue num = JS_GetPropertyUint32(ctx, owned, 1);
    check(pairs && JS_IsNumber(num) && JS_VALUE_GET_INT(num) == 37,
          "weak map preview snapshots live keys and values");
    JS_FreeValue(ctx, num);
    run(ctx, "delete globalThis.weakPreviewKey");
    done_qjs_JS_ClearKeptObjects(JS_GetRuntime(ctx));
    JS_RunGC(JS_GetRuntime(ctx));
    JSValue saved = done_qjs_js_v82jsc_iterator_preview(ctx, set, &pairs);
    JSValue key = JS_GetPropertyUint32(ctx, saved, 0);
    check(!pairs && JS_IsObject(key), "a held snapshot keeps its keys alive");
    JS_FreeValue(ctx, key);
    JS_FreeValue(ctx, saved);
    JS_FreeValue(ctx, owned);
    JS_RunGC(JS_GetRuntime(ctx));
    JSValue empty = done_qjs_js_v82jsc_iterator_preview(ctx, map, NULL);
    JSValue size = JS_GetPropertyStr(ctx, empty, "length");
    check(JS_IsNumber(size) && JS_VALUE_GET_INT(size) == 0,
          "weak preview releases temporary roots and skips expired keys");
    JS_FreeValue(ctx, size);
    JS_FreeValue(ctx, empty);
    JS_FreeValue(ctx, set);
    JS_FreeValue(ctx, map);
    run(ctx, "delete globalThis.weakPreviewMap;delete globalThis.weakPreviewSet");
}

static void test_collection_clones(JSContext *ctx, JSValue global)
{
    JS_SetPropertyStr(ctx, global, "cloneForTest",
        JS_NewCFunction(ctx, clone_for_test, "cloneForTest", 1));
    JS_SetPropertyStr(ctx, global, "viewForTest",
        JS_NewCFunction(ctx, view_for_test, "viewForTest", 1));
    JS_SetPropertyStr(ctx, global, "collectionForTest",
        JS_NewCFunction(ctx, collection_for_test, "collectionForTest", 1));
    test_boolean(ctx,
        "(()=>{const buffer=new ArrayBuffer(32);return [new Uint8Array(buffer,2,8),"
        "new Uint16Array(buffer,4,3),new Float64Array(buffer,8,2),new DataView(buffer,3,7)].every(view=>{"
        "const out=viewForTest(view);return out.constructor===view.constructor"
        "&&out.buffer===buffer&&out.byteOffset===view.byteOffset&&out.byteLength===view.byteLength})})()",
        "clone view helpers preserve type, backing buffer, offset and span");
    test_boolean(ctx,
        "(()=>{const key={};const map=new Map([[key,42]]);"
        "map[Symbol.iterator]=()=>{throw Error('unused')};const copy=collectionForTest(map);"
        "const set=collectionForTest(new Set([key]));return copy instanceof Map"
        "&&copy.get(key)===42&&set instanceof Set&&set.has(key)})()",
        "clone collection helpers bypass mutable iterators and retain keys");
    test_boolean(ctx,
        "(()=>{const key={key:1},map=new Map([[key,key],['self',null]]);"
        "map.set('self',map);const set=new Set([key,map]);set.add(set);"
        "const out=cloneForTest({key,map,set});return out.key!==key&&out.map instanceof Map"
        "&&out.set instanceof Set&&out.map.get(out.key)===out.key"
        "&&out.map.get('self')===out.map&&out.set.has(out.set)"
        "&&out.set.has(out.key)&&out.set.has(out.map)})()",
        "Map and Set clones preserve cycles, object keys and shared references");
    test_boolean(ctx,
        "(()=>{const map=new Map([[NaN,'nan'],[-0,'zero'],['gone',1]]);"
        "map.delete('gone');map[Symbol.iterator]=()=>{throw Error('unused')};"
        "const out=cloneForTest(map);return out.size===2&&out.get(NaN)==='nan'"
        "&&out.get(0)==='zero'&&[...out.keys()].length===2})()",
        "Map clones use native entries and retain insertion order and special keys");
    test_boolean(ctx,
        "[new WeakMap(),new WeakSet(),new Map([[1,()=>{}]])].every(value=>{"
        "try{cloneForTest(value);return false}catch(e){return true}})",
        "collection clones reject weak collections and uncloneable entries");
    JSAtom name = JS_NewAtom(ctx, "cloneForTest");
    JS_DeleteProperty(ctx, global, name, 0);
    JS_FreeAtom(ctx, name);
}

static void empty_buffer_free(JSRuntime *rt, void *opaque, void *data)
{
    (void)rt; (void)opaque; (void)data;
}

static void test_empty_buffer_detachment(JSContext *ctx)
{
    JSValue buffer = JS_NewArrayBuffer(ctx, NULL, 0, empty_buffer_free, NULL, false);
    check(!JS_IsException(buffer), "external empty buffer can have null storage");
    size_t length = 1;
    uint8_t *data = JS_GetArrayBuffer(ctx, &length, buffer);
    check(data == NULL && length == 0 && !JS_HasException(ctx),
          "null buffer storage does not imply detachment");
    JS_DetachArrayBuffer(ctx, buffer);
    data = JS_GetArrayBuffer(ctx, &length, buffer);
    check(data == NULL && length == 0 && JS_HasException(ctx),
          "detached empty buffer reports a pending exception");
    JS_FreeValue(ctx, JS_GetException(ctx));
    JS_FreeValue(ctx, buffer);
}

static void test_async_iterator_close(JSContext *ctx)
{
    FILE *file = fopen("tests/node_async_iterator_close.cjs", "rb");
    if (!file) {
        check(0, "load async iterator cleanup fixture");
        return;
    }
    fseek(file, 0, SEEK_END);
    long length = ftell(file);
    rewind(file);
    char *source = length >= 0 && length < 1024 * 1024
        ? js_malloc(ctx, length + 1) : NULL;
    if (!source || fread(source, 1, length, file) != (size_t)length) {
        check(0, "read async iterator cleanup fixture");
        js_free(ctx, source);
        fclose(file);
        return;
    }
    fclose(file);
    source[length] = 0;
    run(ctx, source);
    js_free(ctx, source);
    drain(JS_GetRuntime(ctx));
    test_boolean(ctx, "globalThis.NODE_ASYNC_ITERATOR_PASS===true",
        "async iterator cleanup preserves awaited completion semantics");
}

static void test_promise_handler_state(JSContext *ctx)
{
    JSValue promise = evaluate(ctx, "new Promise(()=>{})");
    check(!done_qjs_JS_PromiseHasHandler(promise), "pending promise starts without handlers");
    JSValue child = done_qjs_JS_PromiseThen(ctx, promise, JS_UNDEFINED, JS_UNDEFINED);
    check(done_qjs_JS_PromiseHasHandler(promise), "native then marks its parent handled");
    check(!done_qjs_JS_PromiseHasHandler(child), "derived promise has independent handler state");
    done_qjs_JS_PromiseMarkAsHandled(ctx, child);
    check(done_qjs_JS_PromiseHasHandler(child), "explicit native mark updates handler state");
    JSValue ordinary = JS_NewObject(ctx);
    check(!done_qjs_JS_PromiseHasHandler(ordinary) && !done_qjs_JS_PromiseHasHandler(JS_NULL),
          "non-promises have no native handlers");
    JS_FreeValue(ctx, ordinary);
    JS_FreeValue(ctx, child);
    JS_FreeValue(ctx, promise);
}

static void test_private_buffer_slots(JSContext *ctx)
{
    JSValue buffer = evaluate(ctx, "globalThis.protectedBuffer = new ArrayBuffer(8)");
    JSValue key = JS_NewString(ctx, "untransferable");
    done_qjs_JS_SetArrayBufferDetachKey(ctx, buffer, key);
    check(done_qjs_JS_ArrayBufferDetachKeyMatches(ctx, buffer, key), "native detach keys match by value");
    check(!done_qjs_JS_ArrayBufferDetachKeyMatches(ctx, buffer, JS_UNDEFINED), "undefined cannot bypass a native detach key");
    test_boolean(ctx, "Reflect.ownKeys(protectedBuffer).length===0", "buffer detach keys have no public property");
    test_boolean(ctx, "(()=>{try{protectedBuffer.transfer();return false}catch(e){return e instanceof TypeError&&protectedBuffer.byteLength===8}})()", "transfer rejects protected buffer without detaching it");
    test_boolean(ctx, "(()=>{protectedBuffer.__v8x_detach_key_set=false;protectedBuffer.__v8x_detach_key=undefined;try{protectedBuffer.transferToFixedLength();return false}catch(e){return e instanceof TypeError&&protectedBuffer.byteLength===8}})()", "spoofed properties cannot bypass native transfer state");
    done_qjs_JS_SetArrayBufferDetachKey(ctx, buffer, JS_UNDEFINED);
    test_boolean(ctx, "(()=>{const copy=protectedBuffer.transfer();return copy.byteLength===8&&protectedBuffer.detached})()", "clearing the key restores normal transfer");
    JS_FreeValue(ctx, key);
    JS_FreeValue(ctx, buffer);
    buffer = evaluate(ctx, "globalThis.fixedBuffer = new ArrayBuffer(8)");
    done_qjs_JS_MarkArrayBufferNonDetachable(buffer);
    check(!done_qjs_JS_ArrayBufferIsDetachable(buffer), "non-detachable backing stores use native state");
    test_boolean(ctx, "(()=>{for(const method of ['transfer','transferToFixedLength']){try{fixedBuffer[method]();return false}catch(e){if(!(e instanceof TypeError))return false}}return fixedBuffer.byteLength===8})()", "both transfer methods preserve non-detachable backing stores");
    JS_FreeValue(ctx, buffer);
    buffer = JS_NewArrayBufferCopy(ctx, (const uint8_t *)"1234", 4);
    key = JS_NewObject(ctx);
    JS_SetPropertyStr(ctx, key, "buffer", JS_DupValue(ctx, buffer));
    done_qjs_JS_SetArrayBufferDetachKey(ctx, buffer, key);
    JS_FreeValue(ctx, key);
    JS_FreeValue(ctx, buffer);
    JS_RunGC(JS_GetRuntime(ctx));
    check(!JS_HasException(ctx), "native detach-key cycles survive garbage collection");
}

static void test_revoked_proxy_slots(JSContext *ctx)
{
    JSValue proxy = evaluate(ctx, "(()=>{const pair=Proxy.revocable({},{});pair.revoke();return pair.proxy})()");
    JSValue target = done_qjs_JS_GetProxyTarget(ctx, proxy);
    JSValue handler = done_qjs_JS_GetProxyHandler(ctx, proxy);
    check(JS_IsNull(target) && JS_IsNull(handler), "revoked proxy introspection exposes null slots");
    JS_FreeValue(ctx, target);
    JS_FreeValue(ctx, handler);
    JS_FreeValue(ctx, proxy);
}

static void test_native_utf16_strings(JSContext *ctx)
{
    uint16_t units[] = {0xd800, 0x41, 0xdc00, 0xd83d, 0xdc4d, 0, 0xff, 0x100};
    uint16_t copy[9] = {0};
    JSValue text = done_qjs_JS_NewString16(ctx, units, 8);
    check(!JS_IsException(text) && done_qjs_JS_StringLength(text) == 8,
          "native UTF-16 construction counts code units");
    check(done_qjs_JS_CopyString16(text, copy, 8) == 8 && !memcmp(units, copy, sizeof(units)),
          "native UTF-16 copy preserves lone surrogates, pairs and NUL");
    check(!done_qjs_JS_StringIsOneByte(text), "wide native UTF-16 strings retain their representation");
    units[0] = 0;
    check(done_qjs_JS_CopyString16(text, copy, 1) == 1 && copy[0] == 0xd800,
          "native UTF-16 constructors copy caller storage");
    copy[3] = 0xbeef;
    check(done_qjs_JS_CopyString16(text, copy, 3) == 3 && copy[3] == 0xbeef,
          "native UTF-16 writes respect capacity");
    JSValue global = JS_GetGlobalObject(ctx);
    JS_SetPropertyStr(ctx, global, "nativeUnits", JS_DupValue(ctx, text));
    test_boolean(ctx, "nativeUnits.length===8&&nativeUnits.charCodeAt(0)===0xd800&&nativeUnits.charCodeAt(2)===0xdc00&&nativeUnits.charCodeAt(5)===0",
          "JavaScript sees exact host-supplied UTF-16 code units");
    JS_FreeValue(ctx, global);
    JS_FreeValue(ctx, text);
    uint16_t latin[] = {0x41, 0xff};
    text = done_qjs_JS_NewString16(ctx, latin, 2);
    check(done_qjs_JS_StringIsOneByte(text) && done_qjs_JS_StringLength(text) == 2,
          "Latin-1 UTF-16 input compacts without UTF-8 conversion");
    JS_FreeValue(ctx, text);
    text = done_qjs_JS_NewString16(ctx, NULL, 0);
    check(JS_IsString(text) && done_qjs_JS_StringLength(text) == 0,
          "empty UTF-16 strings accept null storage");
    JS_FreeValue(ctx, text);
    text = done_qjs_JS_NewString16(ctx, NULL, (size_t)JS_STRING_LEN_MAX + 1);
    check(JS_IsException(text), "oversized UTF-16 strings fail before reading caller storage");
    JS_FreeValue(ctx, JS_GetException(ctx));
}

static void test_array_from_async(JSContext *ctx)
{
    FILE *file = fopen("tests/node_array_from_async.cjs", "rb");
    if (!file) {
        check(0, "load Array.fromAsync fixture");
        return;
    }
    fseek(file, 0, SEEK_END);
    long length = ftell(file);
    rewind(file);
    char *source = length >= 0 && length < 1024 * 1024
        ? js_malloc(ctx, length + 1) : NULL;
    if (!source || fread(source, 1, length, file) != (size_t)length) {
        check(0, "read Array.fromAsync fixture");
        js_free(ctx, source);
        fclose(file);
        return;
    }
    fclose(file);
    source[length] = 0;
    run(ctx, source);
    js_free(ctx, source);
    drain(JS_GetRuntime(ctx));
    test_boolean(ctx, "globalThis.NODE_ARRAY_FROM_ASYNC_PASS===true",
        "Array.fromAsync preserves asynchronous collection semantics");
}

static void test_native_brands(JSContext *ctx)
{
    struct { const char *expression; const char *brand; } cases[] = {
        {"new Boolean(true)", "Boolean"}, {"new Number(1)", "Number"},
        {"new String('x')", "String"}, {"Object(2n)", "BigInt"},
        {"Object(Symbol())", "Symbol"}, {"new Date", "Date"},
        {"/x/g", "RegExp"}, {"new Map", "Map"}, {"new Set", "Set"},
        {"new Map().entries()", "Map Iterator"},
        {"new Set().entries()", "Set Iterator"},
        {"new WeakMap", "WeakMap"}, {"new WeakSet", "WeakSet"},
        {"new ArrayBuffer(0)", "ArrayBuffer"},
        {"new SharedArrayBuffer(0)", "SharedArrayBuffer"},
        {"new DataView(new ArrayBuffer(1))", "DataView"},
        {"(function(){return arguments})(1)", "Arguments"},
        {"(function*(){})()", "Generator"},
        {"(async function*(){})()", "Generator"},
        {"new Proxy(new String('x'),{})", NULL}, {"'text'", NULL},
        {"({[Symbol.toStringTag]:'Map'})", NULL},
    };
    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        JSValue value = evaluate(ctx, cases[i].expression);
        const char *tag = done_qjs_JS_ClassTag(value);
        check(cases[i].brand ? tag && !strcmp(tag, cases[i].brand) : !tag,
              "native type brand ignores spoofed tags and proxies");
        JS_FreeValue(ctx, value);
    }
    JSValue altered = evaluate(ctx,
        "(()=>{const value=new Boolean(true);"
        "Object.setPrototypeOf(value,String.prototype);"
        "Object.defineProperty(value,Symbol.toStringTag,{get(){throw Error('tag getter')}});"
        "return value})()");
    const char *tag = done_qjs_JS_ClassTag(altered);
    check(tag && !strcmp(tag, "Boolean"),
          "native type brand never executes a toStringTag getter");
    JS_FreeValue(ctx, altered);
}

static void test_constructor_label(JSContext *ctx, const char *source,
                                   const char *label, const char *description)
{
    JSValue object = evaluate(ctx, source);
    /* Collection here catches an unmarked edge to the constructor. */
    JS_RunGC(JS_GetRuntime(ctx));
    JSValue name = done_qjs_v82jsc_get_null_proto_constructor_name(ctx, object);
    const char *actual = label ? JS_ToCString(ctx, name) : NULL;
    check(label ? actual && !strcmp(actual, label) : JS_IsUndefined(name), description);
    if (actual)
        JS_FreeCString(ctx, actual);
    JS_FreeValue(ctx, name);
    JS_FreeValue(ctx, object);
}

static void test_record_links(JSContext *ctx)
{
    JSValue key = JS_UNDEFINED, child = JS_UNDEFINED;
    JSValue value = evaluate(ctx, "({link:{}})");
    int found = done_qjs_JS_InspectRecord(ctx, value, &key, &child);
    JS_FreeValue(ctx, value);
    JS_RunGC(JS_GetRuntime(ctx));
    const char *label = JS_ToCString(ctx, key);
    check(found == 2 && label && !strcmp(label, "link") &&
          done_qjs_JS_InspectRecord(ctx, child, &key, &value) == 1,
          "inspection owns the link key and child across garbage collection");
    JS_FreeCString(ctx, label);
    JS_FreeValue(ctx, key);
    JS_FreeValue(ctx, child);
    const char *cases[] = {
        "({get link(){throw 1}})", "({a:1,b:2})",
        "new Proxy({link:1},{ownKeys(){throw 2},getPrototypeOf(){throw 3}})",
        "Object.setPrototypeOf(new Date(),Object.prototype)",
        "({['x'.repeat(257)]:1})", "({[Symbol()]:1})"
    };
    for (size_t i = 0; i < sizeof(cases)/sizeof(cases[0]); ++i) {
        value = evaluate(ctx, cases[i]);
        check(JS_IsObject(value) && !done_qjs_JS_InspectRecord(ctx, value, &key, &child)
              && !JS_HasException(ctx), "inspection declines non-plain or oversized links");
        JS_FreeValue(ctx, value);
    }
}

static void test_constructor_labels(JSContext *ctx)
{
    test_constructor_label(ctx, "(()=>{class Foo{};return Object.setPrototypeOf(new Foo,null)})()",
                           "Foo", "a detached ordinary instance retains its allocation constructor");
    test_constructor_label(ctx, "(()=>{class Foo{};const x=Object.setPrototypeOf(new Foo,null);"
                           "Object.defineProperty(Foo,'name',{value:'Changed'});return x})()",
                           "Changed", "the exposed data name may change after detachment");
    test_constructor_label(ctx, "(()=>{class Foo{};"
                           "Object.defineProperty(Foo,'name',{get(){throw Error('name getter')}});"
                           "Object.defineProperty(Foo.prototype,'constructor',"
                           "{get(){throw Error('constructor getter')}});"
                           "return Reflect.setPrototypeOf(x=new Foo,null)&&x;var x})()",
                           "Foo", "name and prototype constructor accessors are not invoked");
    check(!JS_HasException(ctx), "constructor lookup leaves no pending exception");
    test_constructor_label(ctx, "(()=>{class Foo{static get name(){throw Error('static getter')}};"
                           "return Object.setPrototypeOf(new Foo,null)})()",
                           "Foo", "declared class names survive static name accessors");
    test_constructor_label(ctx, "(()=>{class Foo{};delete Foo.name;"
                           "Object.setPrototypeOf(Foo,{name:'Inherited'});"
                           "return Object.setPrototypeOf(new Foo,null)})()",
                           "Inherited", "an inherited data name is resolved without a JavaScript get");
    test_constructor_label(ctx, "(()=>{class Base{};class Foo extends Base{};"
                           "return Object.setPrototypeOf(new Foo,null)})()",
                           "Object", "derived construction does not claim the base constructor");
    test_constructor_label(ctx, "(()=>{class Foo{constructor(){Object.setPrototypeOf(this,null)}};"
                           "return new Foo})()",
                           "Foo", "the allocation edge exists before constructor execution");
    test_constructor_label(ctx, "(()=>{class Foo{constructor(){return Object.create(null)}};"
                           "return new Foo})()",
                           "Object", "a constructor cannot label a different returned object");
    test_constructor_label(ctx, "({__proto__:null})", "Object", "null prototype literals keep their fallback");
    test_constructor_label(ctx, "({__proto__:null,get constructor(){throw Error('getter')}})",
                           "Object", "ordinary null-prototype lookup ignores an own constructor accessor");
    test_constructor_label(ctx, "({__proto__:null,[Symbol.toStringTag]:'Tagged'})",
                           "Tagged", "ordinary null-prototype lookup honors a data toStringTag");
    test_constructor_label(ctx, "new class Foo{}", NULL, "ordinary existing prototype lookup is unchanged");
    test_constructor_label(ctx, "Object.setPrototypeOf([],null)", NULL,
                           "built-in null-prototype fallbacks are unchanged");
    test_constructor_label(ctx, "(()=>{class Foo{};const x=new Foo;Foo.cycle=x;"
                           "return Object.setPrototypeOf(x,null)})()",
                           "Foo", "the GC traces the retained constructor through cycles");
    JS_RunGC(JS_GetRuntime(ctx));
}

int main(void)
{
    check(offsetof(JSContext, header) == 0, "context GC header starts at zero");
    JSRuntime *rt = JS_NewRuntime();
    if (!rt)
        return 1;
    JSContext *ctx = done_qjs_JS_NewContext(rt);
    if (!ctx) {
        JS_FreeRuntime(rt);
        return 1;
    }
    JSValue global = JS_GetGlobalObject(ctx);
    test_record_links(ctx);
    test_constructor_labels(ctx);
    test_native_brands(ctx);
    test_empty_buffer_detachment(ctx);
    test_async_iterator_close(ctx);
    test_array_from_async(ctx);
    test_native_utf16_strings(ctx);
    test_revoked_proxy_slots(ctx);
    test_private_buffer_slots(ctx);
    test_promise_handler_state(ctx);
    test_collection_clones(ctx, global);
    test_weak_preview(ctx);
    test_boolean(ctx,
        "(()=>{const prepare=Error.prepareStackTrace,limit=Error.stackTraceLimit;try{"
        "Error.prepareStackTrace=(error,sites)=>sites;Error.stackTraceLimit=1;"
        "function capture(){const error={};Error.captureStackTrace(error,capture);return error.stack;}"
        "return [()=>capture.apply(null,[]),()=>capture.call(null),"
        "()=>Reflect.apply(capture,null,[]),()=>capture.bind(null)()].every(call=>{"
        "const sites=call();return sites.length===1&&sites[0].getFileName()==='adapter-test.js';})"
        "}finally{Error.prepareStackTrace=prepare;Error.stackTraceLimit=limit}})()",
        "call forwarders do not consume bounded source stack traces");
    test_boolean(ctx,
        "[Uint8Array,Uint16Array,Float64Array].every(Type=>[-1,Infinity,2**53].every(length=>{"
        "try{new Type(length);return false}catch(error){return error instanceof RangeError"
        "&&error.message==='Invalid typed array length: '+length}}))"
        "&&new Uint8Array(NaN).length===0&&new Uint8Array(-0.5).length===0",
        "typed array bounds retain coercion and report Node-compatible native errors");

    /* Regression for Bellard commit c17f7fc1db6ee691bb73cb3aad82ea4c08ba66b8. */
    test_boolean(ctx,
        "[0,1,8,31,32,63,64,65,100,127,128,129].every(width=>{"
        "const modulus=1n<<BigInt(width);"
        "return [-1n,-2n,-(1n<<80n)-1233n,0n,1n,1n<<130n].every(value=>{"
        "const unsigned=((value%modulus)+modulus)%modulus;"
        "const signed=width&&unsigned>=(modulus>>1n)?unsigned-modulus:unsigned;"
        "return BigInt.asUintN(width,value)===unsigned"
        "&&BigInt.asIntN(width,value)===signed})})",
        "BigInt width conversion wraps negative and limb-aligned values");
    test_boolean(ctx,
        "['dispose','asyncDispose'].every(name=>{const d=Object.getOwnPropertyDescriptor(Symbol,name);"
        "return typeof d.value==='symbol'&&!d.writable&&!d.enumerable&&!d.configurable"
        "&&d.value.description==='Symbol.'+name&&Symbol.keyFor(d.value)===undefined})"
        "&&Symbol.dispose!==Symbol.asyncDispose",
        "resource management symbols have immutable well-known descriptors");
    {
        JSContext *other = done_qjs_JS_NewContext(rt);
        check(other != NULL, "resource management peer context exists");
        if (other) {
            const char *names[] = {"dispose", "asyncDispose"};
            JSValue peer_global = JS_GetGlobalObject(other);
            JSValue first_symbol = JS_GetPropertyStr(ctx, global, "Symbol");
            JSValue peer_symbol = JS_GetPropertyStr(other, peer_global, "Symbol");
            for (size_t i = 0; i < 2; i++) {
                JSValue first = JS_GetPropertyStr(ctx, first_symbol, names[i]);
                JSValue peer = JS_GetPropertyStr(other, peer_symbol, names[i]);
                check(done_qjs_JS_IsStrictEqual(ctx, first, peer),
                      "resource management well-known symbol identity survives contexts");
                JS_FreeValue(ctx, first);
                JS_FreeValue(other, peer);
            }
            JS_FreeValue(ctx, first_symbol);
            JS_FreeValue(other, peer_symbol);
            JS_FreeValue(other, peer_global);
            JS_FreeContext(other);
        }
    }
    test_module_bindings(ctx, global);
    test_reentrant_module_link(ctx, global);
    test_native_microtasks(ctx);
    test_function_line_adjustment(ctx, -1, 2);
    test_function_line_adjustment(ctx, 200, 203);

    JS_SetPropertyStr(ctx, global, "terminateFromNative",
        JS_NewCFunction(ctx, terminate_from_native, "terminateFromNative", 0));
    const char *termination =
        "globalThis.caughtTermination=false;try{terminateFromNative()}"
        "catch{caughtTermination=true}";
    JSValue terminated = JS_Eval(ctx, termination, strlen(termination),
                                  "termination-test.js", 0);
    check(JS_IsException(terminated), "marked native exception bypasses JavaScript catch");
    JS_FreeValue(ctx, terminated);
    JSValue termination_error = JS_GetException(ctx);
    done_qjs_JS_ResetUncatchableError(ctx);
    JS_FreeValue(ctx, termination_error);
    test_boolean(ctx,
        "!caughtTermination&&(()=>{try{throw Error('ordinary')}catch{return true}})()",
        "reset restores ordinary catchable exceptions");

    native_receiver = JS_NewObject(ctx);
    JS_SetPropertyStr(ctx, global, "receiver", JS_DupValue(ctx, native_receiver));
    JSValue ctor = JS_NewCFunction2(ctx, (JSCFunction *)native_constructor,
                                    "Ctor", 0, (JSCFunctionEnum)13, 0);
    JS_SetPropertyStr(ctx, ctor, "prototype", JS_NewObject(ctx));
    JS_SetPropertyStr(ctx, global, "Ctor", ctor);
    test_boolean(ctx,
        "Ctor.call(receiver)===true && new Ctor().newTargetName==='Ctor' && "
        "(new (class Derived extends Ctor {})()).newTargetName==='Derived'",
        "native callback preserves receiver and constructor newTarget");
    JS_FreeValue(ctx, native_receiver);

    JSValue namespace = done_qjs_v82jsc_new_module_namespace(ctx);
    check(done_qjs_v82jsc_module_namespace_set(ctx, namespace, "default",
                                              JS_NewInt32(ctx, 1)) == 0,
          "namespace setter returns zero");
    JS_SetPropertyStr(ctx, global, "namespace", namespace);
    test_text(ctx,
        "Object.preventExtensions(namespace); "
        "[Object.prototype.toString.call(namespace),"
        "Object.getPrototypeOf(namespace)===null,Object.isExtensible(namespace),"
        "Reflect.set(namespace,'default',2),namespace.default,"
        "Object.getOwnPropertyDescriptor(namespace,'default').writable].join(':')",
        "[object Module]:true:false:false:1:true", "namespace module semantics");

    JSValue owned = JS_NewObject(ctx);
    JSValue weak = done_qjs_v82jsc_new_weak_ref(ctx, owned);
    namespace = done_qjs_v82jsc_new_module_namespace(ctx);
    done_qjs_v82jsc_module_namespace_set(ctx, namespace, "owned", owned);
    JS_FreeValue(ctx, namespace);
    check(!done_qjs_v82jsc_weak_ref_is_live(weak), "namespace setter consumes value");
    JS_FreeValue(ctx, weak);

    run(ctx, "globalThis.jsWeak=new WeakRef({})");
    JS_RunGC(rt);
    test_boolean(ctx, "jsWeak.deref()!==undefined", "JS WeakRef keeps target during job");
    done_qjs_JS_ClearKeptObjects(rt);
    JS_RunGC(rt);
    test_boolean(ctx, "jsWeak.deref()===undefined", "clearing kept objects permits collection");

    owned = JS_NewObject(ctx);
    weak = done_qjs_v82jsc_new_weak_ref(ctx, owned);
    JS_FreeValue(ctx, owned);
    check(!done_qjs_v82jsc_weak_ref_is_live(weak), "native weak handle does not keep target");
    JS_FreeValue(ctx, weak);

    JSValue symbol = done_qjs_JS_NewSymbol(ctx, NULL, 1);
    JSValue expected = evaluate(ctx, "Symbol.for('undefined')");
    check(js_strict_eq(ctx, symbol, expected), "global symbol without description");
    JS_FreeValue(ctx, symbol);
    JS_FreeValue(ctx, expected);

    JSValue promise = evaluate(ctx,
        "globalThis.p=Promise.resolve(1);"
        "Object.defineProperty(p,'constructor',{get(){throw Error('species')}});p");
    JSValue result = done_qjs_JS_PromiseThen(ctx, promise, JS_UNDEFINED, JS_UNDEFINED);
    check(!JS_IsException(result), "embedding PromiseThen ignores species");
    JS_FreeValue(ctx, result);
    JS_FreeValue(ctx, promise);
    drain(rt);

    JS_SetPropertyStr(ctx, global, "observe", JS_NewCFunction(ctx, observe, "observe", 0));
    done_qjs_JS_SetJobContextHooks(rt, capture_context, restore_context, NULL);
    done_qjs_JS_SetPromiseHook(rt, promise_hook, NULL);
    run(ctx, "globalThis.pending=new Promise(r=>globalThis.resolve=r)");
    expected_parent = JS_GetPropertyStr(ctx, global, "pending");
    current_context = 41;
    run(ctx, "pending.then(observe)");
    current_context = 99;
    run(ctx, "resolve(7)");
    drain(rt);
    check(observed_context == 41, "reaction restores registration context");
    check(current_context == 99, "reaction restores caller context");
    check(hook_init == 1 && hook_before == 1 && hook_after == 1,
          "promise child hooks have matching parent and receiver");
    done_qjs_JS_SetPromiseHook(rt, NULL, NULL);
    done_qjs_JS_SetJobContextHooks(rt, NULL, NULL, NULL);
    JS_FreeValue(ctx, expected_parent);

    done_qjs_JS_SetMemoryLimitHandler(rt, raise_memory_limit, NULL);
    JS_SetMemoryLimit(rt, 0);
    /* Small object allocations may reuse an arena without reaching the limit. */
    void *large = js_malloc_rt(rt, 1 << 20);
    check(limit_calls > 0 && large, "memory limit callback retries allocation");
    js_free_rt(rt, large);

    JSValue callback = JS_NewCFunction(ctx, prepare_stack, "prepare", 2);
    done_qjs_JS_SetPrepareStackTraceCallback(ctx, callback);
    JS_FreeValue(ctx, callback);
    run(ctx, "globalThis.error=new Error('boom')");
    check(prepare_calls == 0, "prepare stack callback is lazy");
    run(ctx, "error.stack");
    check(prepare_calls == 1, "prepare stack callback runs on access");
    test_boolean(ctx, "typeof Error.captureStackTrace==='function'",
                  "captureStackTrace installed");
    prepare_calls = 0;
    run(ctx, "function recapture(){Error.captureStackTrace(error,recapture)};recapture()");
    check(prepare_calls == 0, "recapture remains lazy");
    test_text(ctx, "typeof Object.getOwnPropertyDescriptor(error,'stack').get",
               "function", "recapture replaces stack with accessor");
    run(ctx, "error.stack");
    check(prepare_calls == 1, "recapture callback runs once");
    test_boolean(ctx,
        "globalThis.overwrite=new Error('x');Reflect.set(overwrite,'stack','manual')",
        "stack may be overwritten before formatting");

    done_qjs_JS_SetPrepareStackTraceCallback(ctx, JS_UNDEFINED);
    test_boolean(ctx,
        "Error.prepareStackTrace=(e,s)=>s.map(x=>x.getFunctionName()).join(',');"
        "globalThis.target={};function kept(){function omitted(){"
        "Error.captureStackTrace(target,omitted)};omitted()};kept();"
        "target.stack.startsWith('kept')&&!target.stack.includes('omitted')",
        "captureStackTrace omits specified constructor frame");
    test_boolean(ctx,
        "Error.prepareStackTrace=(e,s)=>s;function named(){return new Error('x')};"
        "globalThis.sites=named.call(receiver).stack;(()=>{"
        "let f=sites.find(x=>x.getFunctionName()==='named');"
        "return !!f&&!f.isToplevel()&&!f.isConstructor()&&!f.isAsync()&&!f.isEval()"
        "&&f.getThis()===receiver})()",
        "ordinary frame exposes real kind and receiver");
    test_boolean(ctx,
        "class FrameCtor{constructor(){this.error=new Error('x')}};(()=>{"
        "let f=new FrameCtor().error.stack.find(x=>x.getFunctionName()==='FrameCtor');"
        "return !!f&&f.isConstructor()&&!f.isToplevel()&&f.getThis()===undefined})()",
        "constructor frame reports kind and hides strict receiver");
    test_boolean(ctx,
        "async function asyncFrame(){globalThis.asyncError=new Error('x')};"
        "asyncFrame();(()=>{let f=asyncError.stack.find("
        "x=>x.getFunctionName()==='asyncFrame');return !!f&&!f.isAsync()&&!f.isToplevel()})()",
        "active async function is not a suspended async CallSite");
    run(ctx,
        "Error.prepareStackTrace=undefined;"
        "async function stackLeaf(){await 0;return new Error('async')};"
        "async function stackCaller(){return await stackLeaf()};"
        "Error.stackTraceLimit=1;"
        "stackCaller().then(e=>globalThis.boundedAsync=e)");
    drain(rt);
    JS_RunGC(rt);
    test_boolean(ctx,
        "boundedAsync.stack.includes('at stackLeaf')&&!boundedAsync.stack.includes('stackCaller')",
        "fallback async stack observes the capture-time limit");
    run(ctx,
        "Error.stackTraceLimit=2;"
        "stackCaller().then(e=>globalThis.fallbackAsync=e);"
        "const shared=stackLeaf();"
        "async function leftAwaiter(){return await shared};"
        "async function rightAwaiter(){return await shared};"
        "leftAwaiter().then(e=>globalThis.sharedAsync=e);rightAwaiter();");
    drain(rt);
    JS_RunGC(rt);
    test_boolean(ctx, "fallbackAsync.stack.includes('at async stackCaller (adapter-test.js:')",
        "fallback formats the saved awaiter and bytecode position after settlement and GC");
    test_boolean(ctx, "!sharedAsync.stack.includes('Awaiter')",
        "shared promise awaits are not attributed to either concurrent caller");
    run(ctx,
        "Error.stackTraceLimit=10;"
        "function Toolkit(){};async function retrieve(){'use strict';return await stackLeaf()};"
        "Toolkit.retrieve=retrieve;"
        "({retrieve}).retrieve().then(e=>globalThis.objectAsync=e);"
        "({__proto__:null,retrieve}).retrieve().then(e=>globalThis.nullAsync=e);"
        "Toolkit.retrieve().then(e=>globalThis.ownedAsync=e);"
        "retrieve().then(e=>globalThis.detachedAsync=e);");
    drain(rt);
    run(ctx, "delete Toolkit.retrieve;Object.defineProperty(Toolkit,'name',{value:'Changed'});");
    JS_RunGC(rt);
    test_boolean(ctx,
        "objectAsync.stack.includes('at async Object.retrieve (adapter-test.js:')"
        "&&nullAsync.stack.includes('Object.retrieve')"
        "&&ownedAsync.stack.includes('at async Toolkit.retrieve (adapter-test.js:')"
        "&&!ownedAsync.stack.includes('Changed')"
        "&&detachedAsync.stack.includes('at async retrieve (adapter-test.js:')",
        "async method owner is qualified by its actual receiver at capture time");
    run(ctx,
        "Error.prepareStackTrace=(e,s)=>s;"
        "function Owner(){};Owner.retrieve=retrieve;"
        "globalThis.stackPropertyReads=0;"
        "Object.defineProperty(retrieve,'name',{get(){stackPropertyReads++;return 'spoofed'}});"
        "function Accessor(){};Object.defineProperty(Accessor,'retrieve',"
        "{get(){stackPropertyReads++;return retrieve}});"
        "function Other(){};Other.retrieve=()=>{};"
        "const proxyOwner=new Proxy(Owner,{get(){stackPropertyReads++;throw 1},"
        "getOwnPropertyDescriptor(){stackPropertyReads++;throw 1},"
        "getPrototypeOf(){stackPropertyReads++;throw 1}});"
        "Promise.all([Owner.retrieve(),retrieve.call(Accessor),retrieve.call(Other),"
        "retrieve.call(proxyOwner)]).then(errors=>globalThis.ownerChecks=errors);");
    drain(rt);
    test_boolean(ctx,
        "(()=>{const [owned,...unowned]=ownerChecks.map(e=>e.stack.find(s=>s.isAsync()));"
        "return owned.getFunctionName()==='retrieve'&&owned.getTypeName()==='Owner'"
        "&&owned.getMethodName()==='retrieve'&&owned.getThis()===undefined"
        "&&owned.getFunction()===undefined&&unowned.every(s=>s.getTypeName()===null"
        "&&s.getMethodName()===null&&s.getFunctionName()==='retrieve')"
        "&&stackPropertyReads===0})()",
        "async owner metadata observes strict privacy without getters, proxies or false matches");
    run(ctx, "Error.stackTraceLimit=10;Error.prepareStackTrace=(e,s)=>s;");
    test_boolean(ctx,
        "function evaluator(){return eval(\"new Error('eval')\")};"
        "evaluator().stack.some(x=>x.isEval())", "eval frame reports eval origin");

    test_boolean(ctx,
        "(()=>{class A{async;static async;get;set;}class B{async(){return 42}};"
        "const a=new A;return Object.hasOwn(a,'async')&&a.async===undefined"
        "&&Object.hasOwn(A,'async')&&A.async===undefined&&new B().async()===42})()",
        "async contextual keyword is a valid class field name");
    test_boolean(ctx,
        "(()=>{class Queue{};const q=new Queue();let hits=0;"
        "function inspect(){'use strict';return new Error().stack[0]};"
        "const first=inspect.call(q);"
        "const proxy=new Proxy(q,{getPrototypeOf(){hits++;throw 1}});"
        "Object.defineProperty(Queue.prototype,'constructor',{get(){hits++;throw 2}});"
        "return first.getTypeName()==='Queue'&&first.getThis()===undefined"
        "&&first.getFunction()===undefined&&first.getMethodName()===null"
        "&&inspect.call(q).getTypeName()===null"
        "&&inspect.call(proxy).getTypeName()===null&&inspect().getTypeName()===null"
        "&&hits===0})()",
        "live strict frames retain only verified receiver names without getters or proxies");
    JSValue native_error = evaluate(ctx, "eval(\"void 0;\\nnew Error('native eval')\")");
    JSValue native_line = done_qjs_JS_GetCapturedSourceLine(ctx, native_error);
    const char *native_text = JS_ToCString(ctx, native_line);
    check(native_text && !strcmp(native_text, "new Error('native eval')"),
          "native eval source line follows bytecode location");
    check(done_qjs_JS_GetCapturedSourceColumn(ctx, native_error) >= 0,
          "native eval source column is available");
    JS_FreeCString(ctx, native_text); JS_FreeValue(ctx, native_line); JS_FreeValue(ctx, native_error);
    native_error = evaluate(ctx, "new Function(\"return new Error('constructed')\")()");
    native_line = done_qjs_JS_GetCapturedSourceLine(ctx, native_error);
    native_text = JS_ToCString(ctx, native_line);
    check(native_text && !strcmp(native_text, "return new Error('constructed')"),
          "Function constructor retains its native source");
    JS_FreeCString(ctx, native_text); JS_FreeValue(ctx, native_line); JS_FreeValue(ctx, native_error);
    test_boolean(ctx, "globalThis.retainedEval=eval(\"(function(){return new Error('retained')})\");"
        "eval(\"void 'replacement'\");true", "retain native eval function across another eval");
    native_error = evaluate(ctx, "retainedEval()");
    native_line = done_qjs_JS_GetCapturedSourceLine(ctx, native_error);
    native_text = JS_ToCString(ctx, native_line);
    check(native_text && !strcmp(native_text, "(function(){return new Error('retained')})"),
          "retained eval reports its original source");
    JS_FreeCString(ctx, native_text); JS_FreeValue(ctx, native_line); JS_FreeValue(ctx, native_error);
    JSValue native_func = evaluate(ctx, "new Function('return 42')");
    JSFunctionBytecode *native_bc = JS_VALUE_GET_OBJ(native_func)->u.func.function_bytecode;
    size_t native_size = 0;
    uint8_t *native_bytes = JS_WriteObject(ctx, &native_size,
        JS_MKPTR(JS_TAG_FUNCTION_BYTECODE, native_bc), JS_WRITE_OBJ_BYTECODE);
    JSValue native_copy = native_bytes ? JS_ReadObject(ctx, native_bytes, native_size,
        JS_READ_OBJ_BYTECODE) : JS_EXCEPTION;
    check(JS_VALUE_GET_TAG(native_copy) == JS_TAG_FUNCTION_BYTECODE &&
        js_strict_eq(ctx, native_bc->debug.done_eval_source,
            ((JSFunctionBytecode *)JS_VALUE_GET_PTR(native_copy))->debug.done_eval_source),
        "bytecode serialization preserves native source metadata");
    js_free(ctx, native_bytes); JS_FreeValue(ctx, native_copy); JS_FreeValue(ctx, native_func);
    test_import_export_cycles();

    JS_FreeValue(ctx, global);
    JS_FreeContext(ctx);
    JS_FreeRuntime(rt);
    return failures ? 1 : 0;
}
