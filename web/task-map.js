/* Task records in normal document flow. No overlays and no HTML from agent text. */
const roots = new WeakMap();
const labels = {ready:'Ready', working:'Working', reviewing_previous:'Reviewing previous task',
  partial:'Partial', completed:'Complete', stage_completed:'Stage complete', submitted:'Submitted for review',
  needs_work:'Work remains', review_pending:'Review pending'};
const make = (tag, text, className) => {
  const value = document.createElement(tag);
  if (text != null) value.textContent = String(text);
  if (className) value.className = className;
  return value;
};
const isImage = output => /\.(?:png|jpe?g|gif|webp)$/i.test(output.path);
export const money = usd => Number.isFinite(usd) && usd >= 0
  ? (usd > 0 && usd < 0.01 ? '~<$0.01' : '~$' + usd.toFixed(2)) : '';
const priced = cost => cost && cost.calls > (cost.unpriced || 0) && money(cost.usd);
export function runCostLabel(nodes = []) {
  const pricedNodes = nodes.filter(node => priced(node.cost));
  const runCost = pricedNodes.reduce((sum, node) => sum + node.cost.usd, 0);
  const partial = pricedNodes.length < nodes.length || nodes.some(node => node.cost?.unpriced);
  if (pricedNodes.length) return money(runCost) + (partial ? ' (partial)' : '');
  return nodes.some(node => node.cost?.calls) ? 'Price unavailable' : 'No usage yet';
}
const costTitle = cost => (cost.source === 'text_estimate'
  ? 'Estimated from saved prompt and reply lengths. Tool activity and other context are excluded.'
  : `Approximate cost of ${cost.calls} agent call${cost.calls === 1 ? '' : 's'}.`) +
  (cost.unpriced ? ` Missing model price for ${cost.unpriced}.` : '');
const when = value => value ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString() : 'No saved update';

function excerpt(text, limit = 210) {
  const clean = (text || '').replace(/[`*]/g, '').trim();
  if (clean.length <= limit) return clean;
  return clean.slice(0, limit).replace(/\s+\S*$/, '') + '…';
}

export function reportedActivity(text = '') {
  const lines = text.split(/\r?\n/).filter(line => !/^\s*[|#]/.test(line))
    .map(line => line.replace(/^\s*[-*]\s+/, '').trim());
  const sentences = lines.flatMap(line => line.split(/(?<=[.!?])\s+(?=[A-Z`])/));
  return [
    sentences.find(sentence => /\b(?:downloaded|fetched)\b/i.test(sentence)),
    sentences.find(sentence => /\b(?:experiment|experiments|training)\b/i.test(sentence) &&
      /\b(?:ran|started|launched|performed|completed|was run|were run)\b/i.test(sentence))
  ].filter((value,index,all) => value && all.indexOf(value) === index).map(text=>excerpt(text));
}

