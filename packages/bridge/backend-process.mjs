// 로컬 백엔드 자식 프로세스 실행 (PRD §5.2 1~3).
// 토큰은 표준입력으로만 전달한다(명령줄·환경변수·renderer 노출 없음). 포트는 DA_READY 줄로 받는다.
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { createInterface } from 'node:readline';

export const START_TIMEOUT_MS = 120_000;

export function startBackend({ python, cwd, env = {}, args = ['-m', 'app.main'], onExit }) {
  const token = randomBytes(32).toString('base64url');
  const child = spawn(python, args, {
    cwd,
    env: { ...process.env, ...env },
    stdio: ['pipe', 'pipe', 'inherit'],
    windowsHide: true,
  });
  child.stdin.write(token + '\n');
  child.stdin.end();
  const ready = new Promise((resolve, reject) => {
    const rl = createInterface({ input: child.stdout });
    // 모델 확인·로딩은 준비 신호 뒤에 하므로(2026-12-12 감사 T2) 보통 몇 초면 된다. 느린 PC의 첫 실행(실행 파일 풀기·백신 검사)을 생각해 넉넉히 둔다.
    const timer = setTimeout(() => reject(new Error('backend start timeout')), START_TIMEOUT_MS);
    rl.on('line', (line) => {
      const m = /^DA_READY (\d+)$/.exec(line.trim());
      if (m) { clearTimeout(timer); resolve({ port: Number(m[1]), token }); }
    });
    child.on('exit', (code) => { clearTimeout(timer); reject(new Error(`backend exited ${code}`)); onExit?.(code); });
  });
  return { child, ready, stop: () => { if (!child.killed) child.kill(); } };
}
