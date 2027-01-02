// 실행 환경: 설치본·개발 실행의 경로, 함께 배포되는 모듈, 기록, 창·bridge를 나누는 상태(shell).
import { app } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const here = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const packaged = app.isPackaged;
export const repo = path.resolve(here, '../..');
export const res = (...p) => (packaged ? path.join(process.resourcesPath, ...p) : path.join(repo, ...p));

export const { createBridge } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'bridge.mjs')).href);
export const { startBackend } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'backend-process.mjs')).href);
export const { modelCandidates, modelManifest } = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'model-paths.mjs')).href);
const logging = await import(pathToFileURL(res(packaged ? 'bridge' : 'packages/bridge', 'desktop-log.mjs')).href);
export const operations = JSON.parse(fs.readFileSync(res(packaged ? 'contracts' : 'packages/contracts', 'operations.json'), 'utf-8')).operations;
export const pins = JSON.parse(fs.readFileSync(res(packaged ? 'contracts' : 'packages/content', 'models.json'), 'utf-8'));  // 이 버전이 쓰는 모델의 확인값

export const { safeStderr } = logging;
export const log = logging.createLog(logging.dataDir(process.env, app.getPath('home')));  // 창·백엔드 종료 기록(사건 내용 없음)

// 여러 조각이 함께 보는 것: 지금 창과 백엔드 중계
export const shell = { win: null, bridge: null };
// 실행 점검 모드(DA_SMOKE=1)
export const SMOKE = process.env.DA_SMOKE === '1';