export function stageHighlights(report = '') {
  const facts = [], explicit = [];
  let section = '', inCode = false;
  for (const raw of report.split(/\r?\n/)) {
    const line = raw.trim();
    if (/^(```|~~~)/.test(line)) { inCode = !inCode; continue; }
    if (inCode || !line || line.startsWith('|')) continue;
    if (line.startsWith('#')) { section = line.replace(/^#+\s*/, '').toLowerCase(); continue; }
    const text = line.replace(/^(?:[-*]\s+|\d+[.)]\s+)/, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/\*\*/g,'');
    const field = /^(Stage input|Stage work|Stage result|Stage remaining):\s*(.+)$/i.exec(text);
    if (field) { explicit.push({label:field[1].toLowerCase().slice(6), text:excerpt(field[2])}); continue; }
    if (/^(?:files?|outputs?|sources|references)$/.test(section) || /^(?:Reviewer|task_type|Patch|Canonical plan|Decision file|Ack|Current product):?\s/i.test(text)) continue;
    const relevant = /\b(?:added|mapped|found|confirmed|checked|compared|verified|corrected|completed|matched|fixed|proposes|tested|failed|passed|reconciled|implemented|downloaded|read|reviewed|identified|still|remain[s]?)\b/i.test(text);
    if (!relevant && !/^(?:result|decision|next|status):/i.test(text)) continue;
    if (/^next:/i.test(text)) { facts.push({label:'remaining',text:excerpt(text.slice(5)),rank:5}); continue; }
    const rank = /^(?:result|decision):/i.test(text) ? 4 : /changes|findings|results|checks performed/.test(section) ? 3 : 1;
    facts.push({label:'reported',text:excerpt(text),rank});
  }
  if (explicit.length) return explicit;
  const results = facts.filter(f=>f.label==='reported').sort((a,b)=>b.rank-a.rank).slice(0,2);
  const next = facts.find(f=>f.label==='remaining');
  return next ? [...results,next] : results;
}

function explainReference(text, references = {}) {
  let first = true;
  return String(text).replace(/\b[CS]\d{3,}\b/g, id => {
    if (!first || !references[id]) return id;
    first = false;
    return id + ' (' + references[id] + ')';
  });
}

function referenceText(text, references) {
  const span = make('span');
  const parts = explainReference(text, references).split(/(\b[CS]\d{3,}\b)/);
  for (const part of parts) {
    const meaning = references?.[part];
    const piece = make(meaning ? 'abbr' : 'span', part);
    if (meaning) piece.title = meaning;
    span.append(piece);
  }
  return span;
}

function stageCard(assignment, node, replies, models, pending, progress, references) {
  const lines = (assignment.specification || node.specification || '').split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const instruction = lines.find(line => line.startsWith('Your task now:'))?.slice(14) ||
    lines.find(line => !/^(?:DUO turn #|#|You are |Your handoff )/i.test(line));
  const path = assignment.reply || '';
  const reply = replies.find(e => (e.task === assignment.task_id || e.task === node.id) &&
    (assignment.turn ? assignment.turn === e.n : path === e.file || path.endsWith('/' + e.file)));
  const turn = assignment.turn || reply?.n || Number(path.match(/reply-(\d+)-[^/]+$/)?.[1]);
  const model = assignment.model || models[turn] || assignment.agent;
  const section = make('span', null, 'taskmap-stage');
  section.append(make('strong', [turn && 'Turn ' + turn, assignment.role?.replaceAll('_',' '), model].filter(Boolean).join(' · ')));
  const list = make('span', null, 'taskmap-stage-facts');
  list.setAttribute('role','list');
  const fact = (label, text) => {
    const row = make('span'); row.setAttribute('role','listitem');
    row.append(make('b', label + ' '), referenceText(text, references)); list.append(row);
  };
  const highlights = reply?.highlights || stageHighlights(reply?.result);
  const assigned = lines.find(line=>/^Required next action:\s*\S/i.test(line))?.replace(/^Required next action:\s*/i,'') || instruction;
  if (!highlights.some(f=>f.label==='input')) fact('Assigned:', excerpt(assigned) || 'No saved assignment.');
  const labels = {input:'Received:',work:'Work reported:',result:'Result reported:',remaining:'Remaining:',reported:'Reported:'};
  for (const item of highlights) fact(labels[item.label], item.text);
  if (reply) {
    if (reply.invalid || reply.verdict) fact('Review:', reply.invalid ? 'Invalid reply' : reply.verdict);
    if (!highlights.length) {
      const prose = (reply.result || '').split(/\r?\n/).find(line=>line.trim() &&
        !/^(?:[#|`]|[-*]?\s*\[|APPROVED|REVISE|task_type:|Reviewer:|Ack:)/i.test(line.trim()) && !line.trim().endsWith(':'));
      fact('Reported:', excerpt(prose) || 'The saved reply lists artifacts without a work summary.');
    }
    for (const activity of reply.activity || []) {
      if (!highlights.some(f=>f.text.includes(activity))) fact('Activity reported:', activity);
    }
  } else {
    const active = pending.find(p=>p.n === turn && (p.task === node.id || p.task === assignment.task_id));
    const update = active && progress.findLast(event=>event.node === node.id && event.time >= assignment.time && event.text);
    if (update) fact('Latest update:',excerpt(update.text));
    else if (active?.now) fact('Latest worker output:',excerpt(active.now));
    else if (active) fact('Now:', 'The worker has the assignment. Waiting for its first activity update.');
    else fact('Result:', 'No finished reply recorded.');
  }
  for (const event of (node.worker_actions || []).filter(event=>assignment.attempt && event.attempt === assignment.attempt).slice(-3)) {
    fact(when(event.time), event.action + ' · ' + event.status);
  }
  section.append(list);
  return section;
}

function styles() {
  if (document.querySelector('link[data-task-map]')) return;
  const link = document.createElement('link'); link.rel = 'stylesheet'; link.dataset.taskMap = '';
  link.href = new URL('./task-map.css', import.meta.url).href; document.head.append(link);
}

