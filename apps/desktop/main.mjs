// Electron main (PRD §5.2). renderer는 허용된 IPC만 호출하고, main이 토큰·세션을 붙여 로컬 백엔드에 전달한다.
// 하는 일별 조각은 main/ 폴더에 있다: env(경로·기록·공용 상태) · webBundle(화면 번들·외부 연결 차단) · backendHost(백엔드) ·
// fileDialogs(파일 대화상자·한글 열기) · window(창) · closing(닫을 때 확인) · updates(새 판 확인·설치) · smoke(실행 점검). 이 파일은 시작·종료 순서만 정한다.
import { app, ipcMain, powerMonitor } from 'electron';
import { SMOKE, log, shell } from './main/env.mjs';
import { registerScheme, serveBundle, turnOffChromiumNetwork } from './main/webBundle.mjs';
import { hasBackend, launchBackend, startBackendOnce, stopBackend } from './main/backendHost.mjs';
import { installIfChosen, startUpdates, stopUpdates, updateOnLaunch } from './main/updates.mjs';
import { createWindow, lockNow } from './main/window.mjs';

// 두 번째 실행은 첫 창을 앞으로 보내고 끝난다. app.quit()는 바로 끝나지 않으므로 아래 준비(백엔드 실행)도 건너뛴다(2026-12-15 외부 감사)
const PRIMARY = app.requestSingleInstanceLock();
if (!PRIMARY) app.quit();
registerScheme();
turnOffChromiumNetwork();

// Electron 34~45 호환성 변경 점검(2026-11-30): 35 WebRequestFilter.urls(필터 미사용) · 36 app.commandLine 소문자화(소문자 Chromium 스위치만 사용)
// · 43 대화상자 기본 위치가 다운로드 폴더(기능 영향 없음) · 45 화면 캡처 권한 이름(모든 권한 거부라 영향 없음).

function isAppFrame(frame) {
  try { return new URL(frame.url).protocol === 'app:'; } catch { return false; }
}

app.whenReady().then(async () => {
  if (!PRIMARY) return;
  log(`프로그램 시작: ${app.getVersion()} Electron ${process.versions.electron}`);
  if (!SMOKE && await updateOnLaunch()) { app.quit(); return; }
  serveBundle();
  ipcMain.handle('da:invoke', async (e, op, payload) => {
    if (!isAppFrame(e.senderFrame)) return { status: 403, body: { error: { code: 'FORBIDDEN', message: '허용되지 않은 화면입니다.' } } };
    if (typeof op !== 'string') return { status: 400, body: { error: { code: 'BAD_PAYLOAD', message: '요청 형식이 올바르지 않습니다.' } } };
    try {
      return await shell.bridge.invoke(op, payload);
    } catch {
      return { status: 503, body: { error: { code: 'BACKEND_UNAVAILABLE', message: '로컬 서비스가 응답하지 않습니다. 입력 내용은 유지됩니다.', retryable: true } } };
    }
  });
  powerMonitor.on('lock-screen', () => lockNow('lock-screen'));
  powerMonitor.on('suspend', () => lockNow('suspend'));
  launchBackend();
  createWindow();
  shell.win.webContents.once('did-finish-load', startBackendOnce);
  setTimeout(startBackendOnce, 5000); // 화면을 불러오지 못해도 백엔드는 시작한다
  if (!SMOKE) shell.win.webContents.once('did-finish-load', startUpdates);
});

app.on('second-instance', () => { const { win } = shell; if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
// 종료: Electron은 before-quit의 비동기 처리를 기다리지 않아, 잠금 요청을 기다리는 사이 앱이 끝나면 백엔드가 남을 수 있었다(2026-12-15 외부 감사).
// 첫 종료 요청은 막고 잠금(최대 5초)·백엔드 종료(최대 10초)·고른 새 판의 설치 시작을 마친 뒤 다시 끝낸다. will-quit에서도 한 번 더 백엔드를 끈다.
let quitReady = false;
app.on('before-quit', (e) => {
  app.isQuitting = true;
  if (quitReady || !hasBackend()) return;
  e.preventDefault();
  const lock = shell.bridge ? shell.bridge.invoke('auth.lock', { body: {} }).catch(() => {}) : Promise.resolve();
  const within = (ms, job) => Promise.race([job, new Promise((r) => setTimeout(r, ms))]);
  stopUpdates();
  within(5000, lock).then(() => within(10_000, stopBackend())).then(installIfChosen).finally(() => {
    quitReady = true;
    app.quit();
  });
});
app.on('will-quit', () => { stopBackend(); });
app.on('window-all-closed', () => app.quit());
