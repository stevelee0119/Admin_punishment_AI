// 서식 직접 그리기 화면 시험: 4단계 우측 '문서 초안'에 별지 제1호·제2호가 원본 배치로 그려지는지 확인한다(가상 사건).
// 사용: node tests/e2e/forms.mjs <출력 폴더>  (DA_USE_MOCK=1 개발 서버, walkthrough 이후 잠금 해제 가능한 상태)
// 사건 준비는 bridge API로 하고, 1~4단계 값 고치기는 대화 입력창으로 한다(계획 3).
import { createRequire } from 'node:module';
import fs from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1366, height: 800 }, deviceScaleFactor: 1 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
const api = (op, payload = {}) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  const j = await r.json();
  if (j.status >= 300) throw new Error(op + ' ' + JSON.stringify(j.body));
  return j.body.data;
}, [op, payload]);
const key = () => crypto.randomUUID();
// bridge로 바꾼 값은 화면이 모르므로, 창 초점 이벤트로 다시 불러오게 한다(react-query refetchOnWindowFocus).
const refocus = () => page.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('focus')); });
const fail = (m) => { errors.push(m); console.log('[forms] FAIL', m); };

try {
  await page.goto(BASE);
  await page.waitForTimeout(800);
  const hello = page.getByRole('button', { name: /^인사를 받고/ });  // 첫 화면 환영 인사(잠겨 있을 때만)
  if (await hello.isVisible().catch(() => false)) { await hello.click(); await page.waitForTimeout(500); }
  if (await page.getByRole('heading', { name: '로그인' }).isVisible().catch(() => false)) {
    await page.getByLabel('비밀번호').fill(PW);
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    await page.waitForTimeout(800);
  }
  await api('settings.patch', { body: { values: { 'writer.unit': '가상 본부', 'writer.position': '징계업무담당', 'writer.rank': '중사', 'writer.name': '이가상', 'unit.name': '가상 제1대대' } }, idempotencyKey: key() });
  const c0 = await api('cases.create', { body: {}, idempotencyKey: key() });
  const id = c0.id;
  const get = () => api('cases.get', { params: { caseId: id } });
  const add = async (kind) => (await api('entities.add', { params: { caseId: id }, body: { kind, expected_revision: (await get()).revision }, idempotencyKey: key() })).entity_id;
  const patch = async (changes) => api('cases.patchFacts', { params: { caseId: id }, body: { expected_revision: (await get()).revision, changes }, idempotencyKey: key() });
  const act = await add('act');
  const long = '징계혐의자는 가상 장소에서 가상의 행위를 하였다. '.repeat(12);
  await patch([{ path: '/subject/name', value: '김가상' }, { path: '/subject/rank', value: '상병' }, { path: '/subject/unit', value: '제3보병대대 1중대' },
    { path: '/subject/position', value: '운전병' }, { path: `/acts/${act}/title`, value: '근무지 무단 이탈' },
    { path: `/acts/${act}/content`, value: long }, { path: `/acts/${act}/date_mode`, value: 'exact' }, { path: `/acts/${act}/date_exact`, value: '2026-11-20' },
    { path: '/case/investigation_opinion', value: '가상 조사 의견' }, { path: '/case/conduct', value: '가상 평소 행실: 구두 주의 2회' }]);
  const advance = async () => {
    const cur = await get();
    const ev = await api('cases.evaluate', { params: { caseId: id }, body: { purpose: 'transition' } });
    const body = { target_step: cur.current_step + 1, expected_revision: cur.revision, evaluation_id: ev.evaluation_id };
    if (ev.blockers.length) body.exception = { result_ids: ev.blockers, reason: '화면 시험 준비(가상)' };
    await api('cases.transition', { params: { caseId: id }, body, idempotencyKey: key() });
  };
  for (let i = 0; i < 3; i++) await advance();
  await patch([{ path: '/case/referral_decision', value: 'request' }, { path: '/case/violation_types', value: [] }]);
  await page.goto(`${BASE}#/cases/${id}/steps/4`);
  const pageEl = page.getByTestId('hwpx-page').first();
  await pageEl.waitFor({ timeout: 20000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${out}/forms-01-d09.png` });

  for (const [name, n] of [['조사결과 보고', 'd09']]) {
    const box = await pageEl.boundingBox();
    const panel = await page.locator('aside.rp').boundingBox();
    if (!box || !panel || box.width > panel.width) fail(`${name}: 서식 쪽이 패널보다 넓음`);
    const tables = await pageEl.locator('table.hwpx-table').count();
    if (tables < 4) fail(`${name}: 표 ${tables}개(원본 4개 이상)`);
    const overflow = await pageEl.evaluate((el) => [...el.querySelectorAll('td')].filter((td) => td.scrollWidth > td.clientWidth + 1).length);
    if (overflow) fail(`${name}: 칸 밖으로 넘친 글자 ${overflow}칸`);
    if (!(await pageEl.innerText()).includes('김가상')) fail(`${name}: 대상자 이름이 서식에 없음`);
    if (!(await pageEl.innerText()).includes('상벌발췌확인서')) fail(`${name}: 정상자료 '상벌발췌확인서' 없음`);
  }
  // 확인서(별지 제2호): 의결요구로 정해 사용할 수 있음
  await page.getByRole('tab', { name: '확인서', exact: true }).click();
  await page.waitForTimeout(800);
  const t2 = await page.getByTestId('hwpx-page').first().innerText();
  if (!t2.includes('가상 평소 행실')) fail('확인서: 평소 행실 값 없음');
  if (!t2.includes('이가상')) fail('확인서: 작성자(최초 등록 정보) 없음');
  await page.screenshot({ path: `${out}/forms-02-d35.png` });
  // 붙임 징계혐의사실: 긴 사실도 칸 밖으로 나가지 않고 이어서 그려짐
  await page.getByRole('tab', { name: /징계혐의사실/ }).click();
  await page.waitForTimeout(800);
  const att = page.getByTestId('hwpx-page').first();
  if (!(await att.innerText()).includes('가상의 행위')) fail('붙임: 혐의사실 본문 없음');
  await page.screenshot({ path: `${out}/forms-03-d09a.png` });
  // 붙임 문서는 '공식 서식'으로 표시하지 않는다
  const attCard = await page.locator('aside .dc', { hasText: 'D09A' }).innerText();
  // 2026-12-12 사용자 요청: 문서 카드의 서식 설명 줄('필수 누락 없음 · 붙임 「…」 — … · 검토 전 원문')을 지움
  if (/공식 양식 없음|검토 전|필수 누락 없음/.test(attCard)) fail('붙임 카드에 서식 설명 줄이 남음: ' + attCard.split('\n')[1]);
  // 값을 고치면 초안이 사라졌다 다시 나타나지 않고(깜빡임 없음), 바뀐 글자 강조는 잠시 뒤 사라진다.
  // 1~4단계는 대화로 고친다(계획 3): 붙임을 보면서 '장소는 …'으로 장소를 고친다.
  await page.getByRole('tab', { name: /징계혐의사실/ }).click();
  await page.waitForTimeout(800);
  const probe = page.evaluate(() => new Promise((res) => { let gone = 0, n = 0; const t = setInterval(() => { if (!document.querySelector('[data-testid=hwpx-page]')) gone++; if (++n > 60) { clearInterval(t); res(gone); } }, 25); }));
  await page.getByLabel('답변 입력').fill('장소는 가상 행정반이에요');
  await page.getByLabel('답변 입력').press('Enter');
  if (await probe) fail('값을 고칠 때 초안이 사라짐(깜빡임)');
  // 저장 → 서식 다시 채우기까지 시간이 걸리므로 강조가 나타날 때까지 최대 3초 기다린다
  if (!(await page.locator('.hwpx-flash').first().waitFor({ timeout: 3000 }).then(() => true).catch(() => false))) fail('바뀐 글자 강조 없음');
  // 2026-12-12 사용자 요청: 강조는 반영 뒤 10초 동안 보이고 사라진다
  await page.waitForTimeout(5000);
  if (!(await page.locator('.hwpx-flash').count())) fail('강조가 10초 전에 사라짐');
  await page.waitForTimeout(6500);
  if (await page.locator('.hwpx-flash').count()) fail('강조가 사라지지 않음');
  // 1단계: 처음엔 서식이 없다가 '진행하지 않기로'를 정하면 중지 통보서가 나타나며, 패널 폭에 맞게 그려진다
  const s1 = (await api('cases.create', { body: {}, idempotencyKey: key() })).id;
  const add1 = (await api('entities.add', { params: { caseId: s1 }, body: { kind: 'act', expected_revision: (await api('cases.get', { params: { caseId: s1 } })).revision }, idempotencyKey: key() })).entity_id;
  await api('cases.patchFacts', { params: { caseId: s1 }, body: { expected_revision: (await api('cases.get', { params: { caseId: s1 } })).revision, changes: [
    { path: '/subject/name', value: '박가상' }, { path: '/subject/rank', value: '일병' }, { path: '/subject/unit', value: '가상 제2중대' },
    { path: `/acts/${add1}/content`, value: '가상 행위' }, { path: `/acts/${add1}/date_mode`, value: 'exact' }, { path: `/acts/${add1}/date_exact`, value: '2026-11-20' }] }, idempotencyKey: key() });
  await page.setViewportSize({ width: 1024, height: 800 });  // 우측 패널이 좁아지는 폭(1024~1199px)
  await page.goto(`${BASE}#/cases/${s1}/steps/1`);
  await page.getByLabel('답변 입력').waitFor();
  await page.waitForTimeout(800);
  if (await page.getByRole('tab', { name: /중지/ }).count()) fail('1단계: 진행 결정 전에 중지 서식이 보임');
  // 수사 개시 통보 + 진행하지 않기로(준비는 API로, 화면은 다시 읽기)
  await api('cases.patchFacts', { params: { caseId: s1 }, body: { expected_revision: (await api('cases.get', { params: { caseId: s1 } })).revision, changes: [
    { path: '/case/notice_kind', value: '수사기관' }, { path: '/case/proceed_decision', value: 'not_proceed' }] }, idempotencyKey: key() });
  await page.reload();
  await page.getByRole('tab', { name: /중지/ }).first().click({ timeout: 15000 });
  await page.getByTestId('hwpx-page').first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(600);
  const pb = await page.getByTestId('hwpx-page').first().boundingBox();
  const pn = await page.locator('aside.rp').boundingBox();
  if (!pb || !pn || pb.width > pn.width) fail(`1단계 서식이 패널보다 넓음(${pb?.width} > ${pn?.width})`);
} catch (e) { await page.screenshot({ path: `${out}/forms-FAIL.png` }); console.log('[forms] step failed:', String(e).split('\n')[0]); errors.push('step'); }
console.log('[forms] errors', errors);
await browser.close();
