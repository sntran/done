'use strict';
const assert = require('node:assert/strict');
const zlib = require('node:zlib');
const groups = [
  [[zlib.createGzip, zlib.createInflate], [0, 2, 4, 5], [-1, 6, 100]],
  [[zlib.createBrotliCompress, zlib.createBrotliDecompress], [0, 1, 2, 3], [-1, 4, 5, 100]],
  [[zlib.createZstdCompress, zlib.createZstdDecompress], [0, 1, 2], [-1, 3, 100]],
];
for (const [factories, valid, invalid] of groups) {
  for (const factory of factories) {
    for (const kind of invalid) {
      const stream = factory();
      try { assert.throws(() => stream.flush(kind), { code: 'ERR_OUT_OF_RANGE', name: 'RangeError' }); }
      finally { stream.destroy(); }
    }
    for (const kind of [null, 'bad', {}]) {
      const stream = factory();
      try { assert.throws(() => stream.flush(kind), { code: 'ERR_INVALID_ARG_TYPE', name: 'TypeError' }); }
      finally { stream.destroy(); }
    }
    for (const kind of [...valid, undefined, NaN]) {
      const stream = factory();
      stream.on('error', () => {});
      try { stream.flush(kind); }
      finally { stream.destroy(); }
    }
  }
}
console.log('NODE_ZLIB_CONTRACT_PASS');
