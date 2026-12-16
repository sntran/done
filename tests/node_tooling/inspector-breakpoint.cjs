const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');

function breakpointTarget() {
  const value = 40;
  console.log(value + 2); // requested breakpoint, zero-based line 5
}

if (process.argv[2] === 'target') {
  process.stdin.once('data', breakpointTarget);
} else {
  const withDebugger = require('./debugger-session.cjs');
  withDebugger('--inspect', __filename, async ({ child, post, event, waitFor, getStdout }) => {
    await post('Debugger.enable');
    const url = pathToFileURL(__filename).href;
    const breakpoint = await post('Debugger.setBreakpointByUrl', { url, lineNumber: 5 });
    assert.ok(breakpoint?.breakpointId, `no breakpoint id: ${JSON.stringify(breakpoint)}`);
    assert.equal(breakpoint.locations?.[0]?.lineNumber, 5, `wrong location: ${JSON.stringify(breakpoint)}`);
    child.stdin.end('go');
    const paused = await event('Debugger.paused');
    assert.ok(paused.hitBreakpoints.includes(breakpoint.breakpointId), JSON.stringify(paused));
    const frame = paused.callFrames?.[0];
    assert.equal(frame?.functionName, 'breakpointTarget');
    assert.equal(frame.location.lineNumber, 5);
    assert.equal(getStdout(), '', 'target printed before breakpoint resume');
    await post('Debugger.resume');
    await waitFor(() => getStdout().includes('42'), 'stdout after breakpoint resume');
    return { breakpointId: breakpoint.breakpointId, functionName: frame.functionName, line: 6 };
  }).catch(error => { console.error(error); process.exitCode = 1; });
}
