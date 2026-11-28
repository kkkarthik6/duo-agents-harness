import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

class Element {
  children = []; dataset = {}; attrs = {}; classList = {add() {}, remove() {}};
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(name, value) { this.attrs[name] = value; }
  replaceWith() {}
  remove() { this.removed = true; }
  focus() {}
}
const listeners = {};
const body = new Element();
globalThis.document = {
  createElement: () => new Element(), querySelector: selector => selector.includes('data-task-map') ? {} : null, head: new Element(), body, activeElement: null,
  addEventListener: (type, fn, capture) => { (listeners[type] ||= []).push(fn); },
  removeEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).filter(f => f !== fn); },
};
const source = readFileSync(new URL('../web/task-map.js', import.meta.url), 'utf8');
const { openLightbox } = await import('data:text/javascript,' + encodeURIComponent(source));

test('the viewer shows the image at its original size with a caption and closes on Escape', () => {
  const overlay = openLightbox('/api/task-image?id=r&path=a.png', 'a.png');
  assert.equal(overlay.className, 'duo-lightbox');
  assert.equal(overlay.attrs['aria-modal'], 'true');
  const [close, stage, caption] = overlay.children;
  assert.equal(stage.children[0].src, '/api/task-image?id=r&path=a.png');
  assert.equal(caption.textContent, 'a.png');
  assert.equal(close.textContent, 'Close');
  listeners.keydown.at(-1)({key: 'Escape', stopPropagation() {}});
  assert.ok(overlay.removed);
});

test('an image link opens the viewer instead of a new tab', () => {
  const click = listeners.click[0];
  let prevented = false;
  const link = {title: 'Open full image · out/a.png', href: 'http://x/api/task-image?id=r&path=a.png',
    getAttribute: () => '/api/task-image?id=r&path=a.png', querySelector: () => null};
  click({defaultPrevented: false, button: 0, target: {closest: selector => selector === 'a[href]' ? link : null},
    preventDefault() { prevented = true; }, stopPropagation() {}});
  assert.ok(prevented);
  assert.ok(body.children.some(node => node.className === 'duo-lightbox'));
});

test('a plain link is left alone', () => {
  const click = listeners.click[0];
  let prevented = false;
  const link = {title: '', href: 'http://x/docs', getAttribute: () => '/docs', querySelector: () => null};
  click({defaultPrevented: false, button: 0, target: {closest: selector => selector === 'a[href]' ? link : null},
    preventDefault() { prevented = true; }, stopPropagation() {}});
  assert.equal(prevented, false);
});
