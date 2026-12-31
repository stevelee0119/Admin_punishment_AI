// Electron main (PRD §5.2). renderer는 허용된 IPC만 호출하고, main이 토큰·세션을 붙여 로컬 백엔드에 전달한다.
import { app, BrowserWindow, dialog, ipcMain, powerMonitor, protocol, session, shell } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { findHangul } from './hangul.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const packaged = app.isPackaged;
const repo = path.resolve(here, '../..');
const res = (...p) => (packaged ? path.join(process.resourcesPath, ...p) : path.join(repo, ...p));

const { createBridge } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'bridge.mjs')).href);
const { startBackend } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'backend-process.mjs')).href);
const { createLog, dataDir, safeStderr } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'desktop-log.mjs')).href);
const operations = JSON.parse(fs.readFileSync(res(packaged ? 'contracts' : 'packages/contracts', 'operations.json'), 'utf-8')).operations;
const WEB_ROOT = packaged ? path.join(process.resourcesPath, 'web') : path.join(repo, 'apps/web/dist');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon',
  '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.map': 'application/json', '.txt': 'text/plain; charset=utf-8' };
const CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";

// 두 번째 실행은 첫 창을 앞으로 보내고 끝난다. app.quit()는 바로 끝나지 않으므로 아래 준비(백엔드 실행)도 건너뛴다(2026-12-15 외부 감사)
const PRIMARY = app.requestSingleInstanceLock();
if (!PRIMARY) app.quit();
protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: false } }]);

const log = createLog(dataDir(process.env, app.getPath('home')));  // 창·백엔드 종료 기록(사건 내용 없음)

let win = null;
let backend = null;
let bridge = null;
let lastExportDir = null; // 이번 실행에서 마지막으로 저장한 폴더(저장 대화상자 기본 위치)

// Electron 34~45 호환성 변경 점검(2026-11-30): 35 WebRequestFilter.urls(필터 미사용) · 36 app.commandLine 소문자화(소문자 Chromium 스위치만 사용)
// · 43 대화상자 기본 위치가 다운로드 폴더(기능 영향 없음) · 45 화면 캡처 권한 이름(모든 권한 거부라 영향 없음).
// 실행 점검 모드(DA_SMOKE=1): 창·preload·CSP·백엔드 연결을 확인하고 한 줄 결과를 출력한 뒤 종료한다(CI·설치 확인용, 화면 데이터 출력 없음).
const SMOKE = process.env.DA_SMOKE === '1';
const smoke = { csp: false };
function smokeEnd(ok, info) {
  const line = ok ? `DA_SMOKE_OK ${JSON.stringify(info)}` : `DA_SMOKE_FAIL ${info}`;
  console.log(line);
  // Windows GUI 실행 파일은 콘솔 출력을 받을 수 없어 지정한 파일에도 쓴다.
  if (process.env.DA_SMOKE_OUT) { try { fs.writeFileSync(process.env.DA_SMOKE_OUT, line + '\n', 'utf-8'); } catch { /* noop */ } }
  // 백엔드 종료 알림(onExit)이 창을 다시 불러오면 Windows에서 종료가 멈출 수 있어(CI 2026-12-02) 먼저 종료 중으로 표시하고 창을 닫는다.
  app.isQuitting = true;
  win?.destroy();
  backend?.stop();
  app.exit(ok ? 0 : 1);
}
async function smokeCheck() {
  try {
    const page = await win.webContents.executeJavaScript('({ title: document.title, preload: typeof window.da === "object" && typeof window.da.invoke === "function" })');
    const auth = await bridge.invoke('auth.status', {});
    smokeEnd(true, { electron: process.versions.electron, chromium: process.versions.chrome, node: process.versions.node,
      title: page.title, preload: page.preload, csp: smoke.csp, auth: auth.status });
  } catch (e) { smokeEnd(false, String(e && e.message || e)); }
}

