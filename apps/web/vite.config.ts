import { type Plugin } from 'vite';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import fs from 'node:fs';

const root = path.resolve(fileURLToPath(new URL('.', import.meta.url)), '../..');
// 좌하단 버전 표시(2026-12-12): 설치본 태그(CI가 DA_BUILD_TAG로 넘김)·package.json 버전·빌드 날짜(한국 시간)
const pkgVersion: string = JSON.parse(fs.readFileSync(new URL('./package.json', import.meta.url), 'utf-8')).version;
const buildDate = process.env.DA_BUILD_DATE || new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());

/**
 * 개발 전용 bridge: Electron main과 같은 bridge.mjs로 로컬 백엔드를 띄우고 /__bridge에서 작업을 중계한다.
 * 프로세스 토큰·로그인 세션은 이 Node 프로세스에만 있다. renderer는 작업명과 인자만 보낸다.
 * 운영 빌드에는 포함되지 않는다(configureServer는 dev 서버에서만 실행).
 */
function devBridge(): Plugin {
  return {
    name: 'da-dev-bridge',
    apply: 'serve',
    async configureServer(server) {
      if (process.env.VITEST) return;  // 단위 시험(vitest)에서는 백엔드를 띄우지 않는다
      // Windows: import()는 'C:\…' 절대 경로를 받지 않으므로 file:// URL로 넘긴다.
      const { startBackend } = await import(pathToFileURL(path.join(root, 'packages/bridge/backend-process.mjs')).href);
      const { createBridge } = await import(pathToFileURL(path.join(root, 'packages/bridge/bridge.mjs')).href);
      const ops = JSON.parse(fs.readFileSync(path.join(root, 'packages/contracts/operations.json'), 'utf-8')).operations;
      const py = path.join(root, process.platform === 'win32' ? 'backend/.venv/Scripts/python.exe' : 'backend/.venv/bin/python');
      const dataDir = process.env.DA_DATA_DIR || path.join(root, '.devdata');
      const env: Record<string, string> = { DA_PROFILE: 'development', DA_DATA_DIR: dataDir };
      // AI 모델(2026-12-01: A.X 4.0 Light 하나로 통합 — 추출·문장 고르기·AI 설명)과 의미 검색(e5): 실제 모델 실행일 때만.
      // Mock에서 DA_MOCK_EXPLAIN=1이면 개발용 가짜 설명.
      for (const [k, rel] of [['DA_MODEL_MANIFEST', 'models/ax4/model-manifest.json'], ['DA_EMBED_MANIFEST', 'models/e5/model-manifest.json']]) {
        const m = path.join(root, rel);
        if (fs.existsSync(m) && process.env.DA_USE_MOCK !== '1') env[k] = m;
      }
      if (process.env.DA_USE_MOCK === '1' && process.env.DA_MOCK_EXPLAIN === '1') Object.assign(env, { DA_USE_MOCK: '1', DA_MOCK_EXPLAIN: '1' });
      const be = startBackend({ python: py, cwd: path.join(root, 'backend'), env });
      server.httpServer?.on('close', () => be.stop());
      const bridge = createBridge({ operations: ops, getBackend: () => be.ready });
      server.middlewares.use('/__bridge', (req, res) => {
        if (req.method !== 'POST') { res.statusCode = 405; return res.end(); }
        let raw = '';
        req.on('data', (c) => { raw += c; if (raw.length > 1_000_000) req.destroy(); });
        req.on('end', async () => {
          try {
            const { op, payload } = JSON.parse(raw || '{}');
            const r = await bridge.invoke(op, payload);
            res.setHeader('Content-Type', 'application/json');
            res.end(JSON.stringify(r));
          } catch (e) {
            res.statusCode = 500;
            res.end(JSON.stringify({ status: 503, body: { error: { code: 'BACKEND_UNAVAILABLE', message: '로컬 서비스가 응답하지 않습니다. 입력 내용은 유지됩니다. 잠시 후 다시 시도해 주세요.', retryable: true } } }));
          }
        });
      });
    },
  };
}

export const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; " +
  "font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";

/** 운영 빌드 HTML에 CSP를 넣는다(개발 서버는 HMR 인라인 스크립트 때문에 제외). */
function cspMeta(): Plugin {
  return {
    name: 'da-csp',
    apply: 'build',
    transformIndexHtml: (html) => html.replace('<head>', `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP}" />`),
  };
}

export default defineConfig({
  plugins: [react(), devBridge(), cspMeta()],
  define: {
    __APP_TAG__: JSON.stringify(process.env.DA_BUILD_TAG || ''),
    __APP_VERSION__: JSON.stringify(pkgVersion),
    __BUILD_DATE__: JSON.stringify(buildDate),
  },
  base: './',
  build: { outDir: 'dist', sourcemap: false },
  server: { host: '127.0.0.1', port: 5173, strictPort: true },
  test: { environment: 'jsdom' },
});
