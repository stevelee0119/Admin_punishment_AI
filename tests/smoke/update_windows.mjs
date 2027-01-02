// Windows에서 자동 업데이트 전체 흐름(2027-01-03 계획 작업 10): 앞 판 설치 → 새 판을 받아 끌 때 설치 → 도중에 끊긴 설치 되살리기 → 자료만 바뀐 때 → 서버 꺼짐
// → 배포할 판은 시험 키를 거절 → '모든 사용자용'에서 옮기기(OLD_SETUP이 있을 때).
// 빌드한 win-unpacked의 사본에 시험용 공개키와 버전을 넣어 설치 파일 두 개를 만든다. 배포할 설치 파일은 바꾸지 않는다.
// 이 PC의 실제 자료 폴더와 설치를 건드리므로 CI에서만 돌린다. 사용: node tests/smoke/update_windows.mjs <작업 폴더>
import assert from 'node:assert/strict';
import { execFileSync, spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

if (process.platform !== 'win32' || process.env.CI !== 'true') throw new Error('이 PC의 설치와 자료를 바꾸는 시험이라 Windows CI에서만 돌립니다.');
const root = path.resolve(import.meta.dirname, '../..');
const work = path.resolve(process.argv[2]);
const desktop = path.join(root, 'apps/desktop');
const asar = createRequire(path.join(desktop, 'package.json'))('@electron/asar');
const { flipFuses, FuseVersion, FuseV1Options } = await import(pathToFileURL(createRequire(path.join(desktop, 'package.json')).resolve('@electron/fuses')).href);
const { _electron } = createRequire(path.join(root, 'tests/e2e/package.json'))('playwright');
const built = path.join(desktop, 'dist/win-unpacked');
const data = path.join(process.env.LOCALAPPDATA, 'DisciplineAssistant');
const common = path.join(process.env.ProgramData, 'DisciplineAssistant');
const KEY = 'db1ff9cd-b0cb-5b4c-857f-0753667682a7';
const RUN_ONCE = 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce';
const password = 'virtual-password-1234';
const sleep = (ms) => new Promise((r) => { setTimeout(r, ms); });
const say = (x) => console.log(`[${new Date().toISOString().slice(11, 19)}] ${x}`);
const python = (...a) => execFileSync(path.join(root, 'backend/.venv/Scripts/python.exe'), ['-I', path.join(root, 'tests/smoke/update_site.py'), ...a], { stdio: 'inherit' });

async function until(what, ok, seconds = 180) {
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await sleep(200)) if (await ok()) return;
  throw new Error(`${seconds}초 안에 되지 않음: ${what}`);
}
function reg(...a) {
  const r = spawnSync('reg', a, { encoding: 'utf8' });
  return r.status === 0 ? r.stdout : null;
}
/** 레지스트리 값 하나. 없으면 null. */
const regValue = (key, name) => /REG_SZ\s+(.*?)\r?\n/.exec(reg('query', key, '/v', name) ?? '')?.[1].trim() ?? null;
const resume = () => regValue(RUN_ONCE, '!DisciplineAssistantUpdate');
const installDir = (hive = 'HKCU') => regValue(`${hive}\\Software\\${KEY}`, 'InstallLocation');
const exe = () => path.join(installDir(), 'DisciplineAssistant.exe');
const shortcut = () => fs.readdirSync(path.join(process.env.USERPROFILE, 'Desktop')).some((f) => f.includes('이어서 하기'));
const running = (image) => execFileSync('tasklist', ['/FI', `IMAGENAME eq ${image}`, '/NH'], { encoding: 'latin1' }).toLowerCase().includes(image.toLowerCase());
const kill = (image) => spawnSync('taskkill', ['/F', '/T', '/IM', image]);
/** 설치된 판. 설치 중이거나 깨졌으면 null. */
function version() {
  try { asar.uncacheAll(); return JSON.parse(asar.extractFile(path.join(installDir(), 'resources/app.asar'), 'package.json')).version; } catch { return null; }
}

