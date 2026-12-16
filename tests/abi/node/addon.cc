#include <node.h>

NODE_MODULE_INIT() {
  v8::Isolate* isolate = v8::Isolate::GetCurrent();
  exports->Set(context, v8::String::NewFromUtf8Literal(isolate, "answer"),
               v8::Integer::New(isolate, 42)).Check();
}