/* Full-size viewer. Any image link or thumbnail opens here at its original size; Esc, the backdrop or Close dismisses it. */
export function openLightbox(url, caption) {
  styles();
  document.querySelector('.duo-lightbox')?.remove();
  const overlay = make('div', null, 'duo-lightbox');
  overlay.setAttribute('role', 'dialog'); overlay.setAttribute('aria-modal', 'true'); overlay.setAttribute('aria-label', caption || 'Image');
  const close = make('button', 'Close', 'duo-lightbox-close'); close.type = 'button';
  const stage = make('div', null, 'duo-lightbox-stage');
  const image = make('img'); image.alt = caption || ''; image.src = url;
  image.onerror = () => image.replaceWith(make('p', 'The image could not be loaded.'));
  stage.append(image);
  overlay.append(close, stage);
  if (caption) overlay.append(make('p', caption, 'duo-lightbox-caption'));
  const dismiss = () => { overlay.remove(); document.removeEventListener('keydown', onKey, true); previous?.focus?.(); };
  const onKey = event => { if (event.key === 'Escape') { event.stopPropagation(); dismiss(); } };
  const previous = document.activeElement;
  close.onclick = dismiss;
  overlay.onclick = event => { if (event.target === overlay || event.target === stage) dismiss(); };
  document.addEventListener('keydown', onKey, true);
  document.body.append(overlay); close.focus();
  return overlay;
}

const IMAGE_LINK = /\/api\/(?:task-image|shot|versions\/shot)\?|\.(?:png|jpe?g|gif|webp)(?:$|\?)/i;
if (typeof document !== 'undefined' && !globalThis.__duoLightbox) {
  globalThis.__duoLightbox = true;
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey) return;
    const thumb = event.target.closest?.('img.taskmap-thumbnail');
    const link = event.target.closest?.('a[href]');
    const url = thumb?.src || (link && (link.querySelector('img') || IMAGE_LINK.test(link.getAttribute('href'))) ? link.href : null);
    if (!url) return;
    event.preventDefault(); event.stopPropagation();
    openLightbox(url, (link?.title || thumb?.closest('button')?.title || '').replace(/^Open full image · /, ''));
  }, true);
}

export function imageGallery(title, images) {
  if (!images.length) return null;
  styles();
  const section = make('section', null, 'duo-image-gallery');
  section.append(make('h2', title));
  const grid = make('div', null, 'duo-image-grid');
  for (const {path, url, project} of images) {
    const link = make('a');
    link.href = url; link.target = '_blank'; link.rel = 'noopener';
    const name = path.split('/').pop();
    link.title = 'Open full image · ' + path;
    const image = make('img');
    image.alt = ''; image.loading = 'lazy';
    image.onerror = () => image.replaceWith(make('span', 'Preview unavailable'));
    image.src = url;
    link.append(image, make('strong', name));
    if (project) link.append(make('small', project));
    grid.append(link);
  }
  section.append(grid);
  return section;
}

