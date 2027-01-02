// 서명된 업데이트 목록 검증과 받을 것 정하기(packages/bridge/update-feed.mjs). 사용: node --test tests/unit/update-feed.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { isNewer, plan, readFeed } from '../../packages/bridge/update-feed.mjs';
import { newKey, payload, sha, sign } from './feed-helper.mjs';

const K = newKey();
const S = newKey();
const trusted = { keys: { main: K.pub, spare: S.pub }, spare: ['spare'] };
const none = { sequence: 0, spareUsed: null };
const read = (text, seen = none, t = trusted) => readFeed(text, t, seen);
const reason = (...a) => { const r = read(...a); assert.equal(r.ok, false); return r.reason; };

test('바른 서명의 목록을 읽고 순번을 기억한다', () => {
  const r = read(sign(payload(), K, 'main'));
  assert.equal(r.ok, true);
  assert.equal(r.feed.app.version, '0.1.530');
  assert.deepEqual(r.seen, { sequence: 7, spareUsed: null });
});

test('내용을 한 글자라도 바꾸면 서명이 맞지 않는다', () => {
  const t = JSON.parse(sign(payload(), K, 'main'));
  assert.equal(reason(JSON.stringify({ ...t, payload: t.payload.replace('0.1.530', '0.1.531') })), 'signature');
  assert.equal(reason(JSON.stringify({ ...t, signature: 'AAAA' })), 'signature');
});

test('등록하지 않은 키, 꼴이 틀린 키', () => {
  assert.equal(reason(sign(payload(), newKey(), 'other')), 'unknown_key');
  assert.equal(reason(sign(payload(), K, 'main'), none, { keys: {}, spare: [] }), 'unknown_key');
  assert.equal(reason(sign(payload(), K, 'toString')), 'unknown_key');
  assert.equal(reason(sign(payload(), K, 'main'), none, { keys: { main: 'AAAA' }, spare: [] }), 'unknown_key');
});

test('목록이 아닌 응답(로그인 화면 HTML, 빈 글, 너무 큰 글)은 무시한다', () => {
  for (const t of ['<!doctype html><title>로그인</title>', '', 'null', '[]', '{"payload":1}', 'x'.repeat(1_048_577)]) assert.equal(reason(t), 'format');
});

test('서명은 맞지만 종류·꼴이 다른 것', () => {
  const bad = (o) => reason(sign(typeof o === 'string' ? o : payload(o), K, 'main'));
  for (const o of ['{깨짐', { type: 'content' }, { format: 2 }, { sequence: 0 }, { sequence: '7' }, { sequence: 1.5 },
    { app: { version: '0.1', file: payload().app.file } }, { app: { version: '0.1.1' } }]) assert.equal(bad(o), 'format');
  const f = payload().app.file;
  const withFile = (file) => bad({ app: { version: '0.1.1', notes: [], file } });
  assert.equal(withFile({ ...f, size: f.size + 1 }), 'format'); // 조각 크기의 합과 다름
  assert.equal(withFile({ ...f, sha256: 'zz' }), 'format');
  assert.equal(withFile({ ...f, parts: [] }), 'format');
});

test('옛 목록을 다시 올린 것은 받지 않고, 같은 순번은 받는다', () => {
  const t = sign(payload(), K, 'main');
  assert.equal(reason(t, { sequence: 8, spareUsed: null }), 'old_sequence');
  assert.equal(read(t, { sequence: 7, spareUsed: null }).ok, true);
});

test('예비 키는 순번과 상관없이 처음 한 번 받고, 그 뒤 평소 키는 받지 않는다', () => {
  const first = read(sign(payload({ sequence: 3 }), S, 'spare'), { sequence: 999_999, spareUsed: null });
  assert.deepEqual(first.seen, { sequence: 3, spareUsed: 'spare' });
  assert.equal(reason(sign(payload({ sequence: 1_000_000 }), K, 'main'), first.seen), 'retired_key');
  assert.equal(reason(sign(payload({ sequence: 2 }), S, 'spare'), first.seen), 'old_sequence');
  // 새 판에서 키를 바꿔 그 예비 키가 더는 예비가 아니면 새 평소 키를 받는다
  const N = newKey();
  assert.equal(read(sign(payload({ sequence: 4 }), N, 'new'), first.seen, { keys: { new: N.pub, spare2: K.pub }, spare: ['spare2'] }).ok, true);
});

