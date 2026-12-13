# Node 26 parity plan

[Executor cards and SDD review gates](node-26-execution.md)

**Decision:** retain Node 26.5.1 as the regression reference and add Node
26.15.0 as the first release target. It was the newest 26.x entry in the
[official release index](https://nodejs.org/dist/index.json) when this plan was
written. Pin the source, platform binaries, bundled npm versions and checksums
for each lane. Don't silently change either reference: when a newer 26.x ships,
measure its delta and name the exact qualified versions in the release notes.

**First delivery target:** a Node application can replace its Node executable
with dOne's Node entry point on Linux or Windows x86_64. That includes children,
shebangs and package scripts. Official Bellard QuickJS remains the engine. This
target is narrower than full parity: keep engine-specific tooling, addon ABI
and other platforms on the ledger even if ordinary applications run first.

## Starting point

The saved Linux candidate ending in SHA-256 `40b3da50…e99` has 96 passing
public semantic runs and 16 offline npm checks (counts include the reference).
In the fixed 360-file comparison, 356 files pass on reference Node. Of those,
335 pass on dOne, 16 fail and five skip. Of the four reference skips, three
also skip on dOne and one passes. Thus the first gap is **21 reference-passing
files**, not 16. The 335 comparable passes are not a percentage of Node APIs.

The existing harness discovers 5,482 runnable files in Deno's vendored suite.
That inventory excludes directories and applies Deno runner conventions; it
isn't the complete official Node release suite. The broad numbers are Linux
results. Windows smoke results and local Application Control decisions are
separate. See [measured results](../NODE-COMPAT.md) and the
[current pins](../../tests/node_compat.json).

## Milestones and acceptance gates

| Milestone | Work | Exit evidence |
| --- | --- | --- |
| 1. Establish the denominator | Run the existing 360 unchanged under the existing harness. In parallel, inventory the official tagged Node tests for each reference. Map vendored files by path and content hash; identify modified, omitted and new files. Run original files using official Node and dOne's **Node** entry point, with the same flags, fixtures and OS. Keep the existing Deno-mode comparison for continuity. | A versioned ledger by release, OS, architecture, API area, file and subtest. Every case has a result or an explicit reason it has not run. Record prerequisite, reference-only skip, candidate-only skip, partial skip, failure, timeout and crash separately. |
| 2. Close known Linux gaps | Tackle real async error ancestry first (assertions, fs promises and callback stacks); then fs read/Dirent behavior, util inspection, hash-stream errors, module resolution and worker behavior. Classify internal-binding expectations separately from application-visible failures. Run each of the five candidate-only skips with its prerequisites identified. | All 356 reference-passing cases in the frozen run pass unchanged on dOne under comparable conditions. Preserve raw results for the four others; don't erase a gap by removing a flag, changing an expected error or raising a timeout. |
| 3. Broaden API, CLI and language coverage | Shard the tagged suite by subsystem and run all applicable cases. Prioritize failures shared by many packages: CJS/ESM exports and imports, event loop and async hooks, streams, filesystem, child processes, workers, HTTP/TLS and crypto. Inventory builtins, globals, flags, environment and exit behavior against each exact reference. Cover newer Node facilities and engine features where present in that release (e.g. test runner, SQLite, TypeScript execution, Intl and resource management). | Publish per-subsystem results and an explicit uncovered-surface list. Cover both positive and error paths. No stubs, test-specific stack frames or host Node fallback may count as a pass. Use upstream Bellard backports and focused Test262 selections for engine changes, followed by actual runtime checks. |
| 4. Prove applications and OS behavior | Keep Express and offline npm gates; add locked, unmodified workloads for a CLI with subprocesses, an ESM workspace, a streaming server/client and a native dependency. Run the Node reference **on Windows** as well as Linux. Exercise signals/termination, pipes, long paths, permissions, file watching, networking and workers. | Same dOne bytes pass applicable reference tests and end-to-end workloads on both OSes. Verify responses, output, lifecycle behavior and child executable hashes. Report Windows policy refusals separately from runtime crashes. Add each further OS/architecture as its own lane; don't extrapolate. |
| 5. Resolve engine and ABI boundaries | Start feasibility probes alongside milestone 1. Separate stable Node-API addons from V8/C++ addons; try an actual compiled addon, prebuilt loading, callbacks, buffers, threads and teardown. Separately probe debugger protocol, breakpoints, CPU/heap profiling, coverage, VM contexts and V8-specific flags. Compare portable loading and size costs against the current 64 MiB budget. | For each surface: working implementation and tests, or a documented architectural blocker with a backend decision. If QuickJS cannot provide a required observable behavior, explicitly choose compatibility scope or consider the deferred V8 backend. An exclusion does not satisfy full parity. |
| 6. Qualify a release | Run the fast regression set per change and the sharded full matrix on release candidates. Repeat flaky cases on both references without overwriting original results. Include platform-specific, stress and external-service cases in appropriate environments. | A clean build produces a checksum-bound package, manifest, source-hidden smoke results, full differential reports, application results, size and platform matrix. No unexplained failures, candidate-only skips, crashes, timeouts or unmeasured required surfaces for the claimed version/platform. |

**Claim policy:** use “application compatible for these workloads” as soon as
the evidence supports it. Use “parity with Node 26.x.y on platform P” only when
the declared surface, reference suite, platform matrix and real workloads agree.
If inspector, V8 addon ABI or a platform remains unsupported, name it. Passing
a finite suite is evidence, not proof that every possible program behaves identically.

## First implementation slice

1. Add a second reference pin and a discovery-only inventory of the official
   release; leave the 26.5.1 pin and historical 360 unchanged.
2. Add paired execution in Node mode with per-file and per-subtest results.
   Run the reference twice to identify environmental instability, then reproduce
   the 21 gaps against the saved image. Start the Windows reference lane here
   so platform support isn't left until the end.
3. For the first fix, reproduce the missing async caller with a minimal nested
   await and a negative case where the caller should be absent. Fix actual
   ancestry capture, check stack limits and retained references, then rerun the
   unchanged assertion and filesystem cases. If they have different causes,
   record them separately.
4. Commit verified slices directly to main. Measure progress as reference-passing
   cases restored **and** new surfaces measured; publish regressions alongside
   gains. Estimate the remaining work after the full inventory and ABI probes,
   not from the 360-file pass rate.
