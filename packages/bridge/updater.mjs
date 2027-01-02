// 새 판 확인·내려받기·준비(2027-01-03 자동 업데이트 설계 8절). 설치는 update-install.mjs, 화면·창과의 연결은 apps/desktop/main/updates.mjs.
import fs from 'node:fs';
import path from 'node:path';
import { modelFolder } from './model-paths.mjs';
import { fetchFile, matches } from './update-download.mjs';
import { isNewer, plan, readFeed } from './update-feed.mjs';

const MIN = 60_000;
const FIRST = MIN;
const EVERY = 24 * 60 * MIN;
const RETRY = 60 * MIN;
const SPREAD = 30 * MIN;      // PC가 한꺼번에 몰리지 않게 이 사이 아무 때나 받기 시작한다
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

class Updater {
  /**
   * o: {fetch, store, modelsDir, trusted, serverUrl(): 주소|null, local(): plan()의 local, freeBytes(dir), clock: {now, setTimeout, clearTimeout},
   *     random, log, blocked(): 설치를 미뤄야 하는지, inUse(): 지금 판이 쓰는 모델의 확인값 Set}
   */
  constructor(o) { Object.assign(this, { blocked: () => false, inUse: () => new Set() }, o); this.job = null; this.timer = null; this.problem = null; }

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
    const items = this.items(feed);
    const key = JSON.stringify(items.map((i) => i.file.sha256));
    if (this.job?.key !== key) {
      this.cancel();
      this.problem = null;
      if (items.length) this.job = { key, items, text, feed, stop: new AbortController(), timer: null, running: false, done: 0 };
    }
    if (!this.job || this.job.running) return;
    this.clock.clearTimeout(this.job.timer);
    const { job } = this;
    job.timer = this.clock.setTimeout(() => this.run(job), soon ? 0 : this.random() * SPREAD);
  }

  /** 받을 파일을 차례대로: 자료, 새 판에 필요한 모델(목록 파일은 맨 마지막), 설치 파일. */
  items(feed) {
    const todo = plan(feed, this.local());
    const skip = todo.app && (this.state.ready === todo.app.version || this.gaveUp(todo.app.version));
    const models = skip && this.gaveUp(todo.app.version) ? [] : todo.models;
    return [
      ...(todo.content ? [{ dir: path.join(this.store.dir, 'content'), file: todo.content.file }] : []),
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

  /** 목록의 판이 아닌 받은 설치 파일과, 지금 판도 목록의 판도 쓰지 않는 받은 모델을 지운다. */
  clean(feed) {
    const { ready, models } = this.state;
    if (ready && ready !== feed.app.version) this.store.set({ ready: null });
    if (this.job && this.job.feed.app.version !== feed.app.version) this.cancel();
    for (const d of this.listed(this.appDir)) if (d !== feed.app.version) this.remove(path.join(this.appDir, d));
    const keep = new Set([...this.inUse(), ...Object.values(feed.models).map((m) => m.sha256)].map((s) => s.slice(0, 12)));
    const gone = models.filter((m) => !keep.has(m.split('-')[1]));
    gone.forEach((m) => this.remove(path.join(this.modelsDir, m)));
    if (gone.length) this.store.set({ models: models.filter((m) => !gone.includes(m)) });
  }

  listed(dir) { try { return fs.readdirSync(dir); } catch { return []; } }

  remove(p) { try { fs.rmSync(p, { recursive: true, force: true }); } catch { /* 아직 쓰는 중이면 다음 확인 때 */ } }

  async run(job) {
    job.running = true;
    job.total = job.items.reduce((n, i) => n + i.file.size, 0);
    try {
      for (const i of job.items) {
        if (i.folder && !this.state.models.includes(i.folder)) this.store.set({ models: [...this.state.models, i.folder] });
        const before = job.done;
        await fetchFile({ fetch: this.fetch, base: this.base(), file: i.file, dir: i.dir, signal: job.stop.signal,
          freeBytes: () => this.freeBytes(i.dir), onProgress: (n) => { job.done = before + n; } });
        job.done = before + i.file.size;
        if (i.app) this.keep(i, job);
      }
    } catch (e) {
      if (this.job === job) this.failed(e);
      return;
    }
    if (this.job === job) this.job = null;
  }

  /** 다 받았다. 설치 직전에 서명을 다시 볼 수 있게 목록도 함께 둔다. */
  keep(item, job) {
    fs.writeFileSync(path.join(item.dir, 'latest.json'), job.text, 'utf8');
    this.store.set({ ready: item.app });
    this.log(`새 판 준비됨: ${item.app}`);
  }

  failed(e) {
    this.job = null;
    this.problem = e.code === 'space' ? 'no_space' : null;
    this.log(`업데이트를 받지 못함: ${e.code ?? e.name}`);
    this.schedule(RETRY);
  }

  /** 설치할 수 있는 판 {version, notes} 또는 null. */
  ready() {
    const { ready, notes } = this.state;
    if (!ready || this.blocked() || this.gaveUp(ready) || !isNewer(ready, this.local().appVersion)) return null;
    return fs.existsSync(path.join(this.appDir, ready, 'setup.exe')) ? { version: ready, notes } : null;
  }

  /** 설치 직전: 거둬들인 판인지(5초까지만 기다림), 서명과 파일이 그대로인지 본다. 돌려줌: {version, setup} 또는 null(받은 것도 지움). */
  async recheck() {
    const r = this.ready();
    if (!r) return null;
    const now = this.reason ? null : await this.latest(LAST_LOOK);
    const dir = path.join(this.appDir, r.version);
    const setup = path.join(dir, 'setup.exe');
    if ((!now || now.feed.app.version === r.version) && await this.intact(dir, setup, r.version)) return { version: r.version, setup };
    this.log(`받아 둔 판을 설치하지 않음: ${r.version}`);
    this.store.set({ ready: null });
    this.remove(dir);
    return null;
  }

  async intact(dir, setup, version) {
    let text;
    try { text = fs.readFileSync(path.join(dir, 'latest.json'), 'utf8'); } catch { return false; }
    const r = readFeed(text, this.trusted, { sequence: 0, spareUsed: null });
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
    const newer = target && isNewer(target, appVersion);
    return { enabled: !this.reason, reason: this.reason, server: this.serverUrl(), current: appVersion, content: contentVersion, checkedAt, phase: this.phase(),
      target: newer ? target : null, notes: newer ? notes : [], percent: this.job?.running ? Math.floor((this.job.done / this.job.total) * 100) : null };
  }
}

export const createUpdater = (o) => new Updater(o);
