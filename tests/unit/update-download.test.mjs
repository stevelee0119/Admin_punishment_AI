// 업데이트 파일 내려받기(packages/bridge/update-download.mjs). 실제 로컬 HTTP 서버로 시험한다. 사용: node --test tests/unit/update-download.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fetchFile } from '../../packages/bridge/update-download.mjs';
import { fileEntry } from './feed-helper.mjs';

const data = crypto.randomBytes(300_000);

/** 파일을 내주는 서버. s.hook(req, res, body)이 참을 돌려주면 그 요청은 hook이 처리한 것이다. */
async function serve(t, files) {
  const s = { files, requests: [], hook: null, ranges: true };
  const srv = http.createServer((req, res) => {
    s.requests.push({ url: req.url, range: req.headers.range ?? null, method: req.method });
    const body = s.files[decodeURIComponent(req.url.slice(4))];
    if (s.hook?.(req, res, body)) return;
    if (!body) { res.writeHead(404).end(); return; }
    const from = s.ranges && req.headers.range ? Number(/bytes=(\d+)-/.exec(req.headers.range)[1]) : 0;
    if (from >= body.length) { res.writeHead(416).end(); return; }
    res.writeHead(from ? 206 : 200, { 'content-length': body.length - from, ...(from ? { 'content-range': `bytes ${from}-${body.length - 1}/${body.length}` } : {}) });
    res.end(body.subarray(from));
  });
  await new Promise((r) => { srv.listen(0, '127.0.0.1', r); });
  t.after(() => { srv.closeAllConnections(); srv.close(); });
  s.base = `http://127.0.0.1:${srv.address().port}/da`;
  return s;
}

function setup(cut) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'da-dl-'));
  const file = fileEntry('setup.bin', data, 'app/0.1.2', cut);
  const files = Object.fromEntries(file.parts.map((p, i) => [p.path, data.subarray(i * (cut ?? data.length), (i + 1) * (cut ?? data.length))]));
  return { dir, file, files };
}
const get = (s, x, o = {}) => fetchFile({ fetch, base: s.base, file: x.file, dir: x.dir, freeBytes: async () => 10 * 1024 ** 3, ...o });
const code = (c) => (e) => { assert.equal(e.code, c, e.message); return true; };
const left = (x) => fs.readdirSync(x.dir).sort();
/** 처음 n바이트만 보내고 연결을 끊는다(한 번만). */
function cutOnce(s, name, n) {
  s.hook = (req, res, body) => {
    if (!req.url.endsWith(name)) return false;
    s.hook = null;
    res.writeHead(200, { 'content-length': body.length });
    res.write(body.subarray(0, n), () => setTimeout(() => res.destroy(), 100)); // 받는 쪽이 읽을 틈을 준 뒤 끊는다
    return true;
  };
}

for (const cut of [undefined, 100_000, 120_000]) {
  test(`받아서 확인값이 맞는 파일 하나를 만든다(조각 ${cut ? Math.ceil(data.length / cut) : 1}개)`, async (t) => {
    const x = setup(cut);
    const s = await serve(t, x.files);
    const seen = [];
    const out = await get(s, x, { onProgress: (n) => seen.push(n) });
    assert.equal(out, path.join(x.dir, 'setup.bin'));
    assert.ok(fs.readFileSync(out).equals(data));
    assert.deepEqual(left(x), ['setup.bin']);
    assert.equal(seen.at(-1), data.length);
    assert.ok(s.requests.every((r) => r.method === 'GET' && r.range === null));
  });
}

test('이미 받은 파일은 확인값만 보고 다시 받지 않는다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  await get(s, x);
  s.requests.length = 0;
  await get(s, x);
  assert.equal(s.requests.length, 0);
  fs.writeFileSync(path.join(x.dir, 'setup.bin'), '바뀐 파일');
  assert.ok(fs.readFileSync(await get(s, x)).equals(data));
});

test('끊긴 곳부터 이어받고, 다 받은 조각은 다시 받지 않는다', async (t) => {
  const x = setup(100_000);
  const s = await serve(t, x.files);
  cutOnce(s, '.002', 40_000);
  await assert.rejects(get(s, x), code('offline'));
  s.requests.length = 0;
  assert.ok(fs.readFileSync(await get(s, x)).equals(data));
  assert.deepEqual(s.requests.map((r) => [r.url.slice(-3), r.range]), [['002', 'bytes=40000-'], ['003', null]]);
});

test('이어받기를 모르는 서버면 그 조각을 처음부터 받는다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  s.ranges = false;
  cutOnce(s, 'setup.bin', 50_000);
  await assert.rejects(get(s, x), code('offline'));
  assert.ok(fs.readFileSync(await get(s, x)).equals(data));
});

test('이어받은 앞부분이 다른 내용이면 지우고, 다음에 처음부터 받는다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  cutOnce(s, 'setup.bin', 50_000);
  await assert.rejects(get(s, x), code('offline'));
  const tmp = path.join(x.dir, left(x)[0]);
  fs.writeFileSync(tmp, Buffer.alloc(50_000));
  await assert.rejects(get(s, x), code('mismatch'));
  assert.deepEqual(left(x), []);
  assert.ok(fs.readFileSync(await get(s, x)).equals(data));
});

