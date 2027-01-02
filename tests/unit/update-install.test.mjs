// 새 판 설치·되살리기·정리(packages/bridge/update-install.mjs, 2027-01-03 자동 업데이트 설계 8절). 사용: node --test tests/unit/update-install.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createInstaller, installArgs, moveModels, RESUME_NAME, RESUME_SHORTCUT } from '../../packages/bridge/update-install.mjs';
import { createStore } from '../../packages/bridge/update-store.mjs';

function setup(over = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'da-in-'));
  const store = createStore(path.join(root, 'update'));
  const did = [];
  const say = (name, ret) => async (...a) => { did.push([name, ...a]); if (over[name]) throw new Error(name); return ret; };
  const os_ = { reserve: say('reserve'), unreserve: say('unreserve'), shortcut: say('shortcut'), removeShortcut: say('removeShortcut'), run: say('run', 4321) };
  const logs = [];
  const time = { t: 1000 };
  const inst = createInstaller({ os: os_, store, log: (x) => logs.push(x), now: () => time.t, alive: (pid) => pid === over.alive });
  const setupFile = path.join(root, 'update', 'app', '0.1.5', 'setup.exe');
  fs.mkdirSync(path.dirname(setupFile), { recursive: true });
  fs.writeFileSync(setupFile, 'x');
  return { root, store, did, inst, logs, time, file: setupFile, job: (relaunch = false) => ({ version: '0.1.5', setup: setupFile, relaunch }) };
}
const names = (x) => x.did.map((d) => d[0]);

test('조용히, 현재 사용자용으로, 업데이트 표시를 붙여 설치한다', () => {
  assert.deepEqual(installArgs(false), ['/S', '--updated', '/currentuser']);
  assert.deepEqual(installArgs(true), ['/S', '--updated', '/currentuser', '--force-run']);
});

test('예약 → 바로 가기 → 설치 실행 순서로 한다', async () => {
  const x = setup();
  assert.equal(await x.inst.begin(x.job()), true);
  assert.deepEqual(names(x), ['reserve', 'shortcut', 'run']);
  assert.ok(RESUME_NAME.startsWith('!')); // 실행이 끝난 뒤에 지워지게(Windows RunOnce)
  const [, name, command] = x.did[0];
  assert.equal(name, RESUME_NAME);
  assert.equal(command, `"${x.file}" /S --updated /currentuser --da-resume`);
  assert.deepEqual(x.did[1].slice(1), [RESUME_SHORTCUT, x.file, '/S --updated /currentuser --force-run --da-resume']);
  assert.deepEqual(x.did[2].slice(1), [x.file, installArgs(false)]);
  assert.deepEqual(x.store.get().attempts, { '0.1.5': 1 });
  assert.deepEqual(x.store.get().installing, { version: '0.1.5', pid: 4321, at: 1000 });
});

test('예약하지 못하면 설치하지 않는다(끊기면 되살릴 수 없으므로)', async () => {
  const x = setup({ reserve: true });
  assert.equal(await x.inst.begin(x.job()), false);
  assert.ok(!names(x).includes('run'));
  assert.deepEqual(x.store.get().attempts, { '0.1.5': 1 }); // 보안 정책이 막은 PC에서 끝없이 되묻지 않게 실패로 센다
});

test('예약 명령이 Windows 한도(260자)를 넘으면 설치하지 않는다', async () => {
  const x = setup();
  assert.equal(await x.inst.begin({ version: '0.1.5', setup: `C:\\${'가'.repeat(240)}\\setup.exe`, relaunch: false }), false);
  assert.deepEqual(names(x), []);
});

test('바로 가기를 못 만들어도 설치는 한다', async () => {
  const x = setup({ shortcut: true });
  assert.equal(await x.inst.begin(x.job()), true);
  assert.deepEqual(names(x), ['reserve', 'shortcut', 'run']);
});

test('설치 파일이 실행되지 않으면 예약과 바로 가기를 되돌리고 실패로 센다', async () => {
  const x = setup({ run: true });
  assert.equal(await x.inst.begin(x.job()), false);
  assert.deepEqual(names(x), ['reserve', 'shortcut', 'run', 'unreserve', 'removeShortcut']);
  assert.deepEqual(x.store.get().attempts, { '0.1.5': 1 });
});

test('새 판이 켜지면 받은 파일·바로 가기·예약과 실패 기록을 지운다', async () => {
  const x = setup();
  await x.inst.begin(x.job());
  x.did.length = 0;
  await x.inst.finishAfterStart('0.1.5');
  assert.deepEqual(names(x).sort(), ['removeShortcut', 'unreserve']);
  assert.ok(!fs.existsSync(path.dirname(x.file)));
  assert.deepEqual([x.store.get().installing, x.store.get().attempts], [null, {}]);
  x.did.length = 0;
  await x.inst.finishAfterStart('0.1.5'); // 그다음부터는 하지 않는다
  assert.deepEqual(names(x), []);
});

