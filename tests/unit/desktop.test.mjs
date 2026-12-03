// 데스크톱 셸 버전·보안 설정 점검(계획 4 Task 1). 사용: node --test tests/unit/desktop.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

test('electron pinned to supported 45.5.0', () => {
  const p = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8'));
  assert.equal(p.devDependencies.electron, '45.5.0');
  assert.match(p.devDependencies['electron-builder'], /^\^?26\./);
});

test('main has smoke mode and keeps offline hardening', () => {
  const m = fs.readFileSync('apps/desktop/main.mjs', 'utf8');
  for (const s of ['DA_SMOKE', 'disable-component-update', 'disable-background-networking', 'sandbox: true', 'contextIsolation: true', "protocol.handle('app'"]) assert.ok(m.includes(s), s);
});
