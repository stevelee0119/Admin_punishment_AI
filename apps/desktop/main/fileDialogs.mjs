// 파일 고르기·저장 대화상자와 한글로 열기(bridge가 부르는 화면 쪽 처리).
import { app, dialog, shell as os } from 'electron';
import path from 'node:path';
import fs from 'node:fs';
import { spawn } from 'node:child_process';
import { findHangul } from '../hangul.mjs';
import { shell } from './env.mjs';

let lastExportDir = null; // 이번 실행에서 마지막으로 저장한 폴더(저장 대화상자 기본 위치)

export const fileDialogs = {
  chooseExportDir: async () => {
    const r = await dialog.showOpenDialog(shell.win, { title: 'HWPX 저장 위치 선택', properties: ['openDirectory', 'createDirectory'] });
    return r.canceled ? null : r.filePaths[0];
  },
  // HWPX 저장: OS 저장 대화상자에 기본 이름('YYMMDD 문서명(계급 성명).hwpx')을 넣어 연다. 같은 이름이 있으면 OS가 덮어쓸지 묻는다.
  // 기본 위치(2026-12-03 사용자 요청): C:\ProgramData\DisciplineAssistant\[사건명] — 사건별로 모아 둔다. 폴더를 만들 수 없으면 문서 폴더.
  chooseExportFile: async (suggested, caseFolder, kind) => {
    // zip: 문서 전체 일괄 내려받기(2026-12-12), txt: 진단 정보(2026-12-17)
    const k = { zip: { title: '문서 전체 내려받기', name: '문서 전체.zip', ext: '.zip', filter: { name: '압축 파일(ZIP)', extensions: ['zip'] } },
      txt: { title: '진단 정보 저장', name: '진단 정보.txt', ext: '.txt', filter: { name: '텍스트 파일', extensions: ['txt'] } } }[kind]
      || { title: 'HWPX 저장', name: '문서.hwpx', ext: '.hwpx', filter: { name: '한글 문서(HWPX)', extensions: ['hwpx'] } };
    let base = app.getPath('documents');
    try { if (lastExportDir && fs.statSync(lastExportDir).isDirectory()) base = lastExportDir; } catch { /* 지워진 폴더 */ }
    const safe = String(caseFolder || '').replace(/[\\/:*?"<>|\x00-\x1f]/g, '').trim().replace(/\.+$/, '');
    if (process.platform === 'win32' && safe) {
      const dir = path.join(process.env.ProgramData || 'C:\\ProgramData', 'DisciplineAssistant', safe);
      try { fs.mkdirSync(dir, { recursive: true }); base = dir; } catch { /* 권한 없음: 문서 폴더(또는 마지막 위치) */ }
    }
    const r = await dialog.showSaveDialog(shell.win, {
      title: k.title, defaultPath: path.join(base, suggested || k.name),
      filters: [k.filter], properties: ['createDirectory', 'showOverwriteConfirmation'],
    });
    if (r.canceled || !r.filePath) return null;
    const file = r.filePath.toLowerCase().endsWith(k.ext) ? r.filePath : r.filePath + k.ext;
    if (kind !== 'txt') lastExportDir = path.dirname(file);
    return file;
  },
  chooseImportFile: async (kind) => {
    const filters = kind === 'update' ? [{ name: '업데이트 패키지', extensions: ['daup'] }] : [{ name: '백업 파일', extensions: ['dabk'] }];
    const r = await dialog.showOpenDialog(shell.win, { title: kind === 'update' ? '업데이트 패키지 선택' : '복원할 백업 선택', properties: ['openFile'], filters });
    return r.canceled ? null : r.filePaths[0];
  },
  // 앱이 내보낸 .hwpx만 OS 기본 연결 프로그램(한컴 한글)으로 연다. shell 문자열을 조합하지 않는다(한글·띄어쓰기 경로 그대로 전달).
  // shell.openPath는 성공하면 빈 문자열, 연결 프로그램이 없거나 실패하면 오류 문장을 돌려준다.
  openPath: async (p) => {
    const file = path.normalize(String(p || ''));
    if (!path.isAbsolute(file) || !file.toLowerCase().endsWith('.hwpx') || !fs.existsSync(file)) return '열 파일을 찾지 못했습니다';
    // 설치된 한글 중 가장 새 판으로 직접 연다(연결 프로그램이 오래된 판이면 HWPX를 열다 멈춤, hangul.mjs). 못 찾으면 연결 프로그램.
    const hwp = process.platform === 'win32' ? findHangul()[0] : null;
    if (hwp) {
      const ok = await new Promise((resolve) => {
        try {
          const child = spawn(hwp.path, [file], { detached: true, stdio: 'ignore', windowsHide: false });
          child.once('error', () => resolve(false));
          child.once('spawn', () => { child.unref(); resolve(true); });
        } catch { resolve(false); }
      });
      if (ok) return '';
    }
    return os.openPath(file);
  },
};
