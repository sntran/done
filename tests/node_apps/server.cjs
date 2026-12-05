'use strict';
const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { Readable } = require('node:stream');
const express = require('express');
const interop = require('./interop.mjs');
assert.equal(interop.answer, 42);
assert.equal(typeof interop.default.readFile, 'function');
assert.equal(interop.__esModule, true);
const app = express();
app.use(express.json());
app.get('/hello/:name', (request, response) => {
  response.json({ greeting: `Hello, ${request.params.name}!`, runtime: 'node-compatible' });
});
app.post('/digest', (request, response) => {
  assert.equal(typeof request.body.text, 'string');
  response.json({ sha256: createHash('sha256').update(request.body.text).digest('hex') });
});
app.get('/stream', (_request, response) => {
  Readable.from(['one\n', 'two\n', 'three\n']).pipe(response);
});
let server;
app.post('/shutdown', (_request, response) => {
  response.end('bye');
  server.close((error) => {
    if (error) throw error;
    console.log('closed');
  });
});
server = app.listen(0, '127.0.0.1', () => {
  console.log(JSON.stringify({ port: server.address().port }));
});
