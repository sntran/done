const assert = require('node:assert/strict');
const { Session } = require('node:inspector/promises');

async function main() {
  const session = new Session();
  session.connect();
  try {
    await session.post('Profiler.enable');
    await session.post('Profiler.startPreciseCoverage', { callCount: true, detailed: true });
    const value = eval(`function c5Covered(n) {
  if (n === 0) return 9001;
  return n * 2;
}
function c5NotCovered() { return -1; }
c5Covered(10) + c5Covered(11)
//# sourceURL=c5-precise-coverage.js`);
    assert.equal(value, 42);
    const { result } = await session.post('Profiler.takePreciseCoverage');
    const script = result.find(item => item.url.endsWith('c5-precise-coverage.js'));
    assert.ok(script, `missing evaluated script in ${result.length} script results`);
    const covered = script.functions.find(fn => fn.functionName === 'c5Covered');
    const notCovered = script.functions.find(fn => fn.functionName === 'c5NotCovered');
    assert.equal(covered?.ranges[0]?.count, 2, JSON.stringify(covered));
    assert.equal(notCovered?.ranges[0]?.count, 0, JSON.stringify(notCovered));
    assert.ok(covered.ranges.slice(1).some(range => range.count === 0 && range.endOffset > range.startOffset),
      `missing untaken branch: ${JSON.stringify(covered)}`);
    await session.post('Profiler.stopPreciseCoverage');
    console.log(JSON.stringify({ url: script.url, covered: covered.ranges, notCovered: notCovered.ranges, value }));
  } finally {
    session.disconnect();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
