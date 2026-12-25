// 1~4단계 대화 화면 흐름 시험(계획 3 Task 5). 개발 서버(DA_USE_MOCK=1, 새 데이터 폴더)에서 실행한다.
// 사용: node tests/e2e/walkthrough.mjs <출력 폴더>
// 대본 3차안(docs/superpowers/specs/2026-11-30-대화대본-1-4단계-design.md)의 가상 사건을 화면에서 진행한다:
// 최초 설정(작성자 정보) → 1~4단계 대화 → 되돌리기·되돌리기 거절 → 버전 충돌 뒤 다시 보내기 → 작성자 고치기.
import { createRequire } from 'node:module';
import fs from 'node:fs';
const { chromium } = createRequire(import.meta.url)('playwright');

const out = process.argv[2] || '.';
fs.mkdirSync(out, { recursive: true });
const BASE = process.env.BASE || 'http://127.0.0.1:5173/';
const PW = '가상 시험용 공용 비밀번호 2026';
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 760 }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
// 서버가 의도적으로 돌려준 409(되돌리기 거절·버전 충돌)는 브라우저 콘솔 오류로 남지 않지만, 혹시 남으면 아래에서 따로 거른다.
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
let inflight = 0; let last = Date.now();
page.on('request', (r) => { if (r.url().includes('__bridge')) { inflight++; last = Date.now(); } });
const fin = (r) => { if (r.url().includes('__bridge')) { inflight--; last = Date.now(); } };
page.on('requestfinished', fin); page.on('requestfailed', fin);
const settle = async () => { await page.waitForTimeout(50); while (inflight > 0 || Date.now() - last < 300) await page.waitForTimeout(50); };
const shot = async (n) => { await settle(); await page.screenshot({ path: `${out}/${n}.png` }); };
const input = () => page.getByLabel('답변 입력');
// 보낸 뒤 답이 와도 입력창에 그대로 머물러야 한다(2026-12-02 사용자 의견: 답할 때마다 입력창을 다시 눌러야 했음).
const say = async (t) => {
  await input().fill(t); await input().press('Enter'); await settle();
  const focused = await page.evaluate(() => document.activeElement?.id);
  if (focused !== 'dialogue-input') throw new Error(`보낸 뒤 입력창 포커스 잃음: ${focused || "(없음)"}`);
};
const slot = async () => (await page.locator('[data-slot]').last().getAttribute('data-slot'));
const expectSlot = async (s, why) => { const now = await slot(); if (now !== s) throw new Error(`${why}: 질문 ${now} (기대 ${s})`); };
const panel = () => page.locator('aside');
const api = (op, payload) => page.evaluate(async ([op, payload]) => {
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  const j = await r.json();
  if (j.status >= 300) throw new Error(op + ' ' + JSON.stringify(j.body));
  return j.body.data;
}, [op, payload]);
const caseId = () => /cases\/([^/?#]+)/.exec(page.url())[1];
async function nextStep(n) {
  await page.getByRole('button', { name: '다음 단계로' }).last().click();
  await settle();
  const dlg = page.getByLabel('넘어가는 사유 메모 (선택, 최대 2,000자)');
  if (await dlg.count()) { await dlg.fill('대본 시험(가상)'); await page.getByRole('button', { name: '확인할 항목을 남기고 다음 단계로' }).click(); await settle(); }
  await page.waitForURL(new RegExp(`/steps/${n}$`));
  await settle();
}

try {
  // ---- 최초 설정: 작성자 정보(대본 §1.1) ----
  await page.goto(BASE);
  // 첫 화면 환영 인사(2026-12-05): 인사하는 그림을 눌러야 최초 설정으로 간다
  await page.getByRole('button', { name: '인사를 받고 최초 설정 시작하기' }).waitFor({ timeout: 60000 });
  await shot('00-welcome');
  await page.getByRole('button', { name: '인사를 받고 최초 설정 시작하기' }).click();
  await page.getByRole('heading', { name: '공용 비밀번호와 본인 확인 질문' }).waitFor({ timeout: 60000 });
  // 화면 글꼴(강한육군체)이 실제로 불러와졌는지: 글꼴 검사기(OTS)가 거부하면 대체 글꼴로 조용히 바뀐다(2026-12-01 발견)
  const fontsOk = await page.evaluate(async () => { await document.fonts.ready; return [...document.fonts].filter((f) => f.family.replace(/"/g, '') === 'ROKA').map((f) => f.status); });
  if (!fontsOk.length || fontsOk.some((x) => x !== 'loaded')) throw new Error('화면 글꼴(ROKA)을 불러오지 못함: ' + JSON.stringify(fontsOk));
  await page.getByLabel('공용 비밀번호', { exact: true }).fill(PW);
  await page.getByLabel('비밀번호 확인').fill(PW);
  // 본인 확인 질문 3개(기본 질문 그대로)와 답(가상) — 복구키는 만들지 않는다
  for (const [i, a] of ['가상 제1대대', '가상동', '가상선생'].entries()) await page.getByLabel(`답 ${i + 1}`, { exact: true }).fill(a);
  // 답 칸은 보이는 글 칸이어야 한다(비밀번호 칸이면 한글 입력기가 꺼져 영어로만 적힘, 2026-12-14 사용자 지적)
  for (const i of [1, 2, 3]) {
    const f = page.getByLabel(`답 ${i}`, { exact: true });
    if ((await f.getAttribute('type')) !== 'text' || (await f.getAttribute('lang')) !== 'ko') throw new Error(`답 ${i} 칸이 보이는 한글 글 칸이 아님`);
  }
  await shot('00-setup-questions');
  await page.getByRole('button', { name: '다음: 부대 기본정보' }).click();
  for (const [k, v] of [['writer.unit', '제3보병대대 1중대'], ['writer.position', '행정보급관'], ['writer.rank', '상사'], ['writer.name', '홍가상']]) {
    await page.locator(`#pf-${k.replace('.', '\\.')}`).fill(v);
  }
  await shot('01-setup-people');
  await page.getByRole('button', { name: '다음: 환경 확인' }).click();
  await page.getByRole('button', { name: '다음', exact: true }).click();
  await page.getByRole('button', { name: '시작 안내로 이동' }).click();
  // AI 사용 안내(2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-1-a): 처음 한 번 보이고, 확인해야 시작한다
  const aiNotice = page.getByRole('dialog', { name: '이 프로그램은 AI를 사용해요' });
  await aiNotice.waitFor({ timeout: 15000 });
  if (!(await aiNotice.innerText()).includes('AI는 실수할 수 있어요')) throw new Error('AI 사용 안내에 오류 가능성 문구가 없음');
  await shot('01b-ai-notice');
  await aiNotice.getByRole('button', { name: '확인했어요, 시작할게요' }).click();
  await aiNotice.waitFor({ state: 'detached', timeout: 15000 });
  await page.getByRole('main').getByRole('button', { name: '새 사건 시작' }).click();
  await input().waitFor();
  await settle();

  // 가운데 챗봇 창만 나눔스퀘어 라운드, 그 밖은 강한육군체(2026-12-12 사용자 지정): 글꼴을 실제로 불러왔고 창마다 맞게 쓰이는지
  const chatFont = await page.evaluate(async () => {
    await document.fonts.ready;
    const fam = (sel) => getComputedStyle(document.querySelector(sel)).fontFamily.split(',')[0].replace(/"/g, '').trim();
    const ok = await document.fonts.load('15px "NanumSquareRound"', '가');
    return { chat: fam('section.ch'), input: fam('#dialogue-input'), body: fam('body'), loaded: ok.length > 0 };
  });
  if (chatFont.chat !== 'NanumSquareRound' || chatFont.input !== 'NanumSquareRound' || chatFont.body !== 'ROKA' || !chatFont.loaded) {
    throw new Error('챗봇 창 글꼴이 맞지 않음: ' + JSON.stringify(chatFont));
  }

  // 우측 할 일·근거 탭 내용은 IBM Plex Sans KR, 문서 초안 탭은 그대로(2026-12-12 사용자 지정)
  const panelFont = await page.evaluate(async () => {
    const fam = () => getComputedStyle(document.querySelector('aside.rp .scroll')).fontFamily.split(',')[0].replace(/"/g, '').trim();
    const tabs = [...document.querySelectorAll('.rp-tabs .tab.rt')];
    const out = {};
    for (const [k, i] of [['docs', 0], ['check', 1], ['src', 2]]) { tabs[i].click(); await new Promise((r) => setTimeout(r, 300)); out[k] = fam(); }
    tabs[0].click();
    out.loaded = (await document.fonts.load('14px "IBM Plex Sans KR"', '가')).length > 0;
    return out;
  });
  if (panelFont.check !== 'IBM Plex Sans KR' || panelFont.src !== 'IBM Plex Sans KR' || panelFont.docs === 'IBM Plex Sans KR' || !panelFont.loaded) {
    throw new Error('우측 패널 글꼴이 맞지 않음: ' + JSON.stringify(panelFont));
  }

  // ---- 1단계 ----
  if (await page.getByLabel('이 단계에서 할 일').count() !== 1) throw new Error('시작 안내가 1개가 아님');
  if (!(await input().getAttribute('placeholder')).includes('예:')) throw new Error('입력창 예시 없음');
  await shot('02-step1-start');
  // 빠르게 Enter 두 번 → 사용자 말풍선은 1개(Review Focus 1)
  await input().fill('이름은 김가상이에요');
  await input().press('Enter'); await input().press('Enter');
  await settle();
  if (await page.locator('.user-row', { hasText: '이름은 김가상이에요' }).count() !== 1) throw new Error('중복 전송');
  await say('계급은 상병이에요');
  await say('소속은 제3보병대대 1중대예요');
  await expectSlot('position', '대상자 뒤');
  await say('운전병이에요');
  await say('나중에 알려 드릴게요.');
  await say('네, 같아요.');
  // 근거 질의응답(계획 5, 원문 강조형): 근거 원문이 보이고 AI가 고른 문장이 원문 그대로 강조된다. 질문 흐름은 그대로.
  await say('출석통지서는 언제까지 보내야 하나요?');
  await page.locator('[data-source="DEC_MDD:제9조"]').first().waitFor();
  await page.locator('mark[data-picked]').first().waitFor({ timeout: 20000 });
  if (process.env.EXPECT_EXPLAIN === '1') {  // 개발 서버를 DA_MOCK_EXPLAIN=1로 띄운 경우: AI 설명 상자와 '원문 확인 필요' 표시
    const ex = page.locator('.ai-explain').first();
    await ex.waitFor({ timeout: 20000 });
    if (!(await ex.innerText()).includes('원문 확인 필요')) throw new Error('AI 설명에 원문 확인 필요 표시 없음');
  }
  await expectSlot('acts', '질문 뒤 흐름 유지');
  await shot('02b-cited-answer');
  // 정리 보기: 사건 기록으로 정리표
  await say('지금까지 정리된 내용 보여줘');
  if (!(await page.locator('.check-box', { hasText: '대상자' }).last().innerText()).includes('김가상')) throw new Error('정리표에 대상자 없음');
  await shot('02c-facts');
  await expectSlot('acts', '행위 질문');
  await say('후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.');
  await expectSlot('specific', '구체화');
  await shot('03-concrete');
  await say('“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.');
  await say('후임 일병이요. 피해자 A로 할게요.');
  await say('11월 3일 저녁 9시 반쯤이요.');
  if (!(await page.locator('[data-slot]').last().innerText()).includes('몇 년도')) throw new Error('연도를 묻지 않음');
  await say('2026년이요.');
  await expectSlot('location', '장소');
  await say('2생활관이요.');
  // 되돌리기: 방금 반영한 장소를 되돌리면 같은 질문을 다시 묻는다
  await page.getByRole('button', { name: '되돌리기' }).last().click();
  await settle();
  await expectSlot('location', '되돌리기 뒤 다시 묻기');
  await shot('04-undo');
  await say('2생활관이요.');
  // 되돌리기 거절: 행위를 만든 답은 뒤에 사실이 더 쌓여 되돌릴 수 없다(Review Focus 4)
  await page.locator('.user-row', { hasText: '후임한테 폭언을 했고' }).locator('xpath=following-sibling::*[1]').getByRole('button', { name: '되돌리기' }).click();
  await settle();
  await page.getByText('더 기록되어 되돌릴 수 없어요').first().waitFor();
  // 버전 충돌: 다른 곳에서 사건이 바뀐 뒤 보내면 문장이 남고 다시 보내기로 반영(Review Focus 2)
  const cur = await api('cases.get', { params: { caseId: caseId() } });
  await api('cases.patchFacts', { params: { caseId: caseId() }, body: { expected_revision: cur.revision, changes: [{ path: '/subject/service_number', value: null, knowledge_state: 'unknown' }] }, idempotencyKey: crypto.randomUUID() });
  await input().fill('점호 준비가 늦었다는 이유로요. 그날 한 번이었어요.');
  await input().press('Enter');
  await settle();
  const retry = page.getByRole('button', { name: '다시 보내기' });
  if (await retry.count()) {
    if ((await input().inputValue()) !== '점호 준비가 늦었다는 이유로요. 그날 한 번이었어요.') throw new Error('충돌 뒤 문장이 사라짐');
    await shot('05-conflict');
    await retry.click(); await settle();
  }
  await expectSlot('specific', '두 번째 일');
  await say('2026년 11월 20일 새벽 2시에 위병소 근무 중에 허락 없이 PX 앞 자판기에 갔다가 2시 30분쯤 돌아왔어요.');
  await expectSlot('more_acts', '더 반영할 사항');  // 2026-12-14 사용자 요청: 징계번호 전에 혐의사실에 더 반영할 일이 있는지 묻는다
  await say('없어요.');
  await expectSlot('number', '징계번호');  // 2026-12-05: 징계번호(아직 없음 가능)
  await say('아직 없어요.');
  await expectSlot('notice', '통보');
  await say('없어요.');
  await page.getByText('1단계 정리가 끝났어요.').waitFor();
  if (!(await panel().innerText()).includes('징계혐의자는 2026. 11. 3. 21:30경')) throw new Error('붙임 초안에 혐의사실 문장 없음');
  await page.getByRole('tab', { name: '할 일' }).click(); await settle();
  await shot('06-step1-done-todo');
  await page.getByRole('tab', { name: '문서 초안' }).click();

  // ---- 2단계 ----
  await nextStep(2);
  // 2026-12-05: 의무 조항 → 징계건명 순(조사할 점·목격자·징계부가금은 묻지 않음)
  await expectSlot('duty', '의무 조항');
  await say('첫 번째는 ‘군인의 지위 및 복무에 관한 기본법 제26조에 따르면 군인은 사적 제재를 하여서는 아니 된다.’, 두 번째는 ‘같은 법 제25조, 제29조에 따르면 군인은 허가 없이 근무지를 이탈하여서는 아니 된다.’로 해 주세요.');
  await expectSlot('charge', '징계건명');
  await shot('07-step2-charge');
  await say('첫 번째는 ①번, 두 번째도 ①번이요.');
  await page.getByText('2단계 정리가 끝났어요.').waitFor();

  // ---- 3단계 ----
  await nextStep(3);
  await say('진술은 하겠대요. 일정 안내랑 결과 통보 다 원한대요.');
  await expectSlot('victim_request', '개최일시 안내 신청');  // 훈령 제27조①(2026-12-05)
  await say('2026년 12월 4일에 서면으로 신청했어요.');
  // 정상 참작 사유는 묻지 않는다(2026-12-02: 조사결과 보고의 정상자료는 '상벌발췌확인서' 고정)
  await say('위병소 근무일지, 피해자·목격자 진술서 3부요.');
  await page.getByText('3단계 정리가 끝났어요.').waitFor();

  // ---- 4단계 ----
  await nextStep(4);
  await say('첫 번째 일이 한 번이 아니라 11월 3일, 7일, 10일 세 번이었고 말은 비슷했대요.');
  await say('둘 다 저녁 9시쯤이요.');
  await expectSlot('decision', '건의');
  if (!(await page.locator('[data-slot]').last().innerText()).includes('징계의결불요구(서면경고)')) throw new Error('건의 세 가지를 안내하지 않음');
  await say('징계의결요구로 건의할게요.');
  await say('해당하는 거 없어요. 형사처벌이나 변상도 없어요.');
  await say('없어요.');
  await say('네, 확정해 주세요.');
  await page.getByText('4단계 정리가 끝났어요.').waitFor();
  // 확인서(별지 제2호): 최초 설정의 작성자 → 초안에서 고치기
  await page.getByRole('tab', { name: '확인서', exact: true }).click(); await settle();
  if (!(await panel().innerText()).includes('홍가상')) throw new Error('확인서에 작성자 없음');
  await shot('08-d35-writer');
  await page.getByRole('button', { name: '작성자 고치기' }).click();
  await page.getByLabel('성명').last().fill('홍가람');
  await page.getByRole('button', { name: '이 사건에 반영' }).click(); await settle();
  await page.getByRole('button', { name: '이 사건만' }).click(); await settle();
  if (!(await panel().innerText()).includes('홍가람')) throw new Error('고친 작성자가 초안에 없음');
  await shot('09-d35-writer-fixed');

  const real = errors.filter((e) => !/409|Conflict/.test(e));
  if (real.length) throw new Error('화면 오류: ' + real.join(' | '));
  console.log('OK walkthrough');
} catch (e) {
  await page.screenshot({ path: `${out}/zz-fail.png` }).catch(() => {});
  console.error('FAIL', e.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