function backendCommand() {
  if (packaged) return { python: path.join(process.resourcesPath, 'backend', 'DisciplineAssistantBackend.exe'), args: [], cwd: path.join(process.resourcesPath, 'backend') };
  const py = process.platform === 'win32' ? path.join(repo, 'backend/.venv/Scripts/python.exe') : path.join(repo, 'backend/.venv/bin/python');
  return { python: py, args: ['-m', 'app.main'], cwd: path.join(repo, 'backend') };
}

// 백엔드가 예기치 않게 끝나면 다시 띄운다(2026-12-12 감사 T2: 예전에는 화면만 다시 불러와 '로컬 서비스가 응답하지 않습니다'가 계속됨).
// 5분 안에 3번 넘게 끝나면 되풀이하지 않고 알린다. 새 백엔드는 잠긴 상태로 시작하므로 세션을 비우고 화면을 다시 불러온다(로그인 화면).
const RESTART_WINDOW_MS = 5 * 60_000;
const RESTART_MAX = 3;
let backendSpec = null;
// 백엔드는 화면을 불러온 뒤에 띄운다(2026-12-17 실측): 창과 동시에 띄우면 화면 프로세스가 죽어도 Electron이 render-process-gone을
// 보내지 않는 일이 잦아(8번 중 6번) 빈 창이 남았다. 화면이 뜬 뒤 띄우면 모두 알렸다. 그 사이 온 요청은 기다렸다가 처리한다.
let markStarted;
const backendStarted = new Promise((r) => { markStarted = r; });
function startBackendOnce() {
  if (backend || app.isQuitting) return;
  backend = startBackend({ ...backendSpec, onExit: onBackendExit, onStderr: onBackendStderr });
  markStarted();
}
let restarts = [];
let screenRestarts = [];

let stderrLines = 0;
function onBackendStderr(line) {
  if (!packaged) console.error(line);
  const s = safeStderr(line);
  if (s && stderrLines++ < 500) log(`백엔드 오류 출력: ${s}`);
}

function onBackendExit(code, signal) {
  console.error('backend exited', code);
  log(`백엔드 종료: 코드 ${code}${signal ? ` 신호 ${signal}` : ''}${app.isQuitting ? ' (프로그램 종료 중)' : ` · 최근 5분 재시작 ${restarts.length}회`}`);
  if (app.isQuitting || !backendSpec) return;
  bridge?.clearSession();
  const now = Date.now();
  restarts = restarts.filter((t) => now - t < RESTART_WINDOW_MS);
  if (restarts.length >= RESTART_MAX) {
    log('백엔드를 다시 시작하지 않음(5분에 3회 초과)');
    win?.webContents.reload();
    dialog.showErrorBox('징계업무보조 AI', '로컬 서비스가 계속 종료되어 다시 시작하지 않았습니다. 프로그램을 닫고 다시 실행해 주세요. 입력한 내용은 이 PC에 암호화되어 저장되어 있습니다.');
    return;
  }
  restarts.push(now);
  backend = startBackend({ ...backendSpec, onExit: onBackendExit, onStderr: onBackendStderr });
  backend.ready.then(() => { if (!app.isQuitting) win?.webContents.reload(); }, (e) => { console.error('backend restart failed', e?.message || e); log('백엔드 다시 시작 실패'); });
}

