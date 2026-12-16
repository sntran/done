import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

const entered = Date.now();
console.log(JSON.stringify({
  entered,
  sha256: createHash('sha256').update(readFileSync(process.execPath)).digest('hex'),
  finished: Date.now(),
  args: process.argv.slice(2),
  execPath: process.execPath,
}));
