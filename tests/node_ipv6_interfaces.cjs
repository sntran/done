'use strict';
const assert = require('node:assert/strict');
const { networkInterfaces } = require('node:os');
const net = require('node:net');
const { once } = require('node:events');

async function main() {
  const server = net.createServer(socket => socket.end('loopback'));
  server.listen(0, '::1');
  try {
    await once(server, 'listening');
    const addresses = Object.values(networkInterfaces()).flat();
    const loopback = addresses.filter(row => row.address === '::1');
    assert.equal(loopback.length, 1);
    assert.equal(loopback[0].family, 'IPv6');
    assert.equal(loopback[0].internal, true);
    assert.equal(loopback[0].scopeid, 0);
    assert.equal(loopback[0].cidr, '::1/128');
    assert.equal(loopback[0].netmask, 'ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff');
    const client = net.connect(server.address().port, loopback[0].address);
    let body = '';
    client.on('data', bytes => { body += bytes; });
    await once(client, 'end');
    assert.equal(body, 'loopback');
  } finally {
    server.close();
  }
  console.log('NODE_IPV6_INTERFACES_PASS');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
