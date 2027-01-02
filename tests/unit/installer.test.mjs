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

// PATH에 없어도 Windows 기본 설치 위치의 NSIS를 쓴다(2026-12-13: 개발 PC에 NSIS를 설치했으나 PATH에 없어 늘 건너뛰던 문제).
const MAKENSIS = ['makensis', 'C:\\Program Files (x86)\\NSIS\\makensis.exe', 'C:\\Program Files\\NSIS\\makensis.exe'].find((p) => {
  try { execFileSync(p, ['-VERSION'], { stdio: 'ignore' }); return true; } catch { return false; }
});

test('makensis로 컴파일된다(있을 때만)', (t) => {
  if (!MAKENSIS) { t.skip('makensis 없음'); return; }
  const dir = mkdtempSync(path.join(tmpdir(), 'nsis-'));
  const nsi = path.join(dir, 't.nsi');
  writeFileSync(nsi, ['Unicode true', '!include LogicLib.nsh', '!define isUpdated \'"0" == "1"\'', `!include "${nsh}"`,
    `OutFile "${path.join(dir, 't.exe')}"`, 'RequestExecutionLevel user', 'Section', '  WriteUninstaller "$EXEDIR\\u.exe"', 'SectionEnd',
    'Section "Uninstall"', '  !insertmacro customUnInstall', 'SectionEnd'].join('\n'));
  execFileSync(MAKENSIS, ['-V2', '-WX', nsi], { stdio: 'pipe' });
  assert.ok(existsSync(path.join(dir, 't.exe')));
});

// 현재 사용자용으로만 설치(2027-01-03 자동 업데이트 설계 9절): 업데이트 때 관리자 확인이 뜨지 않게.
const macro = (name) => code.match(new RegExp(`!macro ${name}\\b([\\s\\S]*?)!macroend`))?.[1] ?? '';

test('설치 범위는 현재 사용자로 고정하고 설치 위치를 묻지 않는다', () => {
  assert.match(macro('customInstallMode'), /StrCpy \$isForceCurrentInstall "1"/);
  assert.equal(build.nsis.perMachine, false);
  assert.equal(build.nsis.allowToChangeInstallationDirectory, false);
});

test('모든 사용자용 설치본이 남아 있으면 설치 파일을 직접 열지 않고 install_all.cmd로 안내한다', () => {
  const m = macro('customInit');
  assert.match(m, /ReadRegStr \$R0 HKLM "\$\{INSTALL_REGISTRY_KEY\}" InstallLocation/);
  assert.match(m, /install_all\.cmd/);
  assert.match(m, /Quit/);
});

test('설치 매크로가 실제 틀과 같은 이름·변수로 컴파일된다(있을 때만)', (t) => {
  if (!MAKENSIS) { t.skip('makensis 없음'); return; }
  const dir = mkdtempSync(path.join(tmpdir(), 'nsis-'));
  const nsi = path.join(dir, 't.nsi');
  writeFileSync(nsi, ['Unicode true', '!include LogicLib.nsh', '!include FileFunc.nsh', '!define APP_INSTALLER_STORE_FILE "x-updater\\installer.exe"', '!define INSTALL_REGISTRY_KEY "Software\\t"', '!define APP_EXECUTABLE_FILENAME "a.exe"',
    `!include "${nsh}"`, 'Var isForceCurrentInstall', `OutFile "${path.join(dir, 't.exe')}"`, 'RequestExecutionLevel user',
    'Function .onInit', '  !insertmacro customInit', '  !ifmacrodef customInstallmode', '    !insertmacro customInstallMode', '  !endif',
    '  DetailPrint $isForceCurrentInstall', 'FunctionEnd', 'Section', '  !insertmacro customInstall', 'SectionEnd'].join('\n'));
  execFileSync(MAKENSIS, ['-V2', '-WX', nsi], { stdio: 'pipe' });
  assert.ok(existsSync(path.join(dir, 't.exe')));
});

// 설치 창 그림(2026-12-06 사용자 요청): 설치·제거 창의 아이콘·머리 그림·왼쪽 그림은 금색 휘장, 프로그램 아이콘(win.icon)은 그대로.
const desktop = path.join(root, 'apps/desktop');
const build = JSON.parse(readFileSync(path.join(desktop, 'package.json'), 'utf8')).build;
const image = (key) => path.join(desktop, build.nsis[key]);

function bmpInfo(file) {
  const b = readFileSync(file);
  return { sig: b.toString('latin1', 0, 2), header: b.readUInt32LE(14), width: b.readInt32LE(18), height: Math.abs(b.readInt32LE(22)),
    bits: b.readUInt16LE(28), compression: b.readUInt32LE(30), size: b.length };
}

