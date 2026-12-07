# Upstream patches

The native builder applies `quickjs/*.patch` and `official-deno/*.patch` to a
fresh extraction of the SHA-256-verified Deno archive. The APE builder also
applies `portable/*.patch`. A patch that does not apply stops the build; the
original archive remains unchanged.

`official-quickjs/0001-embedder-hooks.patch` adapts the verified Bellard engine,
including two upstream fixes and local parser/circular-export fixes.
`official-quickjs/v8x-*.patch` adapts the checksum-pinned facade crate without
compiling its vendored QuickJS-ng engine. The facade owns JS references by
runtime/context, releases native and WASM payloads before context teardown, and
keeps QuickJS's assertions enabled.

The official Deno patches bootstrap from bundled eager/lazy extension sources,
initialize snapshot-free contexts and the typechecker, report the actual engine,
and preserve compiler operation bindings after bootstrap removes them from the
mutable core operation table. See
[backend details](../docs/OFFICIAL-QUICKJS.md).

Node formatting and proxy inspection are adapted from the pinned Node.js 26.5.1
runtime's `internal/util/inspect`; relative module lookup follows its CommonJS
loader. The Node.js contributors'
[MIT license](Node.js-LICENSE.txt) accompanies those portions. The acceptance
tests compare the resulting public APIs with that same checksum-pinned Node
release.

## Bellard Array.fromAsync backport

[The native Array.fromAsync patch](official-quickjs/0007-array-from-async.patch)
backports Bellard commit
[`ec87e1a59fc3fdb153230363c6ca9323866a589b`](https://github.com/bellard/quickjs/commit/ec87e1a59fc3fdb153230363c6ca9323866a589b)
to the pinned official 2026-06-04 engine. The upstream commit patch has SHA-256
`61052c07049385ce50d769597b4cffac203897e48140259c04e38fdffccfc83b`.
The state machine, promise reactions and garbage-collector ownership remain
upstream code; surrounding class registrations are adapted to the older source.
The bytecode version increases to invalidate caches with older atom/class IDs.

[The promise-handler bridge](official-quickjs/v8x-0012-native-promise-handler-state.patch)
queries actual engine state through the C adapter. It removes a hardcoded class
number and a Rust copy of QuickJS's private promise layout, both of which would
be invalidated by adding a native engine class.

## Retain QuickJS import edges

The pinned Deno drops module import requests after instantiation and from its
snapshot sidecar. That optimization relies on V8 never resolving an
already-linked dependency again.

The pinned v8x QuickJS backend's `build_resolution_map` walks the dependencies
of each new graph, including already-linked modules. Loading Node crypto after
other builtins therefore revisits `node:stream` and requests `ext:core/mod.js`,
whose Deno import edge has been dropped. The unmodified debug build panics in
`module_resolve_callback` with:

```text
no registered import edge for "ext:core/mod.js" in "node:stream"
```

The patch retains both runtime and snapshot import requests for the `quickjs`
feature. V8 keeps its original optimization. This uses more memory for QuickJS's
module graph; it preserves resolution rather than suppressing the assertion or
substituting a different resolver.

The Node builtins case of `scripts/smoke.py` requires Buffer, Node SHA-256 and
path joining to work together. It catches this regression alongside the official
engine's circular imported-export regression. Runtime and relocated checks use
the exact recorded executable hash.

The accompanying test patch expects retained requests for QuickJS and dropped
requests for V8, while requiring the original request from the cloned accessor
for both. It changes the implementation-specific optimization expectation rather
than weakening the public module-loading assertions.

## glibc allocator trimming

The portable runtime patch guards `malloc_trim` with `target_env = "gnu"`. The
upstream code only checks Linux, but the Rust musl libc declarations do not
provide this glibc allocator extension. Worker cleanup and the signal receiver
remain; only the unavailable allocator optimization is excluded. The native
glibc build keeps its original behavior.

## AWS-LC 0.40.0 and 0.46.0 entropy selection

The target integration build uses a separate, checksum-verified copy of the
locked AWS-LC crate. Its CMake source is redirected to that copy; Cargo's
registry cache and the host-native baseline remain unchanged.

Cosmopolitan does not identify itself as one fixed host OS at compile time. The
old AWS-LC random backend therefore selects its generic urandom path, which
nevertheless references Linux's `RNDGETENTCNT` unconditionally and fails to
compile. The patch selects AWS-LC's existing `getentropy` backend when
`__COSMOPOLITAN__` is defined. Cosmopolitan declares that API through its
standard library headers and dispatches it to the running OS.

The upstream backend chunks requests to 256 bytes and aborts if `getentropy`
fails. No entropy counter, random data or success result is fabricated.

Both crypto versions in the locked graph receive the same backend-selection
change. The verifier derives their archive paths from the active link, exercises
normal and injected-failure paths for each, and refuses export on failure. Rust
remains size-optimized. The default crypto backend now enables assembly and
`OPENSSL_SMALL` for both versions. The optional no-assembly diagnostic backend
retains its upstream-required optimization level zero.

The additional header patch adds a local absolute symbol for Cosmopolitan
assembly translation units. Optional platform-guarded files can be empty;
Cosmocc still requires a symbol table. This symbol contributes no executable
code and cannot satisfy a missing crypto function. Both selected libraries
receive 24 known-vector/authentication checks in addition to the entropy
probes. See [size and profile details](../docs/SIZE.md).

## Private buffer state and lossless strings

[The native buffer patch](official-quickjs/0008-private-array-buffer-detach-state.patch)
and [facade bridge](official-quickjs/v8x-0013-native-array-buffer-detach-state.patch)
store detach keys and non-detachable state in QuickJS's actual ArrayBuffer data.
The collector traces keys and releases them with their buffer. Public properties
cannot bypass pooled Buffer or WebAssembly memory transfer restrictions.
[Private Node marks](official-deno/0046-private-untransferable-object-marks.patch)
use weak object identity, including frozen objects, and reject marked transfer
lists after iterable conversion but before sending or detaching anything.

[The UTF-16 facade patch](official-quickjs/v8x-0014-preserve-native-utf16-code-units.patch)
uses native QuickJS code-unit copies for string construction, length, views and
concatenation. It preserves lone surrogates instead of replacing them during a
UTF-8 round trip, including Node StringDecoder's split UTF-16 output.
