// 화면 흐름 시험을 모두 돌린다: 새 데이터 폴더로 개발 서버를 켜고 차례로 실행한 뒤 끈다.
// 사용: node tests/e2e/all.mjs <출력 폴더>
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const { createServer } = await import(new URL('../../apps/web/node_modules/vite/dist/node/index.js', import.meta.url));

const root = path.resolve(import.meta.dirname, '../..');
const out = path.resolve(process.argv[2] || 'e2e-out');
process.env.DA_USE_MOCK = '1';
process.env.DA_DATA_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'da-e2e-'));
process.chdir(path.join(root, 'apps/web'));
const server = await createServer({ server: { port: 5173, strictPort: true } });
await server.listen();
let failed = 0;
for (const name of ['walkthrough', 'forms', 'recover', 'later', 'errors', 'broken']) {  // 뒤 시험이 앞 시험이 만든 비밀번호·사건을 쓴다
  const code = await new Promise((r) => spawn(process.execPath, [path.join(root, 'tests/e2e', name + '.mjs'), path.join(out, name)], { stdio: 'inherit' }).on('exit', r));
  console.log(`== ${name}: ${code === 0 ? '통과' : '실패'}`);
  if (code !== 0) failed++;
}
await server.close();
process.exit(failed ? 1 : 0);
