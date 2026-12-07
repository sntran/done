'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
(async () => {
 const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'done-write-validation-'));
 try {
  for (const method of ['writeFile', 'appendFile']) {
   for (const invalid of [false, 5, {}, null, undefined]) {
    const file = path.join(directory, method + '-new');
    await assert.rejects(fs.promises[method](file, invalid), {code: 'ERR_INVALID_ARG_TYPE'});
    assert.equal(fs.existsSync(file), false);
    const existing = path.join(directory, method + '-existing');
    fs.writeFileSync(existing, 'unchanged');
    await assert.rejects(fs.promises[method](existing, invalid), {code: 'ERR_INVALID_ARG_TYPE'});
    assert.equal(fs.readFileSync(existing, 'utf8'), 'unchanged');
   }
   for (const [data, options, code] of [
    ['a', {encoding: 'invalid'}, 'ERR_INVALID_ARG_VALUE'],
    [Buffer.from('a'), {encoding: 'invalid'}, 'ERR_INVALID_ARG_VALUE'],
    ['a', {flush: 'invalid'}, 'ERR_INVALID_ARG_TYPE'],
    ['a', 5, 'ERR_INVALID_ARG_TYPE'],
   ]) {
    const file = path.join(directory, method + '-options');
    await assert.rejects(fs.promises[method](file, data, options), {code});
    assert.equal(fs.existsSync(file), false);
   }
  }
  const chunks = path.join(directory, 'chunks');
  await fs.promises.writeFile(chunks, (async function*() {yield 'first';yield Buffer.from('-second');})());
  assert.equal(fs.readFileSync(chunks, 'utf8'), 'first-second');
  console.log('NODE_WRITE_VALIDATION_PASS');
 } finally {fs.rmSync(directory, {recursive: true, force: true});}
})().catch(error => {console.error(error);process.exitCode = 1;});
