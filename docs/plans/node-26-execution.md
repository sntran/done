# Node 26 parity: SDD implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development. Implement one checked-off task at a time, with a fresh executor and two independent reviews. Checked boxes have passed their scoped implementation and reviews.

**Goal:** Produce defensible parity results for Node 26.5.1 and 26.15.0, then close the differences, starting on Linux and Windows x86_64.

**Architecture:** Keep the [historical comparator](../../scripts/node_compat.py) and its [frozen selection](../../tests/node_compat.json) intact. Add a sibling official-release lane. Both feed evidence into the [parity roadmap](node-26-parity.md); they have different denominators.

**Tech stack:** Python stdlib, official Node release archives, PowerShell, GitHub Actions, official Bellard QuickJS, tracked Deno/facade patches, Cosmopolitan APE.

---

## Dispatch contract

Controller, executor and reviewers: **GPT-6.2-Sol or lower**. Use a lower model for pins, inventories and report fixtures; use Sol for platform execution, engine ownership and final integration. If a smaller model stalls, supply the missing evidence or split its card; never escalate above the ceiling. Work on main, one writer at a time. Read [AGENTS.md](../../AGENTS.md). No worktrees, edits to extracted sources, registry changes or QuickJS-ng fallback.

For each card the controller sends the following prompt **with the complete card text**, its dependencies' commit IDs, and the relevant input/output contracts. Future commands below describe interfaces to build, not tools already shipped.

> Implement only this card. Record your starting HEAD and existing edits. Write the specified failing test or reproduce the listed reference/candidate difference first. Show the red result, implement the minimum change, rerun it, then run the listed regression gate. Stage only your paths, run git diff --cached --check and commit. Return DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT or BLOCKED, followed by commit, commands, results, evidence paths, executable hashes where applicable, and remaining uncertainty.

1. **Spec auditor** (read-only): compare base-to-head diff with the card. Independently check the evidence, negative case and anything the implementation silently omitted. Return PASS or file-specific changes required.
2. **Quality auditor** (fresh, read-only, only after spec PASS): check source and artifact identity, platform behavior, cleanup, failure paths and unintended coupling. Repeat the focused check. Return PASS or actionable findings.
3. The executor fixes findings in follow-up commits; reviewers re-review changed behavior. Controller records card, base/head, both verdicts and evidence under `build/node-parity/handoff/`. Mark complete only after both pass. Push reviewed increments on main. Never turn a blocked result into a skip or pass. The final auditor reconciles all cards against the roadmap before a release claim.

## Batch A — make the first measurement reproducible

**Artifact contract:** version -> platform -> candidate SHA-256 -> run ID under `build/node-parity/`. Include reference archive and executable digests, candidate and loader digests, runner revision, flags, environment overrides, source hashes, budget, raw status, exit/signal, captured logs and skip reason. Keep two independent reference observations and one candidate observation. Only count a comparable pass when all three pass unchanged with no partial skips. A launch failure is not a test failure. Do not compare TAP timings, PIDs or absolute paths as program semantics.

- [x] **A1 · Freeze release inputs** (lower model; no dependencies). Create `tests/node_releases.json`, `scripts/node_release.py`, `tests/test_node_release.py`. Each of the two release records names the source tarball, Linux x64 tarball and Windows x64 ZIP. Derive exact URLs under `https://nodejs.org/dist/v<VERSION>/`; pin SHA-256 and archive root. Reuse `bootstrap.download`; never resolve “latest” at runtime. Read npm's version from each verified binary distribution. Test a modified cached archive: it must fail before extraction. Cross-check the old Linux digest with the frozen comparator. Sources: [26.5.1 checksums](https://nodejs.org/dist/v26.5.1/SHASUMS256.txt) and [26.15.0 checksums](https://nodejs.org/dist/v26.15.0/SHASUMS256.txt).

  | Version | Source .tar.xz | Linux x64 .tar.xz | Windows x64 .zip |
  | --- | --- | --- | --- |
  | 26.5.1 | df7770a9a99346f8b73ba6d31ad89bd6f868b51c7387c3627dcb44ca065f4948 | cc7b3484ade63bd203a9d304f21ec37a3b622b988d7bdecf1dc4d68fc44a91b7 | c432c996b95cbf7568f13a0fbb37526de84a27e3a5c520c3be15f05a9a168212 |
  | 26.15.0 | b41e7fba2d7ecb25d3a6155bb6a4308023ac1df783e05ae078d3e24340235f4b | 8cca2e7a67e8e7d21ba7929638b18c5ad1c77a3229c1105b687dd1522b7c3fc6 | 879421a4c4fc4c77a55c8e12ac1e1dadb3c4d4a52292d89d86a853468ba97f53 |

