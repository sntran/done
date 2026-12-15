import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = mkdtempSync(join(process.cwd(), 'resolution fixture '));
try {
  const pkg = join(root, 'node_modules', 'local-resolution');
  mkdirSync(pkg, { recursive: true });
  writeFileSync(join(pkg, 'package.json'), JSON.stringify({
    name: 'local-resolution',
    exports: { '.': './public.mjs' },
  }));
  writeFileSync(join(pkg, 'public.mjs'), 'export const answer = 42;');
  writeFileSync(join(pkg, 'private.mjs'), 'export default false;');
  writeFileSync(join(root, 'link.mjs'), "import { missing } from 'local-resolution';");
  writeFileSync(join(root, 'entry.mjs'), `
    export const load = specifier => import(specifier);
    export const privateImport = () => import('local-resolution/private.mjs');
  `);
  const { load, privateImport } = await import(pathToFileURL(join(root, 'entry.mjs')).href);
  assert.equal((await load('local-resolution')).answer, 42);
  const denied = { code: 'ERR_PACKAGE_PATH_NOT_EXPORTED' };
  await assert.rejects(privateImport(), denied);
  await assert.rejects(load('local-resolution/private.mjs'), denied);
  await assert.rejects(load('./missing.mjs'), { code: 'ERR_MODULE_NOT_FOUND' });
  await assert.rejects(load('./link.mjs'), error =>
    error instanceof SyntaxError && !Object.hasOwn(error, 'code'));
} finally {
  rmSync(root, { recursive: true, force: true });
}
console.log('NODE_IMPORT_RESOLUTION_PASS');
