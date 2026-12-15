import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

console.log(JSON.stringify({
  sha256: createHash('sha256').update(readFileSync(process.execPath)).digest('hex'),
  args: process.argv.slice(2),
  execPath: process.execPath,
}));