- [x] **A2 · Inventory without executing** (lower; A1). Create `scripts/node_inventory.py` and `tests/test_node_inventory.py`. Inventory the release's test suites, suite configs, native and WPT drivers, fixtures and test entries; classify non-JS suites explicitly. Use the union of relative paths and byte digests to map vendored vs official: identical, changed, official-only, vendored-only. Do not use the vendored runnable filter as the official denominator. Unit fixture: four paths, one of each relation; a support fixture must not become an executable case. Command: `python3 scripts/node_inventory.py --release 26.15.0 --output build/node-parity/26.15.0/inventory.json`. Repeat for 26.5.1. Gate: two inventories, deterministic order, class totals reconcile, no test executed.
- [x] **A3 · Linux paired runner** (Sol; A2). Create `scripts/node_differential.py` and `tests/test_node_differential.py`. Start with individual JS entry files from the inventory. Reuse the existing saved-candidate identity and child dispatch helpers. Invoke the pinned Node executable twice and the explicit Linux loader + saved image + `node` once; use three independent fixture trees, caches and working directories. Preserve upstream flags and env directives; record unsupported ones instead of dropping them. Test with a fixture that spawns bare node and one that spawns process.execPath; verify each child's executable digest. Negative: altered candidate bytes must prevent all execution. Acceptance command: `python3 scripts/node_differential.py --release 26.15.0 --candidate-record build/node-expansion/phase17 --case parallel/test-path-join.js`. Expect three measured observations of the same test body. On a fresh checkout, create a saved record from a successful build first; never substitute a host Node for missing dOne.
- [x] **A4 · Result classification** (lower; A3). Create `scripts/node_results.py` and `tests/test_node_results.py`; integrate into A3. Keep pass, fail, skip, partial skip, timeout, crash, blocked launch and not-run distinct. Preserve nested TAP IDs/status when available; a silent exit-zero assertion file has a file result and no invented subtests. A test whose reference observations disagree is unstable, not comparable. Test nested skip with successful process exit, nonzero exit after passing subtests, different reference outcomes, killed child and missing prerequisite. Gate: per-file totals sum to selected count; subtests cannot inflate file totals.
- [x] **A5 · Windows paired runner** (Sol; A3–4). Add the Windows backend to `scripts/node_differential.py` and a paired job to `.github/workflows/runtime.yml`; keep the existing Windows smoke gate. Use the pinned Windows node.exe, a native Windows working directory and the exact Linux-built APE. Exercise paths with spaces, PATH dispatch, process.execPath, timeouts and process-tree cleanup. Do not assume a .cmd wrapper works for direct CreateProcess launches: prove child hashes or report unsupported dispatch. Run A3's path case and child fixtures on a Windows runner. Record policy-blocked process starts separately. Gate: same candidate digest on both OSes and real Windows reference evidence, not translated Linux results.
- [ ] **A6 · Freeze the gap queue** (lower; A4, then append Windows after A5). Add `scripts/node_gap_report.py` and `tests/test_node_gap_report.py`. Derive work items from raw observations, keyed by release/platform/file; include both commands, logs, owner area and first divergent behavior. Against the existing phase17 extended report the historical reconciliation must be 335 paired passes, 16 ref-pass/dOne-fail, 5 ref-pass/dOne-skip, 3 both-skip and 1 ref-skip/dOne-pass. Re-run those 21 paths in the official lane on both versions; a removed or modified upstream path gets a mapping, never a fabricated comparison. Do not assume 21 failures carry forward.

