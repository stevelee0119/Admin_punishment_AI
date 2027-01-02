// 새 판 확인·내려받기·준비(packages/bridge/updater.mjs, 2027-01-03 자동 업데이트 설계 8절). 사용: node --test tests/unit/updater.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createStore } from '../../packages/bridge/update-store.mjs';
import { createUpdater } from '../../packages/bridge/updater.mjs';
import { fileEntry, newKey, sha, sign } from './feed-helper.mjs';

const MIN = 60_000;
const DAY = 24 * 60 * MIN;
const K = newKey();
const tick = () => new Promise((r) => { setImmediate(r); });

/** 손으로 움직이는 시계. */
function fakeClock() {
  const c = { t: 1_800_000_000_000, q: [], now: () => c.t, busy: () => false };
  c.setTimeout = (fn, ms) => { const e = { fn, at: c.t + ms }; c.q.push(e); return e; };
  c.clearTimeout = (e) => { c.q = c.q.filter((x) => x !== e); };
  c.advance = async (ms) => {
    const end = c.t + ms;
    for (;;) {
      const e = c.q.filter((x) => x.at <= end).sort((a, b) => a.at - b.at)[0];
      if (!e) break;
      c.clearTimeout(e);
      c.t = e.at;
      e.fn();
      await settle(c);
    }
    c.t = end;
    await settle(c);
  };
  return c;
}
/** 내려받기(파일 쓰기 포함)가 끝날 때까지 기다린다. 디스크가 바쁘면 오래 걸리므로 시간만 세지 않는다. */
async function settle(c) {
  const until = Date.now() + 20_000;
  for (let i = 0; i < 3 || (c.busy() && Date.now() < until); i += 1) { await new Promise((r) => { setTimeout(r, 15); }); await tick(); }
}

/** 서버: 파일 이름 → 내용. down이면 연결되지 않는다. */
function server() {
  const s = { files: {}, asked: [], down: false, hold: null, held: 0, seq: 0 };
  s.fetch = async (url, o = {}) => {
    const rel = decodeURIComponent(new URL(url).pathname).replace('/da/', '');
    s.asked.push(rel);
    if (s.down) throw new TypeError('fetch failed');
    if (s.hold?.(rel)) {
      s.held += 1;
      await new Promise((_r, no) => { o.signal.addEventListener('abort', () => { s.held -= 1; no(new Error('abort')); }, { once: true }); });
    }
    return s.files[rel] === undefined ? new Response('', { status: 404 }) : new Response(s.files[rel], { status: 200 });
  };
  s.model = (text) => {
    const d = Buffer.from(text);
    const files = ['m.gguf', 'model-manifest.json'].map((n) => {
      const body = n === 'm.gguf' ? d : Buffer.from(JSON.stringify({ sha256: sha(d), file: 'm.gguf' }));
      const e = fileEntry(n, body, `models/${sha(d).slice(0, 12)}`);
      s.files[e.parts[0].path] = body;
      return e;
    });
    return { sha256: sha(d), files };
  };
  const models = { embed: s.model('embed-1'), rerank: s.model('rerank-1'), llm: s.model('llm-1') };
  s.publish = ({ app = '0.1.1', content = '2027.1.1', models: m = models, key = K, id = 'main', text = `설치 파일 ${app}` } = {}) => {
    const body = Buffer.from(text);
    const file = { ...fileEntry(`${app}.bin`, body, `app/${app}`), name: 'setup.exe' };
    s.files[file.parts[0].path] = body;
    const data = Buffer.from(`자료 ${content}`);
    const c = { ...fileEntry(`${content}.bin`, data, 'content'), name: `${content}.daup` };
    s.files[c.parts[0].path] = data;
    s.seq += 1;
    s.files['latest.json'] = sign({ type: 'update-feed', format: 1, sequence: s.seq, created_at: 'x', app: { version: app, notes: [`${app}에서 바뀐 것`], file }, models: m,
      content: { version: content, min_app_version: '0.1.0', file: c } }, key, id);
  };
  s.models = models;
  s.publish();
  return s;
}