test('폴더를 벗어나는 경로와 파일 이름을 거절한다', () => {
  for (const p of ['../x', 'a/../../x', '/x', 'C:/x', 'a\\x', 'a//x', './x', 'http://x/y', 'a/%2e%2e/x', 'a?x', '']) {
    const f = payload().app.file;
    assert.equal(reason(sign(payload({ app: { version: '0.1.1', notes: [], file: { ...f, parts: [{ ...f.parts[0], path: p }] } } }), K, 'main')), 'path', p);
  }
  for (const name of ['../x', 'a/b', '..', 'a\\b', '', 'CON.', 'a:b']) {
    assert.equal(reason(sign(payload({ app: { version: '0.1.1', notes: [], file: { ...payload().app.file, name } } }), K, 'main')), 'path', name);
  }
});

test('모르는 항목이 더 있어도 읽는다(새 판 목록을 옛 판이 읽음)', () => {
  const p = payload({ later: { a: 1 } });
  p.models.voice = { anything: true };
  p.app.extra = 1;
  assert.equal(read(sign(p, K, 'main')).ok, true);
});

test('첫 형식의 목록은 언제나 읽을 수 있다', () => {
  const dir = new URL('../fixtures/feed-v1/', import.meta.url);
  const r = readFeed(fs.readFileSync(new URL('latest.json', dir), 'utf8'), JSON.parse(fs.readFileSync(new URL('trusted_keys.json', dir), 'utf8')), none);
  assert.equal(r.ok, true);
  assert.deepEqual([r.feed.app.version, r.feed.content.version, Object.keys(r.feed.models)], ['0.1.530', '2027.110.1', ['embed', 'rerank', 'llm']]);
});

test('버전은 수로 견준다', () => {
  assert.ok(isNewer('0.1.10', '0.1.9') && isNewer('2027.1010.1', '2027.930.2') && isNewer('0.2.0', '0.1.999'));
  assert.ok(!isNewer('0.1.9', '0.1.9') && !isNewer('0.1.9', '0.1.10'));
});

const all = ['embed', 'rerank', 'llm'].map((r) => sha(Buffer.from(r)));
const local = (o = {}) => ({ appVersion: '0.1.524', contentVersion: '2027.102.1', haveModels: new Set(all), usesLlm: true, ...o });

test('여러 판을 건너뛰었어도 최신본 하나만 받는다', () => {
  const p = plan(payload(), local({ appVersion: '0.1.100' }));
  assert.equal(p.app.version, '0.1.530');
  assert.equal(p.content.version, '2027.110.1');
  assert.deepEqual(p.models, []);
});

test('자료만 새것이면 프로그램을 받지 않는다', () => {
  const p = plan(payload(), local({ appVersion: '0.1.530' }));
  assert.equal(p.app, null);
  assert.equal(p.content.version, '2027.110.1');
});

test('거둬들여 목록의 판이 지금보다 낮으면 아무것도 받지 않는다(그 판의 모델 포함)', () => {
  const p = plan(payload(), local({ appVersion: '0.1.540', contentVersion: '2027.110.1', haveModels: new Set() }));
  assert.deepEqual(p, { app: null, models: [], content: null });
});

test('검색용 모델은 없으면 받고, AI 모델은 쓰고 있는 PC에서만 받는다', () => {
  const roles = (l) => plan(payload(), l).models.map((m) => m.role);
  assert.deepEqual(roles(local({ haveModels: new Set() })), ['embed', 'rerank', 'llm']);
  assert.deepEqual(roles(local({ haveModels: new Set(), usesLlm: false })), ['embed', 'rerank']);
  assert.deepEqual(roles(local({ haveModels: new Set(all.slice(1)), appVersion: '0.1.530' })), ['embed']); // 프로그램이 같아도 빠진 모델은 채운다
});

test('목록에 없는 모델은 받지 않는다(AI 모델을 서버에 올리지 않은 경우)', () => {
  const p = payload();
  delete p.models.llm;
  const r = read(sign(p, K, 'main'));
  assert.equal(r.ok, true);
  assert.deepEqual(plan(r.feed, local({ haveModels: new Set() })).models.map((m) => m.role), ['embed', 'rerank']);
});

test('지금 자료 번호를 아직 모르면(한 번도 열지 않음) 자료를 받지 않는다', () => {
  assert.equal(plan(payload(), local({ contentVersion: null })).content, null);
});
