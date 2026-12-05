#!/usr/bin/env python3
"""Behavior checks against an explicit Deno command, with no remote imports.

Usage: python3 scripts/smoke.py -- deno
       python3 scripts/smoke.py -- sh /absolute/path/to/done.com

Passing on upstream Deno validates the baseline only, not the portable port.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    command = options.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("specify the runtime command after --")
    executable = shutil.which(command[0])
    if executable is None:
        parser.error(f"executable not found: {command[0]}")
    command[0] = str(Path(executable).absolute())
    # Resolve local script/binary arguments before changing the working directory.
    command[1:] = [str(Path(a).resolve()) if Path(a).is_file() else a for a in command[1:]]

    with tempfile.TemporaryDirectory(prefix="done-com-smoke-") as temporary:
        work = Path(temporary)
        (work / "fixture.txt").write_text("fixture\n")
        (work / "dependency.ts").write_text("export const double = (n: number): number => n * 2;\n")
        (work / "main.ts").write_text(
            'import { double } from "./dependency.ts";\n'
            'const name: string = Deno.args[0];\n'
            'console.log(`${name}:${double(21)}`);\n'
        )
        # No inherited DENO_* switches, cache, or project configuration.
        env = {k: v for k, v in os.environ.items() if not k.startswith("DENO_")}
        env.update(DENO_DIR=str(work / "cache"), DENO_NO_UPDATE_CHECK="1", NO_COLOR="1",
                   DONE_COM_TEST_VALUE="allowed")

        def execute(args):
            return subprocess.run(command + args, cwd=work, env=env,
                                  capture_output=True, text=True, timeout=options.timeout)

        version = execute(["--version"])
        if version.returncode != 0 or not version.stdout.startswith("deno "):
            raise SystemExit(f"Runtime version check failed: {version.stdout}{version.stderr}")
        print("# command: " + json.dumps(command))
        for line in version.stdout.splitlines():
            print("# " + line)

        def run(source, permissions=()):
            # eval grants capabilities in upstream Deno; permission tests must use run.
            return ["run", "--quiet", "--no-config", "--no-prompt", "--no-remote",
                    *permissions, "--", "-"], source

        denial = """catch (e) {
          if (e.name !== 'NotCapable') throw e;
          console.log('denied');
        }"""
        cases = [
            ("TypeScript, relative ESM, arguments", ["run", "--no-config", "--no-remote", "main.ts", "hello"], None, "hello:42\n", 0),
        ]

        def case(name, source, expected, permissions=(), status=0):
            args, source = run(source, permissions)
            cases.append((name, args, source, expected, status))

        case("JavaScript and promise jobs", "console.log(await Promise.resolve(6 * 7));", "42\n")
        case("timer and top-level await", "await new Promise(r => setTimeout(r, 5)); console.log('timer');", "timer\n")
        case("file access denied", "try { Deno.readTextFileSync('fixture.txt'); throw Error('permission bypass'); }" + denial, "denied\n")
        case("file access granted", "console.log((await Deno.readTextFile('fixture.txt')).trim());", "fixture\n", ["--allow-read=fixture.txt"])
        case("write access denied", "try { Deno.writeTextFileSync('output.txt', 'bad'); throw Error('permission bypass'); }" + denial, "denied\n")
        case("file write and read", "await Deno.writeTextFile('output.txt', 'written'); console.log(await Deno.readTextFile('output.txt'));", "written\n", ["--allow-write=output.txt", "--allow-read=output.txt"])
        case("environment denied", "try { Deno.env.get('DONE_COM_TEST_VALUE'); throw Error('permission bypass'); }" + denial, "denied\n")
        case("environment granted", "console.log(Deno.env.get('DONE_COM_TEST_VALUE'));", "allowed\n", ["--allow-env=DONE_COM_TEST_VALUE"])
        case("network denied", "try { Deno.listen({hostname:'127.0.0.1',port:0}); throw Error('permission bypass'); }" + denial, "denied\n")
        case("HTTP server and fetch", """
          const server = Deno.serve({ hostname: '127.0.0.1', port: 0, onListen() {} },
            request => new Response(new URL(request.url).pathname));
          try {
            const response = await fetch(`http://127.0.0.1:${server.addr.port}/portable`);
            if (response.status !== 200) throw Error(`status ${response.status}`);
            console.log(await response.text());
          } finally { await server.shutdown(); }
        """, "/portable\n", ["--allow-net=127.0.0.1"])
        case("subprocess denied", "try { new Deno.Command(Deno.execPath(), {args:['--version']}).outputSync(); throw Error('permission bypass'); }" + denial, "denied\n")
        case("subprocess exit and output", """
          const result = await new Deno.Command(Deno.execPath(), {
            args: ['eval', "console.log('child'); Deno.exit(7)"]
          }).output();
          if (result.code !== 7) throw Error(`exit ${result.code}`);
          console.log(new TextDecoder().decode(result.stdout).trim());
        """, "child\n", ["--allow-run", "--allow-read"])
        case("Node builtins", """
          import { Buffer } from 'node:buffer';
          import { createHash } from 'node:crypto';
          import { posix } from 'node:path';
          console.log(Buffer.from('hello').toString('hex'));
          console.log(createHash('sha256').update('abc').digest('hex'));
          console.log(posix.join('a', 'b'));
        """, "68656c6c6f\nba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\na/b\n")
        case("WebAssembly", """
          // (module (func (export "answer") (result i32) i32.const 42))
          const bytes = new Uint8Array([0,97,115,109,1,0,0,0,
            1,5,1,96,0,1,127,3,2,1,0,7,10,1,6,97,110,115,119,101,114,0,0,
            10,6,1,4,0,65,42,11]);
          const { instance } = await WebAssembly.instantiate(bytes);
          console.log(instance.exports.answer());
        """, "42\n")
        case("exit status", "Deno.exit(23);", "", status=23)
        case("uncaught exception", "throw new Error('done-com-expected-error');", "", status=1)

        print(f"1..{len(cases)}")
        failures = 0
        for i, (name, args, source, expected, status) in enumerate(cases, 1):
            try:
                result = subprocess.run(command + args, input=source, cwd=work, env=env,
                                        capture_output=True, text=True, timeout=options.timeout)
                good = result.returncode == status and result.stdout == expected
                if name == "uncaught exception":
                    good = good and "done-com-expected-error" in result.stderr
                details = {"status": result.returncode, "stdout": result.stdout, "stderr": result.stderr}
            except subprocess.TimeoutExpired:
                good, details = False, {"error": f"timeout after {options.timeout}s"}
            print(f"{'ok' if good else 'not ok'} {i} - {name}", flush=True)
            if not good:
                failures += 1
                print("# " + json.dumps(details), flush=True)
        return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
