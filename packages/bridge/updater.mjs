// 새 판 확인·내려받기·준비(2027-01-03 자동 업데이트 설계 8절). 설치는 update-install.mjs, 화면·창과의 연결은 apps/desktop/main/updates.mjs.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { modelFolder } from './model-paths.mjs';
import { fetchFile, matches } from './update-download.mjs';
import { isNewer, plan, readFeed } from './update-feed.mjs';
import { SPEED, busyWait, waitFor } from './update-pace.mjs';

const MIN = 60_000;
const FIRST = MIN;
const EVERY = 24 * 60 * MIN;
const RETRY = 60 * MIN;
const LIST_WAIT = 30_000;
const LAST_LOOK = 5_000;      // 설치 직전 확인
const MAX_LIST = 1024 * 1024;
const MAX_ATTEMPTS = 2;       // 같은 판 설치를 시도하는 횟수

/** 글을 MAX_LIST까지만 읽는다. */
async function readText(res) {
  const chunks = [];
  let n = 0;
  for await (const c of res.body) {
    n += c.length;
    if (n > MAX_LIST) throw new Error('too big');
    chunks.push(c);
  }
  return Buffer.concat(chunks).toString('utf8');
}

function shaOf(file) { try { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); } catch { return null; } }

class Updater {
  /**
   * o: {fetch, store, modelsDir, trusted, serverUrl(): 주소|null, local(): plan()의 local, freeBytes(dir), clock: {now, setTimeout, clearTimeout},
   *     random, log, blocked(): 설치를 미뤄야 하는지, inUse(): 지금 판이 쓰는 모델의 확인값 Set}
   */
  constructor(o) { Object.assign(this, { blocked: () => false, inUse: () => new Set() }, o); this.job = null; this.timer = null; this.problem = null; this.refusal = null; this.mismatches = 0; }

  get reason() { return !this.serverUrl() ? 'no_server' : !Object.keys(this.trusted.keys).length ? 'no_key' : null; }

  get appDir() { return path.join(this.store.dir, 'app'); }

  start() { if (!this.reason) this.schedule(FIRST); }

  schedule(ms) {
    this.clock.clearTimeout(this.timer);
    this.timer = this.clock.setTimeout(() => { this.schedule(EVERY); this.check().catch((e) => this.log(`업데이트 확인 오류: ${e.name}`)); }, ms);
  }

  stop() { this.clock.clearTimeout(this.timer); this.cancel(); }

  cancel() {
    this.clock.clearTimeout(this.job?.timer);
    this.job?.stop.abort();
    this.job = null;
  }

  /** 서버의 목록을 읽고 검증한다. 못 읽거나 거절하면 null. */
  async latest(wait) {
    const quiet = new AbortController();
    const timer = this.clock.setTimeout(() => quiet.abort(), wait);
    let text;
    try {
      const res = await this.fetch(new URL('latest.json', this.base()), { signal: quiet.signal, redirect: 'error', cache: 'no-store' });
      if (res.status !== 200) throw new Error(`status ${res.status}`);
      text = await readText(res);
    } catch {
      this.log('업데이트 서버에서 목록을 받지 못함');
      return null;
    } finally {
      this.clock.clearTimeout(timer);
    }
    const r = readFeed(text, this.trusted, this.store.get().seen);
    if (!r.ok) { this.log(`업데이트 목록 거절: ${r.reason}`); return null; }
    this.store.set({ seen: r.seen, checkedAt: this.clock.now(), target: r.feed.app.version, notes: r.feed.app.notes ?? [] });
    return { text, feed: r.feed };
  }

  base() { const u = this.serverUrl(); return u.endsWith('/') ? u : `${u}/`; }

  /** 지금 확인한다. soon: 받을 것이 있으면 바로 받기 시작한다(사용자가 누른 경우). */
  async check({ soon = false } = {}) {
    if (this.reason) return this.status();
    const got = await this.latest(LIST_WAIT);
    if (got) this.settle(got, soon);
    return this.status();
  }

