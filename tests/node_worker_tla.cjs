'use strict';
const assert = require('node:assert/strict');
const { Worker } = require('node:worker_threads');
const { once } = require('node:events');
async function exiting(source, expected) {
  const worker = new Worker(new URL('data:text/javascript,' + encodeURIComponent(source)));
  let timer;
  try {
    const [code] = await Promise.race([once(worker, 'exit'), new Promise((_, reject) => { timer = setTimeout(() => reject(Error('idle worker did not exit')), 5000); })]);
    assert.equal(code, expected);
  } finally { clearTimeout(timer); await worker.terminate(); }
}
async function main() {
  // User-controlled error text must not be mistaken for the engine's
  // stalled-module signal, including after asynchronous evaluation.
  for (const source of [
    "throw new Error('Top-level await promise never resolved');",
    "await Promise.resolve();throw new Error('Top-level await promise never resolved');",
  ]) {
    const failed = new Worker(new URL('data:text/javascript,' + encodeURIComponent(source)));
    const errors = [];
    failed.on('error', error => errors.push(error));
    assert.equal(await new Promise(resolve => failed.once('exit', resolve)), 1);
    assert.equal(errors.length, 1);
    assert.equal(errors[0].message, 'Top-level await promise never resolved');
  }
  await exiting('export {};', 0);
  await exiting('await Promise.resolve();', 0);
  await exiting('await new Promise(resolve=>setTimeout(resolve,10));', 0);
  await exiting('await new Promise(()=>{});', 13);
  await exiting("import process from 'node:process';process.exitCode=7;await new Promise(()=>{});", 7);
  await exiting("import process from 'node:process';process.exitCode=0;await new Promise(()=>{});", 13);
  await exiting('await new Promise(resolve=>setTimeout(resolve,500).unref());', 13);
  await exiting("import {parentPort} from 'node:worker_threads';parentPort.on('message',()=>{});parentPort.unref();await new Promise(()=>{});", 13);
  const worker = new Worker(new URL('data:text/javascript,' + encodeURIComponent("import {parentPort} from 'node:worker_threads';const data=await new Promise(resolve=>{parentPort.once('message',resolve);parentPort.postMessage('ready');});parentPort.postMessage(data);")));
  let timer;
  try {
    const [ready] = await Promise.race([once(worker, 'message'), new Promise((_, reject)=>{timer=setTimeout(()=>reject(Error('refed worker did not get ready')),5000);})]);
    assert.equal(ready, 'ready');
    const message = once(worker, 'message');
    const exit = once(worker, 'exit');
    worker.postMessage(42);
    assert.equal((await message)[0], 42);
    assert.equal((await exit)[0], 0);
  } finally {clearTimeout(timer);await worker.terminate();}
  console.log('NODE_WORKER_TLA_PASS');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
