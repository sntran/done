'use strict';

const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');

async function throwAfterAwait(label) {
  await Promise.resolve();
  throw new Error(label);
}

async function alphaCaller() { await throwAfterAwait('alpha'); }
async function betaCaller() { await throwAfterAwait('beta'); }
async function outerAlpha() { await alphaCaller(); }

function synchronousThrow() { throw new Error('sync'); }

function frames(error) {
  return String(error.stack).split('\n').slice(1).map(line => line.trim());
}

function hasFunction(stack, name, asyncFrame = false) {
  const pattern = new RegExp(
    '^at ' + (asyncFrame ? 'async ' : '(?:async )?') + '(?:[^ .()]+\\.)?' + name + '(?: |$)',
  );
  return stack.some(line => pattern.test(line));
}

async function main() {
  let sync;
  try { synchronousThrow(); } catch (error) { sync = frames(error); }

  const [alpha, beta, unrelated] = await Promise.allSettled([
    outerAlpha(),
    betaCaller(),
    Promise.resolve().then(() => { throw new Error('unrelated'); }),
  ]);
  const a = frames(alpha.reason);
  const b = frames(beta.reason);
  const u = frames(unrelated.reason);
  const previousLimit = Error.stackTraceLimit;
  let bounded;
  try {
    Error.stackTraceLimit = 1;
    try { await outerAlpha(); } catch (error) { bounded = frames(error); }
  } finally {
    Error.stackTraceLimit = previousLimit;
  }

  const result = {
    alpha: {
      leaf: hasFunction(a, 'throwAfterAwait'),
      caller: hasFunction(a, 'alphaCaller', true),
      outer: hasFunction(a, 'outerAlpha', true),
      foreign: hasFunction(a, 'betaCaller'),
    },
    beta: {
      leaf: hasFunction(b, 'throwAfterAwait'),
      caller: hasFunction(b, 'betaCaller', true),
      foreign: hasFunction(b, 'alphaCaller') || hasFunction(b, 'outerAlpha'),
    },
    unrelatedHasAwaiter: ['alphaCaller', 'outerAlpha', 'betaCaller'].some(name => hasFunction(u, name)),
    synchronous: {
      present: hasFunction(sync, 'synchronousThrow'),
      markedAsync: hasFunction(sync, 'synchronousThrow', true),
    },
    bounded: { length: bounded.length, leaf: hasFunction(bounded, 'throwAfterAwait') },
  };
  assert.deepEqual(result, {
    alpha: { leaf: true, caller: true, outer: true, foreign: false },
    beta: { leaf: true, caller: true, foreign: false },
    unrelatedHasAwaiter: false,
    synchronous: { present: true, markedAsync: false },
    bounded: { length: 1, leaf: true },
  });

  const previousPrepare = Error.prepareStackTrace;
  try {
    Error.prepareStackTrace = (_error, sites) => sites;
    const [{ reason }] = await Promise.allSettled([outerAlpha()]);
    const leaf = reason.stack.find(site => site.getFunctionName() === 'throwAfterAwait');
    const caller = reason.stack.find(site => site.getFunctionName() === 'alphaCaller');
    assert.equal(leaf.isAsync(), false);
    assert.equal(caller.isAsync(), true);
    assert.equal(caller.getFileName(), __filename);
    const source = readFileSync(__filename, 'utf8').split('\n');
    assert.match(source[caller.getLineNumber() - 1], /await throwAfterAwait\('alpha'\)/);
    assert.ok(caller.getColumnNumber() > 0);

    Error.stackTraceLimit = 2;
    const [limited] = await Promise.allSettled([outerAlpha()]);
    assert.deepEqual(limited.reason.stack.map(site => site.getFunctionName()),
                     ['throwAfterAwait', 'alphaCaller']);
  } finally {
    Error.prepareStackTrace = previousPrepare;
    Error.stackTraceLimit = previousLimit;
  }
  console.log('NODE_ASYNC_ANCESTRY_PASS');
}

main().catch(error => { console.error(error); process.exitCode = 1; });