function launchBackend() {
  const cmd = backendCommand();
  const env = { DA_PROFILE: process.env.DA_PROFILE || (packaged ? 'production' : 'development') };
  if (process.env.DA_DATA_DIR) env.DA_DATA_DIR = process.env.DA_DATA_DIR;
  // 개발자·운영자 화면(AI 설명 검토 등, 2026-12-04 사용자 결정): 실행 파일을 --operator로 열거나 DA_OPERATOR=1일 때만.
  if (process.argv.includes('--operator') || process.env.DA_OPERATOR === '1') env.DA_OPERATOR = '1';
  // AI 모델(2026-12-01 사용자 결정: A.X 4.0 Light 하나로 통합 — 추출·문장 고르기·AI 설명). 약 4.4GB라 설치 파일(NSIS 2GB 한도)에
  // 넣지 못하고 별도 모델 묶음으로 배포한다. 찾는 순서: 설치 폴더의 models\ax4 → C:\ProgramData\DisciplineAssistant\models\ax4.
  const modelCandidates = packaged
    ? [path.join(path.dirname(process.execPath), 'models', 'ax4', 'model-manifest.json'),
       path.join(process.env.ProgramData || 'C:\\ProgramData', 'DisciplineAssistant', 'models', 'ax4', 'model-manifest.json')]
    : [path.join(repo, 'models/ax4/model-manifest.json')];
  const manifest = modelCandidates.find((p) => fs.existsSync(p));
  if (manifest) env.DA_MODEL_MANIFEST = manifest;
  // 시작할 때 모델이 없으면 백엔드가 요청마다 같은 곳을 다시 찾는다(설치 마지막 화면이 프로그램을 먼저 켜고 모델은 그 뒤에
  // 설치되는 경우, 2026-12-07). 설치 폴더는 백엔드 실행 파일 위치로 알 수 없어 찾을 곳을 넘긴다.
  else env.DA_MODEL_CANDIDATES = modelCandidates.join(path.delimiter);
  // 의미 검색 모델(e5, 근거 찾기 보조). 없으면 낱말 검색만 쓴다.
  const embed = packaged ? path.join(process.resourcesPath, 'embed', 'model-manifest.json') : path.join(repo, 'models/e5/model-manifest.json');
  if (fs.existsSync(embed)) env.DA_EMBED_MANIFEST = embed;
  // 근거 재정렬 모델(찾은 조문을 질문과 함께 읽어 다시 줄 세움, 2026-12-20). 없으면 검색 순서 그대로 쓴다.
  const rerank = packaged ? path.join(process.resourcesPath, 'rerank', 'model-manifest.json') : path.join(repo, 'models/rerank/model-manifest.json');
  if (fs.existsSync(rerank)) env.DA_RERANK_MANIFEST = rerank;
  backendSpec = { ...cmd, env };
  bridge = createBridge({
    operations,
    getBackend: async () => { await backendStarted; return backend.ready; },
    chooseExportDir: async () => {
      const r = await dialog.showOpenDialog(win, { title: 'HWPX 저장 위치 선택', properties: ['openDirectory', 'createDirectory'] });
      return r.canceled ? null : r.filePaths[0];
    },
    // HWPX 저장: OS 저장 대화상자에 기본 이름('YYMMDD 문서명(계급 성명).hwpx')을 넣어 연다. 같은 이름이 있으면 OS가 덮어쓸지 묻는다.
    // 기본 위치(2026-12-03 사용자 요청): C:\ProgramData\DisciplineAssistant\[사건명] — 사건별로 모아 둔다. 폴더를 만들 수 없으면 문서 폴더.
    chooseExportFile: async (suggested, caseFolder, kind) => {
      // zip: 문서 전체 일괄 내려받기(2026-12-12), txt: 진단 정보(2026-12-17)
      const k = { zip: { title: '문서 전체 내려받기', name: '문서 전체.zip', ext: '.zip', filter: { name: '압축 파일(ZIP)', extensions: ['zip'] } },
        txt: { title: '진단 정보 저장', name: '진단 정보.txt', ext: '.txt', filter: { name: '텍스트 파일', extensions: ['txt'] } } }[kind]
        || { title: 'HWPX 저장', name: '문서.hwpx', ext: '.hwpx', filter: { name: '한글 문서(HWPX)', extensions: ['hwpx'] } };
      let base = app.getPath('documents');
      try { if (lastExportDir && fs.statSync(lastExportDir).isDirectory()) base = lastExportDir; } catch { /* 지워진 폴더 */ }
      const safe = String(caseFolder || '').replace(/[\\/:*?"<>|\x00-\x1f]/g, '').trim().replace(/\.+$/, '');
      if (process.platform === 'win32' && safe) {
        const dir = path.join(process.env.ProgramData || 'C:\\ProgramData', 'DisciplineAssistant', safe);
        try { fs.mkdirSync(dir, { recursive: true }); base = dir; } catch { /* 권한 없음: 문서 폴더(또는 마지막 위치) */ }
      }
      const r = await dialog.showSaveDialog(win, {
        title: k.title, defaultPath: path.join(base, suggested || k.name),
        filters: [k.filter], properties: ['createDirectory', 'showOverwriteConfirmation'],
      });
      if (r.canceled || !r.filePath) return null;
      const file = r.filePath.toLowerCase().endsWith(k.ext) ? r.filePath : r.filePath + k.ext;
      if (kind !== 'txt') lastExportDir = path.dirname(file);
      return file;
    },
    chooseImportFile: async (kind) => {
      const filters = kind === 'update' ? [{ name: '업데이트 패키지', extensions: ['daup'] }] : [{ name: '백업 파일', extensions: ['dabk'] }];
      const r = await dialog.showOpenDialog(win, { title: kind === 'update' ? '업데이트 패키지 선택' : '복원할 백업 선택', properties: ['openFile'], filters });
      return r.canceled ? null : r.filePaths[0];
    },
    // 앱이 내보낸 .hwpx만 OS 기본 연결 프로그램(한컴 한글)으로 연다. shell 문자열을 조합하지 않는다(한글·띄어쓰기 경로 그대로 전달).
    // shell.openPath는 성공하면 빈 문자열, 연결 프로그램이 없거나 실패하면 오류 문장을 돌려준다.
    openPath: async (p) => {
      const file = path.normalize(String(p || ''));
      if (!path.isAbsolute(file) || !file.toLowerCase().endsWith('.hwpx') || !fs.existsSync(file)) return '열 파일을 찾지 못했습니다';
      // 설치된 한글 중 가장 새 판으로 직접 연다(연결 프로그램이 오래된 판이면 HWPX를 열다 멈춤, hangul.mjs). 못 찾으면 연결 프로그램.
      const hwp = process.platform === 'win32' ? findHangul()[0] : null;
      if (hwp) {
        const ok = await new Promise((resolve) => {
          try {
            const child = spawn(hwp.path, [file], { detached: true, stdio: 'ignore', windowsHide: false });
            child.once('error', () => resolve(false));
            child.once('spawn', () => { child.unref(); resolve(true); });
          } catch { resolve(false); }
        });
        if (ok) return '';
      }
      return shell.openPath(file);
    },
  });
}

function isAppFrame(frame) {
  try { return new URL(frame.url).protocol === 'app:'; } catch { return false; }
}

async function lockNow(reason) {
  if (!bridge) return;
  try { await bridge.invoke('auth.lock', { body: {} }); } catch { /* 백엔드가 이미 내려간 경우 */ }
  bridge.clearSession();
  win?.webContents.reload(); // renderer 메모리의 화면 데이터를 비운다
  console.log('locked:', reason);
}

let closeConfirmed = false;

async function confirmClose() {
  let st;
  try { st = await bridge.invoke('backups.status', {}); } catch { return true; }
  if (st?.status !== 200 || !st.body?.data?.has_changes) return true; // 잠김·바뀐 내용 없음
  const r = await dialog.showMessageBox(win, {
    type: 'question', title: '징계업무보조 AI 종료',
    message: '마지막 백업 뒤에 바뀐 내용이 있습니다. 백업하고 종료할까요?',
    detail: '입력한 내용은 이미 이 PC에 암호화되어 저장되어 있습니다. 백업하면 저장소를 한 번 더 복사해 둡니다(가장 새 백업과 앞선 날의 마지막 백업을 보관).',
    buttons: ['백업하고 종료', '백업하지 않고 종료', '취소'], defaultId: 0, cancelId: 2, noLink: true,
  });
  if (r.response === 2) return false;
  if (r.response === 0) {
    const b = await bridge.invoke('backups.create', { body: { kind: 'exit' }, idempotencyKey: randomUUID() }).catch(() => null);
    if (!b || b.status >= 300) {
      const again = await dialog.showMessageBox(win, {
        type: 'warning', title: '백업 실패', message: '백업하지 못했습니다. 그래도 종료할까요?',
        detail: b?.body?.error?.message || '로컬 서비스가 응답하지 않았습니다. 입력한 내용은 저장소에 남아 있습니다.',
        buttons: ['종료', '취소'], defaultId: 1, cancelId: 1, noLink: true,
      });
      return again.response === 0;
    }
  }
  return true;
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 1024, minHeight: 680, show: false, title: '징계업무 보조 AI',
    icon: path.join(here, 'build', 'icon.png'),  // 창·작업 표시줄 아이콘: 화면 좌상단과 같은 저울(설치본 아이콘은 build/icon.ico)
    webPreferences: { preload: path.join(here, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false, spellcheck: false },
  });
  win.removeMenu();
  win.once('ready-to-show', () => win.show());
  // 종료 확인(2026-12-04 사용자 요청): 사건 내용은 입력 즉시 암호화 저장되므로, 끌 때는 '마지막 백업 뒤 바뀐 내용을 백업할지' 묻는다.
  // 잠겨 있거나 바뀐 내용이 없으면 묻지 않는다. 백업은 가장 새 것과 앞선 날의 것 하나를 남긴다(백엔드).
  win.on('close', (e) => {
    if (closeConfirmed || SMOKE || !bridge) return;
    e.preventDefault();
    confirmClose().then((ok) => { if (ok) { closeConfirmed = true; win?.close(); } }).catch(() => { closeConfirmed = true; win?.close(); });
  });
  // 화면 프로세스가 죽거나 멈추면 빈 창으로 남지 않게 한다(2026-12-17 점검). 입력은 그때그때 저장되므로 다시 불러와도 남아 있다.
  win.webContents.on('render-process-gone', (_e, d) => {
    log(`화면 프로세스 종료: ${d.reason} 코드 ${d.exitCode}`);
    if (app.isQuitting || SMOKE || d.reason === 'clean-exit') return;
    const now = Date.now();
    screenRestarts = screenRestarts.filter((t) => now - t < RESTART_WINDOW_MS);
    if (screenRestarts.length >= RESTART_MAX) {
      dialog.showErrorBox('징계업무보조 AI', '화면이 계속 멈춰 다시 불러오지 않았습니다. 프로그램을 닫고 다시 실행해 주세요. 입력한 내용은 이 PC에 암호화되어 저장되어 있습니다.');
      return;
    }
    screenRestarts.push(now);
    win?.webContents.reload();
  });
  let asking = false;
  win.on('unresponsive', async () => {
    log('화면 응답 없음');
    if (asking || app.isQuitting || SMOKE) return;
    asking = true;
    const r = await dialog.showMessageBox(win, {
      type: 'warning', title: '화면 응답 없음', message: '화면이 응답하지 않습니다.',
      detail: '잠시 기다리면 돌아올 수 있습니다. 다시 불러오면 아직 보내지 않은 글은 사라질 수 있고, 이미 저장된 내용은 남아 있습니다.',
      buttons: ['기다리기', '화면 다시 불러오기'], defaultId: 0, cancelId: 0, noLink: true,
    }).catch(() => ({ response: 0 }));
    asking = false;
    if (r.response === 1) { log('사용자가 화면을 다시 불러옴'); win?.webContents.forcefullyCrashRenderer(); }
  });
  win.on('responsive', () => log('화면 응답 돌아옴'));
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('app://')) e.preventDefault(); });
  win.webContents.on('will-attach-webview', (e) => e.preventDefault());
  if (SMOKE) {
    setTimeout(() => smokeEnd(false, 'timeout 60s'), 60000).unref();
    win.webContents.once('did-finish-load', () => { smokeCheck(); });
    win.webContents.once('did-fail-load', (_e, code, desc) => smokeEnd(false, `load ${code} ${desc}`));
  }
  win.loadURL('app://bundle/index.html');
}