function find(dir, name) {
  return fs.readdirSync(dir, { withFileTypes: true, recursive: true }).filter((e) => e.isFile() && e.name === name).map((e) => path.join(e.parentPath, e.name));
}
/** 시험이 프로그램을 조종하려면(playwright) 디버그 인수가, 묶음을 고치려면 확인값 검사를 끄는 것이 필요하다. 사본에서만 바꾼다. */
const openUp = (dir, own = {}) => flipFuses(path.join(dir, 'DisciplineAssistant.exe'), { version: FuseVersion.V1, [FuseV1Options.EnableNodeCliInspectArguments]: true, ...own });
/** 시험용 설치 파일: 시험 공개키와 버전을 넣은 사본으로 만든다. */
async function makeSetup(ver) {
  const dir = path.join(work, `unpacked-${ver}`);
  fs.cpSync(built, dir, { recursive: true });
  await openUp(dir, { [FuseV1Options.EnableEmbeddedAsarIntegrityValidation]: false });
  const src = path.join(work, `asar-${ver}`);
  const pack = path.join(dir, 'resources/app.asar');
  asar.extractAll(pack, src);
  const pkg = path.join(src, 'package.json');
  fs.writeFileSync(pkg, JSON.stringify({ ...JSON.parse(fs.readFileSync(pkg, 'utf8')), version: ver }));
  const keys = [...find(src, 'trusted_keys.json'), ...find(path.join(dir, 'resources'), 'trusted_keys.json')];
  const vers = find(path.join(dir, 'resources'), 'app-version.json');
  assert.ok(keys.length >= 2 && vers.length >= 1, '공개키·버전 파일이 설치본에 있음');
  keys.forEach((f) => fs.copyFileSync(path.join(work, 'trusted_keys.json'), f));
  vers.forEach((f) => fs.writeFileSync(f, JSON.stringify({ ...JSON.parse(fs.readFileSync(f, 'utf8')), version: ver })));
  await asar.createPackage(src, pack);
  const out = path.join(work, `setup-${ver}`);
  execFileSync(process.execPath, [path.join(desktop, 'node_modules/electron-builder/cli.js'), '--win', 'nsis', '--x64', '--publish', 'never', '--prepackaged', dir,
    `-c.extraMetadata.version=${ver}`, `-c.directories.output=${out}`, '-c.compression=store'], { cwd: desktop, stdio: 'inherit', env: { ...process.env, CSC_IDENTITY_AUTO_DISCOVERY: 'false' } });
  fs.rmSync(dir, { recursive: true });
  return path.join(out, fs.readdirSync(out).find((f) => f.endsWith('.exe')));
}

const server = http.createServer((req, res) => {
  const f = path.join(work, 'site', decodeURIComponent(req.url.split('?')[0]));
  const size = fs.statSync(f, { throwIfNoEntry: false })?.size;
  if (size === undefined) { res.writeHead(404).end(); return; }
  const from = Number(/bytes=(\d+)-/.exec(req.headers.range ?? '')?.[1] ?? 0);
  res.writeHead(from ? 206 : 200, { 'content-length': size - from, ...(from ? { 'content-range': `bytes ${from}-${size - 1}/${size}` } : {}) });
  fs.createReadStream(f, { start: from }).pipe(res);
});

/** 설치된(또는 file) 프로그램을 켜서 일을 시키고, 창을 닫아 끝낸다. 대화상자는 늘 첫 번째 단추를 누른 것으로 한다. */
async function use(job, file = exe()) {
  const app = await _electron.launch({ executablePath: file, timeout: 120_000 });
  const asked = []; // 끝날 때까지 뜬 대화상자
  app.on('console', (m) => { if (m.text().startsWith('DLG ')) asked.push(m.text().slice(4)); });
  await app.evaluate(({ dialog }) => {
    dialog.showMessageBox = async (...a) => { console.log(`DLG ${(a[1] ?? a[0]).message}`); return { response: 0 }; };
    dialog.showErrorBox = (...a) => { console.log(`DLG 오류 창: ${a.join(' ')}`); };
  });
  const page = await app.firstWindow();
  const call = async (op, body, more = {}) => (await page.evaluate(([o, p]) => window.da.invoke(o, p), [op, { ...(body ? { body } : {}), ...more }])).body;
  await job(call, page);
  const gone = new Promise((r) => { app.process().once('exit', r); });
  await page.evaluate(() => window.close()).catch(() => {});
  await Promise.race([gone, sleep(60_000).then(() => { throw new Error('프로그램이 1분 안에 끝나지 않음'); })]);
  return asked;
}
const unlock = (call) => call('auth.unlock', { password });
const key = () => ({ idempotencyKey: crypto.randomUUID() });
async function getNew(call, target) {
  await call('update.check');
  await until(`${target} 받기`, async () => (await call('update.status')).data.phase === 'ready', 300);
  assert.equal((await call('update.status')).data.target, target);
}
const silent = (file, ...more) => execFileSync(file, ['/S', '/currentuser', ...more]);

