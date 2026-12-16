const assert = require('node:assert/strict');
const { getHeapSnapshot } = require('node:v8');

class C5SnapshotMarker {}
const holder = new C5SnapshotMarker();
holder.c5SnapshotEdge = { value: 42 };
globalThis.c5SnapshotRoot = holder;

async function main() {
  let size = 0;
  const chunks = [];
  for await (const chunk of getHeapSnapshot()) {
    size += chunk.length;
    assert.ok(size <= 32 * 1024 * 1024, 'snapshot exceeds scratch probe budget');
    chunks.push(chunk);
  }
  const { snapshot, nodes, edges, strings } = JSON.parse(Buffer.concat(chunks).toString());
  const nodeFields = snapshot.meta.node_fields;
  const edgeFields = snapshot.meta.edge_fields;
  assert.ok(nodes.length && edges.length && strings.length, 'empty heap graph');
  assert.equal(nodes.length, snapshot.node_count * nodeFields.length);
  assert.equal(edges.length, snapshot.edge_count * edgeFields.length);
  let edgeOffset = 0;
  let found;
  for (let offset = 0; offset < nodes.length; offset += nodeFields.length) {
    const field = name => nodes[offset + nodeFields.indexOf(name)];
    const name = strings[field('name')];
    const type = snapshot.meta.node_types[nodeFields.indexOf('type')][field('type')];
    for (let index = 0; index < field('edge_count'); index++, edgeOffset += edgeFields.length) {
      if (name !== 'C5SnapshotMarker' || type !== 'object') continue;
      const edgeField = name => edges[edgeOffset + edgeFields.indexOf(name)];
      const edgeType = snapshot.meta.edge_types[edgeFields.indexOf('type')][edgeField('type')];
      if (edgeType === 'property' && strings[edgeField('name_or_index')] === 'c5SnapshotEdge') {
        const targetOffset = edgeField('to_node');
        found = snapshot.meta.node_types[nodeFields.indexOf('type')][nodes[targetOffset + nodeFields.indexOf('type')]];
      }
    }
  }
  assert.equal(found, 'object', `missing retained marker edge in ${snapshot.node_count} nodes`);
  assert.equal(holder.c5SnapshotEdge.value, 42);
  console.log(JSON.stringify({ size, nodes: snapshot.node_count, edges: snapshot.edge_count, markerEdgeTargetType: found }));
}
main().catch(error => { console.error(error); process.exitCode = 1; });