function setup(over = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'da-up-'));
  const s = over.server ?? server();
  const clock = fakeClock();
  const logs = [];
  const local = { appVersion: '0.1.1', contentVersion: '2027.1.1', haveModels: new Set(Object.values(s.models).map((m) => m.sha256)), usesLlm: true };
  const dir = path.join(root, 'update');
  const store = createStore(dir);
  const ups = [];
  clock.busy = () => !s.held && ups.some((u) => u.job?.running);
  const make = (o = {}) => ups[ups.push(createUpdater({ fetch: s.fetch, store, modelsDir: path.join(root, 'models'), trusted: { keys: { main: K.pub }, spare: [] }, serverUrl: () => 'http://srv.example/da',
    local: () => local, freeBytes: async () => 100 * 1024 ** 3, clock, random: () => 0.5, log: (x) => logs.push(x), ...over.opts, ...o })) - 1];
  return { root, dir, s, clock, logs, local, store, make, up: make() };
}
const appFiles = (x) => x.s.asked.filter((a) => a.startsWith('app/'));
const exists = (...p) => fs.existsSync(path.join(...p));

test('켠 지 1분 뒤 처음, 그다음은 하루마다 확인한다', async () => {
  const x = setup();
  x.up.start();
  await x.clock.advance(MIN - 1);
  assert.equal(x.s.asked.length, 0);
  await x.clock.advance(1);
  assert.deepEqual(x.s.asked, ['latest.json']);
  await x.clock.advance(DAY - 1);
  assert.equal(x.s.asked.length, 1);
  await x.clock.advance(1);
  assert.equal(x.s.asked.length, 2);
  x.up.stop();
  await x.clock.advance(3 * DAY);
  assert.equal(x.s.asked.length, 2);
});

test('새 판은 0~30분 사이에 받기 시작하고, 다 받아야 준비됨이 된다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  x.up.start();
  await x.clock.advance(MIN);
  await x.clock.advance(15 * MIN - 1);
  assert.equal(appFiles(x).length, 0);
  assert.equal(x.up.ready(), null);
  await x.clock.advance(1);
  assert.deepEqual(x.up.ready(), { version: '0.1.5', notes: ['0.1.5에서 바뀐 것'] });
  const st = x.up.status();
  assert.deepEqual([st.enabled, st.phase, st.current, st.target, st.notes], [true, 'ready', '0.1.1', '0.1.5', ['0.1.5에서 바뀐 것']]);
  assert.equal((await x.up.recheck()).setup, path.join(x.dir, 'app', '0.1.5', 'setup.exe'));
});

test('직접 확인을 누르면 기다리지 않고 바로 받는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.status().phase, 'ready');
  assert.equal(x.up.status().checkedAt, x.clock.now());
});

test('몇 판을 건너뛰었어도 최신본 하나만 받는다', async () => {
  const x = setup();
  for (const v of ['0.1.2', '0.1.3', '0.1.9']) x.s.publish({ app: v });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.deepEqual(appFiles(x), ['app/0.1.9/0.1.9.bin']);
  assert.equal(x.up.ready().version, '0.1.9');
});

