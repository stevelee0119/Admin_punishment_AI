// B1 수직 흐름 시연·검증 (개발 서버 + Mock AI). 사용: node tests/e2e/walkthrough.mjs <출력 폴더>
// 최초 설정 → 시작 안내 → 새 사건 → 챗봇 질문 ①②③에 채팅·입력 카드로 답 → 후보 확인 → 초안 → 질문 보류 → 예외 진행.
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
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
let inflight = 0; let last = Date.now();
page.on('request', (r) => { if (r.url().includes('__bridge')) { inflight++; last = Date.now(); } });
const fin = (r) => { if (r.url().includes('__bridge')) { inflight--; last = Date.now(); } };
page.on('requestfinished', fin); page.on('requestfailed', fin);
const settle = async () => { await page.waitForTimeout(50); while (inflight > 0 || Date.now() - last < 300) await page.waitForTimeout(50); };
const shot = async (n) => { await settle(); await page.screenshot({ path: `${out}/${n}.png` }); };
const form = () => page.locator('.inline-form').last();
const openCard = async () => { const b = page.locator('.chat-actions').last().getByRole('button', { name: '입력 카드로 입력' }); if (await b.count() && await b.isVisible()) { await b.click(); await settle(); } };
const say = async (t) => { await page.getByLabel('질문하거나 사건 정보를 입력').fill(t); await page.keyboard.press('Enter'); await settle(); };

try {
  await page.goto(BASE);
  await page.getByRole('heading', { name: '공용 비밀번호와 복구키' }).waitFor();
  await shot('01-setup');
  await page.getByLabel('공용 비밀번호', { exact: true }).fill(PW);
  await page.getByLabel('비밀번호 확인').fill(PW);
  await page.getByRole('button', { name: '다음: 복구키 발급' }).click();
  await page.getByText('복구키를 오프라인으로 따로 적어 보관했습니다.').click();
  await page.getByRole('button', { name: '다음: 부대 기본정보' }).click();
  await page.getByRole('button', { name: '다음: 환경 확인' }).click();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await page.getByRole('button', { name: '시작 안내로 이동' }).click();
  await page.getByText('사용 전 확인해 주세요').waitFor();
  await shot('02-home');

  await page.getByRole('main').getByRole('button', { name: '새 사건 시작' }).click();
  await page.getByText('대상자의 성명·계급·소속을 알려주세요.').waitFor();
  await shot('03-case-start');

  // ① 채팅으로 답 → AI 후보 확인 카드 → 반영 (질문별 추출: 지금 질문의 항목만 읽는다)
  await say('병장 홍길동입니다.');
  await page.getByText('입력하신 문장에서 읽은 값이 맞나요?').waitFor();
  await shot('04-candidate');
  await page.getByRole('button', { name: '선택한 값 반영' }).last().click();
  await settle();
  // ① 남은 소속도 채팅으로 답한다(기본 방식). 입력 카드는 요청할 때만 열린다.
  if (await page.locator('.inline-form').count()) throw new Error('입력 카드가 자동으로 열림');
  await say('소속은 제3보병대대입니다.');
  await page.getByRole('button', { name: '선택한 값 반영' }).last().click();
  await settle();
  // ② 행위도 채팅으로 답 → 반영 → ‘모두 입력했어요’
  await page.locator('[data-guide="s01_acts"][data-status="current"]').waitFor();
  await say('2025년 3월 10일 부대 내 PX에서 공용물품인 노트북을 무단 사용했습니다.');
  await page.getByRole('button', { name: '선택한 값 반영' }).last().click();
  await settle();
  await page.getByRole('button', { name: '모두 입력했어요' }).last().click();
  await settle();
  // ③ 수사·감사 통보 없음
  await page.getByText('현재 확인된 수사·감사 관련 통보가 있나요?').waitFor();
  await openCard();  // 선택형 답은 입력 카드로도 할 수 있다
  await form().getByRole('button', { name: '현재 확인된 통보 없음' }).click();
  await page.getByText('이 단계의 확인 사항을 정리했어요').waitFor();
  // 1단계에는 공식 서식(별지)이 없어 우측에 서식을 띄우지 않는다(임의 양식 금지, 2026-11-30).
  await page.getByText('이 단계에서 쓰는 공식 서식은 아직 없어요').first().waitFor();
  await shot('05-step1-conversation');

  // 질문 → 답변 보류 + 검토 전 원문
  await say('시효는 어떻게 되나요?');
  await page.getByText('답변 보류').waitFor();
  await page.getByRole('tab', { name: /유의사항/ }).click();
  await shot('06-answer-advice');

  // 예외 진행: 개발용 차단 규칙
  await page.getByRole('link', { name: '설정' }).click();
  await page.getByLabel('개발용 시연 차단 단계').selectOption('1');
  await settle();
  await page.getByRole('link', { name: '현재 사건' }).click();
  await page.getByRole('button', { name: '조사할 사실 정리 단계로' }).click();
  await page.getByRole('dialog').waitFor();
  await page.getByRole('button', { name: '사유를 저장하고 다음 단계' }).click();
  await page.getByText('사유를 입력해 주세요. 공백만으로는 저장할 수 없습니다.').waitFor();
  await shot('07-exception-dialog');
  await page.getByLabel('예외 진행 사유 (필수, 최대 2,000자)').fill('현재 확인된 사정으로 다음 안내 화면을 먼저 확인합니다.');
  await page.getByRole('button', { name: '사유를 저장하고 다음 단계' }).click();
  await page.getByText('각 행위에 관해 확인하려는 내용을 알려주세요.').waitFor();
  await shot('08-step2');
  await page.getByRole('link', { name: '설정' }).click();
  await page.getByLabel('개발용 시연 차단 단계').selectOption('');
  await settle();

  await page.setViewportSize({ width: 1000, height: 700 });
  await page.getByRole('link', { name: '현재 사건' }).click();
  await page.getByRole('button', { name: '문서·점검' }).click();
  await page.waitForTimeout(400);
  await shot('09-narrow-drawer');

  await page.setViewportSize({ width: 1280, height: 720 });
  await page.getByRole('link', { name: '법령·서식' }).click();
  await page.getByLabel('조문·서식 검색').fill('제60조의3');
  await page.getByRole('button', { name: '검색' }).click();
  await page.getByRole('button', { name: /군인사법 제60조의3/ }).click();
  await page.getByText('원문 발췌').waitFor();
  await shot('10-knowledge');
  await page.getByRole('link', { name: '사건 목록' }).click();
  await page.getByText('이어서 작업').first().waitFor();
  await shot('11-cases');
} catch (e) { await shot('FAIL'); console.log('[e2e] step failed:', String(e).split('\n')[0]); errors.push('step'); }
console.log('[e2e] errors', errors);
await browser.close();
if (errors.length) process.exit(1);