**A1–A3 checkpoint:** All six archives verified. The official inventories contain
5,610 and 6,279 ordinary JavaScript source entries, respectively, not test passes.
The first Linux comparison of the unchanged 26.15.0 `parallel/test-path-join.js`
at runner commit `fa824cc` recorded exits 0 and 0 for Node, and 1 for dOne on the
upstream unexpected-globals check. The eligibility follow-up `a04af23` leaves
this case eligible and records detected literal detached-child options as
not-run. Add general process-tree containment before broad unattended sharding.
The isolated child hash checks passed, but an earlier dOne `process.execPath`
child timed out at the same budget. Retain both results as a reliability gap.
A3 collects process observations; A4 owns TAP classification and parity results.

**A4 checkpoint:** Independent spec and quality reviews passed through
`a66c03e`. Replay of the first path comparison verifies log hashes and retains
Node pass/pass, dOne fail, and no comparable pass. Comparison-only normalization
of ephemeral TAP paths, PIDs, and timings leaves raw output and IDs intact.

**A5 checkpoint:** Both native Windows releases passed the unchanged path test
twice. The same APE as the Linux run (`40b3da50…`) failed the extra-global
assertion; the test body and Job cleanup were verified. Reference children
matched their pinned executable hashes. File-based `process.execPath`
children matched the dOne hash on both Windows comparisons; bare `node`
remains unsupported there. Inline quoted eval is a separate argument-handling
failure. Independent reviews passed for the runner and evidence, not for
Windows runtime parity.

**A6 checkpoint:** The frozen Linux selection has 335 paired passes, 16
reference-pass/dOne-fail, 5 reference-pass/dOne-skip, 3 both-skip, and 1
reference-skip/dOne-pass. Full-source Linux replay of the 21 queued files on
each release used the frozen APE `40b3da50…`, not the newer fixes. All pinned
reference executions passed. On 26.5.1, dOne had 13 failures and one timeout;
on 26.15.0 it had 14 failures. On each release seven further files remained
not-run because their candidate flags were unsupported. No queued file
qualified as a paired pass. Unexpected globals masked other behavior in
several cases; stack ancestry, fs error stacks, module error semantics and
worker behavior also diverged.

Native Windows replay of the same frozen APE now covers all 21 paths per
release. Per version, 13 files had passing references and a failing candidate;
both references and dOne failed the remaining launched file, fs-promises
(the references could not create a symlink: EPERM). Seven were not run on
dOne per version. All 28 outstanding release/platform observations require
`--expose-internals`. Neither reduced fixtures nor unsupported launches count
as passes. The frozen queue is not a measurement of later runtime fixes.

For A1–A6, run `python3 -m unittest discover -s tests -p 'test_node_*.py'` after each card. For integration cards also run the named CLI/OS checks: a passing classifier unit test cannot qualify a runtime.

## Batch B — repair observable behavior, one cause per dispatch

- [x] **B1 · Async ancestry reproducer** (Sol; A3–4). Create `tests/node_async_ancestry.cjs`. Compare nested awaits, two concurrent callers, a synchronous throw, an unrelated promise and a bounded stackTraceLimit. Start from the unchanged test-assert-async.js and test-fs-access.js bodies. Record which real caller is missing or leaks; do not pin V8's whole stack string. Deliver the minimal red comparison and ownership diagram before choosing a patch. Keep a known-red diagnostic out of the passing CI gate until B2.
- [x] **B2 · Repair the confirmed cause** (Sol; B1). Follow the await path from promise reaction through the C adapter and stack preparation. Choose a tracked Bellard/facade patch or a Node polyfill patch according to B1's evidence. Record where ancestry is captured, bounded, traced and released. Add the now-green fixture to `scripts/node_features.py`. Build with `python3 scripts/ape.py --optimize --jobs 2`; run `make test-adapter-asan test-buffer-ownership`, the fixture in both entry points, and both unchanged files via A3. Negative: no cross-chain frames. Do not synthesize function names or change the baseline allowlist to obtain green.
- [ ] **B3 · Drain the 21-file queue** (A6; independent of B2 except shared cause/files). Controller creates a fresh card **per root cause**, not one assignment to fix all 21. Batch by fs reads/Dirent, util/callbacks, hash stream, module resolution, workers and skip prerequisites. Each card must name the observed difference, reproducing command, tracked patch/fixture paths, one negative control and unchanged upstream retest. If a test examines private implementation details, retain an internal-compatibility row and separately test the public effect. Exit: the historical 356 reference-passing files pass on the frozen lane; unresolved rows stay open.

