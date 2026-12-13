#!/usr/bin/env python3
"""Verify the recorded runtime candidate using actual Windows processes."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from bootstrap import ROOT, sha256


def run_windows(artifact, arguments, environment=None):
    path = subprocess.check_output(['wslpath', '-w', str(artifact)], text=True).strip()
    quote = lambda text: "'" + text.replace("'", "''") + "'"
    variables = ''.join("$s.EnvironmentVariables[" + quote(key) + "]=" + quote(value) + ";"
                        for key, value in (environment or {}).items())
    script = (
        "$ErrorActionPreference='Stop'; try {"
        "$s=New-Object System.Diagnostics.ProcessStartInfo;"
        "$s.FileName=" + quote(path) + ";"
        "$s.Arguments=" + quote(subprocess.list2cmdline(arguments)) + ";"
        "$s.UseShellExecute=$false; $s.RedirectStandardOutput=$true; $s.RedirectStandardError=$true;"
        + variables +
        "$p=New-Object System.Diagnostics.Process; $p.StartInfo=$s; [void]$p.Start();"
        "$o=$p.StandardOutput.ReadToEndAsync(); $e=$p.StandardError.ReadToEndAsync();"
        "$done=$p.WaitForExit(15000); if (-not $done) {$p.Kill();$p.WaitForExit()};"
        "@{started=$true;exit=$p.ExitCode;timed_out=(-not $done);stdout=$o.Result;stderr=$e.Result}"
        "| ConvertTo-Json -Compress"
        "} catch {@{started=$false;error=$_.Exception.Message} | ConvertTo-Json -Compress;exit 1}"
    )
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                            cwd='/mnt/c/WINDOWS', capture_output=True, text=True, timeout=30)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = dict(started=False, error='Windows runner returned invalid JSON', stdout=result.stdout)
    report.update(arguments=arguments, runner_returncode=result.returncode, runner_stderr=result.stderr)
    return report


def runtime_cases(version):
    cases = [
        ('version', ['--version'], version),
        ('evaluation', ['eval', 'console.log(6 * 7)'], '42\n'),
        ('typescript', ['eval', 'const n: number = 42; console.log(n)'], '42\n'),
        ('timers', ['eval', 'await new Promise(r=>setTimeout(r,10)); console.log("timer-ok")'], 'timer-ok\n'),
        ('long_timer', ['eval', 'await new Promise(r=>setTimeout(r,800)); console.log("long-timer-ok")'], 'long-timer-ok\n'),
        ('node_filesystem', ['eval', 'import fs from "node:fs/promises"; import os from "node:os"; '
         'import path from "node:path"; const d=await fs.mkdtemp(path.join(os.tmpdir(),"done-node-")); '
         'try {await fs.writeFile(path.join(d,"a"),"node-file-ok"); '
         'console.log(await fs.readFile(path.join(d,"a"),"utf8"));} '
         'finally {await fs.rm(d,{recursive:true});}'], 'node-file-ok\n'),
        ('node_http', ['eval', 'import http from "node:http"; '
         'const s=http.createServer((q,r)=>r.end("node-http-ok")); '
         's.listen(0,"127.0.0.1",()=>{http.get("http://127.0.0.1:"+s.address().port,r=>{'
         'let b="";r.on("data",c=>b+=c);r.on("end",()=>{console.log(b);s.close();});'
         '}).on("error",e=>{console.error(e);s.close();process.exitCode=1;});});'], 'node-http-ok\n'),
        ('node_crypto', ['eval', 'import {createHash} from "node:crypto"; '
         'console.log(createHash("sha256").update("abc").digest("hex"))'],
         'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n'),
        ('webcrypto', ['eval', 'const b=crypto.getRandomValues(new Uint8Array(32)); '
         'console.log(b.some(n=>n!==0) ? "random-ok" : "zero")'], 'random-ok\n'),
        ('webassembly', ['eval', 'const b=new Uint8Array([0,97,115,109,1,0,0,0,1,5,1,96,0,1,127,'
         '3,2,1,0,7,10,1,6,97,110,115,119,101,114,0,0,10,6,1,4,0,65,42,11]); '
         'const {instance}=await WebAssembly.instantiate(b); console.log(instance.exports.answer())'], '42\n'),
        ('filesystem', ['eval', 'const p=Deno.makeTempFileSync(); try {'
         'Deno.writeTextFileSync(p,"windows-file-ok"); console.log(Deno.readTextFileSync(p));'
         '} finally {Deno.removeSync(p)}'], 'windows-file-ok\n'),
        ('async_filesystem', ['eval', 'const p=await Deno.makeTempFile(); try {'
         'await Deno.writeTextFile(p,"async-file-ok"); console.log(await Deno.readTextFile(p));'
         '} finally {await Deno.remove(p)}'], 'async-file-ok\n'),
        ('async_crypto', ['eval', 'const hash=await crypto.subtle.digest("SHA-256",'
         'new TextEncoder().encode("abc")); '
         'console.log(Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,"0")).join(""))'],
         'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad\n'),
        ('node_crypto_threads', ['eval', 'import {pbkdf2} from "node:crypto"; '
         'const password=new Uint8Array([112,97,115,115,119,111,114,100]); '
         'const work=Array.from({length:24},()=>new Promise((resolve,reject)=>{'
         'pbkdf2(password,"salt",1,20,"sha256",(e,b)=>e?reject(e):resolve(b.toString("hex")));})); '
         'for(let i=0;i<3000;i++) Object.getOwnPropertyNames({a:i,b:[i]}); '
         'const out=await Promise.all(work); '
         'if(!out.every(x=>x==="120fb6cffcf8b32c43e7225256c4f837a86548c9")) '
         'throw Error("PBKDF2 vector"); console.log("pbkdf2-ok")'], 'pbkdf2-ok\n'),
        ('node_cli', ['node', '-e', 'console.log(require("node:path").basename("a/b"))'], 'b\n'),
        ('node_statfs', ['eval', 'import {statfsSync,promises} from "node:fs"; '
         'const s=statfsSync("."); const b=statfsSync(".",{bigint:true}); '
         'const a=await promises.statfs("."); '
         'if(s.bsize<=0||a.blocks<=0||typeof b.blocks!=="bigint") throw Error("statfs"); '
         'console.log("statfs-ok")'], 'statfs-ok\n'),
        ('collection_clone', ['eval', 'const key={}; const map=new Map([[key,key]]); '
         'const set=new Set([map]); map.set("self",map); set.add(set); '
         'const out=structuredClone({key,map,set}); '
         'if(out.map.get(out.key)!==out.key||out.map.get("self")!==out.map||!out.set.has(out.set)) '
         'throw Error("collection clone"); console.log("clone-ok")'], 'clone-ok\n'),
        ('node_worker', ['eval', 'import {Worker} from "node:worker_threads"; '
         'const w=new Worker(\'const {parentPort,workerData}=require("node:worker_threads"); '
         'parentPort.postMessage(workerData.get("answer"));\','
         '{eval:true,workerData:new Map([["answer",42]])}); '
         'const value=await new Promise((resolve,reject)=>{w.once("message",resolve);w.once("error",reject)}); '
         'await w.terminate(); console.log(value)'], '42\n'),
        ('node_environment_clone', ['eval', 'import process from "node:process"; '
         'import {types} from "node:util"; const env=process.env; '
         'const copy=structuredClone({env,map:new Map([[env,env]])}); '
         'if(types.isProxy(env)||copy.map.get(copy.env)!==copy.env||!Object.keys(copy.env).every(k=>copy.env[k]===env[k])) '
         'throw Error("environment snapshot"); '
         'let rejected=false; try {structuredClone(new Proxy(env,{}))} '
         'catch(e){rejected=e.name==="DataCloneError"} '
         'if(!rejected) throw Error("ordinary proxy cloned"); console.log("env-clone-ok")'], 'env-clone-ok\n'),
        ('node_resource_disposal', ['eval', 'import fs from "node:fs/promises"; '
         'import os from "node:os"; import path from "node:path"; '
         'const dir=await fs.mkdtemp(path.join(os.tmpdir(),"done-using-")); '
         'try {const file=path.join(dir,"a"); await fs.writeFile(file,"resource"); let saved; '
         '{await using handle=await fs.open(file,"r"); saved=handle; '
         'if(await handle.readFile("utf8")!=="resource") throw Error("read");} '
         'if(saved.fd!==-1) throw Error("not disposed"); console.log("dispose-ok");} '
         'finally {await fs.rm(dir,{recursive:true,force:true})}'], 'dispose-ok\n'),
    ]
    # Reuse the exact public fixtures exercised on Linux. Node eval avoids
    # depending on WSL paths or source files on the Windows filesystem.
    for filename, marker in [
        ('node_key_slots.cjs', 'NODE_KEY_SLOTS_PASS'),
        ('node_json_require.cjs', 'NODE_JSON_REQUIRE_PASS'),
        ('node_number_format.cjs', 'NODE_NUMBER_FORMAT_PASS'),
        ('node_decipher_final.cjs', 'NODE_DECIPHER_FINAL_PASS'),
        ('node_message_pause.cjs', 'NODE_MESSAGE_PAUSE_PASS'),
        ('node_worker_tla.cjs', 'NODE_WORKER_TLA_PASS'),
        ('node_array_from_async.cjs', 'NODE_ARRAY_FROM_ASYNC_PASS'),
        ('node_proxy_inspection.cjs', 'NODE_PROXY_INSPECTION_PASS'),
        ('node_buffer_detach.cjs', 'NODE_BUFFER_DETACH_PASS'),
        ('node_string_decoder.cjs', 'NODE_STRING_DECODER_PASS'),
        ('node_util_callsites.cjs', 'NODE_UTIL_CALLSITES_PASS'),
        ('node_buffer_fill.cjs', 'NODE_BUFFER_FILL_PASS'),
        ('node_zlib_contract.cjs', 'NODE_ZLIB_CONTRACT_PASS'),
        ('node_style_text.cjs', 'NODE_STYLE_TEXT_PASS'),
    ]:
        source = (ROOT / 'tests' / filename).read_text()
        cases.append((Path(filename).stem, ['node', '-e', source], marker + '\n'))
    return cases


def record_manifest(report, path):
    """Promote only this passing Windows proof for the same exported bytes."""
    if not report['passed'] or not path.is_file():
        return
    manifest = json.loads(path.read_text())
    if manifest.get('engine_distribution') != 'official' or manifest.get('sha256') != report['artifact_sha256']:
        return
    platforms = manifest.setdefault('verified_platforms', [])
    if 'windows-x86_64' not in platforms:
        platforms.append('windows-x86_64')
    proof = manifest.setdefault('windows_validation', {})
    proof['scope'] = 'basic runtime; full Deno and Windows ABI conformance is not established'
    proof.setdefault('locations', {})[report['location']] = dict(
        artifact_sha256=report['artifact_sha256'], checks=len(report['runs']), passed=True)
    path.write_text(json.dumps(manifest, indent=2) + '\n')


def exported_metadata():
    """Verify the shipped bytes, including a separately qualified CI export."""
    artifact = ROOT / 'dist/done.com'
    manifest = json.loads((artifact.parent / 'manifest.json').read_text())
    if manifest.get('engine_distribution') != 'official' or manifest.get('engine') != 'quickjs':
        raise ValueError('Export must use official Bellard QuickJS')
    digest = sha256(artifact)
    if digest != manifest['sha256']:
        raise ValueError('Export differs from its manifest')
    loader = ROOT / 'build/toolchains' / ('cosmocc-' + manifest['cosmocc']['version']) / 'bin/ape-x86_64.elf'
    version = subprocess.check_output([str(loader), str(artifact), '--version'], text=True, timeout=30)
    expected = 'quickjs ' + manifest['quickjs']['quickjs']['version'] + ' (Bellard)\n'
    if expected not in version or sha256(artifact) != digest:
        raise ValueError('Export version or hash differs from its official-engine manifest')
    return dict(candidate=str(artifact), candidate_sha256=digest, build_returncode=0, engine_distribution='official',
                runtime_version=dict(stdout=version))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wsl-share', action='store_true', help='also reproduce execution from the WSL network share')
    parser.add_argument('--export', action='store_true', help='verify dist/done.com rather than the local build candidate')
    options = parser.parse_args()
    work = ROOT / 'build/ape-quickjs'
    metadata = exported_metadata() if options.export else json.loads((work / 'result.json').read_text())
    if metadata.get('engine_distribution') != 'official':
        raise ValueError('Windows verification requires official Bellard QuickJS')
    artifact = Path(metadata['candidate'])
    digest = sha256(artifact)
    if metadata['build_returncode'] or digest != metadata['candidate_sha256']:
        raise ValueError('Runtime candidate differs from a successful build')
    with artifact.open('rb') as program:
        if program.read(6) != b'MZqFpD':
            raise ValueError('Runtime candidate is not an APE')
    if not shutil.which('powershell.exe') or not shutil.which('wslpath'):
        raise ValueError('Windows verification currently requires WSL and PowerShell')
    if options.wsl_share:
        parent = work
    else:
        windows_temp = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive',
            '-Command', '$env:TEMP'], cwd='/mnt/c/WINDOWS', text=True).strip()
        parent = Path(subprocess.check_output(['wslpath', '-u', windows_temp], text=True).strip())
    with tempfile.TemporaryDirectory(prefix='done-com-check-', dir=parent) as temporary:
        copy = Path(temporary) / 'done.com'
        shutil.copy2(artifact, copy)
        runs = []
        cache = subprocess.check_output(['wslpath', '-w', str(Path(temporary) / 'cache')], text=True).strip()
        cache = cache.replace('\\', '/')
        if len(cache) >= 3 and cache[1:3] == ':/':
            cache = '/' + cache[0] + cache[2:]
        environment = dict(DENO_DIR=cache, DENO_NO_UPDATE_CHECK='1', NO_COLOR='1')
        cases = runtime_cases(metadata['runtime_version']['stdout'])
        for case, arguments, expected in cases:
            run = run_windows(copy, arguments, environment)
            run['case'] = case
            stdout = (run.get('stdout') or '').replace('\r\n', '\n')
            run['passed'] = bool(run.get('started') and not run.get('timed_out') and
                                 run['runner_returncode'] == 0 and run.get('exit') == 0 and stdout == expected)
            runs.append(run)
            if not run['passed']:
                break
        unchanged = sha256(artifact) == digest and sha256(copy) == digest
    report = dict(platform='windows', artifact_sha256=digest, unchanged=unchanged,
                  artifact_source='export' if options.export else 'local-build',
                  location='wsl-share' if options.wsl_share else 'windows-local',
                  runs=runs, fresh_cache=True,
                  passed=unchanged and len(runs) == len(cases) and all(x['passed'] for x in runs))
    name = ('windows-export-' if options.export else 'windows-') + ('share-' if options.wsl_share else '') + 'validation.json'
    (work / name).write_text(json.dumps(report, indent=2) + '\n')
    record_manifest(report, ROOT / 'dist/manifest.json')
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Windows runtime verification failed: ' + str(error), file=sys.stderr)
        sys.exit(1)
