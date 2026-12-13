'use strict';
const assert = require('node:assert/strict');
for (const [source, start, end, expected] of [
  [[1,4],2,8,[0,1,1,2,3,1,2,3]],
  [[0,3],1,7,[0,0,1,2,0,1,2,7]],
  [[0,8],2,8,[0,1,0,1,2,3,4,5]],
]) {
  const bytes = Buffer.from([0,1,2,3,4,5,6,7]);
  const pattern = bytes.subarray(...source);
  assert.equal(bytes.fill(pattern,start,end),bytes);
  assert.deepEqual([...bytes],expected);
}
for (const [value,encoding,expected] of [
  ['a',undefined,'6161616161'],
  ['é','latin1','e9e9e9e9e9'],
  ['é','utf8','c3a9c3a9c3'],
  ['Ž','utf16le','7d017d017d'],
  ['YQ==','base64','6161616161'],
  ['👍','utf8','f09f918df0'],
  [Buffer.from([1,2,3]),undefined,'0102030102'],
]) {
  assert.equal(Buffer.alloc(5).fill(value,encoding).toString('hex'),expected);
}
const pattern=Buffer.from([3,4,5]);
Object.defineProperty(pattern,'constructor',{get(){throw Error('unexpected species access')}});
assert.deepEqual([...Buffer.alloc(8).fill(pattern,1,7)],[0,3,4,5,3,4,5,0]);
let conversions=0;
assert.deepEqual([...Buffer.alloc(4).fill({valueOf(){conversions++;return 257;}})],[1,1,1,1]);
assert.equal(conversions,1);
const large = Buffer.alloc(1024*1024+1,0xaa);
large.fill('abc',1,large.length-1);
assert.deepEqual([...large.subarray(0,8)],[0xaa,97,98,99,97,98,99,97]);
assert.equal(large[large.length-2],99);
assert.equal(large[large.length-1],0xaa);
console.log('NODE_BUFFER_FILL_PASS');
