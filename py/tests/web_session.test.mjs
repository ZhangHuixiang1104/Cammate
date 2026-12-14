import test from 'node:test';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import path from 'node:path';
const storage = new Map();
globalThis.sessionStorage = {getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
globalThis.location = {origin:'https://cammate.test'};
globalThis.window = new EventTarget();
const root=path.join(import.meta.dirname,'../app/web/agent');
const {SessionGuard}=await import(pathToFileURL(path.join(root,'session-guard.js')));
const {readWebEntry}=await import(pathToFileURL(path.join(root,'session-guard.js')));
const api=await import(pathToFileURL(path.join(root,'api.js')).href+'?v=studio114web');
const {readEvents}=await import(pathToFileURL(path.join(root,'stream.js')));

test('only a verified current session can open private navigation',()=>{
  const gate=new SessionGuard();assert.equal(gate.authenticated,false);
  const old=gate.checking();gate.guest();assert.equal(gate.accept(old),false);
  const current=gate.checking();assert.equal(gate.accept(current),true);
  assert.equal(gate.authenticated,true);gate.guest();assert.equal(gate.authenticated,false);
});
test('late old verification cannot replace the latest session',()=>{
  const gate=new SessionGuard(),first=gate.checking(),second=gate.checking();
  assert.equal(gate.accept(first),false);assert.equal(gate.accept(second),true);
});
test('web return destinations are fixed and reference identifiers are validated',()=>{
  assert.deepEqual(readWebEntry('?next=references'),{page:'references',referenceId:null,compose:false});
  assert.deepEqual(readWebEntry('?next=https://evil.test'),{page:'agent',referenceId:null,compose:false});
  assert.deepEqual(readWebEntry('?reference=42&intent=compose'),{page:'agent',referenceId:42,compose:true});
  assert.equal(readWebEntry('?reference=-1').referenceId,null);
  assert.equal(readWebEntry('?reference=9007199254740992').referenceId,null);
});
test('invalid credentials are not a session-expiry event or authenticated request',async t=>{
  const original=globalThis.fetch;t.after(()=>globalThis.fetch=original);
  let expired=0,authorization;const listener=()=>expired++;
  window.addEventListener('cammate-session-expired',listener);t.after(()=>window.removeEventListener('cammate-session-expired',listener));
  api.setToken('old-valid-session');
  globalThis.fetch=async(_,options)=>{authorization=options.headers.Authorization;return new Response(JSON.stringify({detail:'invalid credentials'}),{status:401});};
  await assert.rejects(api.request('/auth/login',{auth:false,method:'POST',body:{}}),/邮箱或密码不正确/);
  assert.equal(authorization,undefined);assert.equal(expired,0);assert.equal(api.hasToken(),true);
});
test('expired SSE uses the same logout path as ordinary private requests',async t=>{
  const original=globalThis.fetch;t.after(()=>globalThis.fetch=original);
  let expired=0;const listener=()=>expired++;
  window.addEventListener('cammate-session-expired',listener);t.after(()=>window.removeEventListener('cammate-session-expired',listener));
  api.setToken('expired-session');
  globalThis.fetch=async()=>new Response(JSON.stringify({detail:'session expired'}),{status:401});
  await assert.rejects(readEvents('run',{onEvent:()=>{throw Error('not reached')}}),e=>e.status===401);
  assert.equal(expired,1);assert.equal(api.hasToken(),false);
});
