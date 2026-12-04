# Running dOne

Build and verify the official QuickJS runtime with `make build`, then run these
examples from the project root:

```sh
python3 scripts/run.py run examples/hello.ts reader
python3 scripts/run.py run examples/node-crypto.ts
python3 scripts/run.py run --allow-net=127.0.0.1:8000 examples/server.ts
python3 scripts/run.py test examples/hello_test.ts
python3 scripts/run.py check --no-remote examples/hello.ts
```

The launcher selects the Linux APE interpreter under WSL. It forwards Deno
arguments and does not grant permissions automatically. The server binds only to
loopback; request `http://127.0.0.1:8000/hello` to see its response.

See [verified capabilities](../docs/CAPABILITIES.md) and
[backend details](../docs/OFFICIAL-QUICKJS.md) for the current platform scope.
