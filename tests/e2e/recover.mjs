// 비밀번호 분실 → 본인 확인 질문 → 새 비밀번호 팝업 화면 시험(2026-12-05). walkthrough 뒤에 실행(같은 답 사용).
// 새 비밀번호는 원래 시험 비밀번호와 같게 정해 later·forms 시험이 이어서 돈다.
// 사용: node tests/e2e/recover.mjs <출력 폴더>
import { createRequire } from 'node:module';
import fs from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
const shot = (n) => page.screenshot({ path: `${out}/${n}.png` });
const api = (op, payload = {}) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  return (await r.json()).body;
}, [op, payload]);

try {
  await page.goto(BASE);
  await page.waitForTimeout(800);
  await api('auth.lock', { body: {} });
  await page.goto(BASE);
  const hello = page.getByRole('button', { name: '인사를 받고 로그인 화면으로 가기' });
  await hello.waitFor({ timeout: 30000 });
  await shot('r0-welcome');
  await hello.click();
  await page.getByRole('heading', { name: '로그인' }).waitFor();
  await page.getByRole('button', { name: '비밀번호를 잊으셨나요?' }).click();
  await page.getByRole('heading', { name: '본인 확인' }).waitFor();
  const labels = ['처음 근무한 부대의 이름은?', '어릴 때 살던 동네 이름은?', '기억에 남는 선생님의 성함은?'];
  for (const l of labels) await page.getByLabel(l).fill('틀린 답');
  for (const l of labels) if ((await page.getByLabel(l).getAttribute('type')) !== 'text') throw new Error('본인 확인 답 칸이 보이는 글 칸이 아님');
  await page.getByRole('button', { name: '확인', exact: true }).click();
  await page.getByText('남은 기회 4번').waitFor();
  await shot('r1-wrong');
  for (const [i, a] of ['가상제1대대', '가상 동', '가상선생'].entries()) await page.getByLabel(labels[i]).fill(a);  // 띄어쓰기 달라도 같은 답
  await page.getByRole('button', { name: '확인', exact: true }).click();
  const dlg = page.getByRole('dialog', { name: '새 비밀번호 정하기' });
  await dlg.waitFor();
  await dlg.getByLabel('새 비밀번호 (12자 이상)').fill(PW);
  await dlg.getByLabel('새 비밀번호 확인').fill(PW);
  await shot('r2-popup');
  await dlg.getByRole('button', { name: '비밀번호 정하고 로그인' }).click();
  await page.getByRole('heading', { name: '무엇을 도와드릴까요?' }).waitFor();
  if (await page.getByText('본인 확인 질문이 아직 없어요').count()) throw new Error('질문이 있는데 등록 안내가 보임');
  await shot('r3-home');
} catch (e) {
  errors.push(String(e));
}
await browser.close();
if (errors.length) { console.log('[recover] FAIL', errors); process.exit(1); }
console.log('[recover] OK');