export function renderTaskMap(root, graph, options = {}) {
  if (!root) return;
  styles(); root.classList.add('duo-taskmap');
  let state = roots.get(root);
  if (!state || state.run !== options.runId) {
    state = {run: options.runId, selected: null, open: new Set(['map','nodes', ...(options.runStatus === 'running' ? ['contributions'] : [])]), files: new Map(), errors: null, errorsBusy: false};
    roots.set(root, state);
  }
  const signature = JSON.stringify([graph, options.helper, options.runStatus, options.globalGoal, options.goalUpdates, options.currentGoal, options.contributions, options.packages, options.checks, options.buildShots, options.stageReplies, options.turnModels, options.pendingActivity, options.plan, options.references]);
  if (state.signature === signature && !state.dirty) return;
  state.signature = signature; state.dirty = false;
  if (state.version !== graph?.updated) {
    state.version = graph?.updated; state.errors = null; state.diagnosticError = null;
  }
  state.graph = graph || {nodes:[], progress:[]}; state.options = options;
  const nodes = state.graph.nodes || [];
  if (!nodes.some(n => n.id === state.selected)) state.selected = null;
  const redraw = () => { state.dirty = true; renderTaskMap(root, state.graph, state.options); };
  const block = (id, title, build) => {
    const details = make('details', null, 'taskmap-section'); details.dataset.section = id;
    details.open = state.open.has(id);
    details.append(make('summary', title));
    const body = make('div', null, 'taskmap-section-body'); details.append(body);
    build(body);
    details.addEventListener('toggle', () => {
      if (!details.isConnected) return;
      if (details.open) state.open.add(id); else state.open.delete(id);
      if (id === 'diagnostics' && details.open && state.errors === null && !state.errorsBusy && !state.diagnosticError) loadErrors();
    });
    return details;
  };
  const pre = text => make('pre', text == null ? 'No record is available.' : typeof text === 'string' ? text : JSON.stringify(text, null, 2), 'taskmap-text');
  const action = (title, run) => {
    const button = make('button', title, 'taskmap-action'); button.type = 'button'; button.onclick = run; return button;
  };
  const select = id => {
    state.selected = id; state.open.add('inspector'); state.open.add('task-context'); state.errors = null;
    state.open.delete('diagnostics'); state.diagnosticError = null; redraw();
  };
  const file = (container, path, caption) => {
    if (!path) return;
    const item = make('div', null, 'taskmap-file');
    const button = action(caption || path, async () => {
      state.files.set(path, {loading:true}); redraw();
      try { state.files.set(path, await options.readFile(path)); }
      catch (error) { state.files.set(path, {error:error.message}); }
      state.open.add('file:' + path); redraw();
    });
    item.append(button); container.append(item);
    const loaded = state.files.get(path);
    if (loaded) item.append(block('file:' + path, 'File preview', body => {
      if (loaded.loading) body.append(make('p', 'Loading the complete file…'));
      else if (loaded.error) body.append(make('p', loaded.error));
      else if (loaded.kind === 'binary') body.append(make('p', `Binary file · ${loaded.size} bytes`), pre(loaded.path));
      else body.append(pre(loaded.content));
    }));
  };
  async function loadErrors() {
    state.errorsBusy = true; state.diagnosticError = null; redraw();
    try { state.errors = (await options.readErrors()).errors || []; }
    catch (error) { state.diagnosticError = error.message; }
    state.errorsBusy = false; redraw();
  }
  function appendTaskCards(body) {
    const map = make('div', null, 'taskmap-nodes'); map.setAttribute('aria-label', 'Task nodes');
    for (const node of nodes) {
      const button = make('button', null, 'taskmap-node'); button.type = 'button';
      button.dataset.task = node.id; button.dataset.status = node.status;
      button.setAttribute('aria-pressed', String(node.id === state.selected));
      const header = make('span', null, 'taskmap-node-top');
      header.append(make('span', labels[node.status] || node.status, 'taskmap-badge'));
      const amount = priced(node.cost);
      const caption = amount ? amount + (node.cost.source === 'text_estimate' ? ' est.' : '')
        : node.cost ? 'Price unavailable' : 'No usage yet';
      const price = make('span', caption, 'taskmap-count taskmap-cost');
      price.title = node.cost ? costTitle(node.cost) : 'No usage recorded for this task.';
      if (!amount) price.classList.add('taskmap-cost-none');
      header.append(price, make('span', `${node.outputs?.length || 0} ${(node.outputs?.length || 0) === 1 ? 'file' : 'files'}`, 'taskmap-count'));
      button.append(header, make('strong', node.title || node.id, 'taskmap-node-title'));
      button.title = node.id;
      const images = node.outputs?.filter(isImage) || [];
      const cover = images.findLast(image => image.path.split('/').includes('Build screenshots')) || images[0];
      if (cover && options.imageUrl) {
        const thumb = make('img', null, 'taskmap-thumbnail');
        thumb.alt = '';
        thumb.loading = 'lazy';
        thumb.onerror = () => thumb.remove();
        thumb.src = options.imageUrl(cover.path);
        button.append(thumb);
      }
      const assignments = node.assignments || [];
      const stages = assignments.map(assignment => stageCard(assignment, node, options.stageReplies || [], options.turnModels || {}, options.pendingActivity || [], graph.progress || [], options.references));
      if (stages.length) button.append(stages.at(-1));
      else if (node.current_role) button.append(make('span', node.current_role.replaceAll('_',' '), 'taskmap-hint'));
      if (node.parent) button.append(make('span', '↳ Continues ' + node.parent, 'taskmap-parent'));
      button.append(make('span', 'Updated ' + when(node.updated), 'taskmap-time'));
      button.onclick = () => select(node.id);
      if (stages.length > 1) {
        const group = make('div', null, 'taskmap-stage-group');
        group.append(button, block('stages:' + node.id, 'Earlier stages (' + (stages.length - 1) + ')',
          content => content.append(...stages.slice(0,-1))));
        map.append(group);
      } else map.append(button);
    }
    body.append(block('nodes', 'Task nodes', content => content.append(map)));
  }
  const paths = new Set(nodes.flatMap(node => [...(node.outputs || []), ...(node.inherited_outputs || [])]
    .filter(isImage).map(output => output.path)));
  const groups = new Map();
  if (options.buildShots?.length) groups.set('Build screenshots', [...options.buildShots].reverse());
  if (options.imageUrl) for (const path of paths) {
    const folders = path.split('/').slice(0,-1);
    const title = folders.includes('Proposed design') ? 'Proposed design' : folders.includes('References') ? 'References' :
      folders.includes('Build screenshots') ? 'Build screenshots' : 'Images';
    if (!groups.has(title)) groups.set(title, []);
    groups.get(title).push({path, url:options.imageUrl(path)});
  }
  const anyUsage = nodes.some(node => node.cost?.calls);
  const panel = block('map', `Task map · ${nodes.length} task${nodes.length === 1 ? '' : 's'}`, body => {
    if (options.plan || options.stageReplies?.length || nodes.some(n=>n.worker_actions?.length)) {
      const overview = make('section', null, 'taskmap-overview');
      const plan = options.plan;
      if (plan) {
        const column = make('div');
        column.append(make('h3', plan.approved ? 'Accepted plan' : 'Draft plan'));
        if (plan.title) column.append(make('strong', plan.title));
        const steps = make('ol');
        for (const step of plan.steps) steps.append(make('li', explainReference(step, options.references)));
        column.append(steps); overview.append(column);
      }
      const column = make('div');
      column.append(make('h3', 'Recent agent steps'));
      const records = nodes.flatMap(node=>(node.worker_actions || []).map(event=>({
        time:event.time, text:event.actor + ' · ' + event.action + ' · ' + event.status
      })));
      for (const reply of options.stageReplies || []) {
        const item = reply.highlights?.find(f=>['work','result','reported'].includes(f.label)) || reply.activity?.[0];
        const text = typeof item === 'string' ? item : item?.text;
        if (text) records.push({time:reply.time, text:'Turn ' + reply.n + ' reported · ' + text});
      }
      for (const node of nodes) {
        for (const assignment of node.assignments || []) {
          if (assignment.time) records.push({time:assignment.time, text:'Assigned ' + (assignment.role || 'work').replaceAll('_',' ') + ' to ' + (assignment.model || assignment.agent || 'worker')});
        }
      }
      const list = make('ul');
      for (const row of records.sort((a,b)=>(b.time || 0)-(a.time || 0)).slice(0,5)) {
        list.append(make('li', (row.time ? when(row.time) + ' · ' : '') + explainReference(row.text,options.references)));
      }
      if (!records.length) list.append(make('li','Waiting for the first recorded step.'));
      column.append(list); overview.append(column); body.append(overview);
      const refs = Object.entries(options.references || {});
      if (refs.length) body.append(block('references', 'Claim and source IDs (' + refs.length + ')', content=>{
        for (const [id,text] of refs.sort(([a],[b])=>a.localeCompare(b))) content.append(make('p', id + ' · ' + text));
      }));
    }
    if (nodes.length) appendTaskCards(body);
    for (const title of ['Build screenshots', 'Proposed design', 'References', 'Images']) {
      if (groups.has(title)) body.append(imageGallery(title, groups.get(title)));
    }
    if (nodes.length && !nodes.some(node => priced(node.cost))) body.append(make('p', anyUsage
      ? 'No model price is available for the recorded usage.'
      : 'No usage has been recorded for this run.', 'taskmap-hint'));
    if (options.globalGoal) {
      body.append(block('goals', 'Global goal and current assignment', content => {
        content.append(make('h4', 'Global goal'), make('p', options.globalGoal));
        for (const update of options.goalUpdates || []) content.append(make('p', 'User update · ' + update));
        if (options.currentGoal) content.append(make('h4', 'Current goal'), make('p', options.currentGoal));
      }));
    }
    const turns = options.contributions || [];
    const packages = options.packages || [];
    if (turns.length || packages.length) body.append(block('contributions', 'What this run contributed', content => {
      const reviews = turns.filter(turn => turn.kind === 'critique');
      const latest = new Map();
      for (const review of reviews) {
        for (const [item, result] of Object.entries(review.outcomes || {})) latest.set(item, result);
      }
      for (const [item, result] of latest) content.append(make('p', item + ' · ' + result));
      const last = turns.at(-1);
      if (last && !Object.keys(last.outcomes || {}).length) content.append(make('p', (last.kind === 'critique' ? 'Reviewer' : 'Builder') + ' reported · ' + last.summary));
      if (last && options.openTurn) content.append(action('Open latest report', () => options.openTurn(last.n)));
      if (last?.next) content.append(make('p', 'Next · ' + last.next));
      const done = new Set(packages.filter(p => p.status === 'done').map(p => p.id));
      const blocked = new Set((options.checks || []).filter(c => c.status === 'blocked').map(c => c.id));
      for (const p of packages) {
        const waiting = [...(p.depends || []).filter(id => !done.has(id)), ...(p.requires || []).filter(id => blocked.has(id))];
        const status = p.status === 'done' ? 'Built' : p.status === 'blocked' ? 'Blocked' :
          waiting.length ? 'Waiting on ' + waiting.join(', ') : 'Pending';
        content.append(make('p', p.id + ' · ' + p.title + ' · ' + status + (p.retry ? ' · ' + p.retry : '')));
      }
      if (reviews.length) content.append(block('cycle-history', 'Build review history', history => {
        for (const review of reviews) {
          history.append(make('h4', 'Review ' + review.n + ' · ' + (review.verdict || 'Recorded')));
          const notes = Object.entries(review.outcomes || {});
          if (!notes.length) history.append(make('p', review.summary));
          for (const [item, result] of notes) history.append(make('p', item + ' · ' + result));
          if (options.openTurn) history.append(action('Open review ' + review.n, () => options.openTurn(review.n)));
          if (review.next) history.append(make('p', 'Next · ' + review.next));
        }
      }));
    }));
    const completion = state.graph.completion_summary;
    if (completion || options.createCompletionSummary) body.append(block('completion', options.runStatus === 'done' ? 'Detailed completion handoff' : 'Run summary', content => {
      const status = completion?.status || 'not_started';
      const ready = ['ready','superseded'].includes(status) ? completion : completion?.previous;
      const descriptions = {writing:'A medium summary agent is preparing the detailed handoff.',
        ready:'The detailed handoff includes evidence, reusable files, user actions, and a next-run plan.',
        unavailable:'The summary agent could not finish. The run is unchanged. Diagnostics are saved separately.',
        interrupted:'Summary preparation was interrupted. The run is unchanged. You can retry.',
        superseded:'This handoff belongs to an earlier completion. Review the current run before reusing it.'};
      content.append(make('p', descriptions[status] || (options.runStatus === 'done' ? 'Create the detailed handoff for this completed run.' : 'The run is still going. Create a summary of its progress so far at any time.'), 'taskmap-hint'));
      if (ready?.interim) content.append(make('p', 'Interim summary written while the run was in progress. Nothing in it is final.', 'taskmap-hint'));
      if (ready) {
        content.append(make('p', `Version ${ready.version} · ${ready.model} · ${when(ready.generated_at || ready.time)}`, 'taskmap-hint'));
        file(content, ready.path, 'Open detailed summary');
        if(options.openCompletionSummary) content.append(action('Read summary document',options.openCompletionSummary));
        file(content, ready.next_run, 'Open next-run prompt');
        if (options.prepareNextRun) content.append(action('Prepare another run', async () => {
          try { await options.prepareNextRun(ready.next_run); }
          catch (error) { state.completionError=error.message; redraw(); }
        }));
        content.append(make('p', 'Review user actions and edit the next-run goal before starting. This button does not start agents.', 'taskmap-hint'));
      }
      if (options.createCompletionSummary) {
        const live = options.runStatus !== 'done';
        const button=action(status==='writing' ? 'Preparing summary…' : ready ? 'Create a new summary version' : live ? 'Summarize progress so far' : 'Create or retry detailed summary', async () => {
          button.disabled=true;
          try { await options.createCompletionSummary(); }
          catch (error) { state.completionError=error.message; redraw(); }
          finally { button.disabled=false; }
        });
        button.disabled=status==='writing'; content.append(button);
      }
      if (state.completionError) content.append(make('p',state.completionError));
    }));
    if (!nodes.length) { body.append(make('p', 'Task records appear when an agent receives an assignment.', 'taskmap-hint')); return; }
    const selected = nodes.find(n => n.id === state.selected);
    if (!selected) return;
    body.append(block('inspector', selected.id + ' · ' + (labels[selected.status] || selected.status), inspector => {
      const line = make('div', null, 'taskmap-toolbar');
      line.append(make('p', selected.title, 'taskmap-title'), action('Close task details', () => { state.selected = null; redraw(); }));
      inspector.append(line);
      const entries = new Map();
      for (const output of selected.inherited_outputs || []) entries.set(output.path, {...output, inherited:true});
      for (const output of selected.outputs || []) entries.set(output.path, output);
      if (selected.parent) inspector.append(action('View parent ' + selected.parent, () => select(selected.parent)));
      if(selected.task_context) inspector.append(block('task-context','Goal, plan, progress, and results',content=>{
        const current=selected.task_context;
        content.append(make('p',current.summary_current?'Summarized task context. Review evidence before treating a claim as accepted.':'This context uses the latest recorded facts. A fresh task summary is still needed.','taskmap-hint'));
        if(options.createSummary) content.append(action('Refresh task context',async()=>{try{await options.createSummary(selected.id);}catch(error){state.summaryError=error.message;redraw();}}));
        for(const [title,value] of [['Goal',current.goal],['Plan',current.plan],['Finished',current.finished],['Doing',current.doing],['Results summary',current.results_summary],['Next steps',current.next_steps]]){
          const section=make('section',null,'taskmap-summary-card');section.append(make('h4',title));
          section.append(make('div',Array.isArray(value)?value.join('\n\n') || 'Not recorded yet.':value || 'Not recorded yet.','taskmap-verbal'));content.append(section);
        }
      }));
      inspector.append(block('summary', 'Subtask summary', content => {
        const top = make('div', null, 'taskmap-toolbar');
        const message = selected.summary_state === 'updating'
          ? 'The summary agent is updating this view. Task workers continue independently.'
          : selected.summary_is_current ? 'Verbal summary based on saved task records and outputs.'
          : 'A current verbal summary is not available yet. Recorded task facts remain available below.';
        top.append(make('p', message, 'taskmap-hint'));
        if (selected.summary_model) {
          const name = selected.summary_model.includes('haiku') ? 'Haiku' : selected.summary_model.includes('terra') ? 'Terra' : selected.summary_model;
          const badge = make('span', 'Summary · ' + name, 'taskmap-badge'); badge.title = selected.summary_model; top.append(badge);
        }
        if (options.createSummary) {
          const button = action(selected.summary_state === 'updating' ? 'Updating summary…' : 'Create or refresh summary', async () => {
            button.disabled = true;
            try { await options.createSummary(selected.id); }
            catch (error) { state.summaryError = error.message; redraw(); }
            finally { button.disabled = false; }
          });
          button.disabled = selected.summary_state === 'updating'; top.append(button);
        }
        content.append(top);
        if (state.summaryError) content.append(make('p', state.summaryError));
        const sections = selected.summary_sections || {};
        const cards = make('div', null, 'taskmap-summary-cards');
        const values = [
          ['Requirement', sections.goal || sections.requirement || selected.task_context?.goal || selected.specification || 'The requirement has not been recorded.'],
          ['Outcomes', sections['results summary'] || sections.outcomes || (selected.verbal_summary && !Object.keys(sections).length ? selected.verbal_summary :
            'Read the saved outputs and review state below. No verbal outcome summary has been saved yet.')],
          ['Next steps', sections['next steps'] || (selected.work_items || []).filter(item => !item.checked).map(item => item.text).join('\n\n') ||
            'Read the current work plan before deciding what remains.'],
        ];
        for (const [title,text] of values) {
          const card = make('section', null, 'taskmap-summary-card');
          card.append(make('h4', title), make('div', text, 'taskmap-verbal')); cards.append(card);
        }
        content.append(cards);
        file(content, selected.summary_file, 'Open summary.md');
      }));
      inspector.append(block('checklist', 'Task checklist · ' + (selected.work_items || []).filter(item=>item.checked).length +
        ' of ' + (selected.work_items || []).length + ' recorded items complete', content => {
        content.append(make('p', 'Agents update these task-specific items in task.md. Checkmarks report progress; review determines acceptance.', 'taskmap-hint'));
        for (const item of selected.work_items || []) {
          const row = make('label', null, 'taskmap-check'); const input = make('input');
          input.type='checkbox'; input.checked=!!item.checked; input.disabled=true;
          row.append(input, make('span', item.text)); content.append(row);
        }
        file(content, selected.task_file, 'Open task.md');
      }));
      inspector.append(block('assignment', 'Assignment and task history', content => {
        content.append(pre(selected.specification));
        for (const [index, assignment] of (selected.assignments || []).entries()) {
          content.append(block('assignment:' + selected.id + ':' + index, `${assignment.role} · ${when(assignment.time)}`, sub => {
            sub.append(pre(assignment.specification)); file(sub, assignment.reply, 'Open saved handoff');
          }));
        }
      }));
      inspector.append(block('outputs', 'Saved outputs and reusable parent work', content => {
        if (!entries.size) content.append(make('p', 'No product files have been recorded yet.', 'taskmap-hint'));
        for (const output of entries.values()) {
          if (isImage(output) && options.imageUrl) {
            const link = make('a', output.path, 'taskmap-action');
            link.href = options.imageUrl(output.path);
            link.target = '_blank';
            link.rel = 'noopener';
            content.append(link);
          } else file(content, output.path);
          content.append(make('p', `${output.inherited ? 'From parent · ' : ''}${output.state || 'Saved'}${output.current?.sha256 && output.current.sha256 !== output.sha256 ? ' · Changed since the recorded version' : ''}`, 'taskmap-hint'));
          if (output.sha256) content.append(block('hash:' + output.path, 'Recorded file version', sub => sub.append(pre(output.sha256))));
        }
        file(content, selected.recovery_plan, 'Open continuation review and work plan');
      }));
      inspector.append(block('requirements', 'Requirement evidence', content => {
        const requirements = {...selected.inherited_requirements, ...selected.requirements};
        if (!Object.keys(requirements).length) content.append(make('p', 'No individual requirement decisions were recorded. Read the review plan before assuming completion.', 'taskmap-hint'));
        for (const [id, requirement] of Object.entries(requirements)) content.append(block('requirement:' + id,
          `${id} · ${requirement.status}`, sub => sub.append(pre(requirement))));
      }));
      inspector.append(block('jobs', 'Shared jobs and inherited job references', content => {
        const references = selected.inherited_jobs || [];
        const jobs = (state.graph.jobs || []).filter(job => job.task_id === selected.id || job.task_id === selected.parent);
        content.append(pre({inherited:references, shared:jobs}));
        content.append(make('p', 'Recorded intent is not proof of process liveness. Agents inspect native job state before starting a replacement.', 'taskmap-hint'));
      }));
      inspector.append(block('diagnostics', 'Diagnostics · separate from task outputs', content => {
        content.append(action('Refresh diagnostics', loadErrors));
        if (state.errorsBusy) content.append(make('p', 'Loading diagnostic records…', 'taskmap-hint'));
        if (state.diagnosticError) content.append(make('p', state.diagnosticError));
        const lineage = new Set([selected.id]); let parent = selected.parent;
        while (parent && !lineage.has(parent)) { lineage.add(parent); parent = nodes.find(n => n.id === parent)?.parent; }
        const records = (state.errors || []).filter(row => lineage.has(row.task_id) || row.applicability?.[selected.id]);
        if (state.errors !== null && !records.length) content.append(make('p', 'No diagnostics are recorded for this task lineage.', 'taskmap-hint'));
        for (const record of records) content.append(block('error:' + record.id,
          `${record.id} · ${record.resolution} · ${record.applicability?.[selected.id] || 'Effect on this task not recorded'}`, sub => {
            sub.append(make('p', `Recorded by ${record.task_id} · ${when(record.time)}`, 'taskmap-hint'));
            sub.append(block('message:' + record.id, 'Complete diagnostic message', raw => raw.append(pre(record.message))));
            sub.append(block('payload:' + record.id, 'Raw tool record', raw => raw.append(pre(record.raw ?? record))));
            sub.append(block('history:' + record.id, 'Status history and evidence', raw => raw.append(pre(record.status_events))));
          }));
      }));
      inspector.append(block('progress', 'Progress updates', content => {
        const progress = (state.graph.progress || []).filter(row => row.node === selected.id);
        if (!progress.length) content.append(make('p', 'No successful progress update has been saved yet.', 'taskmap-hint'));
        for (const update of progress) content.append(block('progress:' + update.id,
          when(update.time) + ' · ' + (update.source || 'Agent report'), sub => sub.append(pre(update.text))));
      }));
      inspector.append(block('helper', 'Helper · explain this task', content => {
        const button = action('Ask Helper about this task', async () => {
          button.disabled = true;
          try { await options.askHelper(selected.id); }
          catch (error) { state.helperError = error.message; redraw(); }
          finally { button.disabled = false; }
        });
        content.append(button);
        if (state.helperError) content.append(make('p', state.helperError));
        const updates = (options.helper || []).filter(row => row.focus === selected.id);
        for (const update of updates) content.append(block('helper:' + update.at, when(update.at), sub => {
          sub.append(make('p', update.q), pre(update.a ?? (['failed','interrupted'].includes(update.status)
            ? 'The answer did not finish. Ask again or retry it in Chat.'
            : 'Helper is reading the task records. Workers continue independently.')));
        }));
      }));
    }));
  });
  root.replaceChildren(panel);
}
