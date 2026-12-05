# What dOne can run today

Verified on Linux x86_64 under WSL2 on 2026-12-04 using the actual official
QuickJS `dist/done.com` APE, SHA-256
`f3ff97baa21cac854fb389ab3986bb86648f0cf2256e671da39925db3383fb8b`. All three
upstream source trees were hidden, the bytecode cache was disabled, and registry
checks used a fresh Deno cache. The launcher selects the Linux APE interpreter;
commands and the `Deno` namespace retain upstream names.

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
| `check`, `fmt`, `lint`                                 | Pass against the examples; a deliberately invalid assignment produces TS2322                   |
| `task`                                                 | Pass; a task's `deno` command resolves to this dOne artifact, verified using `Deno.execPath()` |
| Signals and filesystem watching                        | A delivered/removed SIGUSR1 listener and a watched file-create event pass                      |

These are bounded examples, not ecosystem-wide or complete Deno conformance. The
build uses Bellard QuickJS and reports it in `--version`; the facade retains the
`Deno.version.v8` compatibility field.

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

The original Windows direct-TLS crash is corrected. The latest full artifact
is blocked by Application Control on the local Windows host; the independent
Windows CI result must qualify its own exact artifact. Reactor/socket boundary
checks pass, but wider Windows runtime support remains incomplete. macOS, BSD
and ARM64 are not verified. V8 is deferred. Native npm addons, FFI, WebGPU, the
interactive REPL, workers, WebSocket, `deno compile`, self-upgrade, long-running
stability and a complete dependency license bundle remain release or acceptance
work.

The 17-case runtime suite and source-hidden copy both pass. Fifteen practical
checks, including a real rejected TypeScript assignment, are recorded with
commands and outputs in `build/source-hidden-capabilities.json`. Build identity
and broader limits are in [validation](VALIDATION.md).
