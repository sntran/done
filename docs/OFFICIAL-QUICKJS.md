# Official QuickJS backend

The runtime uses **official Bellard QuickJS**, with a small tracked embedder
port. QuickJS-ng is retired. Selecting a Cargo feature named `quickjs` alone is
not accepted as evidence of the engine used.

## Source and integration

[upstream.json](../upstream.json) pins QuickJS 2026-06-04, SHA-256
`b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a`.
[Source preparation](../scripts/quickjs.py) verifies the release archive and
restores the pristine source tree before deriving each build's private copy.
[The runtime preparation](../scripts/official_runtime.py) also verifies the v8x
crate against the checksum in Deno's locked source archive. Cargo's registry is
never edited. Build provenance records the source pins, patches and adapter
hashes; a change during compilation invalidates the result.

[The facade patch](../patches/official-quickjs/v8x-0001-official-backend.patch)
requires the prepared official source. It never compiles the crate's vendored
QuickJS-ng or falls back to a prebuilt engine. It adapts the class/exotic-method
layout, bool/int and inline-function ABI, reference ownership, module lifecycle,
constructor callbacks and context initialization.

[The C adapter](../c_src/official_quickjs/adapter.c) provides the private-engine
operations needed by that facade.
[The engine patch](../patches/official-quickjs/0001-embedder-hooks.patch) adds
context, promise, weak-reference, memory and stack hooks. It also backports two
fixes from official Bellard development:

