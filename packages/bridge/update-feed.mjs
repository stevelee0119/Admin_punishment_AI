// 인트라넷 서버의 업데이트 목록(latest.json) 검증과 받을 것 정하기(2027-01-03 자동 업데이트 설계 7절). 입출력은 하지 않는다.
// 목록: {payload: 글, signing_key_id, signature}. 서명은 payload 글의 UTF-8 바이트에 한 Ed25519 서명이다.
// 목록 형식은 더하기만 한다(이름·뜻을 바꾸거나 지우지 않음). 오래 꺼 둔 PC의 옛 판도 새 목록을 읽어야 바로 최신본이 된다.
import crypto from 'node:crypto';

const MAX_TEXT = 1024 * 1024;
const SPKI_HEAD = Buffer.from('302a300506032b6570032100', 'hex'); // Ed25519 공개키 32바이트 앞에 붙는 DER 머리
const SEGMENT = /^[0-9A-Za-z가-힣_-][0-9A-Za-z가-힣._-]*$/;
export const SEARCH_ROLES = ['embed', 'rerank'];
const ROLES = [...SEARCH_ROLES, 'llm'];

class Refused extends Error { constructor(reason) { super(reason); this.reason = reason; } }
const need = (ok, reason = 'format') => { if (!ok) throw new Refused(reason); };

const isObject = (v) => typeof v === 'object' && v !== null && !Array.isArray(v);
const isSize = (v) => Number.isSafeInteger(v) && v > 0;
const isSha = (v) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const isVersion = (v) => typeof v === 'string' && /^\d+\.\d+\.\d+$/.test(v);
const isSafeName = (v) => typeof v === 'string' && SEGMENT.test(v) && !v.endsWith('.');
const isSafePath = (v) => typeof v === 'string' && v.split('/').every(isSafeName);

export function isNewer(a, b) {
  const [x, y] = [a, b].map((v) => v.split('.').map(Number));
  for (let i = 0; i < 3; i += 1) if (x[i] !== y[i]) return x[i] > y[i];
  return false;
}

function parse(text) {
  try { return JSON.parse(text); } catch { throw new Refused('format'); }
}

function publicKey(trusted, id) {
  const raw = Object.hasOwn(trusted.keys, id) ? Buffer.from(trusted.keys[id], 'base64') : null;
  need(raw?.length === 32, 'unknown_key');
  return crypto.createPublicKey({ key: Buffer.concat([SPKI_HEAD, raw]), format: 'der', type: 'spki' });
}

function checkFile(f) {
  need(isObject(f) && isSize(f.size) && isSha(f.sha256) && Array.isArray(f.parts) && f.parts.length > 0);
  need(isSafeName(f.name), 'path');
  for (const p of f.parts) {
    need(isObject(p) && isSize(p.size) && isSha(p.sha256));
    need(isSafePath(p.path), 'path');
  }
  need(f.parts.reduce((n, p) => n + p.size, 0) === f.size);
}

function checkFeed(feed) {
  need(isObject(feed) && feed.type === 'update-feed' && feed.format === 1 && isSize(feed.sequence) && isObject(feed.models));
  for (const item of [feed.app, feed.content]) {
    need(isObject(item) && isVersion(item.version));
    checkFile(item.file);
  }
  need(isVersion(feed.content.min_app_version));
  for (const role of ROLES.filter((r) => feed.models[r] !== undefined)) { // 쓰지 않게 된 모델은 나중 목록에서 빠질 수 있다
    const m = feed.models[role];
    need(isObject(m) && isSha(m.sha256) && Array.isArray(m.files) && m.files.length > 0);
    m.files.forEach(checkFile);
  }
}

/** 다시 올린 옛 목록과, 예비 키로 바꾼 뒤의 평소 키를 거절하고 기억할 것을 돌려준다. */
function checkOrder(sequence, id, trusted, seen) {
  const spare = trusted.spare.includes(id);
  const switched = seen.spareUsed !== null && trusted.spare.includes(seen.spareUsed); // 키를 바꾼 새 판에서는 풀린다
  need(spare || !switched, 'retired_key');
  need(sequence >= seen.sequence || (spare && !switched), 'old_sequence'); // 새어 나간 키가 큰 순번을 써도 예비 키로 되찾는다
  return { sequence, spareUsed: spare ? id : null };
}

/**
 * 목록 글을 검증한다. trusted: trusted_keys.json, seen: 지난번에 돌려준 seen(처음은 {sequence: 0, spareUsed: null}).
 * 돌려줌: {ok: true, feed, seen} 또는 {ok: false, reason: 'format'|'signature'|'unknown_key'|'old_sequence'|'retired_key'|'path'}
 */
export function readFeed(text, trusted, seen) {
  try {
    need(text.length <= MAX_TEXT);
    const t = parse(text);
    need(isObject(t) && [t.payload, t.signing_key_id, t.signature].every((v) => typeof v === 'string'));
    const key = publicKey(trusted, t.signing_key_id);
    need(crypto.verify(null, Buffer.from(t.payload, 'utf8'), key, Buffer.from(t.signature, 'base64')), 'signature');
    const feed = parse(t.payload); // 서명을 확인한 뒤에만 읽는다
    checkFeed(feed);
    return { ok: true, feed, seen: checkOrder(feed.sequence, t.signing_key_id, trusted, seen) };
  } catch (e) {
    if (e instanceof Refused) return { ok: false, reason: e.reason };
    throw e;
  }
}

/**
 * 이 PC가 받을 것. local: {appVersion, contentVersion(모르면 null), haveModels: 가진 모델의 확인값 Set, usesLlm: AI 모델을 쓰는 PC인지}
 * 돌려줌: {app: 목록의 app 항목|null, models: [{role, model}], content: 목록의 content 항목|null}
 */
export function plan(feed, local) {
  const withdrawn = isNewer(local.appVersion, feed.app.version); // 거둬들인 목록은 지금보다 옛 판을 가리킨다
  const roles = withdrawn ? [] : local.usesLlm ? ROLES : SEARCH_ROLES;
  return {
    app: isNewer(feed.app.version, local.appVersion) ? feed.app : null,
    models: roles.map((role) => ({ role, model: feed.models[role] })).filter(({ model }) => model && !local.haveModels.has(model.sha256)),
    content: local.contentVersion !== null && isNewer(feed.content.version, local.contentVersion) ? feed.content : null,
  };
}