test('자료만 바뀌면 자료만 받고 설치할 것은 없다', async () => {
  const x = setup();
  x.s.publish({ content: '2027.20.1' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready(), null);
  assert.equal(x.up.status().phase, 'idle');
  assert.equal(appFiles(x).length, 0);
  assert.equal(fs.readFileSync(path.join(x.dir, 'content', '2027.20.1.daup'), 'utf8'), '자료 2027.20.1');
});

test('서버가 꺼져 있으면 조용히 넘어가고 다음에 다시 본다', async () => {
  const x = setup();
  x.s.down = true;
  x.up.start();
  await x.clock.advance(MIN);
  assert.deepEqual([x.up.status().phase, x.up.status().checkedAt], ['idle', null]);
  assert.equal(x.logs.length, 1);
  x.s.down = false;
  x.s.publish({ app: '0.1.5' });
  await x.clock.advance(DAY + 30 * MIN);
  assert.equal(x.up.ready().version, '0.1.5');
});

test('받다가 끊기면 한 시간 뒤 이어서 받는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  const body = x.s.files['app/0.1.5/0.1.5.bin'];
  delete x.s.files['app/0.1.5/0.1.5.bin'];
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.status().phase, 'idle');
  x.s.files['app/0.1.5/0.1.5.bin'] = body;
  await x.clock.advance(90 * MIN);
  assert.equal(x.up.status().phase, 'ready');
});

test('받는 중에 더 새 판이 올라오면 새것만 준비된다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  x.s.hold = (rel) => rel.startsWith('app/0.1.5');
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.status().phase, 'downloading');
  await x.up.check({ soon: true }); // 같은 목록이면 받던 것을 그대로 둔다
  assert.equal(appFiles(x).length, 1);
  x.s.publish({ app: '0.1.6' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready().version, '0.1.6');
  assert.deepEqual(fs.readdirSync(path.join(x.dir, 'app')), ['0.1.6']);
});

test('새 판에 필요한 모델을 먼저 받고, 덜 받았으면 준비됨이 아니다', async () => {
  const x = setup();
  const embed = x.s.model('embed-2');
  x.s.publish({ app: '0.1.5', models: { ...x.s.models, embed } });
  const folder = path.join(x.root, 'models', `embed-${embed.sha256.slice(0, 12)}`);
  const list = embed.files[1].parts[0].path;
  const body = x.s.files[list];
  delete x.s.files[list];
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready(), null);
  assert.ok(exists(folder, 'm.gguf') && !exists(folder, 'model-manifest.json')); // 목록 파일은 맨 마지막: 있으면 다 받은 것
  x.s.files[list] = body;
  await x.clock.advance(2 * 60 * MIN);
  assert.equal(x.up.ready().version, '0.1.5');
  assert.ok(exists(folder, 'model-manifest.json'));
});

test('받은 모델 가운데 더 쓰지 않는 것만 지운다', async () => {
  const x = setup();
  const embed = x.s.model('embed-2');
  x.s.publish({ app: '0.1.5', models: { ...x.s.models, embed } });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  const mine = path.join(x.root, 'models', `embed-${embed.sha256.slice(0, 12)}`);
  const other = path.join(x.root, 'models', 'embed-000000000000'); // 설치 명령이 넣은 것
  fs.mkdirSync(other, { recursive: true });
  x.local.haveModels.add(embed.sha256);
  x.s.publish({ app: '0.1.6', models: { ...x.s.models, embed: x.s.model('embed-3') } });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.ok(!exists(mine) && exists(other));
});

test('지금 판이 쓰는 모델은 새 목록에 없어도 지우지 않는다', async () => {
  const x = setup();
  const embed = x.s.model('embed-2');
  x.store.set({ models: [`embed-${embed.sha256.slice(0, 12)}`] });
  const mine = path.join(x.root, 'models', `embed-${embed.sha256.slice(0, 12)}`);
  fs.mkdirSync(mine, { recursive: true });
  x.up = x.make({ inUse: () => new Set([embed.sha256]) });
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  assert.ok(exists(mine));
});

test('거둬들인 판은 설치 직전에 지운다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.s.publish({ app: '0.1.1' });
  assert.equal(await x.up.recheck(), null);
  assert.equal(x.up.ready(), null);
  assert.ok(!exists(x.dir, 'app', '0.1.5'));
});

test('설치 직전에 서버가 5초 안에 답하지 않으면 받아 둔 것을 그대로 설치한다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.s.hold = (rel) => rel === 'latest.json';
  const going = x.up.recheck();
  await x.clock.advance(4999);
  let done = false;
  going.then(() => { done = true; });
  await tick();
  assert.equal(done, false);
  await x.clock.advance(1);
  assert.equal((await going).version, '0.1.5');
});

