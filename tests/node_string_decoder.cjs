'use strict';
const assert = require('node:assert/strict');
const { StringDecoder } = require('node:string_decoder');
// Check code units as well as display text: UTF-16 permits lone surrogates.
const samples = ['', 'a\0b', '\u00ff', '\u0100', '\ud83d', '\udc4d', '\ud83d\udc4d', 'a\ud83db\udc4dc'];
for (const text of samples) {
  const encoded = Buffer.from(text, 'utf16le');
  assert.equal(encoded.toString('utf16le'), text);
  assert.equal(encoded.toString('utf16le').length, text.length);
  for (let i = 0; i <= encoded.length; i++) {
    const decoder = new StringDecoder('utf16le');
    assert.equal(decoder.write(encoded.subarray(0, i)) + decoder.end(encoded.subarray(i)), text);
  }
}
for (const [parts, expected] of [
  [[[0x3d, 0xd8], [0x4d, 0xdc]], ['', '\ud83d\udc4d', '']],
  [[[0x3d, 0xd8, 0x4d], [0xdc]], ['\ud83d', '\udc4d', '']],
  [[[0x3d], [0xd8, 0x4d, 0xdc]], ['', '\ud83d\udc4d', '']],
  [[[0x3d, 0xd8]], ['', '\ud83d']],
  [[[0x3d]], ['', '']],
]) {
  const decoder = new StringDecoder('utf16le');
  assert.deepEqual([...parts.map(part => decoder.write(Buffer.from(part))), decoder.end()], expected);
}
for (const encoding of ['utf8', 'utf16le', 'base64', 'base64url']) {
  const bytes = Buffer.from('hello \u00e9 \ud83d\udc4d');
  for (let i = 0; i <= bytes.length; i++) {
    const decoder = new StringDecoder(encoding);
    assert.equal(decoder.write(bytes.subarray(0, i)) + decoder.end(bytes.subarray(i)), bytes.toString(encoding));
  }
}
console.log('NODE_STRING_DECODER_PASS');
