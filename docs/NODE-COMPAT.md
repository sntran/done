# Node.js compatibility

Node.js compatibility is dOne's primary acceptance target. Deno-specific APIs
are secondary. dOne currently retains Deno's command-line syntax and permissions;
Node-style command-line compatibility is separate work.

## Current result

On 2026-12-05, the 58-file selection has **52 passes, five failures and one skip**
under dOne; the matching official Node reference passes all 58. The regression
gate passes while retaining those gaps in the raw counts. The unchanged Express
application passes five HTTP checks under both runtimes. This is a bounded
baseline, not full Node parity. [Validation](VALIDATION.md) records the exported
artifact hash and the distinct Windows qualification scope.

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
python3 scripts/node_compat.py --candidate --check-baseline  # before replacing the export
python3 scripts/node_apps.py --candidate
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

## Known language and API gaps

The selected FileHandle readFile upstream test contains `await using` declarations.
Bellard QuickJS 2026-06-04 cannot parse that syntax. Deno's CommonJS fallback
currently reports an uninitialized `module.exports` binding for this file; it is
an explicit failed test, not a passing FileHandle test. The npm application
separately exercises ordinary `fs.open`, `FileHandle.readFile`, `close` and cleanup
without rewriting the upstream test or using Deno APIs.

Other recorded gaps are assertion source-expression diagnostics, async assertion
stack frames, V8-specific typed-array error text and cloning the `process.env`
proxy. The crypto hash file remains a visible skip from pinned Deno's flaky-test
configuration. These are bounded known gaps; thousands of additional upstream
files are not qualified by the default selection.
