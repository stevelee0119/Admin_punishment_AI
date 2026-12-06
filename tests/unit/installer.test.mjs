// 프로그램 제거 스크립트(apps/desktop/build/installer.nsh) 점검(2026-12-06 사용자 보고: 제거해도 '설치된 앱' 목록에 남음).
// 원인: customUnInstall이 SetShellVarContext current로 바꾼 뒤 되돌리지 않아, electron-builder가 HKLM 대신 HKCU에서 제거 목록 키를 지웠다.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, writeFileSync, existsSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const nsh = path.join(root, 'apps/desktop/build/installer.nsh');
const text = readFileSync(nsh, 'utf8');
const code = text.split(/\r?\n/).filter((l) => !l.trim().startsWith(';')).join('\n');

test('제거 매크로는 레지스트리 문맥(SetShellVarContext)을 바꾸지 않는다', () => {
  assert.ok(!/SetShellVarContext/i.test(code));
});

test('업데이트(덮어 설치) 때는 아무것도 지우지 않는다', () => {
  assert.match(code, /\$\{ifNot\} \$\{isUpdated\}/);
});

test('AI 모델 묶음(ProgramData\\DisciplineAssistant\\models)은 제거 때 지운다', () => {
  assert.match(code, /ReadEnvStr \$R9 PROGRAMDATA/);
  assert.match(code, /RMDir \/r "\$R9\\DisciplineAssistant\\models"/);
});

test('사건 데이터·저장 문서는 확인(기본 아니요, 무인 제거는 아니요)한 뒤에만 지운다', () => {
  assert.match(code, /MB_DEFBUTTON2/);
  assert.match(code, /\/SD IDNO/);
  const yes = code.indexOf('da_delete_data:');
  assert.ok(yes > 0 && code.indexOf('RMDir /r "$R7\\DisciplineAssistant"') > yes);
  assert.ok(code.indexOf('RMDir /r "$R9\\DisciplineAssistant"') > yes);
});

test('makensis로 컴파일된다(있을 때만)', (t) => {
  let ok = true;
  try { execFileSync('makensis', ['-VERSION'], { stdio: 'ignore' }); } catch { ok = false; }
  if (!ok) { t.skip('makensis 없음'); return; }
  const dir = mkdtempSync(path.join(tmpdir(), 'nsis-'));
  const nsi = path.join(dir, 't.nsi');
  writeFileSync(nsi, ['Unicode true', '!include LogicLib.nsh', '!define isUpdated \'"0" == "1"\'', `!include "${nsh}"`,
    `OutFile "${path.join(dir, 't.exe')}"`, 'RequestExecutionLevel user', 'Section', '  WriteUninstaller "$EXEDIR\\u.exe"', 'SectionEnd',
    'Section "Uninstall"', '  !insertmacro customUnInstall', 'SectionEnd'].join('\n'));
  execFileSync('makensis', ['-V2', '-WX', nsi], { stdio: 'pipe' });
  assert.ok(existsSync(path.join(dir, 't.exe')));
});
