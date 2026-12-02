# deno.com

Deno as one [Actually Portable Executable](https://justine.lol/ape.html),
built with [Cosmopolitan Libc](https://github.com/jart/cosmopolitan), following
[BEAM.com](https://github.com/sntran/BEAM.com) and
[tailwind.com](https://github.com/sntran/tailwind.com).

**Status: port bootstrap. There is no working `deno.com` executable yet.**
The intended result is one file for Linux, macOS, Windows and the BSDs,
on x86_64 and aarch64. These are targets, not verified platforms.

The starting point is the upstream Deno CLI and runtime. Deno 2.9.8 has
both V8 and an optional QuickJS backend; the engine choice for this port
is still open. Neither backend has been built with Cosmopolitan here.

## What works today

- A source pin to Deno 2.9.8, including its exact commit and archive SHA-256.
- Source download with digest verification and safe archive extraction.
- Seventeen behavior checks that accept an explicit runtime executable:
  TypeScript, modules, arguments, promises, timers, filesystem and
  environment permissions, loopback HTTP, subprocesses, Node builtins,
  WebAssembly, exceptions and exit status.

The checks pass against the installed upstream Deno **2.6.10 on Linux
x86_64**. This validates the test baseline only. It does not establish
compatibility with 2.9.8 or portability of a new executable.

## Start development

Source setup needs Python 3.12 or later and network access:

```sh
python3 scripts/fetch.py
```

The pin is in [upstream.json](upstream.json). Downloads and extracted
source stay under `build/`, outside version control. A repeated fetch
verifies the archive and preserves an existing source directory, including
any local changes; it does not revalidate that directory.

Run the baseline against an installed Deno:

```sh
python3 scripts/smoke.py -- deno
```

Once the port produces a binary, run the same tests against it:

```sh
python3 scripts/smoke.py -- sh /absolute/path/to/deno.com
```

Tests run in a temporary directory with a fresh Deno cache and no remote
imports. HTTP uses loopback only. Permission tests use `deno run`, since
upstream `deno eval` implicitly grants permissions. Each case has a timeout;
any failure makes the runner exit unsuccessfully.

See [the porting plan](docs/PORTING.md) for the remaining work and its
acceptance criteria.

## License

The original code in this repository uses [Apache-2.0](LICENSE).
Deno and other dependencies retain their own licenses. Downloaded upstream
source includes Deno's MIT license. A distributable executable must also
include the notices and license texts of everything linked into it.
