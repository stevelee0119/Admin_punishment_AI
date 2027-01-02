// 창 하나: 만들기, 화면이 죽거나 멈췄을 때, 잠그기. 닫을 때의 확인은 closing.mjs.
import { BrowserWindow, app, dialog } from 'electron';
import path from 'node:path';
import { SMOKE, here, log, shell } from './env.mjs';
import { RESTART_MAX, RESTART_WINDOW_MS } from './backendHost.mjs';
import { confirmBeforeClose } from './closing.mjs';
import { watchSmoke } from './smoke.mjs';

let screenRestarts = [];

export async function lockNow(reason) {
  if (!shell.bridge) return;
  try { await shell.bridge.invoke('auth.lock', { body: {} }); } catch { /* 백엔드가 이미 내려간 경우 */ }
  shell.bridge.clearSession();
  shell.win?.webContents.reload(); // renderer 메모리의 화면 데이터를 비운다
  console.log('locked:', reason);
}

/** 화면 프로세스가 죽으면 다시 불러온다(5분에 3번까지). */
function reviveOnCrash(win) {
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
    shell.win?.webContents.reload();
  });
}

/** 화면이 멈추면 기다릴지 다시 불러올지 묻는다. */
function askWhenFrozen(win) {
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
    if (r.response === 1) { log('사용자가 화면을 다시 불러옴'); shell.win?.webContents.forcefullyCrashRenderer(); }
  });
  win.on('responsive', () => log('화면 응답 돌아옴'));
}

export function createWindow() {
  const win = shell.win = new BrowserWindow({
    width: 1280, height: 800, minWidth: 1024, minHeight: 680, show: false, title: '징계업무 보조 AI',
    icon: path.join(here, 'build', 'icon.png'),  // 창·작업 표시줄 아이콘: 화면 좌상단과 같은 저울(설치본 아이콘은 build/icon.ico)
    webPreferences: { preload: path.join(here, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false, spellcheck: false },
  });
  win.removeMenu();
  win.once('ready-to-show', () => win.show());
  confirmBeforeClose(win);
  // Windows가 꺼지는 중이면 새 판 설치를 시작하지 않는다(다음에 켤 때 다시 묻는다)
  for (const e of ['query-session-end', 'session-end']) win.on(e, () => { shell.sessionEnding = true; });
  reviveOnCrash(win);
  askWhenFrozen(win);
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('app://')) e.preventDefault(); });
  win.webContents.on('will-attach-webview', (e) => e.preventDefault());
  if (SMOKE) watchSmoke();
  win.loadURL('app://bundle/index.html');
}
