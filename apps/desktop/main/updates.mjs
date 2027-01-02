// 프로그램 자동 업데이트를 Electron·Windows에 잇는다(2027-01-03 설계 8절). 확인·내려받기는 packages/bridge/updater.mjs, 설치 순서는 update-install.mjs.
import { app, dialog, session, shell as os } from 'electron';
import { execFile, spawn } from 'node:child_process';
import fs from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import { modelRoots } from './backendHost.mjs';
import { OPERATOR, bridgeModule, commonDir, dataDir, log, modelManifest, packaged, pins, shell, trustedKeys } from './env.mjs';

const { createStore } = await bridgeModule('update-store.mjs');
const { createUpdater } = await bridgeModule('updater.mjs');
const { createInstaller, moveModels } = await bridgeModule('update-install.mjs');

const ROLES = ['embed', 'rerank', 'llm'];
const RUN_ONCE = 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\RunOnce';
const common = commonDir(dataDir);
const serverFile = path.join(common, 'update.json');
const store = createStore(path.join(dataDir, 'update'), log);
// 개발 실행은 업데이트를 하지 않는다. 확인해 볼 때만 DA_UPDATE_TEST에 시험용 공개키 파일을 준다(설치본은 이 값을 읽지 않는다).
const testKeys = packaged ? null : process.env.DA_UPDATE_TEST;
let modelsLeft = false; // 설치 폴더 안에 옮기지 못한 모델이 있다: 설치하면 지워지므로 미룬다

const readJson = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8').replace(/^\ufeff/, '')); } catch { return {}; } };
const isServer = (v) => { try { return ['http:', 'https:'].includes(new URL(v).protocol); } catch { return false; } };

/** 등록된 서버 주소. 설치 명령(install_all)이나 운영자 화면이 적는다. */
function serverUrl() {
  const { server } = packaged || testKeys ? readJson(serverFile) : {};
  return isServer(server) ? server : null;
}

/** 업데이트 전용 통신. 화면의 외부 요청 차단(webBundle.mjs)과 따로이고, 정한 서버의 GET만 보낸다. */
function updateFetch(url, options) {
  const ses = session.fromPartition('da-update', { cache: false });
  ses.setUserAgent('DisciplineAssistant-Update'); // 버전·PC 정보를 보내지 않는다
  return ses.fetch(String(url), { ...options, credentials: 'omit' });
}

const installedModels = () => ROLES.filter((r) => modelManifest(r, pins[r].sha256, modelRoots, fs));

const updater = createUpdater({
  fetch: updateFetch, store, modelsDir: path.join(common, 'models'), trusted: testKeys ? readJson(testKeys) : trustedKeys(), serverUrl, log, random: Math.random,
  clock: { now: Date.now, setTimeout: (f, ms) => setTimeout(f, ms), clearTimeout: (t) => clearTimeout(t) },
  freeBytes: async (dir) => { fs.mkdirSync(dir, { recursive: true }); const s = await fs.promises.statfs(dir); return s.bavail * s.bsize; },
  blocked: () => modelsLeft,
  inUse: () => new Set(ROLES.map((r) => pins[r].sha256)),
  local: () => ({ appVersion: app.getVersion(), contentVersion: readJson(path.join(store.dir, 'content.json')).version ?? null,
    haveModels: new Set([...installedModels().map((r) => pins[r].sha256), ...downloaded()]), usesLlm: installedModels().includes('llm') }),
});

/** 다 받아 둔 모델의 확인값(목록 파일은 맨 마지막에 받으므로 있으면 다 받은 것). */
function downloaded() {
  return store.get().models.map((m) => readJson(path.join(common, 'models', m, 'model-manifest.json')).sha256).filter(Boolean);
}