async function build() {
  const base = JSON.parse(fs.readFileSync(path.join(root, 'packages/content/app-version.json'), 'utf8')).version.split('.').map(Number);
  const [a, b] = [1, 2].map((n) => [base[0], base[1], base[2] + n].join('.'));
  python('keys', work);
  const first = await makeSetup(a);
  const second = await makeSetup(b);
  python('app', work, second, b);
  return { a, b, first };
}

async function updateOnQuit({ a, b, first }) {
  silent(first);
  assert.equal(version(), a);
  let made;
  await use(async (call) => {
    assert.equal((await call('update.status')).data.enabled, true);
    await call('auth.setup', { password });
    made = (await call('cases.create', {}, key())).data.id;
    await getNew(call, b);
  }).then((asked) => { assert.ok(asked.includes('새 판을 설치하고 종료할까요?'), asked.join()); });
  await until('새 판 설치', () => version() === b && !running('setup.exe'));
  assert.equal(reg('query', `HKLM\\Software\\${KEY}`), null, '현재 사용자용으로만 설치됨(관리자 확인 없음)');
  await use(async (call) => {
    assert.equal((await call('update.status')).data.current, b);
    await unlock(call);
    assert.equal((await call('cases.get', null, { params: { caseId: made } })).data.id, made, '시험 사건이 그대로 있음');
  });
  assert.equal(resume(), null, '예약이 남지 않음');
  assert.ok(!shortcut(), '바로 가기가 남지 않음');
  assert.deepEqual(fs.existsSync(path.join(data, 'update/app')) ? fs.readdirSync(path.join(data, 'update/app')) : [], [], '받은 설치 파일을 지움');
  say('통과: 끌 때 새 판 설치, 사건 유지, 정리');
}

async function interrupted({ a, b, first }) {
  silent(first);
  assert.equal(version(), a);
  await use(async (call) => { await unlock(call); await getNew(call, b); });
  for (const n of [1, 2]) {
    await until('설치 도중', () => version() === null, 60);
    kill('setup.exe');
    await sleep(500);
    assert.equal(version(), null, '프로그램이 없는 상태에서 끊김');
    const command = resume();
    assert.match(command ?? '', /--da-resume$/, '로그인 때 되살릴 예약이 있음');
    assert.ok(shortcut(), '이어서 하기 바로 가기가 있음');
    say(`${n}번째로 끊음, 예약 실행`);
    spawn(command, { shell: true, detached: true, stdio: 'ignore' }).unref(); // Windows가 로그인 때 하는 일
    if (n === 1) await until('되살리는 설치 시작', () => running('setup.exe'), 30);
  }
  await until('되살린 설치', () => version() === b && !running('setup.exe'));
  await use(async (call) => { assert.equal((await call('update.status')).data.current, b); });
  assert.equal(resume(), null);
  assert.ok(!shortcut());
  say('통과: 두 번 끊긴 설치를 되살림');
}

async function contentOnly({ b }) {
  python('content', work, '2099.101.1');
  await use(async (call) => {
    await unlock(call);
    await call('update.check');
    await until('자료 받기', () => fs.existsSync(path.join(data, 'update/content/2099.101.1.daup')), 60);
  });
  assert.ok(!running('setup.exe'));
  await use(async (call) => {
    await unlock(call);
    await until('자료 바뀜', async () => (await call('update.status')).data.content === '2099.101.1', 60);
  });
  assert.equal(version(), b);
  say('통과: 자료만 바뀌면 설치 없이 잠금을 풀 때 바뀜');
}

async function serverOff() {
  server.closeAllConnections();
  await new Promise((r) => { server.close(r); });
  const asked = await use(async (call) => { assert.equal((await call('update.check')).data.phase, 'idle'); });
  assert.deepEqual(asked.filter((x) => x.startsWith('오류')), []);
  say('통과: 서버가 꺼져도 오류 창 없이 켜지고 꺼짐');
}

