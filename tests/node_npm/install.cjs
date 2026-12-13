'use strict';
const { strict: assert } = require('node:assert');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
assert.equal(process.env.npm_lifecycle_event, 'install');
const runtime = createHash('sha256').update(fs.readFileSync(process.execPath)).digest('hex');
fs.writeFileSync('installed-by.txt', runtime + '\n', { flag: 'wx' });
