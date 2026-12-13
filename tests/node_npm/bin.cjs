#!/usr/bin/env node
'use strict';
const { strict: assert } = require('node:assert');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
assert.equal(process.env.npm_lifecycle_event, 'check-bin');
assert.deepEqual(process.argv.slice(2), ['two words', '--flag']);
const runtime = createHash('sha256').update(fs.readFileSync(process.execPath)).digest('hex');
assert.equal(fs.readFileSync(path.join(__dirname, 'installed-by.txt'), 'utf8'), runtime + '\n');
console.log('OFFLINE_NPM_BIN_PASS ' + runtime);
