# What dOne can run today

> **Historical QuickJS-ng results:** On 2026-12-02 the project switched to
> official Bellard QuickJS only. The full Deno runtime described below
> is retired pending the facade/snapshot port; its build, export and run
> commands are gated. The current engine-only probe uses official QuickJS.
> See [current migration status](OFFICIAL-QUICKJS.md).

Verified on Linux x86_64 under WSL2 on 2026-12-02 with the actual
`dist/done.com` APE. The launcher selects its Linux interpreter; commands and
the `Deno` JavaScript namespace retain upstream names.

| Workload                                               | Observed result                                                                                |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| TypeScript and JavaScript scripts, relative ES modules | Pass                                                                                           |
| Promises, top-level await and timers                   | Pass                                                                                           |
| Read/write files, environment and subprocesses         | Pass, including permission denials                                                             |
| Loopback HTTP server and `fetch`                       | Pass; the example server returns the requested path                                            |
| HTTPS client                                           | `fetch("https://example.com")` returns 200 without disabling certificate checks                |
| Node builtins                                          | Buffer, crypto SHA-256 and path operations pass                                                |
| npm package resolution                                 | Fresh download/import of `picocolors@1.1.1` passes                                             |
| JSR package resolution                                 | Fresh download/import of `@std/assert@1.0.14`, including its internal dependency, passes       |
| WebAssembly                                            | Instantiation and execution of an exported function returning 42 pass                          |
| `Deno.test`                                            | Two tests pass, both with default type checking and with `--no-check`                          |
| `check`, `fmt`, `lint`                                 | Pass against the included TypeScript examples                                                  |
| `task`                                                 | Pass; a task's `deno` command resolves to this dOne artifact, verified using `Deno.execPath()` |
| Signals and filesystem watching                        | A delivered/removed SIGUSR1 listener and a watched file-create event pass                      |

These are bounded examples, not ecosystem-wide or complete Deno conformance. The
build uses QuickJS even though upstream's version output labels the engine
compatibility string as V8.

## Try it

From the checkout root:

```sh
python3 scripts/run.py run examples/hello.ts reader
python3 scripts/run.py run examples/node-crypto.ts
python3 scripts/run.py run --allow-net=127.0.0.1:8000 examples/server.ts
python3 scripts/run.py test examples/hello_test.ts
python3 scripts/run.py check --no-remote examples/hello.ts
python3 scripts/run.py fmt --check examples
python3 scripts/run.py lint examples
```

The server responds at `http://127.0.0.1:8000/hello`. See
[the example sources](../examples/README.md).

Registry examples require network access on first use:

```sh
python3 scripts/run.py eval 'import pc from "npm:picocolors@1.1.1"; console.log(pc.createColors(false).green("dOne"));'
python3 scripts/run.py eval 'import { assertEquals } from "jsr:@std/assert@1.0.14"; assertEquals(6 * 7, 42); console.log("jsr-ok");'
```

Upstream `eval` grants capabilities by design. Use `run` with explicit
permission flags when you need Deno's permission boundary.

## Still outside the verified scope

Windows launches from a native Windows folder but stops during Tokio runtime
construction. macOS, BSD and ARM64 are not verified. V8 is deferred. Native npm
addons, FFI, WebGPU, the interactive REPL, workers, WebSocket, `deno compile`,
self-upgrade, long-running stability and a complete dependency license bundle
remain release or acceptance work.

The 17-case runtime suite and source-hidden copy both pass. Twelve additional
capability checks are recorded with commands and outputs in
`build/capabilities.json`; registry checks used a separate cache. Build identity
and broader limits are in [validation](VALIDATION.md).
