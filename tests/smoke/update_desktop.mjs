// 실제 Electron에서 업데이트 확인·내려받기를 본다(개발 실행, 시험용 공개키·로컬 서버, 설치는 하지 않음).
// 준비: apps/web/dist 빌드, apps/desktop에 electron 설치. 사용: [xvfb-run -a] node tests/smoke/update_desktop.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { fileEntry, newKey, payload, sign } from '../unit/feed-helper.mjs';

const root = path.resolve(import.meta.dirname, '../..');
const require = createRequire(path.join(root, 'tests/e2e/package.json'));
const { _electron } = require('playwright');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'da-updesk-'));
const key = newKey();
const files = {};
const asked = [];
let move = null;   // 이 경로는 다른 주소로 넘긴다
let cut = null;    // {name, at}: 한 번만 at 바이트에서 끊는다

const data = Buffer.alloc(3_000_000, 'x');
const entry = { ...fileEntry('setup.bin', data, 'app/0.9.1'), name: 'setup.exe' };
files[entry.parts[0].path] = data;
const body = Buffer.from('자료');
const content = { ...fileEntry('2099.1.1.bin', body, 'content'), name: '2099.1.1.daup' };
files[content.parts[0].path] = body;
const feed = (sequence) => sign(payload({ sequence, models: {}, app: { version: '0.9.1', notes: ['가상 변경 1'], file: entry }, content: { version: '2099.1.1', min_app_version: '0.0.1', file: content } }), key, 'test');

const srv = http.createServer((req, res) => {
  const rel = req.url.slice(1);
  asked.push({ rel, range: req.headers.range ?? null, agent: req.headers['user-agent'], cookie: req.headers.cookie ?? null });
  if (move === rel) { res.writeHead(302, { location: '/moved' }).end(); return; }
  const b = files[rel];
  if (!b) { res.writeHead(404).end(); return; }
  const from = req.headers.range ? Number(/bytes=(\d+)-/.exec(req.headers.range)[1]) : 0;
  res.writeHead(from ? 206 : 200, { 'content-length': b.length - from, ...(from ? { 'content-range': `bytes ${from}-${b.length - 1}/${b.length}` } : {}) });
  if (cut?.name === rel) { const { at } = cut; cut = null; res.write(b.subarray(from, at), () => setTimeout(() => res.destroy(), 300)); return; }
  res.end(b.subarray(from));
});
await new Promise((r) => { srv.listen(0, '127.0.0.1', r); });

fs.writeFileSync(path.join(tmp, 'keys.json'), JSON.stringify({ keys: { test: key.pub }, spare: [] }));
const common = process.platform === 'win32' ? path.join(tmp, 'DisciplineAssistant') : tmp;
fs.mkdirSync(common, { recursive: true });
fs.writeFileSync(path.join(common, 'update.json'), JSON.stringify({ server: `http://127.0.0.1:${srv.address().port}` }));
fs.mkdirSync(path.join(tmp, 'update'));
fs.writeFileSync(path.join(tmp, 'update/content.json'), JSON.stringify({ version: '2027.1.1' })); // 잠금을 한 번 푼 PC
const env = { ...process.env, DA_DATA_DIR: tmp, DA_UPDATE_TEST: path.join(tmp, 'keys.json'), DA_USE_MOCK: '1', ...(process.platform === 'win32' ? { ProgramData: tmp } : {}) };
delete env.ELECTRON_RUN_AS_NODE;

const app = await _electron.launch({ executablePath: createRequire(path.join(root, 'apps/desktop/package.json'))('electron'), args: [path.join(root, 'apps/desktop'), '--no-sandbox'], env });
try {
  const page = await app.firstWindow();
  const call = (op, body) => page.evaluate(([o, b]) => window.da.invoke(o, b ? { body: b } : {}), [op, body]).then((r) => r.body.data);
  const until = async (ok) => { for (let i = 0; i < 100; i += 1) { const s = await call('update.status'); if (ok(s)) return s; await new Promise((r) => { setTimeout(r, 100); }); } throw new Error('기다렸지만 상태가 바뀌지 않음'); };

  const first = await call('update.status');
  assert.deepEqual([first.enabled, first.phase, first.checkedAt, first.operator], [true, 'idle', null, false]);

  files['latest.json'] = Buffer.from(feed(1));
  move = 'latest.json';
  assert.equal((await call('update.check')).checkedAt, null);
  assert.ok(!asked.some((a) => a.rel === 'moved'), '다른 주소로 따라가지 않음');
  move = null;

  cut = { name: entry.parts[0].path, at: 1_000_000 };
  await call('update.check');
  await until((s) => s.phase === 'idle' && asked.some((a) => a.rel === entry.parts[0].path));
  await new Promise((r) => { setTimeout(r, 800); });
  await call('update.check');
  const ready = await until((s) => s.phase === 'ready');
  assert.deepEqual([ready.target, ready.notes], ['0.9.1', ['가상 변경 1']]);
  const again = asked.filter((a) => a.rel === entry.parts[0].path);
  assert.equal(again.length, 2);
  assert.match(again[1].range, /^bytes=[1-9]\d*-$/, '끊긴 곳부터 이어받음');
  assert.ok(fs.readFileSync(path.join(tmp, 'update/app/0.9.1/setup.exe')).equals(data));
  assert.equal(fs.readFileSync(path.join(tmp, 'update/content/2099.1.1.daup'), 'utf8'), '자료');
  assert.ok(asked.every((a) => a.agent === 'DisciplineAssistant-Update' && !a.cookie), '버전·PC 정보를 보내지 않음');
  assert.deepEqual(await call('update.setServer', { server: 'http://evil.example' }), { saved: false }); // 운영자 모드가 아님
  assert.deepEqual(await call('update.installNow'), { started: false, reason: 'gone' }); // 개발 실행은 설치하지 않음
  console.log('UPDATE_DESKTOP_OK');
} finally {
  await app.close();
  srv.closeAllConnections();
  srv.close();
}
