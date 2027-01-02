// 데스크톱 셸 버전·보안 설정 점검(계획 4 Task 1). 사용: node --test tests/unit/desktop.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// main 프로세스 글: main.mjs와 하는 일별 조각(main/*.mjs)
const mainSource = () => ['apps/desktop/main.mjs', ...fs.readdirSync('apps/desktop/main').map((f) => `apps/desktop/main/${f}`)]
  .map((f) => fs.readFileSync(f, 'utf8')).join('\n');

test('electron pinned to supported 45.8.2', () => {
  const p = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8'));
  assert.equal(p.devDependencies.electron, '45.8.2');
  assert.match(p.devDependencies['electron-builder'], /^\^?26\./);
});

test('main has smoke mode and keeps offline hardening', () => {
  const m = mainSource();
  for (const s of ['DA_SMOKE', 'disable-component-update', 'disable-background-networking', 'sandbox: true', 'contextIsolation: true', "protocol.handle('app'"]) assert.ok(m.includes(s), s);
});

test('main restarts a backend that exits unexpectedly, with a limit (2026-12-12 audit T2)', () => {
  const m = mainSource();
  for (const s of ['function onBackendExit', 'RESTART_MAX', 'bridge?.clearSession()', 'onExit: onBackendExit']) assert.ok(m.includes(s), s);
  const p = fs.readFileSync('packages/bridge/backend-process.mjs', 'utf8');
  assert.match(p, /START_TIMEOUT_MS = 120_000/);
});

test('검색용 모델은 설치 파일에 넣지 않고, 모델 고정값 파일은 넣는다(2027-01-03)', () => {
  const extra = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8')).build.extraResources;
  assert.deepEqual(extra.filter((e) => e.from.startsWith('../../models')), []);
  assert.ok(extra.some((e) => e.from === '../../packages/content/models.json' && e.to === 'contracts/models.json'));
});