  /** 목록에 맞춰 받을 일을 정한다. */
  settle({ text, feed }, soon) {
    this.clean(feed);
    if (this.state.ready) this.saveList(this.state.ready, text); // 같은 파일을 다른 키로 다시 서명했을 수 있다
    const items = this.items(feed);
    const key = JSON.stringify(items.map((i) => i.file.sha256));
    if (this.job?.key !== key) {
      this.cancel();
      this.problem = null;
      if (items.length) this.job = { key, items, text, feed, stop: new AbortController(), timer: null, running: false, done: 0, total: items.reduce((n, i) => n + i.file.size, 0) };
    }
    if (!this.job || this.job.running) return;
    this.clock.clearTimeout(this.job.timer);
    const { job } = this;
    job.soon ||= soon;
    job.timer = this.clock.setTimeout(() => this.run(job), job.soon ? 0 : waitFor(job, this));
  }

  /** 받을 파일을 차례대로: 새 판에 필요한 모델(목록 파일은 맨 마지막), 설치 파일. 자료는 작고 급할 수 있어 먼저 따로 받는다. */
  items(feed) {
    const todo = plan(feed, this.local());
    const contentDir = path.join(this.store.dir, 'content');
    if (todo.content && !fs.existsSync(path.join(contentDir, todo.content.file.name))) return [{ dir: contentDir, file: todo.content.file }];
    const skip = todo.app && (this.state.ready === todo.app.version || this.gaveUp(todo.app.version));
    const models = skip && this.gaveUp(todo.app.version) ? [] : todo.models;
    return [
      ...models.flatMap(({ role, model }) => {
        const folder = modelFolder(role, model.sha256);
        const last = (f) => f.name === 'model-manifest.json';
        return [...model.files.filter((f) => !last(f)), ...model.files.filter(last)].map((file) => ({ dir: path.join(this.modelsDir, folder), file, folder }));
      }),
      ...(todo.app && !skip ? [{ dir: path.join(this.appDir, todo.app.version), file: todo.app.file, app: todo.app.version }] : []),
    ];
  }

  get state() { return this.store.get(); }

  gaveUp(version) { return (this.state.attempts[version] ?? 0) >= MAX_ATTEMPTS; }

  /** 받아 둔 설치 파일이 목록의 것과 같은 파일인지. 번호만 같고 내용이 다르면(새어 나간 키로 올린 것 등) 아니다. */
  isListed({ app: a }) { return this.state.ready === a.version && this.state.readySha === a.file.sha256; }

  /** 목록에 없는 받은 설치 파일·자료와, 지금 판도 목록의 판도 쓰지 않는 받은 모델을 지운다. */
  clean(feed) {
    const { ready, models } = this.state;
    if (this.job && this.job.feed.app.file.sha256 !== feed.app.file.sha256) this.cancel();
    if (ready && !(this.isListed(feed) && fs.existsSync(path.join(this.appDir, ready, 'setup.exe')))) this.drop(ready);
    const wanted = isNewer(feed.app.version, this.local().appVersion) ? feed.app.version : null;
    for (const d of this.listed(this.appDir)) if (d !== wanted) this.remove(path.join(this.appDir, d));
    this.cleanContent(feed.content.file);
    const keep = new Set([...this.inUse(), ...Object.values(feed.models).map((m) => m.sha256)].map((s) => s.slice(0, 12)));
    const gone = models.filter((m) => !keep.has(m.split('-')[1]));
    gone.forEach((m) => this.remove(path.join(this.modelsDir, m)));
    if (gone.length) this.store.set({ models: models.filter((m) => !gone.includes(m)) });
  }

  /** 백엔드는 받아 둔 자료 가운데 번호가 가장 높은 것을 쓴다. 목록에 없는 것을 남기지 않는다. */
  cleanContent(file) {
    const dir = path.join(this.store.dir, 'content');
    for (const f of this.listed(dir)) if (!f.startsWith(file.name) || (f === file.name && shaOf(path.join(dir, f)) !== file.sha256)) this.remove(path.join(dir, f));
  }

  drop(version) {
    this.store.set({ ready: null, readySha: null });
    this.remove(path.join(this.appDir, version));
  }

  listed(dir) { try { return fs.readdirSync(dir); } catch { return []; } }

  remove(p) { try { fs.rmSync(p, { recursive: true, force: true }); } catch { /* 아직 쓰는 중이면 다음 확인 때 */ } }

