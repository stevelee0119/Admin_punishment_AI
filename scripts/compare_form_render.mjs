// 서식 직접 그리기 비교: 공식 PDF(법령정보센터 수집본) 1쪽과 앱이 그린 같은 서식을 좌우로 붙인 PNG를 만든다(가상 사건, 거의 빈 서식).
// 사용: (DA_USE_MOCK=1 개발 서버 실행, walkthrough 이후) node scripts/compare_form_render.mjs <출력 폴더>
// 필요: pdftoppm, ImageMagick convert. Linux 글꼴로 그린 결과이므로 Windows·한글 글꼴 비교는 별도(미실시)로 기록한다.
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = path.resolve(process.argv[2] || '.');
fs.mkdirSync(out, { recursive: true });
const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const FORMS = path.join(ROOT, 'packages/content/raw/forms/ADM_3084');
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1960, height: 2600 }, deviceScaleFactor: 1 });
const api = (op, payload = {}) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  const j = await r.json();
  if (j.status >= 300) throw new Error(op + ' ' + JSON.stringify(j.body));
  return j.body.data;
}, [op, payload]);
const key = () => crypto.randomUUID();

async function newCase(changes, steps) {
  const c = await api('cases.create', { body: {}, idempotencyKey: key() });
  const get = () => api('cases.get', { params: { caseId: c.id } });
  const act = (await api('entities.add', { params: { caseId: c.id }, body: { kind: 'act', expected_revision: (await get()).revision }, idempotencyKey: key() })).entity_id;
  const base = [{ path: '/subject/name', value: '김가상' }, { path: '/subject/rank', value: '상병' }, { path: '/subject/unit', value: '가상 제1중대' },
    { path: `/acts/${act}/content`, value: '가상 행위' }, { path: `/acts/${act}/date_mode`, value: 'exact' }, { path: `/acts/${act}/date_exact`, value: '2026-11-20' }];
  await api('cases.patchFacts', { params: { caseId: c.id }, body: { expected_revision: (await get()).revision, changes: [...base, ...changes] }, idempotencyKey: key() });
  for (let i = 1; i < steps; i++) {
    const cur = await get();
    const ev = await api('cases.evaluate', { params: { caseId: c.id }, body: { purpose: 'transition' } });
    const body = { target_step: cur.current_step + 1, expected_revision: cur.revision, evaluation_id: ev.evaluation_id };
    if (ev.blockers.length) body.exception = { result_ids: ev.blockers, reason: '비교 준비(가상)' };
    await api('cases.transition', { params: { caseId: c.id }, body, idempotencyKey: key() });
  }
  return c.id;
}

await page.goto(BASE);
await page.waitForTimeout(800);
if (await page.getByRole('heading', { name: '잠금 해제' }).isVisible().catch(() => false)) {
  await page.getByLabel('비밀번호').fill(PW);
  await page.getByRole('button', { name: '잠금 해제' }).click();
  await page.waitForTimeout(800);
}
const stop = await newCase([{ path: '/case/notice_kind', value: '수사기관' }, { path: '/case/proceed_decision', value: 'not_proceed' }], 1);
const req = await newCase([{ path: '/case/referral_decision', value: 'request' }], 4);
const warn = await newCase([{ path: '/case/referral_decision', value: 'not_required' }, { path: '/case/not_required_reason', value: '가상 사유' },
  { path: '/case/warning_planned', value: 'yes' }], 4);
const jobs = [
  [stop, 1, '징계등 절차 진행 중지 통보서', '별지5의2'], [stop, 1, '징계절차 중지결정서', '별지5'],
  [req, 4, '징계혐의 사실조사결과 보고', '별지1'], [req, 4, '확인서', '별지2'], [warn, 4, '경고장', '별지4'],
];
const results = [];
for (const [id, step, tab, form] of jobs) {
  await page.goto(`${BASE}#/cases/${id}/steps/${step}`);
  await page.getByTestId('hwpx-page').first().waitFor({ timeout: 20000 });
  const t = page.getByRole('tab', { name: tab, exact: true });
  if (await t.count()) await t.click();
  await page.waitForTimeout(900);
  const el = page.getByTestId('hwpx-page').first();
  await el.evaluate((n) => { n.style.zoom = '1'; });
  await page.waitForTimeout(300);
  const mine = path.join(out, `${form}-app.png`);
  await el.screenshot({ path: mine });
  const ref = path.join(out, `${form}-pdf`);
  execFileSync('pdftoppm', ['-r', '96', '-f', '1', '-l', '1', '-png', '-singlefile', path.join(FORMS, `${form}.pdf`), ref]);
  const pair = path.join(out, `${form}-비교.png`);
  execFileSync('convert', [`${ref}.png`, '-resize', '794x', mine, '-resize', '794x', '+append', pair]);
  results.push(pair);
}
console.log('[compare] 만든 파일:', results.map((p) => path.basename(p)).join(', '));
await browser.close();
