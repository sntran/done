# Node.js compatibility

[Roadmap to full Node 26 parity](plans/node-26-parity.md)

Node.js compatibility is dOne's primary acceptance target. The pinned reference
is Node.js 26.5.1. Use the explicit Node entry point for Node scripts and eval:

```sh
python3 scripts/run.py node app.cjs
python3 scripts/run.py node --input-type=module -e 'import {basename} from "node:path"; console.log(basename("a/b"))'
```

This entry point supports CommonJS/ESM execution and Node-style eval arguments.
Its `--version` reports the Node API compatibility target. Complete Node CLI
flag compatibility is not established. Node mode uses unrestricted permissions.
Deno's `run`, `test`, permission flags and other retained commands are also
available; Deno-specific APIs are secondary.

## Current export

The December 12 compact export passes **87 public semantic runs**, **ten offline npm
checks** and **31 Windows runtime checks**. It records **336 dOne passes, 16 failures
and eight skips** on the fixed 360-file Linux selection, with **335 comparable
passes** and no native crashes. The 58-file baseline has 56 passes, one failure
and one skip. See [validation](VALIDATION.md) for the binary's checksum.

## Newer Linux candidate

The subsequent candidate has SHA-256
`40b3da50c6f7c2ee402a45a7227484f2557063c5effcb8142d01aa88a2961e99`
and the same installed size. Its native Buffer fill preserves overlapping patterns;
the unchanged large StringDecoder test now finishes within the original 30-second
limit. Compression streams validate flush kinds by codec, and `util.styleText`
accepts nested three- and six-digit hex colors. All 96 public semantic runs,
16 offline npm checks, the baseline gate and Express pass. The fixed 360-file
comparison remains 336 passes, 16 failures and eight skips; these API gains
include files outside that selection. The hex-color upstream file passed under
dOne; Node reported a partial skip in the local environment.

Windows Application Control blocked this build on the local Windows host before
process startup. That is neither a JavaScript failure nor Windows qualification.
The December 12 export above remains separately identified. The same host also
blocked a new direct WSL-share launch of that export; its 31 passing Windows cases
are from Windows-local storage on December 7. Reports for the newer build are
in `build/node-expansion/phase17/`, including `npm-final.json` for the expanded
npm gate.

## December 6 export (historical)

On 2026-12-06, the 58-file selection has **56 passes, one failure and one skip**
under dOne; the matching official Node reference passes all 58. The regression
gate retains those two gaps in the raw counts. The unchanged Express application
passes five HTTP checks under each runtime. [Validation](VALIDATION.md) binds
these measurements to artifact hashes and separates Windows qualification.

The public semantic matrix has **33 successful runs**: nine fixtures under Node,
dOne's Deno entry point and dOne's Node entry point, plus six version/eval probes.
It covers collection/worker cloning, empty-buffer transfer, resource disposal,
filesystem cancellation and validation, callback timing, environment snapshots,
assertion sources and concurrent PBKDF2 buffer ownership. This is a bounded
measurement, not full Node parity.

The fixed 360-file local comparison measures **310 passes, 41 failures, seven
skips and two timeouts** under dOne; Node has 356 passes and four skips.
**309 files pass under both runtimes.** No native crash is recorded in this run.
The remaining failures/timeouts remain visible; they are not accepted baseline
gaps. The local comparison uses an explicit 30-second per-file allowance.
Its artifact hash and evidence are in [validation](VALIDATION.md).

## Newer candidate qualification

The next candidate, built from the async-iterator cleanup, child-process shell,
promise-write validation and directory-operation fixes, improves the same
360-file selection to **321 passes, 30 failures, seven skips and two timeouts**.
**320 files pass under both runtimes**, with no native crashes and no lost
passes from the preceding measurement. Its local SHA-256 is
`014c635046445da75874c7adb25bcddee7743ae0d2df3ff318c387b46ad69388`;
the complete report is `build/node-expansion/phase10/extended.json`.

All 12 targeted upstream files pass, including recursive directory iteration
(an additional file outside the fixed selection), subprocess shells and async
stream iteration. The public semantic matrix passes all **45 runs**: thirteen
fixtures under three execution modes plus six CLI probes. The 58-file baseline
still records 56 passes, one failure and one skip. Directory reads use Deno's
materialized directory snapshot; Node's bounded native directory buffering and
performance characteristics are not established.

