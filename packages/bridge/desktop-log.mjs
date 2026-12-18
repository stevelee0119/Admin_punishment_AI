// 데스크톱 기록(2026-12-17 점검): 창이 멈추거나 백엔드가 끝난 까닭을 배포 PC에서 알 수 있게 <데이터 폴더>/logs/desktop.log에 남긴다.
// 이 파일은 암호화되지 않는다. 사건 내용·오류 문장은 남기지 않고 종류·종료 코드·코드 위치만 남긴다.
import fs from 'node:fs';
import path from 'node:path';

export const MAX_BYTES = 512 * 1024;

/** 데이터 폴더(backend/app/config.py load_settings와 같은 규칙). */
export function dataDir(env = process.env, home = '') {
  return env.DA_DATA_DIR || path.join(env.LOCALAPPDATA || path.join(home, '.local/share'), 'DisciplineAssistant');
}

const FRAME = /^\s*File "[^"]*", line \d+, in [\w<>.]+$/;
const FIXED = /^(Traceback \(most recent call last\):|Fatal Python error: [\w :.-]+$|GGML_ASSERT\b|ggml_abort\b)/;
const EXC = /^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit))\b/;
const PYI = /^\[(?:PYI-)?\d+[^\]]*\]/; // PyInstaller 시작 오류 줄의 머리

/** 백엔드 오류 출력 한 줄에서 남겨도 되는 부분만 돌려준다(아는 꼴이 아니면 null). */
export function safeStderr(line) {
  const s = String(line).trimEnd();
  if (FRAME.test(s) || /^(Traceback|Fatal)/.test(s) && FIXED.test(s)) return s.trim();
  if (FIXED.test(s)) return 'AI 엔진 검사 실패(GGML)';
  if (PYI.test(s)) return '실행 파일 시작 오류(PyInstaller)';
  return EXC.exec(s)?.[1] ?? null;
}

/** 크기를 넘으면 앞 기록 하나(.1)만 남기고 새로 쓴다. 쓰지 못해도 앱은 계속한다. */
export function createLog(dir, { maxBytes = MAX_BYTES, now = () => new Date() } = {}) {
  const file = path.join(dir, 'logs', 'desktop.log');
  const pad = (n) => String(n).padStart(2, '0');
  return (text) => {
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      try { if (fs.statSync(file).size > maxBytes) fs.renameSync(file, file + '.1'); } catch { /* 아직 없음 */ }
      const d = now();
      const at = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
      fs.appendFileSync(file, `${at} ${String(text).replace(/[\r\n]+/g, ' ')}\n`, 'utf-8');
    } catch { /* 디스크 가득 참·권한 없음 */ }
  };
}
