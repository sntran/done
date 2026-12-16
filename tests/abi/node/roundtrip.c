#include <node_api.h>

static napi_value roundtrip(napi_env env, napi_callback_info info) {
  size_t argc = 2, length;
  napi_value argv[2], receiver, result, copy;
  void *data;
  if (napi_get_cb_info(env, info, &argc, argv, &receiver, NULL) != napi_ok ||
      argc != 2 || napi_get_buffer_info(env, argv[0], &data, &length) != napi_ok ||
      napi_create_buffer_copy(env, length, data, NULL, &copy) != napi_ok ||
      napi_call_function(env, receiver, argv[1], 1, &copy, &result) != napi_ok) {
    napi_throw_error(env, NULL, "roundtrip failed");
    return NULL;
  }
  return result;
}

NAPI_MODULE_INIT() {
  napi_value fn;
  if (napi_create_function(env, "roundtrip", NAPI_AUTO_LENGTH, roundtrip, NULL, &fn) != napi_ok)
    return NULL;
  return fn;
}
