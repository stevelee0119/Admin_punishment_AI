// Electron main (PRD §5.2). renderer는 허용된 IPC만 호출하고, main이 토큰·세션을 붙여 로컬 백엔드에 전달한다.
import { app, BrowserWindow, dialog, ipcMain, net, powerMonitor, protocol, session, shell } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const packaged = app.isPackaged;
const repo = path.resolve(here, '../..');
const res = (...p) => (packaged ? path.join(process.resourcesPath, ...p) : path.join(repo, ...p));

const { createBridge } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'bridge.mjs')).href);
const { startBackend } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'backend-process.mjs')).href);
const operations = JSON.parse(fs.readFileSync(res(packaged ? 'contracts' : 'packages/contracts', 'operations.json'), 'utf-8')).operations;
const WEB_ROOT = packaged ? path.join(process.resourcesPath, 'web') : path.join(repo, 'apps/web/dist');
const CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";

if (!app.requestSingleInstanceLock()) app.quit();
protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: false } }]);

let win = null;
let backend = null;
let bridge = null;

function backendCommand() {
  if (packaged) return { python: path.join(process.resourcesPath, 'backend', 'DisciplineAssistantBackend.exe'), args: [], cwd: path.join(process.resourcesPath, 'backend') };
  const py = process.platform === 'win32' ? path.join(repo, 'backend/.venv/Scripts/python.exe') : path.join(repo, 'backend/.venv/bin/python');
  return { python: py, args: ['-m', 'app.main'], cwd: path.join(repo, 'backend') };
}

function launchBackend() {
  const cmd = backendCommand();
  const env = { DA_PROFILE: process.env.DA_PROFILE || (packaged ? 'production' : 'development') };
  if (process.env.DA_DATA_DIR) env.DA_DATA_DIR = process.env.DA_DATA_DIR;
  const manifest = packaged ? path.join(process.resourcesPath, 'model', 'model-manifest.json') : path.join(repo, 'models/kanana/model-manifest.json');
  if (fs.existsSync(manifest)) env.DA_MODEL_MANIFEST = manifest;
  backend = startBackend({ ...cmd, env, onExit: (code) => { if (win && !app.isQuitting) win.webContents.reload(); console.error('backend exited', code); } });
  bridge = createBridge({
    operations,
    getBackend: () => backend.ready,
    chooseExportDir: async () => {
      const r = await dialog.showOpenDialog(win, { title: 'HWPX 저장 위치 선택', properties: ['openDirectory', 'createDirectory'] });
      return r.canceled ? null : r.filePaths[0];
    },
    chooseImportFile: async (kind) => {
      const filters = kind === 'update' ? [{ name: '업데이트 패키지', extensions: ['daup'] }] : [{ name: '백업 파일', extensions: ['dabk'] }];
      const r = await dialog.showOpenDialog(win, { title: kind === 'update' ? '업데이트 패키지 선택' : '복원할 백업 선택', properties: ['openFile'], filters });
      return r.canceled ? null : r.filePaths[0];
    },
    // 앱이 내보낸 .hwpx만 OS 기본 연결 프로그램(한컴 한글)으로 연다. shell 문자열을 조합하지 않는다.
    openPath: async (p) => (p.toLowerCase().endsWith('.hwpx') && fs.existsSync(p) ? shell.openPath(p) : 'not allowed'),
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

function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 1024, minHeight: 680, show: false, title: '징계업무 보조 AI',
    webPreferences: { preload: path.join(here, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false, spellcheck: false },
  });
  win.removeMenu();
  win.once('ready-to-show', () => win.show());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('app://')) e.preventDefault(); });
  win.webContents.on('will-attach-webview', (e) => e.preventDefault());
  win.loadURL('app://bundle/index.html');
}

// 오프라인 운영: Chromium 구성요소 업데이트·백그라운드 네트워크를 끈다(외부 연결 없음, PRD §13.1).
app.commandLine.appendSwitch('disable-component-update');
app.commandLine.appendSwitch('disable-background-networking');
app.commandLine.appendSwitch('no-pings');

app.whenReady().then(() => {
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
    const r = await net.fetch(pathToFileURL(file).href);
    const headers = new Headers(r.headers);
    headers.set('Content-Security-Policy', CSP);
    headers.set('X-Content-Type-Options', 'nosniff');
    return new Response(r.body, { status: r.status, headers });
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
  launchBackend();
  createWindow();
});

app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.on('before-quit', async () => {
  app.isQuitting = true;
  try { await bridge?.invoke('auth.lock', { body: {} }); } catch { /* noop */ }
  backend?.stop();
});
app.on('window-all-closed', () => app.quit());
