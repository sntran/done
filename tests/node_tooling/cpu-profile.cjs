const assert = require('node:assert/strict');
const { Session } = require('node:inspector/promises');

function c5ProfileWork() {
  const end = performance.now() + 140;
  let iterations = 0;
  while (performance.now() < end) iterations++;
  return iterations;
}

async function main() {
  console.error('cpu profile: create session');
  const session = new Session();
  session.connect();
  try {
    console.error('cpu profile: enable');
    await session.post('Profiler.enable');
    console.error('cpu profile: set interval');
    await session.post('Profiler.setSamplingInterval', { interval: 1000 });
    console.error('cpu profile: start');
    await session.post('Profiler.start');
    console.error('cpu profile: execute workload');
    const iterations = c5ProfileWork();
    assert.ok(iterations > 0);
    console.error('cpu profile: stop');
    const { profile } = await session.post('Profiler.stop');
    assert.ok(profile.endTime > profile.startTime);
    const frameNodes = profile.nodes.filter(node => node.callFrame.functionName === 'c5ProfileWork');
    const nodeIds = new Set(frameNodes.map(node => node.id));
    const sampleCount = profile.samples?.filter(sample => nodeIds.has(sample)).length;
    assert.ok(sampleCount > 0, `no executed-workload samples: nodes=${profile.nodes.length}, workloadNodes=${frameNodes.length}, samples=${profile.samples?.length}`);
    assert.equal(profile.samples.length, profile.timeDeltas.length);
    console.log(JSON.stringify({ frame: 'c5ProfileWork', sampleCount, iterations }));
  } finally {
    session.disconnect();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
