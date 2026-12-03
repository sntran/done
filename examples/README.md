# Running dOne

These are regression inputs for the full Deno port. The commands below
describe the retired QuickJS-ng prototype and are currently gated pending
the [official QuickJS migration](../docs/OFFICIAL-QUICKJS.md).

From the project root, after `make ape-attempt verify-ape`:

```sh
python3 scripts/run.py run examples/hello.ts reader
python3 scripts/run.py run examples/node-crypto.ts
python3 scripts/run.py run --allow-net=127.0.0.1:8000 examples/server.ts
python3 scripts/run.py test --no-check examples/hello_test.ts
```

The launcher selects the Linux APE interpreter under WSL. It forwards Deno
arguments and does not grant permissions automatically. The server binds only to
loopback; request `http://127.0.0.1:8000/hello` to see its response.
