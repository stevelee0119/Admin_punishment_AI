// 대화 '멈추기' 화면 확인(2026-12-26) — 실제 AI 모델이 필요하다(개발 Mock은 바로 답해 멈출 틈이 없다).
// 사용: 새 데이터 폴더로 개발 서버를 DA_USE_MOCK 없이 띄우고(models/ax4 필요) node tests/e2e/stop.mjs <출력 폴더>
import { createRequire } from 'node:module';
import fs from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');
const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const PW = '가상 시험용 공용 비밀번호 2026';
const SAID = '김가상 상병이 11월 3일 행정반에서 휴대폰을 몰래 쓰다가 걸렸는데 소속은 확인해 보고 알려 드릴게요';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 760 } });
const input = () => page.getByLabel('답변 입력');
const check = (ok, why) => { if (!ok) throw new Error(why); };
try {
  await page.goto(process.env.BASE || 'http://127.0.0.1:5173/');
  await page.getByRole('button', { name: '인사를 받고 최초 설정 시작하기' }).click({ timeout: 120000 });
  await page.getByLabel('공용 비밀번호', { exact: true }).fill(PW);
  await page.getByLabel('비밀번호 확인').fill(PW);
  for (const i of [1, 2, 3]) await page.getByLabel(`답 ${i}`, { exact: true }).fill(`가상 답 ${i}`);
  await page.getByRole('button', { name: '다음: 부대 기본정보' }).click();
  for (const [k, v] of [['unit', '제3보병대대 1중대'], ['position', '행정보급관'], ['rank', '상사'], ['name', '홍가상']]) await page.locator(`#pf-writer\\.${k}`).fill(v);
  await page.getByRole('button', { name: '다음: 환경 확인' }).click();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await page.getByRole('button', { name: '시작 안내로 이동' }).click();
  await page.getByRole('button', { name: '확인했어요, 시작할게요' }).click();
  await page.getByRole('main').getByRole('button', { name: '새 사건 시작' }).click();
  await page.locator('[data-slot]').first().waitFor({ timeout: 60000 });
  await page.waitForTimeout(1500);
  const talk = () => page.locator('section.ch .user-row, section.ch .bot-row').allInnerTexts();
  const before = await talk();
  await input().fill(SAID);
  await input().press('Enter');
  const stop = page.getByRole('button', { name: '멈추기' });
  await stop.waitFor({ timeout: 10000 });
  await page.screenshot({ path: `${out}/stop-1-sending.png` });
  const t0 = Date.now();
  await stop.click();
  await page.getByText('이 말은 저장하지 않았어요').waitFor({ timeout: 15000 });
  const ms = Date.now() - t0;
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${out}/stop-2-stopped.png` });
  check(await input().inputValue() === SAID, '쓴 글이 입력창에 남지 않음');
  check(JSON.stringify(await talk()) === JSON.stringify(before), '대화가 보내기 전과 다름');
  check(await page.getByRole('button', { name: '다시 보내기' }).count() === 0, '멈춤이 오류로 보임');
  await input().press('Enter');  // 같은 말을 다시 보내면 처리된다
  await page.waitForFunction(() => document.querySelector('#dialogue-input').value === '', null, { timeout: 180000 });
  await page.waitForTimeout(800);
  check(await page.locator('.user-row', { hasText: SAID }).count() === 1, '다시 보낸 말이 한 번 남아야 함');
  await page.screenshot({ path: `${out}/stop-3-resent.png` });
  console.log(`통과: 멈춤까지 ${ms}ms`);
} catch (e) {
  await page.screenshot({ path: `${out}/stop-fail.png` });
  console.error(String(e)); process.exitCode = 1;
} finally { await browser.close(); }
