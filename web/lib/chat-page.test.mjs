import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import vm from 'node:vm';

const require = createRequire(import.meta.url);
const swc = require('next/dist/build/swc');
const source = readFileSync(new URL('../pages/chat.tsx', import.meta.url), 'utf8');
await swc.loadBindings();
const { code } = await swc.transform(source, { filename: 'chat.tsx', jsc: { parser: { syntax: 'typescript', tsx: true }, transform: { react: { runtime: 'automatic' } }, target: 'es2022' }, module: { type: 'commonjs' } });

function mount(chat = async (_history, chunk) => chunk('Hello from AI'), initialStorage = {}) {
  let slots = [], index = 0, pending = [], dirty = true, tree;
  const storage = new Map(Object.entries(initialStorage));
  const timers = new Map(), listeners = new Map(), calls = [];
  let timerId = 0;
  const doc = { visibilityState: 'visible', hasFocus: () => true, addEventListener: (event, fn) => listeners.set(event, fn), removeEventListener: event => listeners.delete(event) };
  const window = { localStorage: { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) }, setTimeout: (fn, delay) => { assert.equal(delay, 300000); timers.set(++timerId, fn); return timerId; }, clearTimeout: id => timers.delete(id), addEventListener: (event, fn) => listeners.set(event, fn), removeEventListener: event => listeners.delete(event) };
  function hook(value) { const i = index++; if (!(i in slots)) slots[i] = value; return i; }
  const same = (a, b) => a && b && a.length === b.length && a.every((value, i) => Object.is(value, b[i]));
  const react = {
    useState: initial => { const i = hook(typeof initial === 'function' ? initial() : initial); return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; dirty = true; }]; },
    useRef: initial => slots[hook({ current: initial })],
    useCallback: (fn, deps) => { const i = hook(null); if (!slots[i] || !same(slots[i].deps, deps)) slots[i] = { deps, fn }; return slots[i].fn; },
    useEffect: (fn, deps) => { const i = hook(null); if (!slots[i] || !same(slots[i].deps, deps)) { const old = slots[i]; slots[i] = { deps, cleanup: old?.cleanup }; pending.push(() => { old?.cleanup?.(); slots[i].cleanup = fn(); }); } },
  };
  const jsx = (type, props) => ({ type, props: props || {} });
  const context = { exports: {}, AbortController, Date, Math, console, window, document: doc, localStorage: window.localStorage, clearTimeout: window.clearTimeout, require: name => {
    if (name === 'react') return react;
    if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx };
    if (name === '../lib/api-client') return { apiClient: { getCharacters: async () => [{ id: 'a', name: 'A' }, { id: 'b', name: 'B' }], chat: (...args) => { calls.push(args); return chat(...args); } } };
    if (name === 'lucide-react') return {};
    return { default: name };
  } };
  vm.runInNewContext(code, context);
  function render() { for (let n = 0; dirty && n < 30; n++) { dirty = false; index = 0; tree = context.exports.default(); const effects = pending; pending = []; effects.forEach(fn => fn()); } }
  async function flush() { for (let n = 0; n < 5; n++) { render(); await Promise.resolve(); } render(); }
  function nodes(node) { if (Array.isArray(node)) return node.flatMap(nodes); if (!node || typeof node !== 'object') return []; return [node, ...nodes(node.props?.children), ...nodes(node.props?.footer)]; }
  const text = node => typeof node === 'string' ? node : Array.isArray(node) ? node.map(text).join('') : node && typeof node === 'object' ? text(node.props?.children) : '';
  function find(predicate) { const result = nodes(tree).find(predicate); assert.ok(result, 'Expected UI control exists'); return result; }
  function button(label) { return find(node => node.type === 'button' && text(node).includes(label)); }
  function checkbox(label) { return find(node => node.type === 'label' && text(node).includes(label)).props.children.find(node => node?.type === 'input'); }
  render();
  return { flush, calls, storage, timers, doc, text: () => text(tree), nodes: () => nodes(tree), find, button, checkbox, change: async (node, value) => { node.props.onChange({ target: { value, checked: value } }); await flush(); }, click: async label => { const node = button(label); assert.ok(!node.props.disabled); node.props.onClick(); await flush(); }, visibility: async state => { doc.visibilityState = state; listeners.get('visibilitychange')?.(); await flush(); }, tick: async () => { const current = [...timers.values()]; timers.clear(); current.forEach(fn => fn()); await flush(); }, unmount: () => slots.forEach(slot => slot?.cleanup?.()) };
}

const persona = page => page.find(node => node.type === 'textarea' && node.props.rows === 5);
const character = page => page.find(node => node.type === 'select');
const messages = page => page.nodes().filter(node => node.props?.message).map(node => node.props.message);

test('welcome message has no render-time timestamp so SSR and hydration stay identical', async () => {
  const page = mount();
  await page.flush();
  const welcome = messages(page).find(message => message.id === 'welcome');
  assert.ok(welcome);
  assert.equal(welcome.timestamp, '');
});

