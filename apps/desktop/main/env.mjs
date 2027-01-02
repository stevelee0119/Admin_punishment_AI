// 실행 환경: 설치본·개발 실행의 경로, 함께 배포되는 모듈, 기록, 창·bridge를 나누는 상태(shell).
import { app } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const here = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const packaged = app.isPackaged;
export const repo = path.resolve(here, '../..');
// 업데이트 검증 코드·공개키·허용 작업 목록은 프로그램 묶음(app.asar) 안에 둔다. 묶음은 실행 파일에 적힌 확인값과 맞아야 열린다(electronFuses).
const inApp = (folder, name) => (packaged ? path.join(here, folder === 'packages/bridge' ? 'bridge' : 'contracts', name) : path.join(repo, folder, name));
// 실행 점검 모드(DA_SMOKE=1). 설치본은 이때만 환경 변수로 자료 폴더를 바꿀 수 있다.
export const SMOKE = process.env.DA_SMOKE === '1';

export const bridgeModule = (name) => import(pathToFileURL(inApp('packages/bridge', name)).href);
export const { createBridge } = await bridgeModule('bridge.mjs');
export const { startBackend } = await bridgeModule('backend-process.mjs');
export const { modelCandidates, modelManifest } = await bridgeModule('model-paths.mjs');
const logging = await bridgeModule('desktop-log.mjs');
export const operations = JSON.parse(fs.readFileSync(inApp('packages/contracts', 'operations.json'), 'utf-8')).operations;
// 프로그램이 함께 쓰는 폴더(모델·업데이트 서버 주소). Windows가 아니면 데이터 폴더.
export const commonDir = (data) => (process.env.ProgramData ? path.join(process.env.ProgramData, 'DisciplineAssistant') : data);
export const trustedKeys = () => JSON.parse(fs.readFileSync(inApp('packages/content', 'trusted_keys.json'), 'utf-8'));
export const pins = JSON.parse(fs.readFileSync(inApp('packages/content', 'models.json'), 'utf-8'));  // 이 버전이 쓰는 모델의 확인값

export const { safeStderr } = logging;
export const DATA_DIR = packaged && !SMOKE ? undefined : process.env.DA_DATA_DIR;
export const dataDir = logging.dataDir({ ...process.env, DA_DATA_DIR: DATA_DIR }, app.getPath('home'));
export const log = logging.createLog(dataDir);  // 창·백엔드 종료 기록(사건 내용 없음)

// 여러 조각이 함께 보는 것: 지금 창, 백엔드 중계, 백엔드로 보내지 않는 화면 작업(local), 끝날 때 설치할 새 판(install), Windows가 꺼지는 중인지
export const shell = { win: null, bridge: null, local: {}, install: null, sessionEnding: false };
// 개발자·운영자 화면(AI 설명 검토 등, 2026-12-04 사용자 결정): 실행 파일을 --operator로 열거나 DA_OPERATOR=1일 때만.
export const OPERATOR = process.argv.includes('--operator') || process.env.DA_OPERATOR === '1';
