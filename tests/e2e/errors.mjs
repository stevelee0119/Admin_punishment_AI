// 오류 화면·진단 정보 흐름 시험(2026-12-17 점검). walkthrough.mjs처럼 개발 서버(DA_USE_MOCK=1, 새 데이터 폴더)에서 실행한다.
// 사용: node tests/e2e/errors.mjs <출력 폴더>   (walkthrough.mjs를 먼저 실행한 서버면 같은 비밀번호로 잠금을 푼다)
import { createRequire } from 'node:module';
import fs from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 760 } });
const ops = [];
let breakOp = null;
await page.route('**/__bridge', async (route) => {
  const b = JSON.parse(route.request().postData() || '{}');
  ops.push(b);
  if (b.op === breakOp) return route.fulfill({ json: { status: 200, body: { data: { cases: [null], items: [null], 김가상: 1 } } } });
  return route.continue();
});
const check = (ok, why) => { if (!ok) throw new Error(why); };
try {
  await page.goto(BASE);
  const st = await page.evaluate(async () => (await (await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'auth.status', payload: {} }) })).json()).body.data);
  if (!st.setup_done) await page.evaluate(async (pw) => { await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'auth.setup', payload: { body: { password: pw } } }) }); }, PW);
  else await page.evaluate(async (pw) => { await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'auth.unlock', payload: { body: { password: pw } } }) }); }, PW);
  // AI 사용 안내(처음 한 번)가 떠 있으면 확인하고 시작한다 — 이 시험만 따로 돌릴 때
  await page.goto(BASE + '#/home'); await page.reload();
  try { const ok = page.getByRole('button', { name: '확인했어요, 시작할게요' }); await ok.waitFor({ timeout: 4000 }); await ok.click(); await ok.waitFor({ state: 'detached', timeout: 10000 }); } catch { /* 이미 확인함 */ }
  // 그리다 오류가 나도 메뉴는 남고 안내가 보인다
  breakOp = 'cases.list';
  await page.goto(BASE + '#/cases'); await page.reload();
  await page.getByText('이 화면을 보여 주는 중에 문제가 생겼어요.').waitFor({ timeout: 20000 });
  check(await page.getByRole('navigation', { name: '주 메뉴' }).count() === 1, '메뉴가 사라짐');
  await page.screenshot({ path: `${out}/error-01.png` });
  const rep = ops.filter((o) => o.op === 'system.clientError');
  check(rep.length >= 1, '오류를 기록하지 않음');
  check(rep.every((o) => Object.keys(o.payload.body).sort().join() === 'name,screen,source,where' && !JSON.stringify(o).includes('가상')), '오류 기록에 다른 내용이 있음');
  // 다른 메뉴로 옮기면 바로 쓸 수 있다
  breakOp = null;
  await page.getByRole('link', { name: '설정' }).click();
  await page.getByRole('button', { name: 'AI·PC 사양' }).click();
  await page.getByRole('button', { name: '진단 정보 보기' }).click();
  const box = page.getByLabel('진단 정보 내용');
  await box.waitFor({ timeout: 20000 });
  const text = await box.inputValue();
  check(/화면 오류 \[render\]/.test(text), '진단 정보에 화면 오류 기록이 없음');
  check(!/Users[\\/]+(?!\(사용자\))/i.test(text), '진단 정보에 Windows 사용자 이름이 있음');
  await page.getByRole('button', { name: '파일로 저장' }).click();
  await page.getByText('저장했어요:').waitFor({ timeout: 10000 });
  await box.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${out}/error-02.png` });
  console.log('ERRORS_E2E_OK');
} catch (e) {
  await page.screenshot({ path: `${out}/error-fail.png` }).catch(() => {});
  console.error('ERRORS_E2E_FAIL', e); process.exitCode = 1;
} finally { await browser.close(); }
