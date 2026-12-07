'use strict';
globalThis.NODE_ASYNC_ITERATOR_PASS = false;
(async () => {
  const check = (ok, name) => { if (!ok) throw new Error(name); };
  const original = new Error('body');
  const closing = new Error('close');
  let events = [];
  async function* values() {
    try { yield 1; yield 2; }
    finally { await Promise.resolve(); events.push('closed'); }
  }
  for await (const item of values()) { break; }
  check(events.join() === 'closed', 'break waits for generator finally');
  events = [];
  const result = await (async () => {
    for await (const item of values()) { return 42; }
  })();
  check(result === 42 && events.join() === 'closed', 'return retains value after cleanup');
  events = [];
  let caught = false;
  try { for await (const item of values()) { throw original; } }
  catch (error) { caught = error === original; }
  check(caught && events.join() === 'closed', 'throw preserves error and waits for cleanup');

  const iterable = (returnMethod, next = async () => ({value: 1, done: false})) => ({
    [Symbol.asyncIterator]() { return this; }, next, return: returnMethod,
  });
  for (const value of [undefined, null, 1, false, 'primitive']) {
    let rejected = false;
    try { for await (const item of iterable(async () => value)) { break; } }
    catch (error) { rejected = error instanceof TypeError; }
    check(rejected, 'break rejects nonobject return result');
  }
  let rejected = false;
  try { for await (const item of iterable(async () => {throw closing;})) { break; } }
  catch (error) { rejected = error === closing; }
  check(rejected, 'return rejection overrides break');

  for (const method of [() => {throw closing;}, async () => {throw closing;}, () => 1]) {
    caught = false;
    try { for await (const item of iterable(method)) { throw original; } }
    catch (error) { caught = error === original; }
    check(caught, 'body throw overrides closing failure');
  }
  const getterThrows = iterable(undefined);
  Object.defineProperty(getterThrows, 'return', {get() {throw closing;}});
  caught = false;
  try { for await (const item of getterThrows) { throw original; } }
  catch (error) { caught = error === original; }
  check(caught, 'body throw overrides return getter failure');

  let closed = 0;
  const completed = iterable(() => {closed++;return {};}, async () => ({
    done: true,
    get value() { throw new Error('completed value must not be read'); },
  }));
  for await (const item of completed) { throw new Error('completed body'); }
  check(closed === 0, 'natural completion does not close');

  const nextFails = iterable(() => {closed++;return {};}, async () => {throw original;});
  caught = false;
  try { for await (const item of nextFails) {} }
  catch (error) { caught = error === original; }
  check(caught && closed === 0, 'next rejection remains original and does not close');
  caught = false;
  const badDone = iterable(() => {closed++;return {};}, async () => ({get done() {throw original;}}));
  try { for await (const item of badDone) {} }
  catch (error) { caught = error === original; }
  check(caught && closed === 0, 'done getter failure does not close');

  events = [];
  outer: for (let i = 0; i < 2; i++) {
    for await (const item of values()) { continue outer; }
  }
  check(events.length === 2, 'outer continue awaits both inner closes');
  events = [];
  for await (const item of values()) { if (item === 1) continue; break; }
  check(events.length === 1, 'same-loop continue does not close');
  events = [];
  async function* forwarding() {
    for await (const item of values()) { yield item; }
  }
  const forwardingIterator = forwarding();
  await forwardingIterator.next();
  const finished = await forwardingIterator.return('finished');
  check(finished.done && finished.value === 'finished' && events.length === 1,
    'external async generator return awaits inner close');
  events = [];
  for await (const outer of values()) {
    for await (const inner of values()) { break; }
    break;
  }
  check(events.length === 2, 'nested async loops close independently');
  let resolveClose;
  const syncClose = new Promise(resolve => {resolveClose = resolve;});
  const sync = {[Symbol.iterator]() {return this;}, next() {return {value: 1, done: false};},
    return() {return syncClose;}};
  const syncResult = await (async () => {for (const item of sync) {return 17;}})();
  check(syncResult === 17, 'ordinary for-of does not await synchronous return result');
  resolveClose({done: true});

  const noReturn = iterable(undefined);
  for await (const item of noReturn) { break; }
  const nullReturn = iterable(null);
  for await (const item of nullReturn) { break; }
  globalThis.NODE_ASYNC_ITERATOR_PASS = true;
  if (typeof console !== 'undefined') console.log('NODE_ASYNC_ITERATOR_PASS');
})().catch(error => {
  globalThis.NODE_ASYNC_ITERATOR_ERROR = String(error.stack || error);
  if (typeof console !== 'undefined') console.error(error);
  if (typeof process !== 'undefined') process.exitCode = 1;
});
