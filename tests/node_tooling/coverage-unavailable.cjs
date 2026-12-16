'use strict';

// dOne-only fallback contract. A diagnostic is not a coverage result.
const assert = require('node:assert/strict');
const { Session } = require('node:inspector/promises');

async function check() {
  const session = new Session();
  session.connect();
  try {
    await session.post('Profiler.enable');
    for (const action of ['start', 'take', 'stop']) {
      await assert.rejects(session.post('Profiler.' + action + 'PreciseCoverage'), {
        code: 'ERR_INSPECTOR_COMMAND',
        message: /Precise coverage is unavailable on official QuickJS/,
      });
    }
    await session.post('Profiler.disable');
    const { result } = await session.post('Runtime.evaluate', { expression: '6 * 7' });
    assert.equal(result.value, 42);
    console.log('COVERAGE_UNAVAILABLE_HANDLED');
  } finally {
    session.disconnect();
  }
}

check().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