function icoSizes(file) {
  const b = readFileSync(file);
  assert.equal(b.readUInt16LE(0), 0);
  assert.equal(b.readUInt16LE(2), 1, '아이콘 파일(ICO) 꼴');
  const out = [];
  for (let i = 0; i < b.readUInt16LE(4); i += 1) {
    const at = 6 + i * 16;
    out.push({ size: b[at] || 256, bits: b.readUInt16LE(at + 6), bytes: b.readUInt32LE(at + 8), offset: b.readUInt32LE(at + 12) });
  }
  for (const e of out) assert.ok(e.offset + e.bytes <= b.length, '아이콘 항목이 파일 안에 있다');
  return out;
}

test('설치·제거 창 그림 설정은 휘장 파일을 가리키고 파일이 있다', () => {
  for (const key of ['installerIcon', 'uninstallerIcon', 'installerHeaderIcon']) assert.equal(build.nsis[key], 'build/installerIcon.ico');
  assert.equal(build.nsis.installerHeader, 'build/installerHeader.bmp');
  assert.equal(build.nsis.installerSidebar, 'build/installerSidebar.bmp');
  assert.equal(build.nsis.uninstallerSidebar, 'build/installerSidebar.bmp');
  for (const key of ['installerIcon', 'installerHeader', 'installerSidebar']) assert.ok(existsSync(image(key)), key);
  assert.equal(build.nsis.oneClick, false, '머리 그림·왼쪽 그림은 단계형 설치 창에서만 쓰인다');
});

test('프로그램 아이콘(바탕 화면·작업 표시줄)은 바꾸지 않았다', () => {
  assert.equal(build.win.icon, 'build/icon.ico');
  assert.ok(!readFileSync(path.join(desktop, build.win.icon)).equals(readFileSync(image('installerIcon'))));
});

test('머리 그림 150×57·왼쪽 그림 164×314, 24비트 비압축 BMP(알파 없음)', () => {
  const head = bmpInfo(image('installerHeader'));
  const side = bmpInfo(image('installerSidebar'));
  for (const [info, w, h] of [[head, 150, 57], [side, 164, 314]]) {
    assert.deepEqual({ sig: info.sig, header: info.header, width: info.width, height: info.height, bits: info.bits, compression: info.compression },
      { sig: 'BM', header: 40, width: w, height: h, bits: 24, compression: 0 });
    assert.equal(info.size, 54 + Math.ceil((w * 3) / 4) * 4 * h, '머리 54바이트 + 줄마다 4바이트 맞춤');
  }
});

test('설치 아이콘은 16~256 크기를 모두 담은 32비트 아이콘', () => {
  const entries = icoSizes(image('installerIcon'));
  assert.deepEqual(entries.map((e) => e.size).sort((a, b) => a - b), [16, 24, 32, 48, 64, 128, 256]);
  assert.ok(entries.every((e) => e.bits === 32));
});

test('휘장 그림으로 설치·제거 창(MUI2)이 컴파일된다(makensis가 있을 때만)', (t) => {
  if (!MAKENSIS) { t.skip('makensis 없음'); return; }
  const dir = mkdtempSync(path.join(tmpdir(), 'nsis-img-'));
  const nsi = path.join(dir, 't.nsi');
  // electron-builder(NsisTarget.configureDefines)가 단계형 설치 창에 넘기는 정의와 같은 이름.
  writeFileSync(nsi, ['Unicode true', '!include MUI2.nsh', 'Name "t"', `OutFile "${path.join(dir, 't.exe')}"`, 'RequestExecutionLevel user',
    `!define MUI_ICON "${image('installerIcon')}"`, `!define MUI_UNICON "${image('uninstallerIcon')}"`,
    '!define MUI_HEADERIMAGE', '!define MUI_HEADERIMAGE_RIGHT', `!define MUI_HEADERIMAGE_BITMAP "${image('installerHeader')}"`,
    `!define MUI_WELCOMEFINISHPAGE_BITMAP "${image('installerSidebar')}"`, `!define MUI_UNWELCOMEFINISHPAGE_BITMAP "${image('uninstallerSidebar')}"`,
    '!insertmacro MUI_PAGE_DIRECTORY', '!insertmacro MUI_PAGE_INSTFILES', '!insertmacro MUI_PAGE_FINISH',
    '!insertmacro MUI_UNPAGE_WELCOME', '!insertmacro MUI_UNPAGE_INSTFILES', '!insertmacro MUI_UNPAGE_FINISH',
    '!insertmacro MUI_LANGUAGE "Korean"', 'Section', '  WriteUninstaller "$EXEDIR\\u.exe"', 'SectionEnd', 'Section "Uninstall"', 'SectionEnd'].join('\n'));
  execFileSync(MAKENSIS, ['-V2', '-WX', nsi], { stdio: 'pipe' });
  assert.ok(existsSync(path.join(dir, 't.exe')));
});
