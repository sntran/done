#include <node_api.h>

NAPI_MODULE_INIT() {
    napi_value result;
    return napi_create_int32(env, 42, &result) == napi_ok ? result : NULL;
}
