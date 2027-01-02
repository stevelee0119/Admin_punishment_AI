// 업데이트 파일 내려받기: 조각마다 이어받고, 크기와 확인값이 맞을 때만 완성한다(2027-01-03 자동 업데이트 설계 7·8절).
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const GB = 1024 ** 3;

/** code: offline(연결 안 됨·끊김) | missing(서버에 아직 없음) | mismatch(내용이 목록과 다름) | space(빈 공간 부족) | aborted */
export class UpdateError extends Error {
  /** after: 서버가 바쁘다며(busy) 적은 다시 물을 시간(Retry-After) */
  constructor(code, after = null) { super(code); this.code = code; this.after = after; }
}

async function hashInto(hash, file) {
  for await (const chunk of fs.createReadStream(file)) hash.update(chunk);
  return hash;
}

const sizeOf = (file) => fs.statSync(file, { throwIfNoEntry: false })?.size ?? 0;

export async function matches(file, { size, sha256 }) {
  return sizeOf(file) === size && (await hashInto(crypto.createHash('sha256'), file)).digest('hex') === sha256;
}

/** 오래 조용하면 끊는 신호. touch()로 다시 센다. */
function watchdog(signal, ms) {
  const quiet = new AbortController();
  let timer;
  const touch = () => { clearTimeout(timer); timer = setTimeout(() => quiet.abort(), ms); };
  touch();
  return { signal: signal ? AbortSignal.any([signal, quiet.signal]) : quiet.signal, touch, end: () => clearTimeout(timer) };
}

/** 응답 상태를 본다. 돌려줌: 이어 쓸 위치. */
function startAt(res, have) {
  if (res.status === 200) return 0; // 이어받기를 모르는 서버는 처음부터 준다
  if (res.status === 206 && res.headers.get('content-range')?.startsWith(`bytes ${have}-`)) return have;
  if (res.status === 416) throw new UpdateError('mismatch'); // 서버의 파일이 이미 받은 것보다 짧다
  if (res.status === 429 || res.status === 503) throw new UpdateError('busy', res.headers.get('retry-after'));
  throw new UpdateError(res.status === 404 ? 'missing' : 'offline');
}

async function request(ctx, part, have) {
  const res = await ctx.fetch(new URL(part.path, ctx.base), { redirect: 'error', cache: 'no-store', signal: ctx.dog.signal, headers: have ? { range: `bytes=${have}-` } : {} });
  return { res, from: startAt(res, have) };
}

/** 조각 하나를 tmp에 이어 쓰고 확인값을 본다. */
async function receive(ctx, part, tmp, done) {
  const have = sizeOf(tmp);
  const before = crypto.createHash('sha256');
  if (have) await hashInto(before, tmp); // 몇 GB면 오래 걸린다. 연결한 뒤에 하면 그동안 조용하다고 끊긴다
  ctx.dog = watchdog(ctx.signal, ctx.stallMs);
  const { res, from } = await request(ctx, part, have);
  const hash = from ? before : crypto.createHash('sha256');
  const out = await fs.promises.open(tmp, from ? 'a' : 'w');
  let size = from;
  const reader = res.body.getReader();
  const t0 = performance.now();
  try {
    for (;;) {
      const { done: end, value } = await reader.read();
      if (end) break;
      ctx.dog.touch();
      size += value.length;
      if (size > part.size) throw new UpdateError('mismatch');
      hash.update(value);
      await out.write(value);
      ctx.onProgress(done + size);
      const ahead = ((size - from) * 8000) / ctx.bps - (performance.now() - t0);
      if (ahead > 10) await new Promise((r) => { setTimeout(r, Math.min(ahead, 1000)); }); // 읽지 않는 동안 서버도 보내기를 늦춘다
    }
    await out.sync();
  } finally {
    await out.close();
    reader.cancel().catch(() => {});
  }
  if (size < part.size) throw new UpdateError('offline');
  if (hash.digest('hex') !== part.sha256) throw new UpdateError('mismatch');
}

async function fetchPart(ctx, part, target, done) {
  if (await matches(target, part)) return;
  const tmp = `${target}.tmp`;
  if (sizeOf(tmp) >= part.size) fs.rmSync(tmp); // 다 받았는데 이름을 바꾸기 전에 꺼진 경우 등
  try {
    await receive(ctx, part, tmp, done);
  } catch (e) {
    const code = ctx.signal?.aborted ? 'aborted' : e instanceof UpdateError ? e.code : e.code === 'ENOSPC' ? 'space' : 'offline';
    if (code === 'mismatch') fs.rmSync(tmp, { force: true });
    throw new UpdateError(code, e.after);
  } finally {
    ctx.dog?.end();
  }
  fs.renameSync(tmp, target);
}

/** 조각을 이어 파일 하나로 만든다. 조각이 하나면 이름만 바꾼다. */
async function join(targets, file, dest) {
  if (targets.length > 1) {
    const tmp = `${dest}.join`;
    const out = fs.createWriteStream(tmp, { flush: true });
    for (const t of targets) for await (const chunk of fs.createReadStream(t)) if (!out.write(chunk)) await new Promise((r) => { out.once('drain', r); });
    await new Promise((resolve, reject) => { out.once('error', reject); out.end(resolve); });
    if (!(await matches(tmp, file))) { [tmp, ...targets].forEach((f) => fs.rmSync(f, { force: true })); throw new UpdateError('mismatch'); }
    fs.renameSync(tmp, dest);
    targets.forEach((f) => fs.rmSync(f));
  } else {
    fs.renameSync(targets[0], dest);
    if (!(await matches(dest, file))) { fs.rmSync(dest); throw new UpdateError('mismatch'); }
  }
  return dest;
}

/**
 * 목록의 파일 항목 하나를 dir에 받는다. 완성 파일의 경로를 돌려주고, 안 되면 UpdateError.
 * bps는 받는 속도 상한(초당 비트). 도중에 그만둔 것은 dir에 남아 다음에 이어받는다.
 */
export async function fetchFile({ fetch, base, file, dir, freeBytes, onProgress = () => {}, signal, stallMs = 60_000, bps = Infinity }) {
  const dest = path.join(dir, file.name);
  if (await matches(dest, file)) return dest;
  fs.mkdirSync(dir, { recursive: true });
  const targets = file.parts.map((_, i) => path.join(dir, `${file.name}.part${i + 1}`));
  const have = targets.reduce((n, t) => n + sizeOf(t) + sizeOf(`${t}.tmp`), 0);
  if (await freeBytes() < Math.max(0, file.size - have) * 2 + GB) throw new UpdateError('space');
  const ctx = { fetch, base: base.endsWith('/') ? base : `${base}/`, onProgress, signal, stallMs, bps };
  let done = 0;
  for (const [i, part] of file.parts.entries()) {
    await fetchPart(ctx, part, targets[i], done);
    done += part.size;
    onProgress(done);
  }
  return join(targets, file, dest);
}
