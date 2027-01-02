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
  for (const caseId of ['..', '.']) {  // 한 칸짜리 '..'도 경로를 거슬러 올라간다(2026-12-15)
    assert.equal((await bridge.invoke('cases.get', { params: { caseId } })).body.error.code, 'BAD_PAYLOAD');
  }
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

test('HWPX 저장: 기본 이름으로 저장 대화상자를 열고 고른 파일 경로에만 capability를 발급한다', async () => {
  const seen = [];
  const local = [];
  const f = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    local.push({ url: String(url), init });
    const u = String(url);
    const body = u.includes('/export-name') ? { data: { file_name: '261202 징계혐의사실조사결과보고(상병 이창민).hwpx' } }
      : u.includes('/internal/capabilities') ? { data: { capability_id: 'CAP1' } } : { data: { file_name: 'x.hwpx' } };
    return { status: 200, json: async () => body };
  };
  try {
    const b = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }),
      chooseExportFile: async (name) => { seen.push(name); return 'C:\\문서\\' + name; } });
    const r = await b.invoke('documents.export', { params: { versionId: 'v1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-000000000009' });
    assert.equal(r.status, 200);
    assert.deepEqual(seen, ['261202 징계혐의사실조사결과보고(상병 이창민).hwpx']);
    const cap = local.find((c) => c.url.includes('/internal/capabilities'));
    assert.equal(JSON.parse(cap.init.body).kind, 'export_file');
    assert.equal(JSON.parse(local.at(-1).init.body).capability_id, 'CAP1');
    const cancel = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }), chooseExportFile: async () => null });
    assert.equal((await cancel.invoke('documents.export', { params: { versionId: 'v1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-000000000009' })).body.error.code, 'CANCELLED');
  } finally { globalThis.fetch = f; }
});

test('문서 전체 내려받기: zip 저장 대화상자(파일 종류 zip)와 사건 기본 이름을 쓴다(2026-12-12)', async () => {
  const f = globalThis.fetch;
  const kinds = [];
  globalThis.fetch = async (url) => {
    const u = String(url);
    const body = u.includes('/export-all-name') ? { data: { file_name: '261212 가상 사건 문서 전체.zip', case_folder: '가상 사건' } }
      : u.includes('/internal/capabilities') ? { data: { capability_id: 'CAP2' } } : { data: { file_name: 'x.zip', count: 3, skipped: [] } };
    return { status: 200, json: async () => body };
  };
  try {
    const b = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }),
      chooseExportFile: async (name, folder, kind) => { kinds.push([name, folder, kind]); return 'C:\\문서\\' + name; } });
    const r = await b.invoke('documents.exportAll', { params: { caseId: 'c1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-00000000001a' });
    assert.equal(r.status, 200);
    assert.deepEqual(kinds, [['261212 가상 사건 문서 전체.zip', '가상 사건', 'zip']]);
  } finally { globalThis.fetch = f; }
});

test('한글로 열기: 사본 경로는 host가 열고 renderer에는 돌려주지 않는다', async () => {
  const f = globalThis.fetch;
  globalThis.fetch = async () => ({ status: 200, json: async () => ({ data: { path: '/data/hangul-open/가.hwpx', file_name: '가.hwpx', notice: 'n' } }) });
  try {
    const opened = [];
    const ok = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }), openPath: async (p) => { opened.push(p); return ''; } });
    const r = await ok.invoke('documents.openInHangul', { params: { versionId: 'v1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-00000000000a' });
    assert.equal(r.status, 200);
    assert.deepEqual(opened, ['/data/hangul-open/가.hwpx']);
    assert.equal(JSON.stringify(r).includes('/data/'), false);
    const noApp = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }), openPath: async () => 'No application is associated' });
    const e = await noApp.invoke('documents.openInHangul', { params: { versionId: 'v1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-00000000000b' });
    assert.equal(e.body.error.code, 'OPEN_FAILED');
    const dev = createBridge({ operations, getBackend: async () => ({ port: 1, token: 'T' }) });
    assert.equal((await dev.invoke('documents.openInHangul', { params: { versionId: 'v1' }, body: {}, idempotencyKey: '00000000-0000-4000-8000-00000000000c' })).body.error.code, 'OPEN_UNAVAILABLE');
  } finally { globalThis.fetch = f; }
});

test('a request that never answers is stopped with BACKEND_TIMEOUT (2026-12-12 audit T3)', async () => {
  const saved = globalThis.fetch;
  globalThis.fetch = (url, init) => new Promise((_, reject) => {
    init.signal.addEventListener('abort', () => reject(init.signal.reason));
  });
  const keepAlive = setTimeout(() => {}, 5000); // AbortSignal.timeout 타이머는 루프를 붙잡지 않는다
  try {
    const b = createBridge({ operations, getBackend: async () => ({ port: 1234, token: 'T0KEN' }), timeoutMs: 50 });
    const r = await b.invoke('cases.list', {});
    assert.equal(r.status, 504);
    assert.equal(r.body.error.code, 'BACKEND_TIMEOUT');
  } finally { globalThis.fetch = saved; clearTimeout(keepAlive); }
});

test('connection failures are still thrown to the host (it answers BACKEND_UNAVAILABLE)', async () => {
  const saved = globalThis.fetch;
  globalThis.fetch = async () => { throw new TypeError('fetch failed'); };
  try {
    const b = createBridge({ operations, getBackend: async () => ({ port: 1234, token: 'T0KEN' }) });
    await assert.rejects(b.invoke('cases.list', {}), /fetch failed/);
  } finally { globalThis.fetch = saved; }
});

test('업데이트 작업은 백엔드로 보내지 않고 데스크톱이 처리한다(2027-01-03)', async () => {
  const n = calls.length;
  const b = createBridge({ operations, getBackend: async () => { throw new Error('백엔드를 부르면 안 됨'); }, local: { 'update.status': async () => ({ phase: 'idle' }), 'update.setServer': async (body) => body } });
  assert.deepEqual(await b.invoke('update.status'), { status: 200, body: { data: { phase: 'idle' } } });
  assert.deepEqual((await b.invoke('update.setServer', { body: { server: 'http://x' } })).body.data, { server: 'http://x' });
  assert.equal(calls.length, n);
  const web = await bridge.invoke('update.status'); // 개발용 웹 화면에는 데스크톱이 없다
  assert.deepEqual([web.status, web.body.error.code], [501, 'DESKTOP_ONLY']);
  for (const op of ['update.status', 'update.check', 'update.installNow', 'update.setServer']) assert.equal(operations[op]?.bridge, 'local', op);
});
