const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');

async function withDebugger(inspectFlag, filename, exercise) {
  const [command, ...args] = process.argv.slice(2);
  const child = spawn(command, [...args, inspectFlag + '=127.0.0.1:0', filename, 'target'], {
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  let stderr = '';
  let stdout = '';
  const messages = [];
  const closed = new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('close', (code, signal) => resolve({ code, signal }));
  });
  child.stderr.setEncoding('utf8').on('data', data => { stderr += data; });
  child.stdout.setEncoding('utf8').on('data', data => { stdout += data; });
  child.stdin.on('error', () => {});
  let ws;
  let wsError;
  const deadline = Date.now() + 26000;

  async function waitFor(read, description) {
    for (;;) {
      const value = read();
      if (value) return value;
      if (child.exitCode !== null || child.signalCode !== null || wsError || Date.now() > deadline) {
        throw new Error(`No ${description}: child=${child.exitCode}/${child.signalCode}, `
          + `stderr=${stderr.slice(0, 1000)}, last methods=${messages.slice(-8).map(m => m.method || m.id)}`);
      }
      await new Promise(resolve => setTimeout(resolve, 10));
    }
  }

  try {
    const endpoint = await waitFor(() => stderr.match(/ws:\/\/127\.0\.0\.1:\d+\/[a-f0-9-]+/)?.[0], 'loopback inspector endpoint');
    ws = new WebSocket(endpoint);
    ws.addEventListener('error', error => { wsError = error; });
    ws.addEventListener('message', ({ data }) => messages.push(JSON.parse(data)));
    await waitFor(() => ws.readyState === WebSocket.OPEN, 'WebSocket open');
    let nextId = 0;
    const proof = await exercise({
      child,
      getStdout: () => stdout,
      waitFor,
      async post(method, params) {
        const id = ++nextId;
        ws.send(JSON.stringify({ id, method, params }));
        const response = await waitFor(() => messages.find(message => message.id === id), method);
        assert.equal(response.error, undefined, `${method} error: ${JSON.stringify(response.error)}`);
        return response.result;
      },
      event(method, occurrence = 0) {
        return waitFor(() => messages.filter(message => message.method === method)[occurrence]?.params, method);
      },
    });
    ws.close();
    const outcome = await closed;
    assert.deepEqual(outcome, { code: 0, signal: null });
    assert.equal(stdout.trim(), '42');
    console.log(JSON.stringify({ ...proof, stdout: stdout.trim(), ...outcome }));
  } finally {
    ws?.close();
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
    await closed.catch(() => {});
  }
}

module.exports = withDebugger;
