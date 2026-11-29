// bridge 허용 목록·인자 검증 단위 시험. 사용: node --test tests/unit
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createBridge } from '../../packages/bridge/bridge.mjs';

const operations = JSON.parse(fs.readFileSync(new URL('../../packages/contracts/operations.json', import.meta.url))).operations;
const calls = [];
globalThis.fetch = async (url, init) => {
  calls.push({ url: String(url), init });
  const body = String(url).includes('/auth/unlock') ? { data: { session: 'S3CRET' } } : { data: { ok: true } };
  return { status: 200, json: async () => body };
};
const bridge = createBridge({ operations, getBackend: async () => ({ port: 1234, token: 'T0KEN' }) });

test('unknown and internal operations are refused', async () => {
  assert.equal((await bridge.invoke('internal.capabilities', {})).body.error.code, 'OP_NOT_ALLOWED');
  assert.equal(calls.length, 0);
});

test('path params are validated (no traversal)', async () => {
  const r = await bridge.invoke('cases.get', { params: { caseId: '../auth/lock' } });
  assert.equal(r.body.error.code, 'BAD_PAYLOAD');
  assert.equal((await bridge.invoke('cases.list', { query: { evil: 1 } })).body.error.code, 'BAD_PAYLOAD');
});

test('mutations require an idempotency key', async () => {
  assert.equal((await bridge.invoke('cases.create', { body: {} })).body.error.code, 'BAD_PAYLOAD');
  const ok = await bridge.invoke('cases.create', { body: {}, idempotencyKey: '00000000-0000-4000-8000-000000000001' });
  assert.equal(ok.status, 200);
  assert.equal(calls.at(-1).init.headers['Idempotency-Key'], '00000000-0000-4000-8000-000000000001');
});

test('session is captured by the bridge and not returned to the renderer', async () => {
  const r = await bridge.invoke('auth.unlock', { body: { password: 'x' } });
  assert.equal(JSON.stringify(r).includes('S3CRET'), false);
  await bridge.invoke('cases.list', {});
  const h = calls.at(-1).init.headers;
  assert.equal(h['X-DA-Session'], 'S3CRET');
  assert.equal(h['X-DA-Token'], 'T0KEN');
  assert.ok(calls.at(-1).url.startsWith('http://127.0.0.1:1234/'));
});
