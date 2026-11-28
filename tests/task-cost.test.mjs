import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../web/task-map.js', import.meta.url), 'utf8');
const { renderTaskMap, money, runCostLabel } = await import('data:text/javascript,' + encodeURIComponent(source));

class Element {
  children = [];
  dataset = {};
  classList = {add() {}, remove() {}};
  title = '';
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener() {}
  setAttribute() {}
  remove() {}
  text() { return [this.textContent, ...this.children.map(child => child.text())].filter(Boolean).join('\n'); }
}

test('money shows an approximate amount, a floor for tiny amounts and nothing for no cost', () => {
  assert.equal(money(0.4237), '~$0.42');
  assert.equal(money(0.002), '~<$0.01');
  assert.equal(money(0), '~$0.00');
  assert.equal(money(undefined), '');
});

test('the run total adds the priced task cards', () => {
  const root = new Element();
  globalThis.document = {querySelector: () => ({}), createElement: () => new Element()};
  const node = (id, usd) => ({id, title: id, status: 'completed', outputs: [], assignments: [], cost: usd == null ? undefined : {usd, calls: 2, unpriced: 0}});
  const nodes = [node('A', 0.5), node('B', 1.25), node('C')];
  renderTaskMap(root, {nodes}, {runId: 'cost'});
  const text = root.text();
  assert.equal(runCostLabel(nodes), '~$1.75 (partial)');
  assert.equal(runCostLabel(nodes.slice(0, 2)), '~$1.75');
  assert.match(text, /~\$0\.50/);
  assert.match(text, /~\$1\.25/);
});

test('the cost sits right after the status badge, with a muted placeholder when none is known', () => {
  const root = new Element();
  globalThis.document = {querySelector: () => ({}), createElement: () => new Element()};
  const find = (el, test) => [el, ...el.children.flatMap(child => child.children ? find(child, test) : [])].filter(x => x && test(x));
  renderTaskMap(root, {nodes: [{id: 'A', title: 'A', status: 'completed', outputs: [], assignments: [], cost: {usd: 0.5, calls: 1, unpriced: 0}},
    {id: 'B', title: 'B', status: 'ready', outputs: [], assignments: []}]}, {runId: 'cost2'});
  const rows = find(root, el => el.className === 'taskmap-node-top');
  assert.equal(rows.length, 2);
  for (const row of rows) assert.match(row.children[1].className, /taskmap-cost/);
  assert.equal(rows[0].children[1].textContent, '~$0.50');
  assert.equal(rows[1].children[1].textContent, 'No usage yet');
  assert.match(rows[1].children[1].title, /No usage recorded/);
});

test('cards distinguish a recorded zero, a text estimate and a missing price', () => {
  const root = new Element();
  globalThis.document = {querySelector: () => ({}), createElement: () => new Element()};
  const costs = [{usd: 0, calls: 1}, {usd: 0.15, calls: 2, source: 'text_estimate'}, {usd: 0, calls: 1, unpriced: 1}];
  renderTaskMap(root, {nodes: costs.map((cost, i) => ({id: String(i), cost}))});
  assert.match(root.text(), /~\$0\.00/);
  assert.match(root.text(), /~\$0\.15 est\./);
  assert.match(root.text(), /Price unavailable/);
  assert.equal(runCostLabel(costs.map(cost => ({cost}))), '~$0.15 (partial)');
  assert.equal(runCostLabel([{cost: costs[0]}]), '~$0.00');
  assert.equal(runCostLabel([{cost: costs[2]}]), 'Price unavailable');
  assert.equal(runCostLabel([]), 'No usage yet');
});