**B2 checkpoint:** The optimized Linux APE `36f7d74c…` passes the bounded
await fixture through both entry points, with sanitizer and buffer checks
green. The unchanged assert test reaches the extra-global assertion instead
of failing the missing `rejects` frame. The unchanged fs test remains not-run
for unsupported `--expose-internals`; the public fs stack gap has a separate
callback-promisifier cause. Windows policy blocked these newer bytes at
launch; the earlier A5 result does not qualify them.

The broader Linux feature gate remains open. Matching staged runs reproduced a
Rust op-driver teardown panic after worker-collections stalled. The older
baseline also has worker watchdog failures and timeouts, but those runs did not
show the same panic. Keep the independent focused passes and the failed broader
gate distinct.

**B2/B3 Linux replay (December 16):** On
`d9a784c1150755133764463deec6e55e05c59a68a7954c291f689021c4aef6b9`,
the official runner classified unchanged `parallel/test-assert-async.js`
as a comparable pass on both releases (two references and one candidate per
release). Both CLI entry points passed the bounded ancestry case. The
[adapter](../../c_src/official_quickjs/adapter.c) qualifies a callable owner
only when an own data property points at that function. It retains strings,
not a strict receiver, and releases them with the bounded await-frame array.
The 117 observations in that image's Linux feature run passed. This is not
a rerun of the frozen selection.

Direct checks on the same image reached the real UV binding via
`--expose-internals`. The [official runner](../../scripts/node_differential.py)
now probes both disabled and enabled CommonJS behavior for each image before
admitting that flag. This does not establish ESM internal imports, all private
bindings, or `NODE_OPTIONS` parity. The unchanged fs-access case still required
an async object-method frame; fs-promises passed the callable-owner check
and then rejected the behavior of `FileHandle.read(0, …)`.

**B2 complete on Linux (December 17):** Optimized APE
`65a01f94e80ccf620bd01b5de69f972331d264cc36e7bcf71d4902dd79829bf1` passed
the [ancestry fixture](../../tests/node_async_ancestry.cjs) through both
entry points, including concurrent, unrelated and bounded stacks. On these
same bytes, the official runner classified both unchanged
`parallel/test-assert-async.js` and `parallel/test-fs-access.js` as comparable
passes on 26.5.1 and 26.15.0 (two reference runs per comparison).
The [engine patch](../../patches/official-quickjs/0009-restore-async-await-stack-ancestry.patch)
follows unique promise reactions from the active async frame at capture time,
stopping at ambiguity, cycles, realm or backtrace boundaries, or 64 frames.
The promise graph retains suspended frames; temporary duplicated JS values
are released after capture. The adapter ASan and buffer ownership checks
passed (128 and 8 checks). This closes the ancestry card, not the wider
feature suite: a separate run passed 128/130 observations with a structured
clone timeout and a worker-collections teardown panic.

**B3 worker checkpoint:** The Node `BroadcastChannel` argument and closed-state
fix passed both independent reviews. On Linux APE `e8f3dae6…`, both pinned
Nodes and both dOne entry points passed the focused test, including unchanged
Web behavior and serialization exception identity. Reduced replays of the
unmodified upstream test hit the next, separate MessageChannel serialization
error mismatch. This does not close the worker group or the file queue.

