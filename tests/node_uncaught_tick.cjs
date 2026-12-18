'use strict';
const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');

if (process.argv[2] === 'child') {
  process.nextTick(() => {
    throw new RangeError('tick failure');
  });
} else {
  const result = spawnSync(process.execPath, [__filename, 'child'], {
    encoding: 'utf8', timeout: 10000,
  });
  assert.ifError(result.error);
  assert.equal(result.status, 1);
  assert.equal(result.stdout, '');
  const lines = result.stderr.trim().split(/[\r\n]+/);
  assert.equal(lines[0], __filename + ':7');
  assert.equal(lines[1].trim(), "throw new RangeError('tick failure');");
  assert.match(lines[2], /^\s*\^$/);
  assert.equal(lines[3], 'RangeError: tick failure');
  assert.ok(lines[4].includes(__filename + ':7:'));
  assert.match(lines[5], /at process\.processTicksAndRejections\b/);
  assert.equal(lines.length, 7);
  // dOne's existing child translator also carries project configuration.
  // Do not reparse a translated child as a standalone Node CLI invocation.
  if (process.argv[2] === '--check-config') {
    const fs = require('node:fs');
    const path = require('node:path');
    const root = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'tick child '));
    try {
      fs.writeFileSync(path.join(root, 'deno.json'), JSON.stringify({
        imports: { '#answer': './answer.mjs' },
      }));
      fs.writeFileSync(path.join(root, 'answer.mjs'), 'export default 42;');
      fs.writeFileSync(path.join(root, 'main.mjs'), 'import n from "#answer"; console.log(n);');
      for (const disabled of ['0', '1']) {
        const configured = spawnSync(process.execPath, ['main.mjs'], {
          cwd: root, encoding: 'utf8', timeout: 10000,
          env: { ...process.env, DENO_DISABLE_NODE_SHIM: disabled },
        });
        assert.ifError(configured.error);
        assert.equal(configured.status, 0, configured.stderr);
        assert.equal(configured.stdout.trim(), '42');
      }
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
  }
  console.log('NODE_UNCAUGHT_TICK_PASS');
}
