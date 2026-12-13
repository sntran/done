'use strict';
const assert = require('node:assert/strict');
const { styleText } = require('node:util');
const options = { validateStream: false };
for (const [hex, rgb] of [['#fc0','255;204;0'],['#aAbBcC','170;187;204'],['#000','0;0;0'],['#ffffff','255;255;255']]) {
  assert.equal(styleText(hex, 'text', options), `\x1b[38;2;${rgb}mtext\x1b[39m`);
}
assert.equal(styleText(['bold','#f00'],'text', options), '\x1b[1m\x1b[38;2;255;0;0mtext\x1b[39m\x1b[22m');
assert.equal(styleText(['none','#f00','#0f0'],'text', options), '\x1b[38;2;255;0;0m\x1b[38;2;0;255;0mtext\x1b[39m\x1b[39m');
const inner = styleText('#00f', 'inner', options);
assert.equal(styleText('#f00', `before${inner}after`, options), '\x1b[38;2;255;0;0mbefore\x1b[38;2;0;0;255minner\x1b[38;2;255;0;0mafter\x1b[39m');
for (const bad of ['#', '#ggg', '#abcd', '#abcde', '#abcdefg', '#fff\n']) {
  assert.throws(() => styleText(bad, 'text', options), { code: 'ERR_INVALID_ARG_VALUE', message: /must be a valid hex color/ });
}
assert.throws(() => styleText(['bold','#xyz'],'text',options), { code: 'ERR_INVALID_ARG_VALUE' });
console.log('NODE_STYLE_TEXT_PASS');
