import test from 'node:test';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import path from 'node:path';

const storage = new Map();
globalThis.sessionStorage = { getItem: key => storage.get(key) || null,
  setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key) };
globalThis.location = { origin: 'https://cammate.test' };
globalThis.window = new EventTarget();
const root = path.join(import.meta.dirname, '../app/web/agent');
const { EventParser, readEvents } = await import(pathToFileURL(path.join(root, 'stream.js')).href);
const { createScope } = await import(pathToFileURL(path.join(root, 'state.js')).href);
const api = await import(pathToFileURL(path.join(root, 'api.js')).href + '?v=product2');

test('SSE parser retains split CRLF frames and multi-line data', () => {
  const parser = new EventParser();
  assert.deepEqual(parser.push('id: 4\r\nevent: tool_finished\r\ndata: {"message":'), []);
  assert.deepEqual(parser.push('"构图建议"}\r\n\r\n'), [{ id: 4, type: 'tool_finished', data: { message: '构图建议' } }]);
  assert.deepEqual(parser.push(': heartbeat\n\n'), []);
});

test('stream decoder handles UTF-8 byte boundaries and releases done stream', async t => {
  const original = globalThis.fetch; t.after(() => { globalThis.fetch = original; });
  let canceled = false;
  const bytes = new TextEncoder().encode('id: 1\nevent: tool_finished\ndata: {"tool":"照片"}\n\nid: 2\nevent: done\ndata: {}\n\n');
  globalThis.fetch = async () => new Response(new ReadableStream({
    start(controller) { for (let n = 0; n < bytes.length; n += 3) controller.enqueue(bytes.slice(n, n+3)); },
    cancel() { canceled = true; },
  }));
  const events = [];
  await readEvents('run', { onEvent: event => events.push(event) });
  assert.equal(events[0].data.tool, '照片'); assert.equal(events[1].type, 'done');
  assert.equal(canceled, true);
});

test('changing conversation invalidates old responses, timers and signals', async () => {
  const scope = createScope(), old = scope.version, signal = scope.signal;
  let touched = false; scope.later(() => { touched = true; }, 5);
  scope.reset(); await new Promise(resolve => setTimeout(resolve, 15));
  assert.equal(signal.aborted, true); assert.equal(scope.current(old), false); assert.equal(touched, false);
});

test('API rejects foreign origins before sending a token', async t => {
  const original = globalThis.fetch; t.after(() => { globalThis.fetch = original; });
  let called = false; globalThis.fetch = async () => { called = true; };
  api.setToken('private-token');
  await assert.rejects(api.request('https://evil.test/steal'));
  assert.equal(called, false);
});

test('an old unauthorized response cannot clear a newer login', async t => {
  const original = globalThis.fetch; t.after(() => { globalThis.fetch = original; });
  let finish;
  globalThis.fetch = () => new Promise(resolve => { finish = resolve; });
  api.setToken('old-token');
  const pending = api.request('/auth/me');
  api.setToken('new-token');
  finish(new Response(JSON.stringify({detail:'expired'}), {status:401}));
  await assert.rejects(pending);
  assert.equal(storage.get('cammate.agent.token'), 'new-token');
});

test('canceling a response body remains an abort rather than a user error', async t => {
  const original = globalThis.fetch; t.after(() => { globalThis.fetch = original; });
  globalThis.fetch = async () => ({ok:true,status:200,json:async()=>{throw new DOMException('stale view','AbortError');}});
  await assert.rejects(api.request('/agent/conversations'), error => error.name === 'AbortError');
});


test('assistant answer removes visible Markdown without interpreting HTML', async () => {
  const { cleanText } = await import(pathToFileURL(path.join(root, 'view-answer.js')).href);
  assert.equal(cleanText('**先退后一点**\n## 补充'), '先退后一点\n补充');
  assert.equal(cleanText('[参考](https://example.test)'), '参考');
  assert.equal(cleanText('<img src=x onerror=alert(1)>'), '<img src=x onerror=alert(1)>');
});

test('assistant renderer separates actions and collapsed detail using text nodes', async t => {
  const original = globalThis.document; t.after(() => {globalThis.document=original});
  function element(tag) {
    return { tag, children: [], textContent: '', append(child) {this.children.push(child)},
      addEventListener() {}, set innerHTML(_) { throw Error('HTML interpretation forbidden') } };
  }
  globalThis.document = {createElement: element};
  const { renderAnswer } = await import(pathToFileURL(path.join(root, 'view-answer.js')).href);
  const parent=element('div');
  renderAnswer(parent,{summary:'**先调距离**',actions:['后退一点'],details:'补充内容',follow_up:'想保留全身吗？',evidence:[]});
  assert.equal(parent.children[0].textContent, '先调距离');
  assert.equal(parent.children[1].tag, 'ul');
  assert.equal(parent.children[1].children.length, 1);
  const folded=parent.children.find(child => child.tag==='details');
  assert.ok(folded); assert.ok(!folded.open);
});