test('적힌 크기보다 많이 오면 끝까지 받지 않고 멈춘다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  let sent = 0;
  s.hook = (req, res) => {
    res.writeHead(200);
    // 끊긴 뒤에는 쓰기가 오류로 바로 돌아온다. 오류를 보지 않으면 Node 26에서 쉬지 않고 맴돌아 시험이 멈춘다
    const more = (err) => { if (err || res.destroyed) return; sent += 65_536; res.write(Buffer.alloc(65_536), more); };
    more();
    return true;
  };
  await assert.rejects(get(s, x), code('mismatch'));
  assert.ok(sent < 50_000_000);
  assert.deepEqual(left(x), []);
});

test('서버의 파일이 적힌 크기보다 짧으면 다음 번에 지우고 다시 받는다', async (t) => {
  const x = setup();
  const s = await serve(t, { 'app/0.1.2/setup.bin': data.subarray(0, 1000) });
  await assert.rejects(get(s, x), code('offline'));
  await assert.rejects(get(s, x), code('mismatch'));
  assert.deepEqual(left(x), []);
});

test('조각이 아직 없으면 missing(서버에 올리는 중), 서버 오류·꺼짐은 offline, 바쁘다는 답은 busy', async (t) => {
  const x = setup(100_000);
  const s = await serve(t, { [x.file.parts[0].path]: data.subarray(0, 100_000) });
  await assert.rejects(get(s, x), code('missing'));
  s.files = x.files;
  assert.ok(fs.readFileSync(await get(s, x)).equals(data));
  const y = setup();
  s.hook = (_q, res) => { res.writeHead(500).end(); return true; };
  await assert.rejects(get(s, y), code('offline'));
  s.hook = (_q, res) => { res.writeHead(503, { 'retry-after': '120' }).end(); return true; };
  await assert.rejects(get(s, y), (e) => e.code === 'busy' && e.after === '120');
  await assert.rejects(get({ base: 'http://127.0.0.1:9/' }, y), code('offline'));
});

test('다른 주소로 넘기는 응답을 따라가지 않는다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  s.hook = (req, res) => { if (req.url.includes('moved')) return false; res.writeHead(302, { location: `${s.base}/moved` }).end(); return true; };
  await assert.rejects(get(s, x), code('offline'));
  assert.ok(s.requests.every((r) => !r.url.includes('moved')));
});

test('빈 공간이 남은 크기의 두 배 + 1GB보다 작으면 받기 전에 알린다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  await assert.rejects(get(s, x, { freeBytes: async () => 2 * data.length + 1024 ** 3 - 1 }), code('space'));
  assert.equal(s.requests.length, 0);
});

test('4GB가 넘는 파일의 빈 공간도 바르게 셈한다', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'da-dl-'));
  const size = 4_435_826_592;
  const file = { name: 'big.gguf', size, sha256: 'a'.repeat(64), parts: [{ path: 'models/x/big.gguf', size, sha256: 'a'.repeat(64) }] };
  const asked = [];
  const run = (free) => fetchFile({ fetch: async (u) => { asked.push(u); throw new TypeError('x'); }, base: 'http://x.example/', file, dir, freeBytes: async () => free });
  await assert.rejects(run(size * 2), code('space'));
  await assert.rejects(run(size * 2 + 1024 ** 3), code('offline'));
  assert.deepEqual(asked.map(String), ['http://x.example/models/x/big.gguf']);
});

test('그만두면 aborted, 받던 것은 남아 이어받는다', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  const stop = new AbortController();
  s.hook = (_q, res, body) => { s.hook = null; res.writeHead(200, { 'content-length': body.length }); res.write(body.subarray(0, 70_000)); return true; };
  await assert.rejects(get(s, x, { signal: stop.signal, onProgress: (n) => { if (n >= 70_000) stop.abort(); } }), code('aborted'));
  assert.equal(left(x).length, 1);
  await get(s, x);
  assert.match(s.requests.at(-1).range, /^bytes=\d+-$/);
});

test('오래 아무것도 오지 않으면 기다리지 않고 offline', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  s.hook = (_q, res, body) => { res.writeHead(200, { 'content-length': body.length }); res.write(body.subarray(0, 1000)); return true; };
  await assert.rejects(get(s, x, { stallMs: 200 }), code('offline'));
});

test('받아 둔 부분이 커서 확인에 오래 걸려도 이어받는다', async (t) => {
  const big = Buffer.alloc(200 * 1024 * 1024);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'da-dl-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const file = fileEntry('big.bin', big, 'x');
  const s = await serve(t, { 'x/big.bin': big });
  fs.writeFileSync(path.join(dir, 'big.bin.part1.tmp'), big.subarray(0, big.length - 1024 * 1024));
  const out = await get(s, { file, dir }, { stallMs: 100 });
  assert.equal(fs.statSync(out).size, big.length);
  assert.match(s.requests[0].range, /^bytes=\d+-$/);
});

test('속도 상한을 넘지 않게 받는다(부대 회선을 독차지하지 않게)', async (t) => {
  const x = setup();
  const s = await serve(t, x.files);
  const t0 = performance.now();
  assert.ok(fs.readFileSync(await get(s, x, { bps: 4_000_000 })).equals(data)); // 300KB면 0.6초
  const took = performance.now() - t0;
  assert.ok(took > 500 && took < 3000, String(took));
});