test('personality is isolated by character and legacy persona only applies to default assistant', async () => {
  const page = mount(undefined, { 'live2d.persona': 'Legacy default' });
  await page.flush();
  assert.notEqual(persona(page).props.value, 'Legacy default');
  await page.change(persona(page), 'Persona A');
  await page.change(character(page), 'b');
  assert.notEqual(persona(page).props.value, 'Persona A');
  await page.change(persona(page), 'Persona B');
  await page.change(character(page), 'a');
  assert.equal(persona(page).props.value, 'Persona A');
  await page.change(character(page), '');
  assert.equal(persona(page).props.value, 'Legacy default');
  page.unmount();
});

test('AI greetings require explicit opt-in and share memory only with consent', async () => {
  const page = mount(undefined, { 'live2d.memory:"a"': '["private memory"]' });
  await page.flush();
  await page.tick();
  assert.equal(page.calls.length, 0);
  assert.equal(page.button('立即问候').props.disabled, true);
  await page.change(page.checkbox('空闲 5 分钟'), true);
  await page.click('立即问候');
  assert.equal(page.calls.length, 1);
  assert.equal(page.calls[0][2], 'a');
  assert.ok(!page.calls[0][3].includes('private memory'));
  assert.ok(messages(page).some(message => message.content === 'Hello from AI'));
  assert.ok(!messages(page).some(message => message.role === 'user'));
  await page.change(page.checkbox('本次会话将记忆'), true);
  await page.click('立即问候');
  assert.ok(page.calls[1][3].includes('private memory'));
  await page.tick();
  assert.equal(page.calls.length, 2, 'automatic greeting does not follow a greeting');
  await page.change(character(page), 'b');
  assert.equal(page.checkbox('空闲 5 分钟').props.checked, false);
  assert.equal(page.checkbox('本次会话将记忆').props.checked, false);
  page.unmount();
});

test('hidden page suspends timer and concurrent greetings use a synchronous request guard', async () => {
  let finish;
  const page = mount(() => new Promise(resolve => { finish = resolve; }));
  await page.flush();
  await page.change(page.checkbox('空闲 5 分钟'), true);
  await page.visibility('hidden');
  await page.tick();
  assert.equal(page.calls.length, 0);
  await page.visibility('visible');
  const control = page.button('立即问候');
  control.props.onClick(); control.props.onClick();
  await page.flush();
  assert.equal(page.calls.length, 1);
  await page.change(character(page), 'b');
  assert.equal(page.calls[0][4].aborted, true);
  page.calls[0][1]('Late A response');
  finish(); await page.flush();
  assert.ok(!messages(page).some(message => message.content.includes('Late A')));
  page.unmount();
});

test('greeting failure and empty response have explicit degraded status', async () => {
  for (const chat of [async () => { throw Error('offline'); }, async () => {}]) {
    const page = mount(chat); await page.flush();
    await page.change(page.checkbox('空闲 5 分钟'), true);
    await page.click('立即问候');
    assert.ok(messages(page).some(message => /降级/.test(message.content)));
    assert.ok(!messages(page).some(message => message.content.includes('要不要休息一下')));
    page.unmount();
  }
});

test('automatic greeting fires once and re-arms after ordinary conversation', async () => {
  const page = mount(); await page.flush();
  await page.change(persona(page), 'Character A prompt');
  await page.change(page.checkbox('空闲 5 分钟'), true);
  await page.tick(); await page.tick();
  assert.equal(page.calls.length, 1);
  assert.equal(page.calls[0][3], 'Character A prompt');
  const input = page.find(node => node.type === 'textarea' && node.props.rows === 1);
  await page.change(input, 'User message');
  page.find(node => node.props['aria-label'] === 'Send').props.onClick();
  await page.flush();
  assert.equal(page.calls.length, 2);
  assert.equal(page.calls[1][0].at(-1).content, 'User message');
  await page.tick(); await page.tick();
  assert.equal(page.calls.length, 3);
  page.unmount();
});

test('old request completion cannot unlock a new character request and unmount aborts it', async () => {
  const finish = [];
  const page = mount(() => new Promise(resolve => finish.push(resolve))); await page.flush();
  await page.change(page.checkbox('空闲 5 分钟'), true);
  await page.click('立即问候');
  await page.change(character(page), 'b');
  await page.change(page.checkbox('空闲 5 分钟'), true);
  await page.click('立即问候');
  finish[0](); await page.flush();
  assert.equal(page.button('立即问候').props.disabled, true);
  assert.equal(page.calls.length, 2);
  page.unmount();
  assert.equal(page.calls[1][4].aborted, true);
  assert.equal(page.timers.size, 0);
  finish[1]();
});

test('timer callback rechecks visibility even before visibility listener runs', async () => {
  const page = mount(); await page.flush();
  await page.change(page.checkbox('空闲 5 分钟'), true);
  page.doc.visibilityState = 'hidden';
  await page.tick();
  assert.equal(page.calls.length, 0);
  page.unmount();
});