**B3 diagnostic replay (December 17):** On Linux x64 APE
`7bf16dc221277bd761bc7121ebe554ec8b651e0c07673fbc9ffcbe5b9e9f565c`,
the 21 unchanged, inventory-hash-checked files were run once per runtime
per release in the extracted trees. These are direct diagnostics, **not**
A3 isolated comparisons, and do not replace the frozen records.

| Release | Reference exit zero | dOne zero, no skip marker | dOne zero with skips | dOne nonzero |
| --- | ---: | ---: | ---: | ---: |
| 26.5.1 | 21 | 6 | 5 | 10 |
| 26.15.0 | 21 | 6 | 4 | 11 |

The six clean exits on each release were assert-async, fs-access,
fs-promises, module-loading-error, require-package-map and
worker-broadcastchannel. The last two filesystem repairs cover timestamp
changes on a renamed open descriptor and invalid FileHandle receivers.
Malformed-addon errors do not establish working native addons. Remaining
skips include crypto algorithms and IPv6. Failures include private fs,
worker and js_stream bindings, util formatting and tick stack names,
a hash stream error, worker data URLs and worker cwd source inspection.
The newer cipher test also expects an exception for SM4-XTS.

**B3 hash streams and worker environment data (December 17):** The
[hash regression](../../tests/node_hash_handle.cjs) checks the shared handle,
failed update callback, digest encoding and independent mutable results.
The [worker regression](../../tests/node_worker_environment_data.cjs) checks
merge and deletion behavior across nested workers, and internal visibility
with and without delegating CommonJS hooks. Only the environment-data part
of the private CommonJS worker module is implemented.

On Linux APE `c4b7d591f0a0cf0b0752c6d107dd8c81caab2642af351cbda7ec404600918c7b`,
A3/A4 classified unchanged `test-crypto-hash-stream-error.js` and
`test-worker-environmentdata.js` as comparable passes against both releases
(two references per case). After correcting delegated `require.resolve()`
on `e4c524c477722862fc26ee32640ee8aaf58fe5d4f9d09e60abc0d32ac4403346`,
the 21-file direct diagnostic above gained exactly those two clean exits on
each release. For 26.5.1 the split is **8 clean / 5 with skips / 8 failed**;
for 26.15.0 it is **8 / 4 / 9**. Neither measurement covers the full suite.

The same `e4c524c4…` image passed all 151 Linux feature observations
(including reference controls), and the offline workspace against both
releases on Linux and native Windows. Workspace child times were 1,081
and 1,087 ms on Linux and 1,279 and 1,187 ms on Windows. The separate
Windows dispatch checks verified all six child hashes. These are local
checks, not a new release or a blanket Windows policy guarantee.

Worker reliability remains open. Under concurrent build load an earlier
`81349c4e…` image panicked in four of twenty worker-collections repetitions.
The symbolized stack reaches the op driver's shutdown and pending-future
queue destruction. A success marker printed before teardown does not
override a nonzero process result.

**B3 IPv6, worker URLs and cipher options (December 18):** On Linux APE
`0ff9b468ae4dcf6abc6f7938c88c0a93efb37ca459b7d91fbb4485551acd53ed`
(58,272,380 bytes), the direct 21-file diagnostic now has **10 clean exits,
4 with skips and 7 failures** on each release. All 42 reference executions
exited cleanly. These are not isolated A3 results. The IPv6 test now uses
the real loopback instead of skipping, and the data-URL worker case now
rejects unsupported media before executing the supplied source. Cipher
option validation is measured against 26.15.0, not the older pin which
ignored those options. The cipher test still skips unsupported algorithms;
this is not SM4-XTS or CTS implementation support.

All 160 Linux feature observations passed including reference controls.
The [runner](../../scripts/node_features.py) records IPv6 as not run when
the host cannot bind IPv6 loopback. A separate permission-denial check
confirmed that interface enumeration still requires system access. Native
Windows dispatch verified all six executable hashes on these same bytes;
the Linux IPv6 fallback is not a Windows network qualification.