  async run(job) {
    job.running = true;
    try {
      for (const i of job.items) {
        if (i.folder && !this.state.models.includes(i.folder)) this.store.set({ models: [...this.state.models, i.folder] });
        const before = job.done;
        await fetchFile({ fetch: this.fetch, base: this.base(), file: i.file, dir: i.dir, signal: job.stop.signal, bps: job.soon ? undefined : SPEED,
          freeBytes: () => this.freeBytes(i.dir), onProgress: (n) => { job.done = before + n; } });
        job.done = before + i.file.size;
        if (i.app) this.keep(i, job);
      }
    } catch (e) {
      if (this.job === job) this.failed(e);
      return;
    }
    this.mismatches = 0;
    if (this.job !== job) return;
    this.job = null;
    if (!job.items.some((i) => i.app || i.folder)) this.settle(job, job.soon); // 자료를 받았으니 이어서 새 판
  }

  /** 다 받았다. 설치 직전에 서명을 다시 볼 수 있게 목록도 함께 둔다. */
  keep(item, job) {
    this.saveList(item.app, job.text);
    this.store.set({ ready: item.app, readySha: item.file.sha256 });
    this.log(`새 판 준비됨: ${item.app}`);
  }

  saveList(version, text) { fs.writeFileSync(path.join(this.appDir, version, 'latest.json'), text, 'utf8'); }

  failed(e) {
    this.job = null;
    this.problem = e.code === 'space' ? 'no_space' : null;
    this.log(`업데이트를 받지 못함: ${e.code ?? e.name}`);
    if (e.code === 'mismatch') this.mismatches += 1;
    this.schedule(e.code === 'busy' ? busyWait(e.after, this.random) : this.mismatches > 1 ? EVERY : RETRY); // 서버의 파일이 잘못 올라가 있으면 몇 GB를 매시간 다시 받지 않게
  }

  /** 설치할 수 있는 판 {version, notes} 또는 null. */
  ready() {
    const { ready, notes } = this.state;
    if (!ready || this.blocked() || this.gaveUp(ready) || !isNewer(ready, this.local().appVersion)) return null;
    return fs.existsSync(path.join(this.appDir, ready, 'setup.exe')) ? { version: ready, notes } : null;
  }

  /** 설치 직전: 거둬들인 판인지(5초까지만 기다림), 서명과 파일이 그대로인지 본다. 돌려줌: {version, setup}.
   * 안 되면 받은 것을 지우고 null, 까닭은 refusal: 'newer'(더 새 판이 있어 새로 받는 중) | 'gone'(거둬들였거나 파일이 바뀜). */
  async recheck() {
    const r = this.ready();
    this.refusal = 'gone';
    if (!r) return null;
    const now = this.reason ? null : await this.latest(LAST_LOOK);
    const dir = path.join(this.appDir, r.version);
    const setup = path.join(dir, 'setup.exe');
    if ((!now || this.isListed(now.feed)) && await this.intact(dir, setup, r.version)) return { version: r.version, setup };
    this.log(`받아 둔 판을 설치하지 않음: ${r.version}`);
    this.drop(r.version);
    if (now && isNewer(now.feed.app.version, r.version)) { this.refusal = 'newer'; this.settle(now, true); }
    return null;
  }

  async intact(dir, setup, version) {
    let text;
    try { text = fs.readFileSync(path.join(dir, 'latest.json'), 'utf8'); } catch { return false; }
    const r = readFeed(text, this.trusted, { sequence: 0, spareUsed: this.state.seen.spareUsed });
    return r.ok && r.feed.app.version === version && matches(setup, r.feed.app.file);
  }

  phase() {
    const { target } = this.state;
    const newer = target && isNewer(target, this.local().appVersion);
    if (this.ready()) return 'ready';
    if (newer && this.gaveUp(target)) return 'failed';
    if (newer && this.blocked()) return 'blocked';
    return this.job?.running ? 'downloading' : this.problem ?? 'idle';
  }

  status() {
    const { checkedAt, target, notes } = this.state;
    const { appVersion, contentVersion } = this.local();
    const newer = !this.reason && target && isNewer(target, appVersion);
    return { enabled: !this.reason, reason: this.reason, server: this.serverUrl(), current: appVersion, content: contentVersion, checkedAt, phase: this.phase(),
      target: newer ? target : null, notes: newer ? notes : [], percent: this.job?.running ? Math.floor((this.job.done / this.job.total) * 100) : null };
  }
}

export const createUpdater = (o) => new Updater(o);