/** 배포할 판은 시험 키로 서명한 목록을 받지 않는다. */
async function refusesTestKey() {
  const { keys } = JSON.parse(asar.extractFile(path.join(built, 'resources/app.asar'), 'contracts/trusted_keys.json'));
  if (!Object.keys(keys).length) { say('미실시: 배포할 판이 시험 키를 거절하는지(등록된 공개키가 없어 업데이트가 꺼져 있음)'); return; }
  const copy = path.join(work, 'deployed');
  fs.cpSync(built, copy, { recursive: true });
  await openUp(copy);
  fs.rmSync(path.join(data, 'update/state.json')); // 앞 단계가 본 목록을 잊는다
  await use(async (call) => {
    const s = (await call('update.check')).data;
    assert.deepEqual([s.phase, s.target], ['idle', null]);
    assert.ok(fs.readFileSync(path.join(data, 'logs/desktop.log'), 'utf8').includes('unknown_key'));
  }, path.join(copy, 'DisciplineAssistant.exe'));
  say('통과: 배포할 판은 시험 키를 거절');
}

/** '모든 사용자용'으로 설치한 옛 판에서 install_all.ps1로 옮긴다. */
async function fromAllUsers({ first }) {
  const old = process.env.OLD_SETUP;
  if (!old) { say('미실시: 모든 사용자용에서 옮기기(옛 설치 파일 없음)'); return; }
  execFileSync(path.join(installDir(), 'Uninstall DisciplineAssistant.exe'), ['/S', '/currentuser', '--updated']);
  await until('현재 사용자용 제거', () => !installDir());
  execFileSync(old, ['/S', '/allusers']);
  const dir = installDir('HKLM');
  assert.ok(dir && fs.existsSync(path.join(dir, 'DisciplineAssistant.exe')));
  const ax4 = path.join(dir, 'models/ax4');
  fs.mkdirSync(ax4, { recursive: true });
  fs.writeFileSync(path.join(ax4, 'm.gguf'), 'model');
  fs.writeFileSync(path.join(ax4, 'model-manifest.json'), JSON.stringify({ file: 'm.gguf', size: 5, sha256: '9372c470eeadd5ecd9c3c74c2b3cb633f8e2f2fad799250a0f70d652b6b825e4' }));
  const header = fs.readdirSync(data);
  const pkg = path.join(work, 'pkg');
  fs.mkdirSync(pkg);
  for (const f of ['install_all.ps1', 'install_model.ps1']) fs.copyFileSync(path.join(root, 'scripts/windows', f), path.join(pkg, f));
  fs.copyFileSync(first, path.join(pkg, 'DisciplineAssistant-Setup-test-x64.exe'));
  execFileSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path.join(pkg, 'install_all.ps1'), '-Silent'], { stdio: 'inherit' });
  assert.equal(installDir('HKLM'), null, '옛 판이 제거됨');
  assert.ok(fs.existsSync(exe()), '현재 사용자용 하나만 남음');
  assert.ok(fs.existsSync(path.join(common, 'models/ax4/m.gguf')), 'AI 모델을 옮김');
  assert.deepEqual(fs.readdirSync(data), header, '사건 자료 유지');
  say('통과: 모든 사용자용에서 옮김');
}

fs.mkdirSync(work, { recursive: true });
assert.ok(!fs.existsSync(data) && !installDir() && !installDir('HKLM'), '처음 쓰는 PC에서만 돌린다');
const t = await build();
await new Promise((r) => { server.listen(0, '127.0.0.1', r); });
fs.mkdirSync(common, { recursive: true });
fs.writeFileSync(path.join(common, 'update.json'), JSON.stringify({ server: `http://127.0.0.1:${server.address().port}` }));
try {
  await updateOnQuit(t);
  await interrupted(t);
  await contentOnly(t);
  await refusesTestKey();
  await serverOff();
  await fromAllUsers(t);
  console.log('UPDATE_WINDOWS_OK');
} catch (e) {
  try { console.log(fs.readFileSync(path.join(data, 'logs/desktop.log'), 'utf8').split('\n').slice(-60).join('\n')); } catch { /* 기록 없음 */ }
  throw e;
}
process.exit(0);
