// 데스크톱 기록과 백엔드 종료 처리(2026-12-17 점검).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createLog, dataDir, safeStderr } from '../../packages/bridge/desktop-log.mjs';
import { startBackend } from '../../packages/bridge/backend-process.mjs';

// main 프로세스 글: main.mjs와 하는 일별 조각(main/*.mjs)
const mainSource = () => ['apps/desktop/main.mjs', ...fs.readdirSync('apps/desktop/main').map((f) => `apps/desktop/main/${f}`)]
  .map((f) => fs.readFileSync(f, 'utf8')).join('\n');

test('백엔드 오류 출력에서 오류 문장·사건 내용은 남기지 않는다', () => {
  assert.equal(safeStderr('ValueError: 김가상 상병이 폭행'), 'ValueError');
  assert.equal(safeStderr('sqlcipher3.dbapi2.OperationalError: near "가상"'), 'sqlcipher3.dbapi2.OperationalError');
  assert.equal(safeStderr('  File "C:\\app\\main.py", line 12, in run'), 'File "C:\\app\\main.py", line 12, in run');
  assert.equal(safeStderr('Fatal Python error: Segmentation fault'), 'Fatal Python error: Segmentation fault');
  assert.equal(safeStderr('GGML_ASSERT(x) failed 김가상'), 'AI 엔진 검사 실패(GGML)');
  for (const s of ['김가상 상병이 폭행', '    name = "김가상"', '', 'Fatal 김가상', 'Traceback 김가상']) assert.equal(safeStderr(s), null, s);
});

test('기록은 한 줄씩 쌓이고 크기를 넘으면 앞 기록 하나만 남긴다', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'da-log-'));
  try {
    const log = createLog(dir, { maxBytes: 200 });
    for (let i = 0; i < 20; i++) log(`백엔드 종료: 코드 ${i}\n둘째 줄`);
    const names = fs.readdirSync(path.join(dir, 'logs')).sort();
    assert.deepEqual(names, ['desktop.log', 'desktop.log.1']);
    const text = fs.readFileSync(path.join(dir, 'logs', 'desktop.log'), 'utf8');
    assert.match(text, /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d 백엔드 종료: 코드 \d+ 둘째 줄\n/);
  } finally { fs.rmSync(dir, { recursive: true, force: true }); }
});

test('데이터 폴더는 백엔드와 같은 규칙', () => {
  assert.equal(dataDir({ DA_DATA_DIR: '/x' }), '/x');
  assert.equal(dataDir({ LOCALAPPDATA: '/l' }), path.join('/l', 'DisciplineAssistant'));
});

test('백엔드가 끝나면 종료 코드와 오류 출력을 알리고, 실행 파일이 없어도 앱이 멈추지 않는다', async () => {
  const lines = [];
  const code = await new Promise((resolve) => {
    const b = startBackend({ python: process.execPath, args: ['-e', 'console.error("ValueError: x"); setTimeout(() => process.exit(7), 100)'],
      onExit: resolve, onStderr: (l) => lines.push(l) });
    b.ready.catch(() => {});
  });
  assert.equal(code, 7);
  assert.ok(lines.includes('ValueError: x'));
  const missing = await new Promise((resolve) => {
    const b = startBackend({ python: path.join(os.tmpdir(), 'no-such-backend.exe'), args: [], onExit: resolve });
    b.ready.catch(() => {});
  });
  assert.equal(missing, 'ENOENT');
});

test('main은 창이 죽거나 멈추면 처리하고, 새 파일이 설치본에 들어간다', () => {
  const m = mainSource();
  for (const s of ["'render-process-gone'", "'unresponsive'", 'onStderr: onBackendStderr', 'screenRestarts.length >= RESTART_MAX']) assert.ok(m.includes(s), s);
  // 백엔드를 창과 동시에 띄우면 화면 종료 알림이 빠진다(실측): 화면을 불러온 뒤 시작한다
  assert.ok(m.includes("once('did-finish-load', startBackendOnce)") && m.includes('await backendStarted'));
  const p = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8'));
  assert.ok(p.build.extraResources.some((r) => r.from === '../../packages/bridge' && !r.filter));
});