- [BigInt signed wrapping](https://github.com/bellard/quickjs/commit/c17f7fc1db6ee691bb73cb3aad82ea4c08ba66b8).
- [Destructured module exports](https://github.com/bellard/quickjs/commit/ef661c39dba9158b4464b19323fe3da72b360daa).

Two additional local correctness patches accept a class field named `async` and
classify exports of imported bindings as indirect exports. Both bugs reproduce
with the unmodified official release; the latter crashed circular imports used
by Node streams. Tests cover live bindings, aliases, default/namespace imports,
and diamond re-exports.

The [resource-symbol patch](../patches/official-quickjs/0002-resource-management-symbols.patch)
adds real well-known disposal atoms, shared across contexts. Deno captures the
symbols before loading Node builtins. The [file-loader lowering](../patches/official-deno/0008-node-language-compat.patch)
uses SWC for `using` and `await using` in ESM and CommonJS files and retains
source maps. Native JavaScript `eval` and `Function` still use QuickJS's parser;
resource declarations inside those strings are not lowered.

The [async iterator patch](../patches/official-quickjs/0006-async-iterator-close.patch)
backports [Bellard's awaited-close fix](https://github.com/bellard/quickjs/commit/1ec58aaa769a992213ec2b871b0228074169904b)
and handles exceptions from the loop body using
[AsyncIteratorClose](https://tc39.es/ecma262/multipage/abstract-operations.html#sec-asynciteratorclose).
It awaits cleanup on break, return and throw, preserves an original throw over
cleanup failures, validates returned objects and avoids closing on exhaustion
or failed `next()` calls. A body-only catch record keeps next-step failures out
of the close handler. Native bytecode version 7 invalidates older cached loop
code. The [shared regression fixture](../tests/node_async_iterator_close.cjs)
runs under pinned Node and the native engine adapter, with the runtime feature
matrix checking both dOne entry points.

The [native Array.fromAsync backport](../patches/official-quickjs/0007-array-from-async.patch)
uses Bellard's official implementation from commit
[`ec87e1a59fc3fdb153230363c6ca9323866a589b`](https://github.com/bellard/quickjs/commit/ec87e1a59fc3fdb153230363c6ca9323866a589b).
Its state machine awaits input and mapper results sequentially, closes iterators
on mapper failure, and traces suspended values through garbage collection.
Bytecode version 8 invalidates older atom/class tables. The promise bridge now
queries native handler state instead of assuming a fixed promise class number.
The current native engine and adapter pass all 186 selected Test262 variants
for this API, with no skips; this is separate from full-runtime qualification.

Native buffer slots hold detach keys and non-detachable backing-store flags.
Keys are traced and released by QuickJS's collector. The facade and JavaScript
transfer methods read the same state, so public property changes cannot make
pooled Buffers or WebAssembly memory transferable. Node's explicit transfer marks
use private weak identity and apply to frozen objects without adding symbols.

The string bridge copies native Latin-1 or UTF-16 code units directly for
construction, length, views and concatenation. This preserves lone surrogates,
including StringDecoder output split across UTF-16 chunks. Converting through
Rust's lossy UTF-8 strings previously changed both contents and lengths.

The [graph serializer](../patches/official-quickjs/v8x-0004-structured-collection-graphs.patch)
preserves Map/Set cycles, object-key identity, shared backing buffers and aliases
across containers. It snapshots native collection entries and reads enumerable
string properties once, preserving getter exceptions. Its private `QJS3` format
is not V8 serialization wire compatibility. The original Node environment host
object is registered privately per runtime for snapshots; arbitrary proxies
remain uncloneable.

Native `eval`/`Function` source text belongs to its compiled bytecode, so retained
functions keep their original diagnostics after later evaluations. Captured
source lines are associated with error objects in a private weak map rather
than JavaScript-visible properties. Ordinary loaded sources use a bounded
registry that evicts builtins before user modules. These mechanisms support
assertion source expressions; they do not synthesize missing asynchronous
ancestor frames.

Backing stores can be released by Rust I/O and crypto threads. The facade
queues releases that touch QuickJS or isolate allocator state until the owning
runtime thread drains them. A shared registry serializes last-reference drops
and runtime teardown; active owner-thread releases remain immediate. The
detachment lookup is scoped to that runtime and excludes null data pointers,
which do not identify unrelated empty buffers. A live external buffer can have
null storage; the facade checks the engine's exception state to distinguish it
from a detached buffer. The
[ownership checks](../scripts/test_buffer_ownership.py) compile the production
release code with recording FFI stubs, while the
[Node crypto fixture](../tests/node_buffer_threads.cjs) exercises real buffers
and concurrent PBKDF2 operations in the runtime. The
[worker fixture](../tests/node_worker_collections.cjs) also transfers an empty
buffer in both directions, preserving aliases inside its collection graph.

The complete NG engine is not transplanted. Operations without an
implementation, including inspector/heap graph and live editing hooks, report
unsupported behavior.

## Bootstrap and lifetime

The [Deno bootstrap patches](../patches/official-deno/) use Deno's supported
snapshot-free path and embed eager and lazy extension sources. Normal execution
boots each context from these bundled sources. It does not restore an NG
snapshot or require a filesystem copy of upstream Deno. The TypeScript compiler
and Node VM contexts use the same bootstrap strategy. The CLI reports the actual
Bellard version; the compatibility field `Deno.version.v8` remains part of the
V8 facade.

Official QuickJS cannot serialize arbitrary captured closures through its normal
bytecode writer. The separate engine probe demonstrates that boundary; snapshot
support is not claimed. Embedding source avoids requiring closure snapshots.

The facade releases owning module references, synthetic exports, function and
object templates, dispatch data, context embedder values, security tokens,
accessors and weak wrappers before freeing their contexts and runtime. Cleanup
is scoped to the owning context/runtime and preserves live nested isolates and
callback indices. Borrowed host pointers are not freed as JS values. QuickJS's
runtime leak assertions remain enabled. Native cppgc payloads are destroyed
through their existing Rust destructor while their owning context is alive.
Detached cppgc heaps and complete V8 heap lifecycle conformance remain
unverified.

## Validation

```sh
make test
make test-adapter-asan
make native verify-native verify-native-relocated
make capabilities-native
```

The adapter has 123 behavioral checks, including explicit module linking before
evaluation, nested source-line adjustments across LEB widths, promise jobs and
handler state, weak references, error stacks, BigInt, destructured exports,
contextual class fields, cyclic/re-export graphs, revoked proxies, native detach
keys, exact UTF-16 units and asynchronous collection. AddressSanitizer with leak
detection passes for the current adapter and official engine patches.
Separate Rust facade tests cover repeated bootstrap, compiled and synthetic
module teardown, template data, nested isolates, sibling contexts, repeated
cleanup and native payloads holding traced JS references. The tracked facade
patch contains seven actual-isolate lifetime cases, two context ownership cases,
and nine WASM cases, including rejected streams and repeated runtimes. WAMR
native store/module/instance handles still retain their existing thread
lifetime; their JS-owning payloads are released before runtime destruction. This
is not a complete WASM or native-heap lifetime conformance claim.

The broader v8x raw test suite is not fully passing. Remaining differences
include V8-specific error wording and structured stack metadata, reconstructed
async stacks, REPL lexical redeclaration, heap accounting assumptions and
collection inspection. Passing the focused checks does not establish full V8
conformance. `build/official-quickjs/raw-conformance.log` records the local run.

[Runtime verification](../scripts/verify_native.py) binds results to the
executable hash. Relocation checks mount empty directories over Deno, v8x and
QuickJS sources and disable the facade's bytecode cache. Export requires
successful build, crypto entropy checks and runtime smoke checks.
[Practical workload checks](../scripts/capabilities.py) use a fresh Deno cache
for HTTPS, npm/JSR imports, tools, tests, tasks and HTTP.

The older `make audit-engine` compares the unported crate's declarations with
the official header. Its 45 missing names and sampled incompatible signatures
explain why a facade was needed; its expected failure is not a test of the
adapted backend. Matching symbol names alone never established ABI
compatibility.

## Binary size and platform scope

The historical unoptimized NG runtime was **253,106,812 bytes** (241.38 MiB),
SHA-256 `d8143f0cb38bbbda37462c2ba38d58bf744d5b273a2838b7c7687cfa4b4fc381`.
Stripping saved only 55,420 bytes. Its sections were:

| Section  |       Bytes |    MiB |
| -------- | ----------: | -----: |
| `.text`  | 176,148,480 | 167.99 |
| `.rdata` |  42,254,336 |  40.30 |
| `.data`  |  34,648,064 |  33.04 |

The CLI snapshot was only 3,929,860 bytes. Most space came from unoptimized
native code and bundled tools, rather than the engine or snapshot alone. The
optimized build uses size-oriented Rust code generation, no debug data,
compressed bundled extension/tool sources and section garbage collection.
The runtime CLI excludes developer commands and uses `panic = "abort"`. AWS-LC
now uses optimized assembly with `OPENSSL_SMALL`; the explicit portable-crypto
diagnostic option keeps its required optimization level zero. The selected
artifact is 55.45 MiB, down 33.5% from 83.38 MiB. See [measurements](SIZE.md).

Optimized Rust can fold its thread-pointer load into direct FS-relative
memory instructions. A segment-prefix substitution is unsafe on Windows:
GS points to the native TEB, while Cosmopolitan stores its thread pointer in a
TEB TLS slot. The [Rust TLS decoder](../scripts/rust_tls.py) uses the pinned
LLVM tools and the [outliner](../scripts/rust_tls_outline.py) replaces each
supported direct access with an indirect operation using Cosmopolitan's
canonical thread-pointer form. The platform startup code can then morph that
form for Windows. The stubs preserve registers, incoming/outgoing flags,
atomic prefixes, relocations and the SysV red zone. Native archive members and
original Rust inputs remain unchanged. Unsupported encodings fail the build.
The small libsui resource helper uses optimization level zero to avoid its
four-byte direct accesses, which cannot hold a near jump safely.

Executed instruction fixtures cover carry/compare flags, atomic operations,
high-byte register aliases, indexed addresses and negative TLS relocations;
a separate audit also checked COMDAT duplicate linking. The brief appended
stubs make no calls and have no asynchronous unwind descriptions, so a stack
walker interrupted inside one can lack unwind information.

Both linked crypto versions are checked for guarded-buffer filling and
fail-closed behavior when OS entropy fails. This is not an RNG quality or
performance claim.

Bellard's multiarchitecture qjs executable is 3,320,398 bytes. It already
supports JS modules and std/os facilities. dOne additionally carries Deno APIs,
permissions, TypeScript tooling, Node compatibility, package resolution and CLI
tools; those features must be verified on the full artifact when comparing
sizes.

Linux x86_64 is the full runtime bring-up target. The approximately 0.96 MiB
unmodified-engine APE probe passes on both Linux and Windows, with identical
bytes, but contains no Deno APIs or CLI. The full Windows direct-TLS fault is
corrected. Thirteen basic full-runtime checks pass on native and WSL-share paths
with identical Linux/Windows bytes; the portable reactor/socket boundary
passes 144 checks. Wider Windows network, process, syscall and signal behavior
has its own acceptance boundary. macOS, BSD, ARM64 and V8 are not verified. See
[Windows findings](WINDOWS.md) for launch policy versus runtime initialization,
and [Rust ABI details](RUST-ABI.md) for portability boundaries.