test('설치가 안 되어 옛 판이 켜졌으면 실패 횟수와 받은 파일은 남긴다', async () => {
  const x = setup();
  await x.inst.begin(x.job());
  await x.inst.finishAfterStart('0.1.1');
  assert.deepEqual([x.store.get().installing, x.store.get().attempts], [null, { '0.1.5': 1 }]);
  assert.ok(fs.existsSync(x.file));
  assert.ok(names(x).includes('unreserve'));
  assert.match(x.logs.at(-1), /0\.1\.5/);
});

test('설치가 도는 중에 프로그램을 또 켜면 알 수 있다', async () => {
  const x = setup({ alive: 4321 });
  assert.equal(x.inst.running('0.1.1'), false);
  await x.inst.begin(x.job());
  assert.equal(x.inst.running('0.1.1'), true);
  assert.equal(x.inst.running('0.1.5'), false); // 설치 파일이 새 판을 켜고 끝나는 중
  x.time.t += 11 * 60_000; // 재부팅 뒤 같은 번호를 쓰는 다른 프로그램과 헷갈리지 않게 10분까지만 본다
  assert.equal(x.inst.running('0.1.1'), false);
});

test('설치 폴더 안의 모델을 밖으로 옮긴다', () => {
  const x = setup();
  const from = path.join(x.root, 'app', 'models');
  const to = path.join(x.root, 'pd', 'models');
  assert.equal(moveModels(from, to), true); // 없으면 할 일 없음
  const sha256 = 'ab'.repeat(32);
  fs.mkdirSync(path.join(from, 'ax4'), { recursive: true });
  fs.writeFileSync(path.join(from, 'ax4', 'model-manifest.json'), JSON.stringify({ sha256 }));
  fs.mkdirSync(path.join(from, 'embed-123'));
  assert.equal(moveModels(from, to), true);
  assert.deepEqual(fs.readdirSync(to).sort(), ['embed-123', 'llm-abababababab']);
  assert.ok(!fs.existsSync(from));
  fs.mkdirSync(path.join(from, 'embed-123'), { recursive: true }); // 이미 밖에 있으면 그대로 둔다(설치할 때 지워져도 됨)
  assert.equal(moveModels(from, to), true);
  assert.equal(moveModels(from, to, () => { throw new Error('EXDEV'); }), true);
  fs.mkdirSync(path.join(from, 'ax4'), { recursive: true });
  assert.equal(moveModels(from, to, () => { throw new Error('EXDEV'); }), false);
});

test('밖에 받다 만 모델이 있으면 설치 폴더의 온전한 것으로 바꾼다', () => {
  const x = setup();
  const from = path.join(x.root, 'app', 'models');
  const to = path.join(x.root, 'pd', 'models');
  fs.mkdirSync(path.join(from, 'embed-123'), { recursive: true });
  fs.writeFileSync(path.join(from, 'embed-123', 'model-manifest.json'), JSON.stringify({ sha256: 'x' }));
  fs.mkdirSync(path.join(to, 'embed-123'), { recursive: true });
  assert.equal(moveModels(from, to), true);
  assert.ok(fs.existsSync(path.join(to, 'embed-123', 'model-manifest.json')));
});

test('설치가 끝나면 설치 파일이 바로 가기·예약·설치 틀 사본을 지운다', () => {
  const nsh = fs.readFileSync('apps/desktop/build/installer.nsh', 'utf8');
  const m = /!macro customInstall\r?\n([\s\S]*?)!macroend/.exec(nsh)[1];
  assert.ok(m.includes(`Delete "$DESKTOP\\${RESUME_SHORTCUT}.lnk"`));
  assert.match(m, /--da-resume[\s\S]*?\$\{If\} \$\{Errors\}[\s\S]*?DeleteRegValue HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce"/);
  assert.ok(m.includes(`"${RESUME_NAME}"`));
  assert.match(m, /^\s*\$\{If\} \$\{FileExists\} "\$INSTDIR\\\$\{APP_EXECUTABLE_FILENAME\}"\s*\n\s*\$\{AndIf\} \$\{FileExists\} "\$INSTDIR\\resources\\app\.asar"/); // 파일을 풀지 못했으면 되살리기 수단을 남긴다
  assert.ok(m.includes('Delete "$LOCALAPPDATA\\${APP_INSTALLER_STORE_FILE}"'));
});
