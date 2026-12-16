const assert = require("node:assert/strict");
const { isMainThread, parentPort, Worker, workerData } = require("node:worker_threads");

const webMode = process.argv.includes("--web");
const done = webMode || process.argv.includes("--done") || workerData?.done;
const globalEventMethods = [
  "addEventListener",
  "removeEventListener",
  "dispatchEvent",
  "getParent",
];
const dOneExtensions = [
  "Deno",
  "ShadowRealm",
  "createImageBitmap",
  "caches",
  "EventSource",
  "reportError",
  "onunhandledrejection",
];
const windowExtensions = [
  "self",
  "alert",
  "confirm",
  "prompt",
  "localStorage",
  "name",
  "close",
  "closed",
  "onerror",
  "onload",
  "onbeforeunload",
  "onunload",
];
const workerExtensions = [
  "self",
  "require",
  "location",
  "name",
  "close",
  "postMessage",
  "onmessage",
  "onerror",
  "pollForMessages",
  "hasMessageEventListener",
];

function enumerableGlobals() {
  const names = new Set();
  for (const name in globalThis) {
    names.add(name);
  }
  return names;
}

function testNodeGlobals() {
  const names = enumerableGlobals();
  for (const name of [
    ...dOneExtensions,
    ...(isMainThread ? windowExtensions : workerExtensions),
    ...globalEventMethods,
  ]) {
    assert.equal(names.has(name), false, `${name} in for…in`);
  }

  for (const name of ["Intl", "WebAssembly"]) {
    const descriptor = Object.getOwnPropertyDescriptor(globalThis, name);
    assert.deepEqual(descriptor, {
      configurable: true,
      enumerable: false,
      writable: true,
      value: globalThis[name],
    });
    assert.equal(typeof descriptor.value, "object", name);
  }
  for (const name of ["setTimeout", "fetch", "structuredClone"]) {
    assert.equal(names.has(name), true, name);
  }

  if (done) {
    assert.equal(typeof Deno, "object");
    assert.equal(globalThis instanceof EventTarget, true);
    for (const name of globalEventMethods) {
      const descriptor = Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(globalThis),
        name,
      );
      assert.equal(descriptor?.enumerable, false, name);
      assert.equal(descriptor.value, EventTarget.prototype[name], name);
    }

    for (const name of isMainThread ? ["alert", "createImageBitmap"] : ["createImageBitmap"]) {
      const descriptor = Object.getOwnPropertyDescriptor(globalThis, name);
      assert.equal(descriptor.enumerable, false, name);
      assert.equal(typeof descriptor.get, "function", name);
      assert.equal(typeof descriptor.set, "function", name);
      const receiver = Object.create(globalThis);
      const value = Symbol(name);
      receiver[name] = value;
      assert.deepEqual(Object.getOwnPropertyDescriptor(receiver, name), {
        configurable: true,
        enumerable: true,
        writable: true,
        value,
      });
      try {
        globalThis[name] = value;
        assert.deepEqual(Object.getOwnPropertyDescriptor(globalThis, name), {
          configurable: true,
          enumerable: false,
          writable: true,
          value,
        });
      } finally {
        Object.defineProperty(globalThis, name, descriptor);
      }
    }
  }
}

function testEvents(target) {
  let calls = 0;
  const listener = () => calls++;
  const event = new Event("done-global-surface");
  target.addEventListener(event.type, listener);
  assert.equal(target.dispatchEvent(event), true);
  target.removeEventListener(event.type, listener);
  assert.equal(target.dispatchEvent(event), true);
  assert.equal(calls, 1);
}

function testUserGlobals() {
  const key = "doneUserEnumerableGlobal";
  assert.equal(key in globalThis, false);
  try {
    globalThis[key] = true;
    assert.equal(enumerableGlobals().has(key), true);
    assert.equal(Object.keys(globalThis).includes(key), true);
    assert.equal(Object.getOwnPropertyDescriptor(globalThis, key).enumerable, true);
  } finally {
    delete globalThis[key];
  }
}

if (webMode) {
  const names = enumerableGlobals();
  for (const name of [...dOneExtensions, ...windowExtensions, ...globalEventMethods]) {
    assert.equal(names.has(name), true, name);
  }
  assert.equal(globalThis instanceof Window, true);
} else {
  testNodeGlobals();
}

for (const name of globalEventMethods.slice(0, 3)) {
  assert.equal(Object.getOwnPropertyDescriptor(EventTarget.prototype, name).enumerable, true, name);
}
testEvents(new EventTarget());
if (done) {
  testEvents(globalThis);
}
testUserGlobals();

if (!isMainThread) {
  parentPort.postMessage("worker ok");
} else if (!webMode) {
  const worker = new Worker(__filename, { workerData: { done } });
  let message;
  worker.on("message", (value) => message = value);
  worker.on("exit", (code) => {
    assert.equal(code, 0, "worker exit");
    assert.equal(message, "worker ok");
    console.log("NODE_GLOBAL_SURFACE_PASS");
  });
} else {
  console.log("NODE_GLOBAL_SURFACE_PASS");
}
