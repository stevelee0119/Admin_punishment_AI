// 설치된 한컴 한글(Hwp.exe) 중 가장 새 판을 찾는다(2026-12-03 사용자 점검).
// 배경: PC에 한글이 여러 판 설치되어 있으면 .hwpx 연결 프로그램이 오래된 판(예: HOffice9 = 한글 2014)일 수 있고,
// 그 판은 최신 한글이 저장한 HWPX(xmlVersion 1.4)를 열다 'R6025 pure virtual function call'로 멈춘다.
// 그래서 연결 프로그램 대신 가장 새 판을 직접 실행하고, 찾지 못하면 연결 프로그램(shell.openPath)으로 연다.
import fs from 'node:fs';
import path from 'node:path';

/** 'HOffice96' → 9.6(NEO), 'HOffice100' → 10(2018), 'HOffice9' → 9(2014), 'HOffice120' → 12(2022). */
export function officeVersion(dirName) {
  const m = /^HOffice(\d+)$/i.exec(dirName);
  if (!m) return null;
  const d = Number(m[1]);
  return d >= 20 ? d / 10 : d;
}

/** Program Files 아래 HNC 폴더에서 Bin\Hwp.exe를 찾아 새 판 순서로 돌려준다. fsImpl은 시험용. */
export function findHangul(env = process.env, fsImpl = fs) {
  const roots = [env.ProgramFiles, env['ProgramFiles(x86)'], env.ProgramW6432].filter(Boolean);
  const found = new Map();
  const consider = (dir) => {
    let names = [];
    try { names = fsImpl.readdirSync(dir); } catch { return; }
    for (const n of names) {
      const v = officeVersion(n);
      if (v == null) continue;
      for (const exe of ['Hwp.exe', 'hwp.exe', 'HWP.EXE']) {
        const p = path.win32.join(dir, n, 'Bin', exe);
        if (fsImpl.existsSync(p)) { found.set(p.toLowerCase(), { path: p, version: v }); break; }
      }
    }
  };
  for (const r of new Set(roots)) {
    const hnc = path.win32.join(r, 'HNC');
    consider(hnc); // HNC\HOffice9\Bin
    let subs = [];
    try { subs = fsImpl.readdirSync(hnc); } catch { continue; }
    for (const s of subs) if (officeVersion(s) == null) consider(path.win32.join(hnc, s)); // HNC\Office NEO\HOffice96\Bin
  }
  return [...found.values()].sort((a, b) => b.version - a.version);
}