test('받아 둔 설치 파일이나 목록이 바뀌었으면 설치하지 않는다', async () => {
  for (const name of ['setup.exe', 'latest.json']) {
    const x = setup();
    x.s.publish({ app: '0.1.5' });
    await x.up.check({ soon: true });
    await x.clock.advance(0);
    const f = path.join(x.dir, 'app', '0.1.5', name);
    fs.writeFileSync(f, fs.readFileSync(f, 'utf8').replace('설치', '가짜').replace('0.1.5', '0.1.6'));
    if (name === 'setup.exe') fs.writeFileSync(f, '가짜');
    x.s.down = true;
    assert.equal(await x.up.recheck(), null, name);
    assert.equal(x.up.ready(), null, name);
  }
});

test('서명이 틀리거나 모르는 키면 아무것도 받지 않는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5', key: newKey() });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.deepEqual([x.up.status().phase, appFiles(x).length], ['idle', 0]);
  assert.match(x.logs.at(-1), /signature/);
});

test('더 옛 목록을 다시 올려도 받지 않고, 껐다 켜도 기억한다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  const old = x.s.files['latest.json'];
  x.s.publish({ app: '0.1.6' });
  await x.up.check();
  x.up.stop();
  x.s.files['latest.json'] = old;
  const again = x.make();
  await again.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(again.ready(), null);
  assert.match(x.logs.at(-1), /old_sequence/);
});

test('같은 판 설치가 두 번 실패하면 멈추고, 새 번호면 다시 한다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.store.set({ attempts: { '0.1.5': 1 } });
  assert.equal(x.up.ready().version, '0.1.5');
  x.store.set({ attempts: { '0.1.5': 2 } });
  assert.deepEqual([x.up.ready(), x.up.status().phase, x.up.status().target], [null, 'failed', '0.1.5']);
  const n = appFiles(x).length;
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(appFiles(x).length, n);
  x.s.publish({ app: '0.1.6' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready().version, '0.1.6');
});

test('빈 공간이 모자라면 받지 않고 알린다', async () => {
  const x = setup({ opts: { freeBytes: async () => 1000 } });
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.status().phase, 'no_space');
  assert.equal(appFiles(x).length, 0);
});

test('주소나 등록된 공개키가 없으면 꺼지고 아무 요청도 하지 않는다', async () => {
  for (const [o, reason] of [[{ serverUrl: () => null }, 'no_server'], [{ trusted: { keys: {}, spare: [] } }, 'no_key']]) {
    const x = setup({ opts: o });
    x.up.start();
    await x.clock.advance(DAY * 2);
    await x.up.check({ soon: true });
    assert.deepEqual([x.up.status().enabled, x.up.status().reason, x.s.asked.length], [false, reason, 0]);
  }
});

test('설치 폴더의 모델을 옮기지 못했으면 준비된 판도 설치하지 않는다', async () => {
  const x = setup({ opts: { blocked: () => true } });
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.deepEqual([x.up.ready(), x.up.status().phase], [null, 'blocked']);
});

test('기록 파일이 깨졌어도 처음부터 다시 한다', async () => {
  const x = setup();
  fs.mkdirSync(x.dir, { recursive: true });
  fs.writeFileSync(path.join(x.dir, 'state.json'), '{"seen":');
  x.s.publish({ app: '0.1.5' });
  const up = x.make({ store: createStore(x.dir) });
  await up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(up.ready().version, '0.1.5');
});