Remaining direct failures on both pins: fs-promises-readfile,
fs-readdir-types, util-callbackify, util-format, util-inspect,
worker-message-not-serializable and worker-process-cwd.

**B3 filesystem follow-up (December 18, runtime commit `496a231`):**
Linux x64 APE `194cdfcaa5554a4fef77e06b79b816c3a5061274c6aa142d95f2449b5ef695a5`
passed all 167 feature observations, including reference controls. The
same direct 21-file diagnostic now reports **12 clean exits, 4 with skips,
5 failures** on each pin. All 42 reference exits were clean. The two new
clean exits are fs-promises-readfile and fs-readdir-types. Both pinned
releases' additional fs-readfile-buffer-option and
fs-promises-readfile-buffer-option tests passed unchanged. These are direct
runs, not isolated A3 results or a full-suite denominator.

The [stat fixture](../../tests/node_readfile_stat.cjs) exercises real
descriptor metadata and unknown-size reads, including exact fit and
overflow. The [buffer fixture](../../tests/node_readfile_buffer.cjs) covers
view boundaries, factory errors and abort precedence. The
[Dirent fixture](../../tests/node_dirent_binding.cjs) forces unknown
types through real lstat calls. This covers part of the private filesystem
binding, not its entire ABI. Remaining failures: util-callbackify,
util-format, util-inspect, worker-message-not-serializable and
worker-process-cwd. Windows Application Control blocked this image on two
local dispatch attempts (4551); previous Windows passes do not transfer.

**B3 callbackify (December 18, runtime commit `579b090`):**
On Linux APE `afc2da927600f2051a5196f36dde64d7c37492402a48e99fe7b86d89f084baf3`,
the 21-file direct diagnostic reached **13 clean exits, 4 with skips,
4 failures** per pin. All 42 reference executions exited cleanly. Both
unchanged util-callbackify cases and four additional next-tick tests per
release passed. The [receiver fixture](../../tests/node_tick_receiver.cjs)
checks strict CallSite metadata and type-prefix formatting. The
[child fixture](../../tests/node_uncaught_tick.cjs) checks uncaught
error presentation and inherited project configuration. This does not
claim identical stderr: the runtime identifies itself as dOne, and retains
real source columns and internal frame locations.

The first Linux feature run passed 172/173 observations; worker-collections
panicked in pending-future teardown. A separate run on unchanged bytes
passed 173/173. The intermittent shutdown issue remains open. Adapter
ASan (129 checks) and eight buffer ownership tests passed. Both native
Windows candidate launches were blocked by Application Control. The four
remaining direct failures are util-format, util-inspect,
worker-message-not-serializable and worker-process-cwd.

**B3 workers and inspection (December 20, runtime commit `74d8cdf`):**
The optimized Linux APE
`4aa02cd66db06d423d73688986fe4d4005039169bcb23df12ab5587609fadca9`
passed all 185 feature observations including reference controls. A3/A4
classified unchanged util-format, worker-process-cwd and
worker-message-not-serializable as comparable passes on both pins
(two reference executions and one candidate per case). On these bytes the
direct 21-file diagnostic now has **16 clean exits, 4 with skips and 1
failure** per release. All 42 direct reference runs exited cleanly.
The four partials are crypto-authenticated, crypto-cipheriv-decipheriv,
crypto-hash and crypto-rsa-dsa. The unchanged util-inspect test stops
at the missing private `js_stream` binding. A separate exploratory run
without the external-stream check found another mismatch when a typed
array shadows its length. This is not an isolated pass or full parity.

The [worker controls](../../tests/node_worker_control.cjs) distinguish
private error notifications from identical-looking public messages.
The [cwd regression](../../tests/node_worker_cwd.cjs) covers nested
workers, failed changes, renamed directories and the real filesystem.
[Formatting](../../tests/node_format_owner.cjs) covers detached prototype
labels, view metadata and detached buffers; [iterator previews](../../tests/node_iterator_preview.cjs)
cover strong Map/Set collections and cursors, not weak collections.
Adapter ASan passed 144 checks; eight buffer ownership tests passed.
Native Windows dispatch verified all six child hashes on the same image.
That checks process dispatch, not the whole worker suite on Windows.

