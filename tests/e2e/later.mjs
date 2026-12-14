// 5~10단계 화면 흐름 시험. 1~4단계는 bridge API로 준비하고(walkthrough·b2에서 화면 시험), 5~10단계를 챗봇 질문 순서대로 진행한다.
// 사용: node tests/e2e/later.mjs <출력 폴더>  (DA_USE_MOCK=1 개발 서버, 잠금 해제 가능한 상태)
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
const fail = (m) => { errors.push(m); console.log('[later] FAIL', m); };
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
const ask = async (text) => { await page.getByText(text).first().waitFor(); await settle(); await openCard(); };
const radio = (group, name) => form().getByRole('radiogroup', { name: group }).getByRole('radio', { name });
const save = () => click(form().getByRole('button', { name: '저장', exact: true }).last());

// bridge 직접 호출(시험 준비용)
const api = (op, payload = {}) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  const j = await r.json();
  if (j.status >= 300) throw new Error(op + ' ' + JSON.stringify(j.body));
  return j.body.data;
}, [op, payload]);
const key = () => crypto.randomUUID();

try {
  await page.goto(BASE);
  await settle();
  const hello = page.getByRole('button', { name: /^인사를 받고/ });  // 첫 화면 환영 인사(잠겨 있을 때만)
  if (await hello.isVisible().catch(() => false)) { await hello.click(); await page.waitForTimeout(500); }
  if (await page.getByRole('heading', { name: '로그인' }).isVisible().catch(() => false)) {
    await page.getByLabel('비밀번호').fill(PW);
    await click(page.getByRole('button', { name: '로그인', exact: true }));
  }
  // ---- 준비: 1~4단계 ----
  let c = await api('cases.create', { body: {}, idempotencyKey: key() });
  const id = c.id;
  const get = () => api('cases.get', { params: { caseId: id } });
  const add = async (kind) => (await api('entities.add', { params: { caseId: id }, body: { kind, expected_revision: (await get()).revision }, idempotencyKey: key() })).entity_id;
  const patch = async (changes) => api('cases.patchFacts', { params: { caseId: id }, body: { expected_revision: (await get()).revision, changes }, idempotencyKey: key() });
  const act = await add('act');
  await patch([{ path: '/subject/name', value: '이가상' }, { path: '/subject/rank', value: '상병' }, { path: '/subject/unit', value: '제9보병대대' },
    { path: `/acts/${act}/title`, value: '근무지 무단 이탈' }, { path: `/acts/${act}/content`, value: '위병 근무 중 무단으로 근무지를 이탈함' },
    { path: `/acts/${act}/location`, value: '위병소' }, { path: `/acts/${act}/date_mode`, value: 'exact' }, { path: `/acts/${act}/date_exact`, value: '2026-11-02' }]);
  const v = await add('related_party');
  await patch([{ path: `/parties/${v}/relation`, value: '피해자' }, { path: `/parties/${v}/alias`, value: '피해자 A' },
    { path: `/parties/${v}/schedule_notice`, value: 'yes' }, { path: `/parties/${v}/result_notice`, value: 'yes' }, { path: `/parties/${v}/statement_intent`, value: 'no' }]);
  const advance = async (reason) => {
    const cur = await get();
    const ev = await api('cases.evaluate', { params: { caseId: id }, body: { purpose: 'transition' } });
    const body = { target_step: cur.current_step + 1, expected_revision: cur.revision, evaluation_id: ev.evaluation_id };
    if (ev.blockers.length) body.exception = { result_ids: ev.blockers, reason };
    await api('cases.transition', { params: { caseId: id }, body, idempotencyKey: key() });
  };
  for (let i = 0; i < 3; i++) await advance('화면 시험 준비(가상)');
  await patch([{ path: '/case/referral_decision', value: 'request' }]);
  await api('allegations.snapshot', { params: { caseId: id }, body: { expected_revision: (await get()).revision }, idempotencyKey: key() });
  await advance('화면 시험 준비(가상)');
  await page.goto(`${BASE}#/cases/${id}/steps/5`);
  await settle();

  // ---- 5~10단계: 대화로 진행(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md) ----
  const input = () => page.getByLabel('답변 입력');
  const talk = async (t) => { await input().fill(t); await input().press('Enter'); await settle(); };
  const panelText = async (tab) => {
    if (tab) { await page.getByRole('tab', { name: tab }).first().click(); await settle(); }
    return page.locator('aside').innerText();
  };
  const done = async (n) => { await page.getByText(`${n}단계 정리가 끝났어요.`).waitFor({ timeout: 15000 }); };
  const nextStep = async (n) => {
    await page.getByRole('button', { name: '다음 단계로' }).last().click();
    await settle();
    const dlg = page.getByLabel('넘어가는 사유 메모 (선택, 최대 2,000자)');
    if (await dlg.count()) { await dlg.fill('화면 시험(가상)'); await page.getByRole('button', { name: '확인할 항목을 남기고 다음 단계로' }).click(); await settle(); }
    await page.waitForURL(new RegExp(`/steps/${n}$`));
    await settle();
  };
  await input().waitFor();
  await page.locator('[data-slot]').first().waitFor();  // 시작 메시지(징계부가금 자동 판단 등)가 다 온 뒤에 말한다
  await settle();
  // 5단계
  for (const t of ['대대 징계위원회요, 징계권자는 대대장이에요.', '2026년 12월 1일에 요구했어요.', '2026년 12월 10일 14시, 대대 본부 회의실이요.', '없어요',  // 징계부가금은 묻지 않음(2026-12-05)
   
    '둘 다 12월 3일 10시에 직접 줬어요']) await talk(t);
  if (!(await page.locator('[data-slot]').last().innerText()).includes('몇 년도')) fail('5단계: 연도를 묻지 않음');
  await talk('2026년이요');
  await talk('2026년 12월 4일 10시에 전화로 안내했어요');  // 피해자 개최일시 안내(신청한 경우만, 2026-12-05)
  // 위원 수·제척은 5단계 '징계등 의결기록' 작성에 쓴다(2026-12-06 사용자 요청: 의결기록은 의결서보다 먼저 작성)
  if (!(await page.locator('[data-slot]').last().innerText()).includes('징계위원회 위원은 위원장을 포함해 몇 명인가요?')) fail('5단계: 위원 수 질문 없음');
  await talk('5명이에요, 1명은 불참했어요.');
  // 성별 질문은 징계건명에 성폭력·성희롱이 있을 때만(2026-12-05) — 이 사건(폭행)은 바로 제척 질문
  if ((await page.locator('[data-slot]').last().innerText()).includes('성별')) fail('5단계: 성 관련 사건이 아닌데 위원 성별을 물음');
  if (!(await page.getByText('3명 이상 7명 이하').count())) fail('5단계: 위원회 구성(제5조) 안내 없음');
  await talk('해당 없어요');
  await talk('없어요');
  await done(5);
  if (!(await panelText('출석통지서')).includes('대대 본부 회의실')) fail('5단계: 출석통지서에 장소 없음');
  if (!(await panelText('징계등 의결기록')).replace(/\s/g, '').includes('징계등의결기록')) fail('5단계: 징계등 의결기록 문서 없음');
  await shot('c-01-s05');
  // 6단계
  await nextStep(6);
  for (const t of ['2026년 12월 10일 14시에 열렸어요', '본인이 출석했고 변호인은 없었어요', '모두 인정했어요', '없어요', '근신 10일 3표, 견책 1표요']) await talk(t);
  await page.getByText('군인 징계령 제14조제3항').first().waitFor();  // 표결로 계산한 제안(확인 전에는 쓰지 않음)
  if (!(await page.locator('[data-slot]').last().innerText()).includes('근신 10일’로 의결된 것이 맞나요')) fail('6단계: 계산한 의결 결과를 확인받지 않음');
  await shot('c-02-s06-tally');
  await talk('네, 맞아요');
  await done(6);
  if (!(await panelText()).includes('근신')) fail('6단계: 의결서에 근신 없음');
  await shot('c-03-s06');
  // 7단계
  await nextStep(7);
  // 근신: 적법성심사(군기교육)·승인(강등) 질문 없이 징계권자 조치 내용·일자만(2026-12-05 사용자 지정)
  if (!(await page.locator('[data-slot]').last().innerText()).includes("'확인', '감경', '유예', '심사청구'")) fail('7단계: 조치 내용·일자 질문이 아님');
  await talk('의결대로요');
  await talk('2026년 12월 11일이요');  // 조치 일자(빠진 것만 다시 물음, 2026-12-05 사용자 지정)
  await done(7);

  // 7단계: 별지 제9호 중 의결기록 쪽만, 조치 기재 위치 음영 + 감경·유예 조문(2026-12-05)
  if (!(await panelText()).includes('징계등 의결기록')) fail('7단계: 의결기록 쪽이 보이지 않음');
  if (!(await page.locator('aside .hwpx-mark, aside .hwpx-mark-cell').count())) fail('7단계: 조치 기재 위치 음영 없음');
  if ((await panelText()).includes('감경·유예 사유(조문 원문)')) fail('7단계: 초안 아래 조문 목록이 남아 있음');
  if (await page.locator('aside').getByRole('button', { name: '파일 저장' }).count()) fail('7단계: 안내용 서식에 파일 저장 버튼이 있음');
  await shot('c-035-s07');
  // 8단계
  await nextStep(8);
  for (const t of ['2026년 12월 15일이요', '2026년 12월 15일 9시에 직접 줬어요']) await talk(t);
  if (!(await page.locator('[data-slot]').last().innerText()).includes('3단계에서 피해자 A가')) fail('8단계: 피해자 결과 통보 확인 질문 없음');
  await talk('네');
  await done(8);
  if (!(await panelText('징계처분서')).includes('근신')) fail('8단계: 처분서에 근신 없음');
  await shot('c-04-s08');
  // 9·10단계
  await nextStep(9);
  await talk('인사과로 통보해요');
  await talk('2026년 12월 16일에 발령했어요');  // 명령 발령일
  await done(9);
  await nextStep(10);
  for (const t of ['근신 10일 처분을 했고 피해자에게 결과를 통보했어요', '항고 기간이 남아 있어요']) await talk(t);
  if (!(await page.locator('[data-slot]').last().innerText()).includes('직근 상급부대 법무실')) fail('10단계: 결과보고 수신처 안내 없음');
  await talk('직근 상급부대 법무실로 보내요');
  await talk('2026년 12월 17일에 보고했어요');  // 최종 결과보고일
  await done(10);
  // 2026-12-12 사용자 결정: 종결 = 이 사건 자료 삭제. 먼저 문서 전체를 zip 하나로 내려받는다.
  await page.getByText('‘사건 종결’ 버튼으로 사건을 종결할까요?').first().waitFor();
  await click(page.getByRole('button', { name: '문서 전체 내려받기(zip)' }).first());
  await page.getByText(/문서 \d+개를 ‘.+\.zip’로 저장했어요/).waitFor({ timeout: 30000 });
  const no = ((await page.locator('main').innerText()).match(/내부번호 (\d{4}-\d{3})/) || [])[1];
  await click(page.getByRole('button', { name: '사건 종결', exact: true }));
  await page.getByRole('heading', { name: '사건을 종결할까요?' }).waitFor();
  if (!(await page.getByRole('button', { name: '종결하고 삭제' }).isDisabled())) fail('종결: 확인 표시 전에 삭제 단추가 눌림');
  await page.getByLabel('이 사건 자료가 삭제되며 되돌릴 수 없음을 확인했습니다').check();
  await click(page.getByRole('button', { name: '종결하고 삭제' }));
  await page.getByRole('heading', { name: '수고 많으셨습니다.' }).waitFor({ timeout: 15000 });
  await shot('c-05-s10-closed');
  await page.waitForURL(/#\/cases$/, { timeout: 10000 });
  await settle();
  if (!no || (await page.locator('main').innerText()).includes(no)) fail('종결한 사건이 목록에 남음: ' + no);
  // ---- 기한·확인사항: 머리 기간 아치(2026-12-05 시안 2 수정안, 네 기간 항상 표시) ----
  await page.goto(`${BASE}#/reminders`);
  await settle();
  await page.locator('.rm-arcs svg').waitFor();
  const tags = await page.locator('.rm-arcs .tag .lbl').allTextContents();
  if (tags.join('|') !== '30일 이내|3일 전 도달|3일 전 안내|최장 25일') fail('기한 아치 이름표: ' + tags.join('|'));
  await shot('c-06-reminders-arcs');
  // ---- 설정: PC 점검·백업·삭제 화면 ----
  await page.goto(`${BASE}#/settings`);
  await settle();
  await click(page.getByRole('button', { name: 'AI·PC 사양' }));
  await page.getByText('이 PC 점검 · 최소/권장 사양').waitFor();
  await shot('c-09-settings-pc');
  await click(page.getByRole('button', { name: '자료·백업' }));
  if (await page.getByText('사건 삭제').count()) fail('설정에 사건 삭제가 남음(사건 목록으로 옮김, 2026-12-14)');
  // ---- 사건 목록의 '삭제': '정말로 삭제하시겠습니까?' 확인 → 취소하면 남고, 삭제하면 목록에서 사라짐(2026-12-14 사용자 요청) ----
  await page.goto(`${BASE}#/cases`);
  await settle();
  const rowsBefore = await page.locator('table.tbl tbody tr').count();
  if (rowsBefore === 0) fail('삭제 시험에 쓸 사건이 없음');
  const delBtn = page.locator('table.tbl tbody tr').first().getByRole('button', { name: /삭제$/ });
  await click(delBtn);
  await page.getByRole('alertdialog').getByText('정말로 삭제하시겠습니까?').waitFor();
  await page.getByText(/지울 내용: 대화/).waitFor();
  await shot('c-10-cases-delete-confirm');
  await click(page.getByRole('alertdialog').getByRole('button', { name: '취소' }));
  await settle();
  if ((await page.locator('table.tbl tbody tr').count()) !== rowsBefore) fail('취소했는데 사건이 지워짐');
  await click(delBtn);
  await page.getByText(/지울 내용: 대화/).waitFor();
  await click(page.getByRole('alertdialog').getByRole('button', { name: '삭제', exact: true }));
  await page.getByRole('alertdialog').waitFor({ state: 'detached' });
  await settle();
  if ((await page.locator('table.tbl tbody tr').count()) !== rowsBefore - 1) fail('삭제했는데 목록에서 사라지지 않음');
} catch (e) { await shot('c-FAIL'); console.log('[later] step failed:', String(e).split('\n')[0]); errors.push('step'); }
console.log('[later] errors', errors);
await browser.close();
if (errors.length) process.exit(1);
