const assert = require('node:assert/strict');

function checkpoint() {
  const value = 42;
  debugger;
  console.log(value);
}

if (process.argv[2] === 'target') {
  checkpoint();
} else {
  const withDebugger = require('./debugger-session.cjs');
  withDebugger('--inspect-brk', __filename, async ({ post, event, waitFor, getStdout }) => {
    await post('Runtime.enable');
    await post('Debugger.enable');
    await post('Runtime.runIfWaitingForDebugger');
    const entry = await event('Debugger.paused');
    assert.ok(entry.callFrames?.length, `entry frame: ${JSON.stringify(entry)}`);
    await post('Debugger.resume');
    const paused = await event('Debugger.paused', 1);
    const frame = paused.callFrames?.[0];
    assert.ok(frame, `debugger statement frame: ${JSON.stringify(paused)}`);
    assert.equal(frame.functionName, 'checkpoint');
    assert.equal(frame.location.lineNumber, 4);
    assert.equal(getStdout(), '', 'target printed before resume');
    const evaluation = await post('Debugger.evaluateOnCallFrame', {
      callFrameId: frame.callFrameId, expression: 'value', returnByValue: true,
    });
    assert.equal(evaluation.result.value, 42);
    await post('Debugger.resume');
    await waitFor(() => getStdout().includes('42'), 'stdout after debugger resume');
    return { entryFrames: entry.callFrames.length, functionName: frame.functionName, line: 5, localValue: evaluation.result.value };
  }).catch(error => { console.error(error); process.exitCode = 1; });
}