const exec = promisify(execFile);
const linkPath = (name) => path.join(app.getPath('desktop'), `${name}.lnk`);
const installer = createInstaller({
  store, log,
  alive: (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } },
  os: {
    reserve: (name, command) => exec('reg', ['add', RUN_ONCE, '/v', name, '/t', 'REG_SZ', '/d', command, '/f'], { windowsHide: true }),
    unreserve: (name) => exec('reg', ['delete', RUN_ONCE, '/v', name, '/f'], { windowsHide: true }),
    shortcut: (name, target, args) => { if (!os.writeShortcutLink(linkPath(name), 'create', { target, args, description: name })) throw new Error('shortcut'); },
    removeShortcut: (name) => fs.promises.rm(linkPath(name), { force: true }),
    // 작업 폴더가 설치 폴더이면 설치 파일이 그 폴더를 바꾸지 못한다
    run: (file, args) => new Promise((resolve, reject) => {
      const child = spawn(file, args, { detached: true, stdio: 'ignore', cwd: tmpdir() });
      child.once('error', reject);
      child.once('spawn', () => { child.unref(); resolve(child.pid); });
    }),
  },
});

export const startUpdates = () => updater.start();
export const stopUpdates = () => updater.stop();
export const readyUpdate = () => (packaged ? updater.ready() : null);
/** 설치 직전 확인. 돌려줌: {version, setup} 또는 {refusal: 'newer'|'gone'} */
export const recheckUpdate = async () => (await updater.recheck()) ?? { refusal: updater.refusal };

/** 프로그램이 끝나기 직전(백엔드까지 끝난 뒤): 사용자가 고른 새 판 설치를 시작한다. 한 번만. */
export async function installIfChosen() {
  const { install } = shell;
  shell.install = null;
  if (!install || shell.sessionEnding) return;
  if (!(await installer.begin(install)) && install.relaunch) app.relaunch(); // 시작하지 못했으면 지금 판을 다시 켠다
}

/** 켠 직후(백엔드를 띄우기 전). 참이면 프로그램을 켜지 않고 끝낸다. 업데이트가 잘못되어도 프로그램은 켠다. */
export async function updateOnLaunch() {
  if (!packaged) return false;
  try { return await onLaunch(); } catch (e) { log(`업데이트 준비 오류: ${e.name}`); return false; }
}

async function onLaunch() {
  if (installer.running(app.getVersion())) {
    await dialog.showMessageBox({ type: 'info', title: '징계업무보조 AI', message: '새 판을 설치하고 있어요.', detail: '1분쯤 뒤에 다시 켜 주세요.', buttons: ['확인'], noLink: true });
    return true;
  }
  await installer.finishAfterStart(app.getVersion());
  modelsLeft = !moveModels(path.join(path.dirname(process.execPath), 'models'), path.join(common, 'models'));
  if (modelsLeft) log('설치 폴더의 모델을 옮기지 못함: 새 판 설치를 미룸');
  const r = updater.ready();
  if (!r) return false;
  const a = await dialog.showMessageBox({ type: 'question', title: '징계업무보조 AI', message: '새 판이 준비됐어요. 설치하고 켤까요?', detail: `${r.version} 판이고, 설치에는 1분쯤 걸려요.`,
    buttons: ['설치하고 켜기', '이번에는 그냥 켜기'], defaultId: 0, cancelId: 1, noLink: true });
  const go = a.response === 0 ? await updater.recheck() : null;
  return !!go && installer.begin({ ...go, relaunch: true });
}

/** 서버 주소 고치기(운영자 모드만). */
function setServer({ server }) {
  if (!OPERATOR || !isServer(server)) return { saved: false };
  fs.mkdirSync(common, { recursive: true });
  fs.writeFileSync(serverFile, JSON.stringify({ server }), 'utf8');
  updater.start();
  return { saved: true };
}

Object.assign(shell.local, {
  'update.status': async () => ({ ...updater.status(), operator: OPERATOR }),
  'update.check': async () => ({ ...(await updater.check({ soon: true })), operator: OPERATOR }),
  'update.setServer': async (body) => setServer(body),
});