## Batch C — expand scope without losing the denominator

| Card / dependency | Executor unit and files | Acceptance before closure |
| --- | --- | --- |
| C1 · Shards (A2–4) | Lower model: add deterministic shard selection/merge to the official runner and its tests. | For both releases, union equals inventory, intersection empty; merging a missing or duplicate shard fails. Unsupported drivers have explicit not-run rows. |
| C2 · Builtins/CLI/language (C1) | Sol: compare exports, globals, CLI parsing, subprocess exit and semantics by area. Dispatch one behavior per card using B3's format. Prioritize module loading, streams, timers, networking, crypto, then uncovered APIs including Intl, SQLite and TypeScript. | Version-specific matrix links each surface to real assertions. An export with the right name alone is not a pass. Use upstream language tests plus a full-runtime case for Bellard changes. |
| C3 · Applications/platform (A5) | Sol: expand the locked workloads alongside scripts/node_apps.py and scripts/node_npm.py: ESM workspace, CLI children and streamed HTTP client/server. | Each reference and dOne completes identical operations on each OS; verify bytes, child identity, termination and cleanup. No host npm cache may supply missing fixtures. |
| C4 · ABI feasibility (start after A1) | Sol: separate cards for stable Node-API and V8/C++ addons. Begin with a tiny compiled addon exporting a numeric result; then callbacks, buffers, worker teardown and prebuilt loading. Keep fixtures under tests/abi and generated modules under build/. | A real module loads, returns the expected result and survives teardown under both runtimes on each claimed platform. Report loader vs ABI failures separately. |
| C5 · Tooling feasibility (start after A1) | Sol: separate inspector protocol, breakpoint, CPU profile, heap snapshot, coverage and VM-context probes. Start with retrieving a real paused frame and resuming the program. | Validate actual frames/profile contents and observable program completion. Document a blocker and backend decision if QuickJS cannot implement the contract; V8 is not an automatic fallback. |
| C6 · Release audit (B/C gates) | Fresh Sol auditor: check scripts/package_runtime.py, release reports, README and docs/NODE-COMPAT.md against the reviewed source. | Rebuild clean, run both OS matrices, source-hidden and app gates, measure installed size, verify packaged SHA256SUMS and launch packaged bytes. List unresolved rows; do not award full parity while required surfaces remain unresolved. |

**C1 complete:** [The shard tool](../../scripts/node_shards.py) partitions all
5,901 and 6,583 official test entries, respectively. Independent spec and
quality reviews passed through `8e60fbf`. Collection only imports individual
runner evidence; omitted and unsupported entries stay not-run. Merge
revalidates the plan, source and artifact identities, and logged observations.
The partition is not a runnable-case count or a parity claim.

**C2 private-bootstrap checkpoint:** Both pinned Linux Nodes and both entry
points of APE `63eb0941…` passed the focused
[bootstrap regression](../../tests/node_bootstrap_global.cjs), including
worker and forked IPC startup. The unchanged Node 26.15.0 path test no
longer reports `nodeBootstrap`, but still fails on other unexpected globals.

