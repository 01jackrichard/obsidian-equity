const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync('components/public-reveals.tsx', 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
function fixture(reduced = false) {
  const listeners = new Map(), rootListeners = new Map(), frames = new Map(), cleanups = [];
  let serial = 0, position = 0, focused = false, prevented = false;
  const target = { getBoundingClientRect: () => ({ top: 2000 - position }), getAttribute: () => null, setAttribute() {}, removeAttribute() {}, focus() { focused = true; } };
  const root = { addEventListener: (n, f) => rootListeners.set(n, f), removeEventListener: n => rootListeners.delete(n) };
  const window = { get scrollY() { return position; }, innerHeight: 800, scrollTo: ({ top }) => { position = top; }, addEventListener: (n, f) => listeners.set(n, f), removeEventListener: n => listeners.delete(n) };
  class Element { closest() { return { hash: '#vision' }; } }
  const context = { exports: {}, require: () => ({ useEffect: f => { const cleanup = f(); if (cleanup) cleanups.push(cleanup); } }), window, Element, document: { fonts: { ready: Promise.resolve() }, querySelector: () => root, querySelectorAll: () => [], getElementById: () => target, documentElement: { scrollHeight: 6000 } }, matchMedia: () => ({ matches: reduced }), location: { hash: '' }, history: { state: { preserved: true }, pushState(state, _, hash) { assert.equal(state.preserved, true); this.hash = hash; } }, getComputedStyle: () => ({ scrollMarginTop: '40px' }), performance: { now: () => 0 }, setTimeout, requestAnimationFrame: f => { const id = ++serial; frames.set(id, f); return id; }, cancelAnimationFrame: id => frames.delete(id), IntersectionObserver: class { observe() {} disconnect() {} unobserve() {} } };
  vm.runInNewContext(code, context); context.exports.default();
  return { async click(extra = {}) { await rootListeners.get('click')({ target: new Element(), button: 0, preventDefault() { prevented = true; }, ...extra }); }, frame(now) { const batch = [...frames.values()]; frames.clear(); batch.forEach(f => f(now)); }, interrupt(type) { listeners.get(type)(); }, get position() { return position; }, get focused() { return focused; }, get prevented() { return prevented; }, get pending() { return frames.size; }, cleanup() { cleanups.forEach(f => f()); assert.equal(frames.size, 0); assert.equal(listeners.size, 0); } };
}
(async () => {
  let f = fixture(); await f.click(); assert.equal(f.position, 0); f.frame(750); assert.equal(f.position, 980); f.frame(1500); assert.equal(f.position, 1960); assert.ok(f.focused); f.cleanup();
  f = fixture(); await f.click(); f.frame(200); const interrupted = f.position; f.interrupt('wheel'); f.frame(1800); assert.equal(f.position, interrupted); f.cleanup();
  f = fixture(); await f.click(); f.interrupt('resize'); assert.equal(f.pending, 0); f.cleanup();
  f = fixture(true); await f.click(); assert.equal(f.position, 1960); assert.equal(f.pending, 0); assert.ok(f.focused); f.cleanup();
  f = fixture(); await f.click({ ctrlKey: true }); assert.equal(f.prevented, false); assert.equal(f.pending, 0); f.cleanup();
  f = fixture(); const pending = f.click(); f.interrupt('wheel'); await pending; assert.equal(f.pending, 0); f.cleanup();
  console.log('PASS: eased destination, margin, focus, wheel/resize cancellation, reduced motion, modified click, stale font-wait cancellation and cleanup.');
})().catch(error => { console.error(error); process.exitCode = 1; });
