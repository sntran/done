# Upstream patches

`scripts/build.py` and `scripts/ape.py` apply `quickjs/*.patch` in filename
order to a fresh extraction of the SHA-256-verified Deno archive. A patch
that does not apply stops the build. The original archive remains unchanged.

## Retain QuickJS import edges

The pinned Deno drops module import requests after instantiation and from
its snapshot sidecar. That optimization relies on V8 never resolving an
already-linked dependency again.

The pinned v8x QuickJS backend's `build_resolution_map` walks the dependencies
of each new graph, including already-linked modules. Loading Node crypto
after other builtins therefore revisits `node:stream` and requests
`ext:core/mod.js`, whose Deno import edge has been dropped. The unmodified
debug build panics in `module_resolve_callback` with:

```text
no registered import edge for "ext:core/mod.js" in "node:stream"
```

The patch retains both runtime and snapshot import requests for the
`quickjs` feature. V8 keeps its original optimization. This uses more memory
for QuickJS's module graph; it preserves resolution rather than suppressing
the assertion or substituting a different resolver.

The regression is the Node builtins case of `scripts/smoke.py`: Buffer,
Node SHA-256 and path joining must work together. It failed on the unpatched
native Deno 2.9.8 build. With the patch, all seventeen smoke checks pass,
including from a copied executable with its original source directory
hidden in a private mount namespace.

## AWS-LC 0.40.0 entropy selection

The target integration build uses a separate, checksum-verified copy of
the locked AWS-LC crate. Its CMake source is redirected to that copy;
Cargo's registry cache and the host-native baseline remain unchanged.

Cosmopolitan does not identify itself as one fixed host OS at compile time.
The old AWS-LC random backend therefore selects its generic urandom path,
which nevertheless references Linux's `RNDGETENTCNT` unconditionally and
fails to compile. The patch selects AWS-LC's existing `getentropy` backend
when `__COSMOPOLITAN__` is defined. Cosmopolitan declares that API through
its standard library headers and dispatches it to the running OS.

The upstream backend chunks requests to 256 bytes and aborts if `getentropy`
fails. No entropy counter, random data or success result is fabricated.
