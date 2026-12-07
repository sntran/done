'use strict';
globalThis.NODE_ARRAY_FROM_ASYNC_PASS = false;
(async () => {
  const check = (ok, label) => { if (!ok) throw Error(label); };
  const equal = (a, b, label) => check(JSON.stringify(a) === JSON.stringify(b), label);
  check(Array.fromAsync.name === 'fromAsync' && Array.fromAsync.length === 1, 'builtin metadata');
  check(!Object.getOwnPropertyDescriptor(Array, 'fromAsync').enumerable, 'non-enumerable builtin');
  let constructed = false;
  try { new Array.fromAsync([]); } catch (error) { constructed = error instanceof TypeError; }
  check(constructed, 'fromAsync is not a constructor');
  equal(await Array.fromAsync([Promise.resolve(2), 3], async function (value, index) {
    check(this.answer === 40, 'mapper receiver');
    return value + index + this.answer;
  }, { answer: 40 }), [42, 44], 'sync promises and async mapper');
  equal(await Array.fromAsync({ length: 3, 0: Promise.resolve(1), 2: 3 }), [1, undefined, 3], 'array-like values and holes');
  const yielded = Promise.resolve(42);
  const asyncValues = () => ({
    [Symbol.asyncIterator]() { return this; },
    next() { return Promise.resolve(this.done ? { done: true } : (this.done = true, { value: yielded, done: false })); },
  });
  const result = await Array.fromAsync(asyncValues());
  check(result[0] === yielded, 'async iterator values are not implicitly awaited');
  equal(await Array.fromAsync(asyncValues(), async value => (await value) + 1), [43], 'mapped async iterator values');
  const events = [];
  const error = Error('mapper failed');
  const iterable = {
    [Symbol.asyncIterator]() { return this; },
    async next() { events.push('next'); return { value: 1, done: false }; },
    async return() { await Promise.resolve(); events.push('closed'); return { done: true }; },
  };
  let failure;
  try { await Array.fromAsync(iterable, () => { events.push('map'); throw error; }); } catch (caught) { failure = caught; }
  check(failure === error, 'mapper error is preserved after close');
  equal(events, ['next', 'map', 'closed'], 'mapper rejection awaits iterator close');
  class Collection { constructor(length) { this.initialLength = length; } }
  const collection = await Array.fromAsync.call(Collection, { length: 2, 0: 4, 1: 5 });
  check(collection instanceof Collection && collection.initialLength === 2 && collection.length === 2 && collection[1] === 5, 'generic constructor');
  const fallback = await Array.fromAsync.call(() => {}, [1, 2]);
  check(Array.isArray(fallback), 'non-constructor receiver uses intrinsic Array');
  let invalid;
  try { await Array.fromAsync(null); } catch (error) { invalid = error; }
  check(invalid instanceof TypeError, 'null input rejects');
  if (typeof require === 'function') {
    const { Worker } = require('node:worker_threads');
    const { once } = require('node:events');
    const worker = new Worker("Array.fromAsync([Promise.resolve(42)]).then(value=>require('node:worker_threads').parentPort.postMessage(value));", { eval: true });
    try { equal((await once(worker, 'message'))[0], [42], 'worker realm builtin'); }
    finally { await worker.terminate(); }
  }
  globalThis.NODE_ARRAY_FROM_ASYNC_PASS = true;
  if (typeof console !== 'undefined') console.log('NODE_ARRAY_FROM_ASYNC_PASS');
})().catch(error => {
  globalThis.NODE_ARRAY_FROM_ASYNC_ERROR = String(error.stack || error);
  if (typeof console !== 'undefined') console.error(error);
  if (typeof process !== 'undefined') process.exitCode = 1;
});
