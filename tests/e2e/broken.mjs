// 저장소가 깨졌을 때 로그인 전에 되살리는 화면 시험(2027-01-02). 데이터 폴더의 파일을 직접 깨뜨린다.
// 개발 서버와 같은 DA_DATA_DIR이 필요하다(all.mjs가 넘긴다). 앞 시험이 만든 비밀번호·사건을 쓰고, 끝나면 그대로 열리는 상태로 둔다.
// 사용: DA_DATA_DIR=<폴더> node tests/e2e/broken.mjs <출력 폴더>
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = process.argv[2] || '.';
const data = process.env.DA_DATA_DIR;
if (!data) throw new Error('DA_DATA_DIR이 필요합니다.');
fs.mkdirSync(out, { recursive: true });
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
const shot = (n) => page.screenshot({ path: `${out}/${n}.png` });
const api = (op, payload = {}) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  return (await r.json()).body;
}, [op, payload]);
const empty = (...names) => { for (const n of names) fs.writeFileSync(path.join(data, n), ''); };
const home = () => page.getByRole('heading', { name: '무엇을 도와드릴까요?' }).waitFor();
const count = async () => (await api('cases.list')).data.length ?? (await api('cases.list')).data.items.length;

try {
  await page.goto(BASE);
  await page.waitForTimeout(800);
  await api('auth.lock', { body: {} });
  const r0 = await api('auth.unlock', { body: { password: PW } });
  if (r0.error) throw new Error('로그인 실패: ' + r0.error.message);
  const before = await count();
  await api('backups.create', { body: {}, idempotencyKey: crypto.randomUUID() });
  await api('auth.lock', { body: {} });

  // 1. 여는 파일 둘이 모두 비었을 때: 비밀번호로 지금 자료를 다시 연다
  empty('vault-header.json', 'vault-header.copy.json');
  await page.goto(BASE);
  await page.getByRole('heading', { name: '저장소를 여는 파일이 깨졌어요' }).waitFor();
  await page.getByLabel('공용 비밀번호', { exact: true }).fill('틀린 비밀번호입니다 1234');
  await page.getByRole('button', { name: '다시 열기' }).click();
  await page.getByText('비밀번호와 맞지 않아요').waitFor();
  await shot('b1-header');
  await page.getByLabel('공용 비밀번호', { exact: true }).fill(PW);
  await page.getByRole('button', { name: '다시 열기' }).click();
  await home();
  if (await count() !== before) throw new Error('다시 연 뒤 사건 수가 다름');

  // 2. 사건 자료 파일이 깨졌을 때: 로그인하면 복구 화면으로 가고 백업에서 복원한다
  await api('auth.lock', { body: {} });
  fs.writeFileSync(path.join(data, 'vault/cases.db'), Buffer.alloc(8192, 7));
  for (const s of ['-wal', '-shm']) fs.rmSync(path.join(data, 'vault/cases.db' + s), { force: true });
  await page.goto(BASE);
  await page.getByRole('button', { name: '인사를 받고 로그인 화면으로 가기' }).click();
  await page.getByLabel('공용 비밀번호').fill(PW);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await page.getByRole('heading', { name: '사건 자료 파일이 깨졌어요' }).waitFor();
  await shot('b2-database');
  await page.getByLabel('백업 당시 비밀번호').fill(PW);
  await page.getByRole('button', { name: '검사', exact: true }).click();
  await page.getByText('검사 통과').waitFor();
  await page.getByLabel('현재 자료를 이 백업으로 대체합니다.').check();
  await shot('b3-restore');
  await page.getByRole('button', { name: '현재 자료 대체' }).click();
  await page.getByRole('heading', { name: '로그인' }).waitFor();
  await page.getByLabel('공용 비밀번호').fill(PW);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await home();
  if (await count() !== before) throw new Error('복원한 뒤 사건 수가 다름');
} catch (e) {
  errors.push(String(e));
  await shot('b9-error');
}
await browser.close();
if (errors.length) { console.log('[broken] FAIL', errors); process.exit(1); }
console.log('[broken] OK');