test('예비 키로 바꾼 뒤에는 새어 나간 키로 받은 같은 번호의 파일을 설치하지 않는다', async () => {
  const spare = newKey();
  const x = setup({ opts: { trusted: { keys: { main: K.pub, spare: spare.pub }, spare: ['spare'] } } });
  x.s.publish({ app: '0.1.5', content: '2099.1.1', text: '나쁜 파일' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready().version, '0.1.5');
  x.s.publish({ app: '0.1.5', content: '2027.2.1', text: '진짜 파일', key: spare, id: 'spare' });
  assert.equal(await x.up.recheck(), null);
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(fs.readFileSync((await x.up.recheck()).setup, 'utf8'), '진짜 파일');
  assert.deepEqual(fs.readdirSync(path.join(x.dir, 'content')), ['2027.2.1.daup']);
});

test('은퇴한 키로 서명한 목록과 함께 받은 것은 서버가 꺼져 있어도 설치하지 않는다', async () => {
  const x = setup({ opts: { trusted: { keys: { main: K.pub, spare: newKey().pub }, spare: ['spare'] } } });
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.store.set({ seen: { sequence: 9, spareUsed: 'spare' } });
  x.s.down = true;
  assert.equal(await x.up.recheck(), null);
});

test('같은 파일을 예비 키로 다시 서명해 올리면 다시 받지 않고 그대로 설치한다', async () => {
  const spare = newKey();
  const x = setup({ opts: { trusted: { keys: { main: K.pub, spare: spare.pub }, spare: ['spare'] } } });
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.s.publish({ app: '0.1.5', key: spare, id: 'spare' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.s.down = true;
  assert.equal((await x.up.recheck()).version, '0.1.5');
  assert.equal(appFiles(x).length, 1);
});

test('설치 직전에 더 새 판이 있으면 까닭을 알려 주고 새 판을 받기 시작한다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  x.s.publish({ app: '0.1.6' });
  assert.equal(await x.up.recheck(), null);
  assert.equal(x.up.refusal, 'newer');
  await x.clock.advance(0);
  assert.equal(x.up.ready().version, '0.1.6');
  x.s.publish({ app: '0.1.1' });
  assert.equal(await x.up.recheck(), null);
  assert.equal(x.up.refusal, 'gone');
});

test('서버의 파일이 목록과 계속 다르면 매시간 다시 받지 않는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  x.s.files['app/0.1.5/0.1.5.bin'] = Buffer.from('다른 것 '.repeat(20));
  x.up.start();
  await x.clock.advance(DAY);
  assert.ok(appFiles(x).length <= 3, String(appFiles(x).length));
});

test('지금 판의 설치 파일이 남아 있으면 확인할 때 지운다', async () => {
  const x = setup();
  const left = path.join(x.dir, 'app', '0.1.1');
  fs.mkdirSync(left, { recursive: true });
  await x.up.check();
  assert.ok(!fs.existsSync(left));
});

test('받아 둔 설치 파일을 누가 지웠으면 다시 받는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  fs.rmSync(path.join(x.dir, 'app'), { recursive: true });
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(x.up.ready().version, '0.1.5');
});

test('꺼져 있으면 예전에 본 새 판을 말하지 않는다', async () => {
  const x = setup({ opts: { trusted: { keys: {}, spare: [] } } });
  x.store.set({ target: '0.1.9' });
  assert.equal(x.up.status().target, null);
});

test('상태를 파일에 쓰지 못해도 프로그램은 계속한다', async () => {
  const x = setup();
  fs.mkdirSync(x.dir, { recursive: true });
  fs.mkdirSync(path.join(x.dir, 'state.json', 'x'), { recursive: true }); // 이름을 바꿔 넣을 수 없음
  x.store.set({ target: '0.1.9' });
  assert.equal(x.store.get().target, '0.1.9');
});

const HOUR = 60 * MIN;
/** 목록에 적힌 크기를 크게 보이게 한 새 판(실제 내용은 작음). 받기 시작하는 때만 본다. */
function bigRelease(x, size) {
  x.s.publish({ app: '0.1.5' });
  const { payload } = JSON.parse(x.s.files['latest.json']);
  const feed = JSON.parse(payload);
  feed.app.file.size = size;
  feed.app.file.parts[0].size = size;
  x.s.files['latest.json'] = sign(feed, K, 'main');
}
const firstAsk = async (x, hours) => { for (let h = 0; h <= hours; h += 1) { if (appFiles(x).length) return h; await x.clock.advance(HOUR); } return null; };

