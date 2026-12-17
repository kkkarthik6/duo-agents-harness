import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../web/task-map.js', import.meta.url), 'utf8');
const { renderTaskMap, reportedActivity, stageHighlights } = await import('data:text/javascript,' + encodeURIComponent(source));

class Element {
  children = [];
  dataset = {};
  classList = {add() {}};
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener() {}
  setAttribute() {}
  text() { return [this.textContent, ...this.children.map(child => child.text())].filter(Boolean).join('\n'); }
}

test('run map shows the latest outcome, earlier reviews and waiting dependencies', () => {
  const root = new Element();
  globalThis.document = {querySelector:() => ({}), createElement:() => new Element()};
  try {
    const options = {runId:'run', globalGoal:'Deliver the export tool', currentGoal:'3. Prepare independent checks', contributions:[
      {kind:'critique', n:2, outcomes:{Save:'Retry failed.'}},
      {kind:'critique', n:4, outcomes:{Save:'Retry passed.'}, next:'Verify reopening.'}
    ], packages:[
      {id:'P2', title:'Import', status:'blocked', retry:'Input arrives'},
      {id:'P4', title:'Export', status:'pending', depends:['P2']}
    ]};
    renderTaskMap(root, {nodes:[]}, options);
    const [summary, history] = root.text().split('Build review history');
    assert.match(summary, /Global goal.*Deliver the export tool.*Current goal.*3. Prepare independent checks/s);
    assert.match(summary, /Save · Retry passed/);
    assert.doesNotMatch(summary, /Retry failed/);
    assert.match(summary, /Waiting on P2/);
    assert.match(history, /Review 2.*Retry failed/s);
    assert.match(history, /Review 4.*Verify reopening/s);
    renderTaskMap(root, {nodes:[]}, {runId:'quick', contributions:[
      {kind:'build', n:1, summary:'Added save button.'}
    ]});
    assert.match(root.text(), /Builder reported · Added save button/);
    assert.doesNotMatch(root.text(), /Retry passed/);
  } finally {
    delete globalThis.document;
  }
});

test('task images appear on their node and in the selected task details', () => {
  const root = new Element();
  const all = node => [node, ...node.children.flatMap(all)];
  globalThis.document = {querySelector:() => ({}), createElement:tag => {
    const el = new Element(); el.tag = tag; el.setAttribute = () => {}; return el;
  }};
  try {
    const graph = {nodes:[{id:'art', title:'Reading list', outputs:[]},
      {id:'text', title:'Notes', outputs:[{path:'notes.md'}]}]};
    const options = {runId:'trial', imageUrl:path => '/api/task-image?' + new URLSearchParams({id:'trial', path})};
    renderTaskMap(root, graph, options);
    all(root).find(el => el.dataset.task === 'art').onclick();
    assert.equal(all(root).filter(el => el.tag === 'img').length, 0);
    graph.nodes[0].outputs.push({path:'draft #2.PNG'});
    renderTaskMap(root, graph, options);
    assert.equal(all(root).filter(el => el.tag === 'img').length, 2);
    const preview = all(root.children[0]).find(el => el.tag === 'img');
    assert.equal(preview.src, '/api/task-image?id=trial&path=draft+%232.PNG');
    all(root).find(el => el.dataset.task === 'text').onclick();
    assert.match(root.text(), /Images.*draft #2.PNG/s);
    graph.nodes[0].outputs.push({path:'References/source.png'}, {path:'Proposed design/original.png'},
      {path:'Build screenshots/play.png'});
    const sections = () => root.children[0].children[1].children;
    renderTaskMap(root, graph, options);
    assert.equal(sections()[0].dataset.section, 'nodes');
    assert.equal(sections()[1].children[0].textContent, 'Build screenshots');
    assert.match(sections()[1].text(), /play.png/);
    assert.match(sections()[2].text(), /Proposed design.*original.png/s);
    assert.match(sections()[3].text(), /References.*source.png/s);
    const cover = all(sections()[0]).find(el => el.tag === 'img');
    assert.equal(cover.src, options.imageUrl('Build screenshots/play.png'));
    options.buildShots = [{path:'round-2.png', url:'/api/shot?id=trial&f=round-2.png', project:'Round 2'}];
    renderTaskMap(root, graph, options);
    assert.match(sections()[1].text(), /round-2.png.*Round 2/s);
    assert.equal(all(sections()[1]).find(el => el.tag === 'img').src, options.buildShots[0].url);
  } finally { delete globalThis.document; }
});

test('each assignment shows its own input and result, including unfinished work', () => {
  globalThis.document = {querySelector:()=>({}), createElement:()=>new Element()};
  try {
    const root = new Element();
    const activity = reportedActivity('The worker downloaded source.pdf. No training was run.');
    const assignments = [
      {turn:1, role:'build', specification:'Fetch the source paper.', reply:'/run/one.md'},
      {turn:2, role:'critique', specification:'Review the source notes.', model:'review-model'}
    ];
    renderTaskMap(root, {nodes:[{id:'T', title:'Research', assignments}]}, {
      runId:'example', turnModels:{1:'build-model'}, stageReplies:[
        {task:'T',n:1,file:'one.md',result:'Saved the paper.',outputs:['source.pdf'],activity}
      ]
    });
    const [current, earlier] = root.text().split('Earlier stages (1)');
    assert.match(current,/review-model.*Assigned:.*Review the source notes.*No finished reply recorded/s);
    assert.doesNotMatch(current,/Saved the paper/);
    assert.match(earlier,/build-model.*Fetch the source.*Saved the paper.*downloaded source.pdf.*No training was run/s);
  } finally { delete globalThis.document; }
});

test('stage highlights prefer work and findings over a long file inventory', () => {
  const report = '# Delivered\n' + '- [Report](report.md)\n'.repeat(200) +
    '## Changes\n- Mapped all eight fields to sources.\n- Verified 18 claims.\nNext: Independently review the evidence.';
  assert.deepEqual(stageHighlights(report).map(f=>f.text), [
    'Mapped all eight fields to sources.', 'Verified 18 claims.', 'Independently review the evidence.'
  ]);
  assert.deepEqual(stageHighlights('- Stage input: 18 disputed claims.\n- Stage result: Two need stronger evidence.'),
    [{label:'input',text:'18 disputed claims.'},{label:'result',text:'Two need stronger evidence.'}]);
});

test('active stages show progress from the current assignment only', () => {
  globalThis.document = {querySelector:()=>({}), createElement:()=>new Element()};
  try {
    const root = new Element();
    renderTaskMap(root, {nodes:[{id:'T',assignments:[{turn:9,time:10,specification:'Check the evidence.'}]}],
      progress:[{node:'T',time:8,text:'Previous turn.'},{node:'T',time:12,text:'Checked six of eight claims.'}]},
      {runId:'live',pendingActivity:[{n:9,task:'T',now:'Reading the paper.'}]});
    assert.match(root.text(),/Latest update:.*Checked six of eight claims/s);
    assert.doesNotMatch(root.text(),/Previous turn|No finished reply/);
  } finally { delete globalThis.document; }
});
