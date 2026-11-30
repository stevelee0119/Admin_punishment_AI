// B2 흐름(S02~S04)을 챗봇 질문 순서대로 진행하는 화면 시험. walkthrough.mjs 실행 뒤 사용.
// 사용: node tests/e2e/b2.mjs <출력 폴더>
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
// 이 시험은 입력 카드 경로를 확인한다: 채팅 우선 화면에서 지금 질문의 입력 카드를 펼친 뒤 진행한다.
const click = async (loc) => { await loc.click(); await settle(); await openCard(); };
const say = async (t) => { await page.getByLabel('질문하거나 사건 정보를 입력').fill(t); await page.keyboard.press('Enter'); await settle(); };
const next = async (label) => { await settle(); await click(page.getByRole('button', { name: `${label} 단계로` })); };
const docsTab = async () => click(page.getByRole('tab', { name: '문서 초안' }));
const ask = async (text) => { await page.getByText(text).first().waitFor(); await settle(); await openCard(); };

try {
  await page.goto(BASE);
  if (await page.getByRole('heading', { name: '잠금 해제' }).isVisible().catch(() => false)) {
    await page.getByLabel('비밀번호').fill(PW);
    await click(page.getByRole('button', { name: '잠금 해제' }));
  }
  // 새 사건 + S01 (채팅으로 답)
  await click(page.getByRole('button', { name: '새 사건 시작' }).first());
  await say('제5보병대대 상병 김가상입니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await page.locator('[data-guide="s01_acts"][data-status="current"]').waitFor();
  await say('2026년 11월 3일 생활관에서 후임에게 폭언을 했습니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await click(form().getByRole('button', { name: '모두 입력했어요' }));
  await ask('현재 확인된 수사·감사 관련 통보가 있나요?');
  await click(form().getByRole('button', { name: '현재 확인된 통보 없음' }));
  await next('조사할 사실 정리');

  // S02 ① 확인하려는 내용 → ② 관련자
  await ask('각 행위에 관해 확인하려는 내용을 알려주세요.');
  await form().getByLabel('확인하려는 내용').first().fill('폭언의 구체적 표현과 당시 함께 있던 사람');
  await click(form().getByRole('button', { name: '저장' }).first());
  await ask('당시 현장에 있었던 사람 또는 목격자가 있었나요?');
  await say('당시 목격자 B가 있었고 피해자 A는 후임입니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await click(form().getByRole('button', { name: '모두 입력했어요' }));
  await shot('b2-01-s02');
  await next('조사와 자료 수집');

  // S03 ① 질문 추천 → ② 피해자 의사 → ③ 자료(선택) → ④ 상벌 → ⑤ 메모(선택, 건너뛰기)
  await ask('관련자별로 확인해 볼 질문을 정리했어요. 필요한 질문을 선택해 주세요.');
  await form().getByText('직접 본 행동은 무엇인가요?').waitFor();
  await click(form().getByRole('button', { name: '질문 선택 저장' }).first());
  await click(form().getByRole('button', { name: '질문 선택 저장' }).first());
  await ask('피해자의 의사를 확인했나요? 실제로 확인한 내용만 저장해 주세요.');
  await form().getByLabel('위원회 일정 안내 희망').selectOption('yes');
  await click(form().getByRole('button', { name: '저장' }));
  await ask('확보한 자료가 있으면 명칭만 적어 주세요.');
  await click(form().getByRole('button', { name: '자료 추가' }));
  await form().getByLabel('자료 명칭').fill('생활관 근무일지 사본');
  await click(form().locator('tbody tr').first().getByRole('button', { name: '저장' }));
  await click(form().getByRole('button', { name: '모두 입력했어요' }));
  await ask('대상자의 상벌유무를 확인했나요?');
  await click(form().getByRole('radio', { name: '없음' }));
  await ask('마지막으로 미확인·추가 확인할 내용이 있나요?');
  await click(form().getByRole('button', { name: '건너뛰기' }));
  await shot('b2-02-s03');
  await next('조사결과보고·의결요구 검토');

  // S04 ① 변경 여부 → ② 조사 의견 → ③ 일정·휴가(건너뛰기) → ④ 결정
  await ask('조사 후 처음 입력한 징계혐의사실에 추가·제외·건명 또는 내용 변경이 있나요?');
  await click(form().getByRole('radio', { name: '변경 없음' }));
  await ask('조사결과보고에 넣을 조사 의견을 적어 주세요.');
  await form().getByLabel('조사 의견').fill('입력한 사실 기준 의견(가상).');
  await click(form().getByRole('button', { name: '저장' }));
  await click(form().getByRole('button', { name: '건너뛰기' }));
  // ④ 징계혐의사실 문안(기재례 구조) — Mock에서는 AI 없이 기본 문안
  await ask('징계혐의사실 문안을 정리할까요?');
  const cards = form().locator('section[aria-label$="혐의사실 문안"]');
  const n = await cards.count();
  for (let i = 0; i < n; i++) {
    const card = cards.nth(i);
    await card.getByLabel('비위 유형').fill('품위유지의무위반(기타)');
    await card.getByLabel(/의무 근거/).fill('가상 규정 제1조에 따르면 군인은 가상의 의무를 지켜야 한다.');
    await click(card.getByRole('button', { name: '초안 만들기' }));
    await card.getByText('입력 내용으로 기본 문안을 만들었어요').waitFor();
    if (i === 0) await shot('b2-02b-s04-allegation');
    await click(card.getByRole('button', { name: '이 문안 저장' }));
  }
  await ask('징계의결요구를 어떻게 진행할까요?');
  await next('의결요구·통지');
  await page.getByText('예외 사유로 넘어갈 수 없습니다').waitFor();
  await shot('b2-03-s04-blocked');
  await click(page.getByRole('button', { name: '보완하러 가기' }).last());
  await click(form().getByRole('radio', { name: '의결요구 절차로 진행' }));
  await click(form().getByRole('button', { name: '현재 혐의사실 확정 (v1)' }));
  await page.getByText('이 단계의 확인 사항을 정리했어요').waitFor();
  await docsTab();
  await click(page.locator('aside .dc', { hasText: /D09\s/ }).getByRole('button', { name: '초안 만들기' }));
  await shot('b2-04-s04-ready');
  await next('의결요구·통지');
  await ask('의결요구일과 위원회 개최 예정 일시·장소를 알려주세요.');
  await shot('b2-05-s05');

  // 지난 단계 정정 → 재검토 표시
  await click(page.getByRole('button', { name: /사건 등록/ }));
  await click(page.locator('[data-guide="s01_subject"]').getByRole('button', { name: '수정' }));
  await form().getByLabel('소속').fill('제7보병대대');
  await click(form().getByRole('button', { name: '사건정보를 저장할게요' }));
  await page.getByText('이 단계를 진행한 뒤 관련 정보가 바뀌었습니다').waitFor();
  await shot('b2-06-review');

  // 두 번째 사건: 불요구 → 종결(보관) → 재개
  await click(page.getByRole('button', { name: '새 사건 시작' }).first());
  await say('일병 박가상입니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  for (const label of ['조사할 사실 정리', '조사와 자료 수집', '조사결과보고·의결요구 검토']) await next(label);
  await click(form().getByRole('radio', { name: '변경 없음' }));
  await form().getByLabel('조사 의견').fill('가상 의견');
  await click(form().getByRole('button', { name: '저장' }));
  await click(form().getByRole('button', { name: '건너뛰기' }));
  await click(form().getByRole('radio', { name: '징계의결 불필요 검토' }));
  await form().getByLabel('의결불요구 사유').fill('가상 사유: 사용자가 확인한 사정을 적습니다.');
  await click(form().locator('.f', { has: page.getByLabel('의결불요구 사유') }).getByRole('button', { name: '저장' }));
  await docsTab();
  await click(page.locator('aside .dc', { hasText: /D09\s/ }).getByRole('button', { name: '초안 만들기' }));
  await click(page.locator('[data-guide="s04_decision"]').getByRole('button', { name: '수정' }));
  await click(form().getByRole('button', { name: '종결(보관)' }));
  await page.getByText('종결(보관)된 사건입니다').first().waitFor();
  await shot('b2-07-closed');
  await click(page.getByRole('button', { name: '재개' }));
  await page.getByText('종결(보관)된 사건입니다').first().waitFor({ state: 'detached' });
} catch (e) { await shot('b2-FAIL'); console.log('[b2] step failed:', String(e).split('\n')[0]); errors.push('step'); }
console.log('[b2] errors', errors);
await browser.close();
if (errors.length) process.exit(1);
