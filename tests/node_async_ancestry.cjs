'use strict';

// B1 diagnostic. Keep out of the required passing fixtures until B2 repairs it.
const assert = require('node:assert/strict');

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
  console.log(JSON.stringify(result));
  assert.deepEqual(result, {
    alpha: { leaf: true, caller: true, outer: true, foreign: false },
    beta: { leaf: true, caller: true, foreign: false },
    unrelatedHasAwaiter: false,
    synchronous: { present: true, markedAsync: false },
    bounded: { length: 1, leaf: true },
  });
}

main().catch(error => { console.error(error); process.exitCode = 1; });
