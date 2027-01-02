// 실행 점검(DA_SMOKE=1): 창·preload·CSP·백엔드 연결을 확인하고 한 줄 결과를 출력한 뒤 종료한다(CI·설치 확인용, 화면 데이터 출력 없음).
import { app } from 'electron';
import fs from 'node:fs';
import { stopBackend } from './backendHost.mjs';
import { shell } from './env.mjs';
import { served } from './webBundle.mjs';

function smokeEnd(ok, info) {
  const line = ok ? `DA_SMOKE_OK ${JSON.stringify(info)}` : `DA_SMOKE_FAIL ${info}`;
  console.log(line);
  // Windows GUI 실행 파일은 콘솔 출력을 받을 수 없어 지정한 파일에도 쓴다.
  if (process.env.DA_SMOKE_OUT) { try { fs.writeFileSync(process.env.DA_SMOKE_OUT, line + '\n', 'utf-8'); } catch { /* noop */ } }
  // 백엔드 종료 알림(onExit)이 창을 다시 불러오면 Windows에서 종료가 멈출 수 있어(CI 2026-12-02) 먼저 종료 중으로 표시하고 창을 닫는다.
  app.isQuitting = true;
  shell.win?.destroy();
  stopBackend();
  app.exit(ok ? 0 : 1);
}
async function smokeCheck() {
  try {
    const page = await shell.win.webContents.executeJavaScript('({ title: document.title, preload: typeof window.da === "object" && typeof window.da.invoke === "function" })');
    const auth = await shell.bridge.invoke('auth.status', {});
    smokeEnd(true, { electron: process.versions.electron, chromium: process.versions.chrome, node: process.versions.node,
      title: page.title, preload: page.preload, csp: served.csp, auth: auth.status });
  } catch (e) { smokeEnd(false, String(e && e.message || e)); }
}

/** 창이 화면을 불러오면 점검하고, 1분 안에 못 불러오면 실패로 끝낸다. */
export function watchSmoke() {
  setTimeout(() => smokeEnd(false, 'timeout 60s'), 60000).unref();
  shell.win.webContents.once('did-finish-load', () => { smokeCheck(); });
  shell.win.webContents.once('did-fail-load', (_e, code, desc) => smokeEnd(false, `load ${code} ${desc}`));
}
