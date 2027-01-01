// 로컬 백엔드 띄우기·지켜보기·끄기. 예기치 않게 끝나면 다시 띄운다(5분에 3번까지).
import { app, dialog } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { createBridge, log, operations, packaged, repo, safeStderr, shell, startBackend } from './env.mjs';
import { fileDialogs } from './fileDialogs.mjs';

function backendCommand() {
  if (packaged) return { python: path.join(process.resourcesPath, 'backend', 'DisciplineAssistantBackend.exe'), args: [], cwd: path.join(process.resourcesPath, 'backend') };
  const py = process.platform === 'win32' ? path.join(repo, 'backend/.venv/Scripts/python.exe') : path.join(repo, 'backend/.venv/bin/python');
  return { python: py, args: ['-m', 'app.main'], cwd: path.join(repo, 'backend') };
}

/** 설치된 모델의 위치를 백엔드에 넘길 환경 변수로. */
function modelEnv() {
  const env = {};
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
  return env;
}

// 백엔드가 예기치 않게 끝나면 다시 띄운다(2026-12-12 감사 T2: 예전에는 화면만 다시 불러와 '로컬 서비스가 응답하지 않습니다'가 계속됨).
// 5분 안에 3번 넘게 끝나면 되풀이하지 않고 알린다. 새 백엔드는 잠긴 상태로 시작하므로 세션을 비우고 화면을 다시 불러온다(로그인 화면).
export const RESTART_WINDOW_MS = 5 * 60_000;
export const RESTART_MAX = 3;
let backend = null;
let backendSpec = null;
// 백엔드는 화면을 불러온 뒤에 띄운다(2026-12-17 실측): 창과 동시에 띄우면 화면 프로세스가 죽어도 Electron이 render-process-gone을
// 보내지 않는 일이 잦아(8번 중 6번) 빈 창이 남았다. 화면이 뜬 뒤 띄우면 모두 알렸다. 그 사이 온 요청은 기다렸다가 처리한다.
let markStarted;
const backendStarted = new Promise((r) => { markStarted = r; });
export function startBackendOnce() {
  if (backend || app.isQuitting) return;
  backend = startBackend({ ...backendSpec, onExit: onBackendExit, onStderr: onBackendStderr });
  markStarted();
}
let restarts = [];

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
  shell.bridge?.clearSession();
  const now = Date.now();
  restarts = restarts.filter((t) => now - t < RESTART_WINDOW_MS);
  if (restarts.length >= RESTART_MAX) {
    log('백엔드를 다시 시작하지 않음(5분에 3회 초과)');
    shell.win?.webContents.reload();
    dialog.showErrorBox('징계업무보조 AI', '로컬 서비스가 계속 종료되어 다시 시작하지 않았습니다. 프로그램을 닫고 다시 실행해 주세요. 입력한 내용은 이 PC에 암호화되어 저장되어 있습니다.');
    return;
  }
  restarts.push(now);
  backend = startBackend({ ...backendSpec, onExit: onBackendExit, onStderr: onBackendStderr });
  backend.ready.then(() => { if (!app.isQuitting) shell.win?.webContents.reload(); }, (e) => { console.error('backend restart failed', e?.message || e); log('백엔드 다시 시작 실패'); });
}

/** 백엔드 실행 방법을 정하고 bridge를 만든다. 실제로 띄우는 것은 startBackendOnce(화면을 불러온 뒤). */
export function launchBackend() {
  const cmd = backendCommand();
  const env = { DA_PROFILE: process.env.DA_PROFILE || (packaged ? 'production' : 'development') };
  if (process.env.DA_DATA_DIR) env.DA_DATA_DIR = process.env.DA_DATA_DIR;
  // 개발자·운영자 화면(AI 설명 검토 등, 2026-12-04 사용자 결정): 실행 파일을 --operator로 열거나 DA_OPERATOR=1일 때만.
  if (process.argv.includes('--operator') || process.env.DA_OPERATOR === '1') env.DA_OPERATOR = '1';
  Object.assign(env, modelEnv());
  backendSpec = { ...cmd, env };
  shell.bridge = createBridge({
    operations,
    getBackend: async () => { await backendStarted; return backend.ready; },
    ...fileDialogs,
  });
}

export const hasBackend = () => !!backend;
export function stopBackend() { backend?.stop(); }
