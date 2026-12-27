// 화면 번들(app://)과 외부 연결 차단: CSP, 파일 종류, 권한 거부, 네트워크 요청 차단(PRD §13.1).
import { app, protocol, session } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { packaged, repo } from './env.mjs';

const WEB_ROOT = packaged ? path.join(process.resourcesPath, 'web') : path.join(repo, 'apps/web/dist');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.ico': 'image/x-icon',
  '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.map': 'application/json', '.txt': 'text/plain; charset=utf-8' };
const CSP = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";

export const served = { csp: false };  // 첫 화면을 CSP와 함께 내보냈는가(실행 점검용)

/** 앱이 준비되기 전에 한 번 부른다. */
export function registerScheme() {
  protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: false } }]);
}

// 오프라인 운영: Chromium 구성요소 업데이트·백그라운드 네트워크를 끈다(외부 연결 없음, PRD §13.1).
export function turnOffChromiumNetwork() {
  app.commandLine.appendSwitch('disable-component-update');
  app.commandLine.appendSwitch('disable-background-networking');
  app.commandLine.appendSwitch('no-pings');
}

export function serveBundle() {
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
    if (rel === 'index.html') served.csp = true;
    headers.set('X-Content-Type-Options', 'nosniff');
    return new Response(body, { status: 200, headers });
  });
}