[CI run 47742328909](https://github.com/sntran/done/actions/runs/47742328909)
independently qualifies source commit
`e93e080a485630a5bfe27ca31b7b9b3d234a4a989ba9265a4c488282cd258ad6`.
Both jobs pass using the same CI image, SHA-256
`8fb7ab3d0011809724d79827fe9c46c5a45d8df562494163327679f593a49f61`:
45 Linux semantic runs, the baseline at its default timeout, source-hidden
checks and the Express application, plus 20 Windows runtime checks. Downloaded
artifact archives were verified against GitHub's recorded SHA-256 digests.
This is a separately built image; the larger local comparison does not imply
that the full Node selection ran on Windows. The exported image above remains
separately identified until its replacement passes the export gates.

The following local candidate adds native engine type predicates, module search
paths, copied-executable dispatch, promisify warnings and worker/URL argument
validation. SHA-256
`3915a0457b893eafe165a064261afe8e93ba77bf4480b6947bc3cde388486679`
records **328 passes, 23 failures, seven skips and two timeouts** in the same
360-file selection, with **327 comparable passes**, no lost passes and no native
crashes. All **54 public semantic runs**, the unchanged baseline and all 20
local Windows cases pass. Its full report is
`build/node-expansion/phase11/extended.json`; the source fixes are committed
through `6f44747` on `main`. This local result does not establish full Node
parity or qualify a replacement export. The remaining deleted-Array-iterator
loader failure is retained in the broader counts.

[CI run 47745964884](https://github.com/sntran/done/actions/runs/47745964884)
also passes for `6f44747`. Its independently built image is 58,260,092 bytes,
SHA-256 `53e5ad38574cac4f214a358c0e1b1120c73a531b2fe0f83187fb4d84078bdd2c`.
Both platforms qualify those exact bytes: 54 Linux semantic runs and 20 Windows
runtime cases pass, alongside the baseline and application gates. The native
adapter has 98 passing AddressSanitizer checks. That component count is separate
from full-runtime and Windows evidence. Downloaded artifact digests are verified.

## Latest independent CI qualification

[CI run 47835153368](https://github.com/sntran/done/actions/runs/47835153368)
qualifies `main` commit `744d71b` on both Linux and Windows. Its exact image is
58,272,380 bytes, SHA-256
`7ec15392fda529c6d575aab358b4e85388c68d14bd7add8438c0f848ad742d29`.
All **72 Linux public semantic runs**, **ten offline npm checks** and **26 Windows
runtime cases** pass. The 58-file baseline retains 56 passes, one failure and one
skip, and passes its regression gate at the default timeout. Source-hidden,
capability, application and ABI gates also pass. Downloaded artifact archives
were checked against GitHub's recorded digests, and the downloaded executable
was hash-checked and executed on Linux.

The preceding [CI run 47830515531](https://github.com/sntran/done/actions/runs/47830515531)
had a failing combined Linux Node acceptance step and a passing Windows job.
Its individual failing gate could not be recovered from public logs. The newer
workflow separates baseline, application, semantic and npm gates and emits
annotations for baseline regressions; it does not relax acceptance or timeouts.
The green rerun establishes current qualification, not a diagnosis of that
older failure. Neither CI image has replaced the separately identified export.

## Current local development image

The following local image adds Bellard's native `Array.fromAsync`, private
buffer detach state and transfer marks, lossless UTF-16 bridging, revoked-proxy
inspection, deleted-parent module lookup, and utility argument/error contracts.
SHA-256 `50b0a00314c7361ac3f8836abef1d0b92e09189895e6531212233e2a69f74890`
is 58,280,572 bytes. All **87 public semantic runs**, **ten offline npm checks**,
**31 Windows runtime cases**, Express checks, source-hidden smoke checks and
capability checks pass. The baseline remains 56 passes, one failure and one
skip, with its regression gate passing. These are the same bytes as the December 12 local export.

A separate 94-file utility/URL/decoder comparison records **68 passes, 12
failures, 11 skips and three timeouts**, with **67 comparable passes**. Decoder
end-state, legacy host/port errors and proxy inspection now pass their unchanged
upstream files. The larger decoder file reaches a large Buffer fill and times
out; it is not counted as passing. The selected zlib trailing-data test also
passes after native asynchronous collection becomes available. Reports are in
`build/node-expansion/phase16/`; the completed fixed comparison is `extended.json`. These bounded results do not establish complete Node 26 parity.

## Upstream test baseline

The runner uses the actual Node.js 26.5.1 tests vendored by Deno's pinned
`tests/node_compat/runner/suite` submodule. The suite and matching official Linux
Node executable are downloaded from pinned, SHA-256-verified archives. Test
bodies and assertions are not rewritten. The Deno archive provides its upstream
runner configuration, including environment variables and explicit exclusions.
Pins and the deliberately bounded selection are in
[the configuration](../tests/node_compat.json).

```sh
make node-compat                 # strict: any gap exits unsuccessfully
make node-compat-baseline        # reject regressions against explicit known gaps
make node-apps                  # locked Express app + independent HTTP client
make node-features              # public semantics under both dOne entry points
make node-npm                   # offline npm install, clean npm ci and package execution
python3 scripts/node_compat.py --candidate --check-baseline  # before replacing the export
python3 scripts/node_compat.py --candidate-record build/node-expansion/saved --extended
python3 scripts/node_apps.py --candidate
python3 scripts/node_workspace.py --candidate  # offline ESM workspace, child identity and HTTP bytes
python3 scripts/node_compat.py --discover
python3 scripts/node_compat.py --extended  # 360 files; all gaps remain failures/skips
python3 scripts/node_compat.py --filter test-next-tick
python3 scripts/node_compat.py --filter test-fs-promises --limit 30
python3 scripts/node_compat.py --filter test-crypto-hash.js --run-ignored --output build/node-expansion/crypto-hash.json
```

Each selected file runs separately under the matching Node release and the
recorded official Bellard QuickJS dOne artifact. Linux uses the explicit APE
loader. The runner records commands, environment, exit status, output logs,
timeouts, per-test source hashes and executable hashes before/after execution.
Both runtimes must pass a file's own assertions for it to count as a comparable
pass; Node TAP and Deno test-report formatting are not compared byte-for-byte.
The dOne side uses Deno's upstream `run -A --quiet --unsafe-proto` integration
(or `test --no-check` for files using `node:test`).

A saved candidate directory containing `done.com`, `inputs.json` and `result.json`
can be measured with `--candidate-record`. Its official-engine build, smoke,
entropy and artifact-hash checks remain mandatory. The loader comes from that
saved toolchain pin, so a new build cannot silently replace the measured image.

The exported-runtime report is `build/node-compat/results.json`; candidate
checks write `candidate-results.json` separately. A skip or timeout never counts
as a pass. Unsupported engine flags are explicit skips, and tests excluded by
Deno remain visible. The complete inventory is included in the report;
`--filter` searches it, and `--all` selects runnable files outside the baseline.
`--extended` measures a fixed 360-file selection (the original 58 plus 302)
covering filesystem, crypto, HTTP, TCP, streams, utilities, timers, modules,
subprocesses, workers and URLs. Its report is separate: `extended-results.json`
or `candidate-extended-results.json`. The added tests were chosen by API coverage
before running them; failures are retained and are not accepted as baseline gaps.
Stress, abort and internet tests require `--allow-stress`. Tests receive full
runtime permissions: run expanded selections only in a suitable test environment.
`--run-ignored` explicitly executes files excluded by Deno's configuration and
records the original exclusion beside the result. It does not enable stress
categories or discard unsupported engine flags. The crypto hash file still
reports a partial skip when run this way: its upstream body skips unsupported
XOF hash cases on the BoringSSL-compatible backend.

Both runtimes receive `NODE_TEST_KNOWN_GLOBALS=0`, because Deno exposes additional
globals, and `NODE_SKIP_FLAG_CHECK=1`, because the harness passes source flags
directly. These disable the upstream common helper's global-leak check and
automatic flag-respawn mechanism; the files and their test assertions remain
unchanged. Mapped options and unsupported engine flags are recorded separately.

The harness prepends a private `node`/`nodejs` dispatch directory to each
runtime's `PATH`. Reference children use the pinned Node binary; dOne children
use the exact measured APE image with an explicit loader and Node argument-zero
dispatch. Shell commands and shebangs therefore cannot silently pick an
unrelated host Node installation through the inherited `PATH`. This controls
runtime selection, not operating-system sandboxing.
Reference and dOne runs also start from independent copies of the verified test
tree, so fixture mutations by the reference cannot prepare or corrupt dOne's
inputs. Each selected entry file has separate before/after hashes in both trees.

The initial Linux measurement selected 58 files from 5,482 runnable upstream
files: dOne passed 49, failed 8 and skipped 1. Filesystem failures included actual
Rust panics. These initial results describe artifact
`2b6063b08ca926fa73bb79c99228772cd3f556361323a4e8979597669a4a6c0f`,
not a full Node compatibility percentage. Updated measurements and fixes will
retain the same selection so improvements remain comparable.

This runner currently measures Linux x86_64. Windows runtime and ABI checks are
separate evidence; Linux Node-test passes do not establish Windows parity.
Native addons, V8 internals and complete Node CLI compatibility remain outside
this bounded baseline.

## Regression gate and application check

The strict report's `passed` field means every selected file passed under both
runtimes. `--check-baseline` separately checks `baseline_passed`: every required
file must pass, and each explicitly documented gap must match its expected
failure/skip status and diagnostic text, with a passing Node reference. New
panics, different failures, unexpected skips and reference failures fail this
gate. Known gaps remain failures/skips in the compatibility counts. They are
listed in the configuration with reasons; successful fixes count as passes.

The application fixture uses Express 5.3.0 and a committed npm lockfile. The
matching official Node/npm installs dependencies with `npm ci --ignore-scripts`;
this verifies dOne's ability to run the installed packages, not npm CLI or
lifecycle-script compatibility. The exact same CommonJS server and ESM dependency
run under both engines from a directory containing spaces. An independent Python
client checks route parameters/JSON, a JSON POST with Node crypto, FileHandle read/close, a streamed
response and graceful shutdown. Evidence is in `build/node-apps/results.json`.

The compact [runtime profile](SIZE.md) keeps this same selection and unchanged
application fixture; removing developer CLI commands does not remove Node
assertions from the acceptance gate.

The offline npm gate runs the npm CLI bundled in the same verified Node archive
under both runtimes. It creates one deterministic local package archive and
uses separate fresh application directories. Each runtime must report npm's
version, install that package, execute it, remove the installed dependency,
reconstruct it with `npm ci`, and execute it again. The install hook must leave
no marker during either install with `--ignore-scripts`. The gate then approves
the local fixture with `npm approve-scripts`, rebuilds it offline under strict
script approval, and runs its package binary via `npm run` with quoted arguments.
Both the install hook and the binary hash their actual executable: a host Node
fallback cannot pass the dOne cases. This gate checks 16 runs in total. It does
not qualify native addon compilation or arbitrary registry package installs.
Evidence is recorded in `build/node-npm/results.json` or its candidate report.
The JSON loader fix prevents resource-management lowering
from parsing package metadata as JavaScript when it contains the word `using`.

## Known language and API gaps

File loaders lower `using` and `await using` through SWC for both ESM and
CommonJS, using native disposal symbols. FileHandle resource disposal and
read cancellation pass the selected upstream tests. JavaScript `eval` and
`Function` strings still use QuickJS's native parser; resource declarations in
those strings are not lowered.

Map/Set graph cloning preserves cycles, object-key identity and shared view
backing buffers. Only the original Node environment host object receives the
private snapshot behavior; ordinary proxies remain uncloneable. The serializer
uses a private `QJS3` format, not V8 wire compatibility.

The remaining default failure is a missing asynchronous ancestor frame in
assertion diagnostics. The crypto hash file remains an explicit skip from
pinned Deno's flaky-test configuration. Running it with `--run-ignored` still
reports its own partial skip for unsupported XOF cases.

The broader selection retains filesystem option/stack gaps, crypto KeyObject
brand/clone differences, util formatting, stream cancellation, subprocess and
worker failures. It does not make these new failures accepted baseline gaps.
Subprocess self-dispatch on WSL and worker data-URL/MessagePort behavior are
priority follow-ups. Thousands of upstream files remain outside the selection;
V8 internals, native addons and full CLI parity are not qualified.
