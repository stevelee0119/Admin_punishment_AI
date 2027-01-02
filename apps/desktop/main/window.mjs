// 창 하나: 만들기, 화면이 죽거나 멈췄을 때, 닫을 때의 백업 확인, 잠그기.
import { BrowserWindow, app, dialog } from 'electron';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { SMOKE, here, log, shell } from './env.mjs';
import { RESTART_MAX, RESTART_WINDOW_MS } from './backendHost.mjs';
import { watchSmoke } from './smoke.mjs';

let screenRestarts = [];
let closeConfirmed = false;

export async function lockNow(reason) {
  if (!shell.bridge) return;
  try { await shell.bridge.invoke('auth.lock', { body: {} }); } catch { /* 백엔드가 이미 내려간 경우 */ }
  shell.bridge.clearSession();
  shell.win?.webContents.reload(); // renderer 메모리의 화면 데이터를 비운다
  console.log('locked:', reason);
}

async function confirmClose() {
  let st;
  try { st = await shell.bridge.invoke('backups.status', {}); } catch { return true; }
  if (st?.status !== 200 || !st.body?.data?.has_changes) return true; // 잠김·바뀐 내용 없음
  const r = await dialog.showMessageBox(shell.win, {
    type: 'question', title: '징계업무보조 AI 종료',
    message: '마지막 백업 뒤에 바뀐 내용이 있습니다. 백업하고 종료할까요?',
    detail: '입력한 내용은 이미 이 PC에 암호화되어 저장되어 있습니다. 백업하면 저장소를 한 번 더 복사해 둡니다(가장 새 백업과 앞선 날의 마지막 백업을 보관).',
    buttons: ['백업하고 종료', '백업하지 않고 종료', '취소'], defaultId: 0, cancelId: 2, noLink: true,
  });
  if (r.response === 2) return false;
  if (r.response === 0) {
    const b = await shell.bridge.invoke('backups.create', { body: { kind: 'exit' }, idempotencyKey: randomUUID() }).catch(() => null);
    if (!b || b.status >= 300) {
      const again = await dialog.showMessageBox(shell.win, {
        type: 'warning', title: '백업 실패', message: '백업하지 못했습니다. 그래도 종료할까요?',
        detail: b?.body?.error?.message || '로컬 서비스가 응답하지 않았습니다. 입력한 내용은 저장소에 남아 있습니다.',
        buttons: ['종료', '취소'], defaultId: 1, cancelId: 1, noLink: true,
      });
      return again.response === 0;
    }
  }
  return true;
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

function confirmBeforeClose(win) {
  // 종료 확인(2026-12-04 사용자 요청): 사건 내용은 입력 즉시 암호화 저장되므로, 끌 때는 '마지막 백업 뒤 바뀐 내용을 백업할지' 묻는다.
  // 잠겨 있거나 바뀐 내용이 없으면 묻지 않는다. 백업은 가장 새 것과 앞선 날의 것 하나를 남긴다(백엔드).
  win.on('close', (e) => {
    if (closeConfirmed || SMOKE || !shell.bridge) return;
    e.preventDefault();
    confirmClose().then((ok) => { if (ok) { closeConfirmed = true; shell.win?.close(); } }).catch(() => { closeConfirmed = true; shell.win?.close(); });
  });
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
  reviveOnCrash(win);
  askWhenFrozen(win);
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('app://')) e.preventDefault(); });
  win.webContents.on('will-attach-webview', (e) => e.preventDefault());
  if (SMOKE) watchSmoke();
  win.loadURL('app://bundle/index.html');
}