// 오프라인 운영: Chromium 구성요소 업데이트·백그라운드 네트워크를 끈다(외부 연결 없음, PRD §13.1).
app.commandLine.appendSwitch('disable-component-update');
app.commandLine.appendSwitch('disable-background-networking');
app.commandLine.appendSwitch('no-pings');

app.whenReady().then(() => {
  if (!PRIMARY) return;
  const ses = session.defaultSession;
  ses.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  ses.setPermissionCheckHandler(() => false);
  // renderer의 외부 네트워크 요청 차단(app:// 번들과 devtools만 허용)
  ses.webRequest.onBeforeRequest((d, cb) => cb({ cancel: !/^(app|devtools|chrome-extension):/.test(d.url) }));
  protocol.handle('app', async (req) => {
    const url = new URL(req.url);
    const rel = decodeURIComponent(url.pathname).replace(/^\/+/, '') || 'index.html';
    const file = path.resolve(WEB_ROOT, rel);
    if (!file.startsWith(WEB_ROOT + path.sep) || !fs.existsSync(file)) return new Response('not found', { status: 404 });
    // Electron 45부터 main의 net.fetch(file://)도 session.webRequest 차단 규칙을 거친다. 차단을 풀지 않고 파일을 직접 읽는다.
    const body = await fs.promises.readFile(file);
    const headers = new Headers({ 'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream' });
    headers.set('Content-Security-Policy', CSP);
    if (rel === 'index.html') smoke.csp = true;
    headers.set('X-Content-Type-Options', 'nosniff');
    return new Response(body, { status: 200, headers });
  });
  ipcMain.handle('da:invoke', async (e, op, payload) => {
    if (!isAppFrame(e.senderFrame)) return { status: 403, body: { error: { code: 'FORBIDDEN', message: '허용되지 않은 화면입니다.' } } };
    if (typeof op !== 'string') return { status: 400, body: { error: { code: 'BAD_PAYLOAD', message: '요청 형식이 올바르지 않습니다.' } } };
    try {
      return await bridge.invoke(op, payload);
    } catch {
      return { status: 503, body: { error: { code: 'BACKEND_UNAVAILABLE', message: '로컬 서비스가 응답하지 않습니다. 입력 내용은 유지됩니다.', retryable: true } } };
    }
  });
  powerMonitor.on('lock-screen', () => lockNow('lock-screen'));
  powerMonitor.on('suspend', () => lockNow('suspend'));
  log(`프로그램 시작: ${app.getVersion()} Electron ${process.versions.electron}`);
  launchBackend();
  createWindow();
  win.webContents.once('did-finish-load', startBackendOnce);
  setTimeout(startBackendOnce, 5000); // 화면을 불러오지 못해도 백엔드는 시작한다
});

app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
// 종료: Electron은 before-quit의 비동기 처리를 기다리지 않아, 잠금 요청을 기다리는 사이 앱이 끝나면 백엔드가 남을 수 있었다(2026-12-15 외부 감사).
// 첫 종료 요청은 막고 잠금(최대 5초)·백엔드 종료를 마친 뒤 다시 끝낸다. will-quit에서도 한 번 더 백엔드를 끈다.
let quitReady = false;
app.on('before-quit', (e) => {
  app.isQuitting = true;
  if (quitReady || !backend) return;
  e.preventDefault();
  const lock = bridge ? bridge.invoke('auth.lock', { body: {} }).catch(() => {}) : Promise.resolve();
  Promise.race([lock, new Promise((r) => setTimeout(r, 5000))]).finally(() => {
    backend?.stop();
    quitReady = true;
    app.quit();
  });
});
app.on('will-quit', () => { backend?.stop(); });
app.on('window-all-closed', () => app.quit());
