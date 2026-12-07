'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
(async () => {
 const root = fs.mkdtempSync(path.join(os.tmpdir(), 'done-dir-'));
 try {
  for (const name of ['one', 'two', 'three']) fs.writeFileSync(path.join(root,name), name);
  const invalid = Object.getOwnPropertyDescriptor(fs.Dir.prototype, 'path').get;
  for (const value of [fs.Dir.prototype, {}]) assert.throws(() => invalid.call(value), {code:'ERR_INVALID_THIS'});
  assert.throws(() => invalid.call(null), TypeError);
  for (const bufferSize of [null,0,-1,0.5]) assert.throws(() => fs.opendirSync(root,{bufferSize}));
  const mixed = fs.opendirSync(root);
  const entries = [mixed.readSync().name, (await mixed.read()).name, mixed.readSync().name];
  assert.equal(new Set(entries).size, 3);
  assert.equal(await mixed.read(), null);
  mixed.closeSync();
  assert.throws(() => mixed.closeSync(), {code:'ERR_DIR_CLOSED'});
  await assert.rejects(mixed.close(), {code:'ERR_DIR_CLOSED'});
  mixed[Symbol.dispose]();
  await mixed[Symbol.asyncDispose]();
  const queued = await fs.promises.opendir(root);
  const first = queued.read(), second = queued.read();
  assert.throws(() => queued.readSync(), {code:'ERR_DIR_CONCURRENT_OPERATION'});
  assert.throws(() => queued.closeSync(), {code:'ERR_DIR_CONCURRENT_OPERATION'});
  const close = queued.close();
  const values = await Promise.all([first,second]);
  assert.notEqual(values[0].name, values[1].name);
  await close;
  await assert.rejects(queued.read(), {code:'ERR_DIR_CLOSED'});
  let synchronous = true;
  await new Promise((resolve,reject) => {
   const result = fs.opendir(root, (error, dir) => {
    if (error) return reject(error);
    try {assert.equal(synchronous,false);assert.equal(dir.close(err => err ? reject(err) : resolve()),undefined);}
    catch(error){reject(error);}
   });
   assert.equal(result, undefined); synchronous=false;
  });
  const early = await fs.promises.opendir(root);
  for await (const entry of early) {break;}
  await assert.rejects(early.read(), {code:'ERR_DIR_CLOSED'});
  const buffer = fs.opendirSync(root,{encoding:'buffer'});
  assert.ok(Buffer.isBuffer(buffer.readSync().name));buffer.closeSync();
  fs.mkdirSync(path.join(root,'child'));
  fs.writeFileSync(path.join(root,'child','leaf'),'leaf');
  const all = [];
  for await (const entry of await fs.promises.opendir(root,{recursive:true})) {
   all.push(path.relative(root,path.join(entry.parentPath,entry.name)));
  }
  assert.deepEqual(all.sort(),['child','child/leaf','one','three','two']);
  console.log('NODE_DIRECTORY_PASS');
 } finally {fs.rmSync(root,{recursive:true,force:true});}
})().catch(error => {console.error(error);process.exitCode=1;});