test('큰 새 판은 네 시간에 나누어 받기 시작한다(200대가 100Mbps 서버에서 함께 받아도 몰리지 않게)', async () => {
  for (const [r, from, to] of [[0.01, 0, 1], [0.5, 2, 3], [0.99, 3, 5]]) {
    const x = setup({ opts: { random: () => r } });
    bigRelease(x, 250_000_000);
    await x.up.check();
    const h = await firstAsk(x, 6);
    assert.ok(h !== null && h >= from && h <= to, `${r}: ${h}`);
  }
});

test('더 큰 것은 여러 날에 나누고, 껐다 켜도 정한 날을 지킨다', async () => {
  const x = setup({ opts: { random: () => 0.9 } });
  bigRelease(x, 780_000_000); // 사흘에 나눔
  await x.up.check();
  await x.clock.advance(20 * HOUR);
  x.up.stop();
  const again = x.make({ random: () => 0 });
  await again.check();
  await x.clock.advance(20 * HOUR);
  assert.equal(appFiles(x).length, 0);
  await again.check();
  await x.clock.advance(12 * HOUR); // 이틀 뒤 3.6시간
  assert.ok(appFiles(x).length > 0);
});

test('하루에 20분만 켜는 PC도 정한 때가 지나면 다음에 켤 때 받는다', async () => {
  const x = setup({ opts: { random: () => 0.9 } }); // 첫날 3.6시간 뒤로 정해진다
  bigRelease(x, 250_000_000);
  let days = 0;
  let up = x.up;
  for (; days < 10 && !appFiles(x).length; days += 1) {
    await up.check();
    await x.clock.advance(20 * MIN);
    up.stop();
    await x.clock.advance(23 * HOUR + 40 * MIN);
    up = x.make({ random: () => 0.9 });
  }
  assert.equal(days, 2);
});

test('서버가 바쁘다고 하면 서버가 적은 시간 뒤에 다시 받는다', async () => {
  const x = setup();
  x.s.publish({ app: '0.1.5' });
  let asked = 0;
  const { fetch } = x.s;
  x.up.fetch = (url, o) => (String(url).endsWith('latest.json') ? fetch(url, o) : (asked += 1, Promise.resolve(new Response('', { status: 503, headers: { 'retry-after': '7200' } }))));
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(asked, 1);
  await x.clock.advance(119 * MIN);
  assert.equal(asked, 1);
  await x.clock.advance(41 * MIN);
  assert.ok(asked > 1);
});

test('사용자가 지금 확인을 누르면 큰 것도 바로 받고, 속도도 늦추지 않는다', async () => {
  const x = setup();
  bigRelease(x, 780_000_000);
  await x.up.check({ soon: true });
  await x.clock.advance(0);
  assert.equal(appFiles(x).length, 1);
});

test('자료는 큰 새 판을 기다리지 않고 먼저 받는다', async () => {
  const x = setup({ opts: { random: () => 0.9 } });
  x.s.publish({ app: '0.1.5', content: '2027.2.1' });
  const feed = JSON.parse(JSON.parse(x.s.files['latest.json']).payload);
  feed.app.file.size = 780_000_000;
  feed.app.file.parts[0].size = 780_000_000;
  x.s.files['latest.json'] = sign(feed, K, 'main');
  await x.up.check();
  await x.clock.advance(31 * MIN);
  assert.ok(exists(x.dir, 'content', '2027.2.1.daup'));
  assert.equal(appFiles(x).length, 0);
  await x.up.check();
  await x.clock.advance(31 * MIN);
  assert.equal(x.s.asked.filter((a) => a.startsWith('content/')).length, 1);
});
