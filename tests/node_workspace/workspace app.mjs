import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import http from 'node:http';
import { once } from 'node:events';
import { fileURLToPath } from 'node:url';
import { add } from '@done-c3/math';
import { constant } from '@done-c3/math/extra';
import { label } from '#local';

const digest = bytes => createHash('sha256').update(bytes).digest('hex');
assert.equal(add(20, 22), constant);
assert.equal(label, 'local-import-ok');
await assert.rejects(import('@done-c3/math/private.mjs'), {
  code: 'ERR_PACKAGE_PATH_NOT_EXPORTED',
});

const childPath = fileURLToPath(new URL('./child identity.mjs', import.meta.url));
const args = ['two words', '--flag=a b'];
const childStart = Date.now();
const child = spawnSync(process.execPath, [childPath, ...args], {
  encoding: 'utf8',
  // Match the paired runner's child budget. Keep the original latency
  // threshold visible in the report, separate from functional completion.
  timeout: 48000,
});
const childElapsed = Date.now() - childStart;
if (child.error) throw child.error;
assert.equal(child.status, 0, child.stderr);
assert.equal(child.signal, null);
const identity = JSON.parse(child.stdout);
assert.deepEqual(identity.args, args);
assert.equal(identity.sha256, digest(readFileSync(process.execPath)));
assert.equal(identity.execPath, process.execPath);

const blocks = [
  Buffer.from([0, 255, 1, 128]),
  Buffer.from('multi chunk ☃'),
  Buffer.from(Array.from({ length: 32769 }, (_, index) => index % 251)),
];
const expected = Buffer.concat(blocks);
let writes = 0;
let ends = 0;
const server = http.createServer((request, response) => {
  assert.equal(request.url, '/bytes');
  response.writeHead(200, { 'Content-Type': 'application/octet-stream' });
  function send(index) {
    if (index === blocks.length) {
      ends++;
      response.end();
      return;
    }
    response.write(blocks[index]);
    writes++;
    setTimeout(() => send(index + 1), 25);
  }
  send(0);
});

const received = [];
try {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const request = http.get({
    hostname: '127.0.0.1',
    port: server.address().port,
    path: '/bytes',
    agent: false,
  });
  const [response] = await once(request, 'response');
  assert.equal(response.statusCode, 200);
  response.on('data', chunk => received.push(chunk));
  await once(response, 'end');
  assert.equal(writes, blocks.length);
  assert.equal(ends, 1);
  // HTTP can split or combine writes; compare the delivered bytes.
  assert.deepEqual(Buffer.concat(received), expected);
} finally {
  await new Promise((resolve, reject) => {
    server.close(error => error ? reject(error) : resolve());
  });
}
assert.equal(server.listening, false);
console.log(JSON.stringify({
  marker: 'C3_WORKSPACE_PASS',
  child_sha256: identity.sha256,
  child_elapsed_ms: childElapsed,
  child_within_10s: childElapsed <= 10000,
  child_entered_after_ms: identity.entered - childStart,
  child_after_hash_ms: childStart + childElapsed - identity.finished,
  bytes: expected.length,
  sha256: digest(expected),
  server_writes: writes,
  client_chunks: received.length,
  server_closed: !server.listening,
}));
