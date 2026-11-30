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
  if (await page.getByRole('heading', { name: '잠금 해제' }).isVisible().catch(() => false)) {
    await page.getByLabel('비밀번호').fill(PW);
    await click(page.getByRole('button', { name: '잠금 해제' }));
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

  // ---- S05 ① 채팅으로 답 → 확인 카드 → 반영 → 장소는 입력 카드 ----
  await ask('의결요구일과 위원회 개최 예정 일시·장소를 알려주세요.');
  await say('2026년 12월 1일에 요구했고 2026년 12월 10일 오후 2시에 열립니다.');
  await page.getByText('입력하신 문장에서 읽은 값이 맞나요?').last().waitFor();
  await shot('c-01-s05-candidate');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await form().getByLabel('개최 장소').fill('제9보병대대 본부 회의실');
  await form().getByLabel('찾아오는 방법').fill('본부 건물 2층, 위병소에서 안내');
  await form().getByLabel('관할 징계위원회').fill('제9보병대대 징계위원회');
  await form().getByLabel('징계권자(직위)').fill('제9보병대대장');
  await save();
  // ② 부가금 ③ 교부 ④ 특별한 사정(건너뛰기) ⑤ 투표용지
  await ask('징계부가금 부과 대상인지 확인했나요?');
  await click(radio('징계부가금 부과 대상 여부', '해당 없음')); await save();
  await ask('고지서와 출석통지서를 교부했나요? 실제 받은 일시를 알려주세요.');
  await click(radio('고지서 교부 상태', '교부함'));
  await form().getByLabel('고지서 실제 받은 일시').fill('2026-12-03T10:00');
  await click(radio('출석통지서 교부 상태', '교부함'));
  await form().getByLabel('출석통지서 실제 받은 일시').fill('2026-12-03T10:00');
  await save();
  await ask('통지 기간에 문제가 있거나 특별한 사정이 있나요?');
  await click(form().getByRole('button', { name: '건너뛰기' }));
  await ask('투표용지를 준비할까요? 위원 수와 여분을 알려주세요.');
  await form().getByLabel('투표용지 위원 수').fill('3');
  await form().getByLabel('투표용지 여분').fill('1');
  await save();
  await page.getByText('이 단계의 확인 사항을 정리했어요').last().waitFor();
  await click(page.getByRole('tab', { name: '문서 초안' }));
  await click(page.locator('aside .dc', { hasText: 'D12' }).getByRole('button', { name: '초안 만들기' }));
  await click(page.locator('aside .dc', { hasText: 'D15' }).getByRole('button', { name: '초안 만들기' }));
  await shot('c-02-s05');
  // 중지·재개(우측 근거·안내 › 사건 상태)
  await click(page.getByRole('tab', { name: '근거·안내' }));
  await click(page.getByRole('button', { name: '절차 중지' }));
  await page.getByLabel('사유').last().fill('수사 개시 통보(가상)');
  await page.getByLabel('관련 일자').last().fill('2026-12-04');
  await click(page.getByRole('button', { name: '절차 중지 기록' }));
  await page.getByText('정보 입력과 문서 초안은 계속 할 수 있어요').waitFor();
  await shot('c-03-suspended');
  await click(page.locator('.banner').getByRole('button', { name: '재개' }));
  await page.locator('.banner').getByLabel('사유').fill('수사 종료 통보(가상)');
  await page.locator('.banner').getByLabel('관련 일자').fill('2026-12-06');
  await click(page.getByRole('button', { name: '재개 기록' }));
  await page.getByText('정보 입력과 문서 초안은 계속 할 수 있어요').waitFor({ state: 'detached' });
  await next('위원회 심의');

  // ---- S06 ----
  await ask('위원 구성과 출석 여부를 입력해 주세요.');
  const members = [['위원장', '장교'], ['위원', '부사관'], ['위원', '장교']];
  for (let i = 0; i < members.length; i++) {
    await click(form().getByRole('button', { name: '위원 추가' }));
    const row = form().locator('tbody tr').nth(i);
    await row.getByLabel('역할').selectOption(members[i][0]);
    await row.getByLabel('신분').selectOption(members[i][1]);
    await row.getByLabel('출석').selectOption('출석');
    await row.getByLabel('제척·기피·회피').selectOption('해당 없음');
    await click(row.getByRole('button', { name: '저장' }));
  }
  await click(form().getByRole('button', { name: '모두 입력했어요' }));
  await ask('심의 기록을 알려주세요.');
  await form().getByLabel('실제 개최 일시').fill('2026-12-10T14:00');
  await form().getByLabel('당사자 및 본인 참여여부').fill('심의대상자 출석, 진술함');
  await form().getByLabel('심의대상사실 인정여부').fill('사실을 인정함');
  await save();
  await ask('주요 문답·최후 진술·위원회 논의를 적어 둘까요?');
  await click(form().getByRole('button', { name: '건너뛰기' }));
  await ask('표결 결과를 입력해 주세요.');
  for (const [d, p, n] of [['군기교육', '10일', '2'], ['근신', '7일', '1']]) {
    await click(form().getByRole('button', { name: '의견 추가' }));
    const row = form().locator('tbody tr').last();
    await row.getByLabel('처분 종류').selectOption(d);
    await row.getByLabel('기간(예: 10일)').fill(p);
    await row.getByLabel('표 수').fill(n);
    await click(row.getByRole('button', { name: '저장' }));
  }
  await click(form().getByRole('button', { name: '집계해 보기' }));
  await form().getByText('집계 결과:').waitFor();
  await shot('c-04-s06-vote');
  await click(form().getByRole('button', { name: '이 결과를 의결서 초안에 반영' }));
  await page.getByText('의결 결과: 군기교육 10일').first().waitFor();
  await click(page.getByRole('tab', { name: '문서 초안' }));
  await click(page.locator('aside .dc', { hasText: 'D17' }).getByRole('button', { name: '초안 만들기' }));
  await next('징계권자 조치');

  // ---- S07 ----
  await ask('적법성심사 대상인가요?');
  await click(radio('적법성심사 적용', '적용 안 됨')); await save();
  await ask('징계권자가 정한 최종 조치를 알려주세요.');
  await say('군기교육 10일로 정했습니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await page.locator('[data-guide="s07_final"][data-status="done"]').waitFor({ timeout: 5000 }).catch(async () => {
    await form().getByLabel('최종 조치 기간').fill('10일'); await save();
  });
  await ask('강등 등 승인이 필요한 처분인가요?');
  await click(radio('승인 필요 여부', '필요 없음')); await save();
  await shot('c-05-s07');
  await next('처분서 교부');

  // ---- S08 ----
  await ask('처분서를 교부했나요?');
  await say('2026년 12월 20일 처분했고 2026년 12월 21일 9시 30분에 교부했습니다.');
  await click(page.getByRole('button', { name: '선택한 값 반영' }).last());
  await page.locator('[data-guide="s08_delivery"][data-status="done"]').waitFor();
  await click(page.getByRole('tab', { name: '문서 초안' }));
  for (const t of ['D21', 'D22', 'D23']) await click(page.locator('aside .dc', { hasText: new RegExp(t + '\\s') }).getByRole('button', { name: '초안 만들기' }));
  await shot('c-06-s08');
  await next('집행 안내');

  // ---- S09 ----
  await ask('인사명령 요청 자료의 수신처를 확인해 주세요.');
  await form().getByLabel('인사명령 통보 수신처').fill('가상 상급부대 인사과');
  await save();
  await ask('군기교육 입소 의뢰 공문에 넣을 예정 일정과 수신처를 알려주세요.');
  await form().getByLabel('입소 의뢰 수신처').fill('가상 군기교육대');
  await form().getByLabel('군기교육 입소 예정일(공문용)').fill('2027-01-05');
  await save();
  await click(page.getByRole('tab', { name: '문서 초안' }));
  await click(page.locator('aside .dc', { hasText: 'D27' }).getByRole('button', { name: '초안 만들기' }));
  await next('결과 정리');

  // ---- S10 ----
  await ask('결과보고에 넣을 요약과 남은 절차를 정리해 주세요.');
  await form().getByLabel('결과 요약').fill('군기교육 10일 처분, 처분서 교부 완료(가상).');
  await form().getByLabel('남은 절차').fill('항고 기간 경과 확인 필요');
  await save();
  await click(page.getByRole('tab', { name: '문서 초안' }));
  await click(page.locator('aside .dc', { hasText: 'D28' }).getByRole('button', { name: '초안 만들기' }));
  await shot('c-07-s10');
  await click(page.getByRole('button', { name: '종결(보관)' }).last());
  await page.getByText('종결(보관)된 사건입니다').first().waitFor();
  await shot('c-08-closed');

  // ---- 설정: PC 점검·백업·삭제 화면 ----
  await page.goto(`${BASE}#/settings`);
  await settle();
  await click(page.getByRole('button', { name: 'AI·PC 사양' }));
  await page.getByText('이 PC 점검 · 최소/권장 사양').waitFor();
  await shot('c-09-settings-pc');
  await click(page.getByRole('button', { name: '자료·백업' }));
  await page.getByLabel('삭제할 사건').selectOption({ index: 1 });
  await click(page.getByRole('button', { name: '삭제 범위 확인' }));
  await page.getByText('확인 문구').first().waitFor();
  await shot('c-10-settings-delete');
} catch (e) { await shot('c-FAIL'); console.log('[later] step failed:', String(e).split('\n')[0]); errors.push('step'); }
console.log('[later] errors', errors);
await browser.close();
if (errors.length) process.exit(1);