**C3 workspace:** On Linux, both pinned references and APE `f4b08ec0…`
passed the offline workspace, including package export errors, exact child
identity and arguments, and 32,788 bytes over three HTTP writes. The
[hosted Windows run](https://github.com/sntran/done/actions/runs/49675689907)
failed both workspace comparisons at the ten-second child timeout. The
separate paired dispatch check did verify a child hash after about 31 seconds
on 26.15.0. Local Application Control refusals are separate from these runs.

The [December 16 hosted comparison](https://github.com/sntran/done/actions/runs/49797139780)
passed both Windows workspace pairs on APE `1030ce05…`, including exact
child identity and payload. The separate ten-second latency check **failed**:
the two dOne children took 30,318 and 30,357 ms, vs 133 and 124 ms for Node.
Bare `node` returned ENOENT in the paired dispatch probe. A local native
Windows run of `d9a784c1…` reproduced the PATH problem with executable files
that launched by absolute path. It also measured 31,745 ms for a child
sharing the parent cache vs 5,200 ms with a separate cache.

**C3 same-image workspace (December 17):** The [offline workspace](../../scripts/node_workspace.py)
passed against both pinned releases on Linux and native Windows with APE
`121c5e47f1d4a3b7b5dc6905608d45cd3b20c595751024669cbd6bd5ddd01f1c`.
The child SHA-256 matched the parent and the HTTP payload matched across
all pairs (32,788 bytes, three server writes, server closed). Child times:

| dOne platform | 26.5.1 comparison | 26.15.0 comparison |
| --- | ---: | ---: |
| Linux x64 | 1,001 ms | 1,194 ms |
| Windows x64 | 1,188 ms | 1,226 ms |

A separate native Windows 26.15.0 dispatch replay verified all six child
hashes, including bare `node` and `process.execPath`. The first workspace
attempt was policy-blocked (4551) and the first dispatch run timed out under
build load. These are successful local reruns, not hosted qualification or
a guarantee of Application Control acceptance. The CLI now uses TRUNCATE
for its own Windows APE caches; application SQLite databases are unaffected.

**C4/C5 Linux x64 feasibility:** Run
`python3 scripts/node_backend.py --record <saved-record>` with GCC and G++.
The [runner](../../scripts/node_backend.py) uses pinned headers and executables,
two reference runs per case, and the saved image with its loader. On APE
`f4b08ec079d87bd52b07ded15297a06939eeb61c3dc3110ea18dcaf2bbde6fd2`,
the observations against 26.5.1 and 26.15.0 agreed. All 36 reference
observations passed. The first divergences were:

| Surface | Linux result on this image | Backend decision |
| --- | --- | --- |
| [Node-API](../../tests/abi/node/roundtrip.c) | The numeric export and callback/buffer cases stopped at the portable loader. The identical Node-API binaries worked on both references, including worker teardown. | Keep the native loader and symbol-provider work separate from the subsequent real environment, callback and lifetime tests. No dOne ABI pass. |
| [V8 C++](../../tests/abi/node/addon.cc) | Both version-specific binaries also stopped before registration. | A loader alone cannot supply the V8 C++ ABI. Do not select a replacement engine implicitly. |
| [Pause](../../tests/node_tooling/inspector-pause.cjs) and [breakpoint](../../tests/node_tooling/inspector-breakpoint.cjs) | Empty startup frames; no breakpoint ID. | Require real suspended frames, locals, source locations and verified resume, not protocol acknowledgements. |
| [CPU profile](../../tests/node_tooling/cpu-profile.cjs) | Both comparisons passed, including samples mapped to the actual workload. | Retain Bellard's sampled profile path. No CLI profiling claim. |
| [Heap](../../tests/node_tooling/heap-snapshot.cjs) and [coverage](../../tests/node_tooling/coverage.cjs) | Heap enumeration unavailable; precise coverage aborted this build. | Live object edges and interpreter range counters are required. A handled unsupported error is not a profile. |
| [VM contexts](../../tests/node_tooling/vm-context.cjs) | Distinct realm prototypes and correct internal values, but stale host-visible writes. | Repair the sandbox write path independently of debugger support. |

On Linux APE `ad46c418…`, the [unsupported coverage check](../../tests/node_tooling/coverage-unavailable.cjs)
verified that all three precise coverage commands rejected and the same session
still evaluated JavaScript. The actual coverage comparison failed without
aborting. CPU sampling remained inconsistent: one paired measurement missed
the workload, although a focused rerun captured it. The 26.5.1 C++ compile
timeout and Node-API callback timeout are not ABI verdicts.

**Handoff after the first batch:** publish exact counts per version/OS and a ranked list of reproduced causes, not an estimated completion percentage. Scope later fix cards from those results; a plan written before discovery cannot responsibly prescribe their patches.
