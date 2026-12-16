/** 함께 보는 제1항(2026-12-06): 고른 항이 가리키는 제1항을 발췌 위에 따로 보인다. 강조 문장 번호(서버와 같은 규칙)는 그대로다. */
import { afterEach, beforeAll, expect, test } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { CitedAnswer } from './DialogueView';
import type { Case, Message } from '../../lib/types';

beforeAll(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; });
afterEach(() => { document.body.innerHTML = ''; });

const LEAD = '① 징계권자는 징계의 필요성이 없다고 인정될 때에는 징계위원회에 의결을 요구하지 아니할 수 있다.';
const src = (extra: object) => ({ id: 's1', doc_id: 'ADM_3084', document_name: '국방부 군인·군무원 징계업무처리 훈령', document_kind: '행정규칙', article_locator: '제21조', title: '징계의결 불요구',
  quotes: ['③ 제1항에 따라 징계의결을 요구하지 아니하는 경우 징계권자는 경고장을 수여할 수 있다. 이때 경고장의 내용은 따로 정한다.'], ...extra });
const answer = (sources: object[]) => ({ id: 'a1', type: 'answer', payload: { status: 'cited', question: '경고장만 줘도 되나요?', text: '찾은 규정이에요.', sources, highlight: 'unavailable' } }) as unknown as Message;
const hl = { id: 'h1', type: 'answer_highlight', payload: { for: 'a1', state: 'ok', picks: [{ label: '1-1' }], notice: '원문 확인 필요' } } as unknown as Message;

function render(m: Message, msgs: Message[]) {
  const host = document.createElement('div');
  document.body.appendChild(host);
  act(() => { createRoot(host).render(<QueryClientProvider client={new QueryClient()}><CitedAnswer c={{ id: 'c1' } as Case} m={m} messages={msgs} failed={false} /></QueryClientProvider>); });
  return host;
}

test('제1항을 발췌 위에 따로 보이고, 강조 번호는 발췌 문장에만 붙는다', () => {
  const m = answer([src({ lead: LEAD })]);
  const host = render(m, [m, hl]);
  const lead = host.querySelector('.quote-lead');
  expect(lead?.textContent).toContain(LEAD);
  expect(lead?.textContent).toContain('함께 보는 제1항');
  expect(lead?.querySelector('mark')).toBeNull();
  const marks = [...host.querySelectorAll('mark')].map((x) => x.getAttribute('data-picked'));
  expect(marks).toEqual(['1-1']);
  expect(host.querySelector('mark')?.textContent).toContain('제1항에 따라');
  // 제1항은 발췌(원문) 앞에 온다
  const body = host.querySelector('details')!;
  expect([...body.children].map((x) => x.className)).toEqual(['nt', 'quote quote-lead', 'quote']);
});

test('함께 볼 항이 없으면 예전 그대로다', () => {
  const m = answer([src({})]);
  const host = render(m, [m]);
  expect(host.querySelector('.quote-lead')).toBeNull();
  expect([...host.querySelector('details')!.children].map((x) => x.className)).toEqual(['nt', 'quote']);
});

test('참고자료(교재)는 이름표와 쪽 번호를 보인다(HWPX 교재의 쪽은 추정값이라 약을 붙인다)', () => {
  const guide = { id: 'g1', doc_id: 'REF_GUIDE', document_name: '가상 교재', document_kind: '참고자료', article_locator: '제2장 징계위원회 > 가. 제척과 기피', title: '',
    quotes: ['피해자와 친족 관계에 있는 위원은 그 사건의 심의에서 제척된다.'], reference: true, reference_label: '참고자료 · 가상 교재(근거 법령 아님)', page: '12', page_estimated: true };
  const m = answer([guide]);
  const host = render(m, [m]);
  const head = host.querySelector('summary')!.textContent!;
  expect(head).toContain('제척과 기피 · 약 12쪽');
  expect(head).toContain('근거 법령 아님');
  const law = answer([src({})]);
  expect(render(law, [law]).querySelector('summary')!.textContent).not.toContain('쪽');
});

test('교재만으로 만든 AI 설명은 법령이 아님을 밝히고, 섞인 답은 교재인 근거 번호를 알린다', () => {
  const guide = { id: 'g1', doc_id: 'REF_GUIDE', document_name: '가상 교재', document_kind: '참고자료', article_locator: '제2장 > 가. 제척', title: '',
    quotes: ['피해자와 친족 관계에 있는 위원은 그 사건의 심의에서 제척된다.'], reference: true, reference_label: '참고자료 · 가상 교재(근거 법령 아님)' };
  const only = { id: 'a1', type: 'answer', payload: { status: 'cited', question: '친족이면?', text: '교재에서 찾았어요.', sources: [guide], reference_only: true, highlight: 'pending' } } as unknown as Message;
  // 준비 중: 문장 고르기 문구가 아니라 교재 설명 준비 문구
  expect(render(only, [only]).textContent).toContain('교재 대목으로 설명을 준비하는 중');
  const done = { id: 'h1', type: 'answer_highlight', payload: { for: 'a1', state: 'skipped', picks: [],
    explanation: { state: 'ok', text: '참고자료에 따르면 해당 위원은 제척됩니다. [1]', reference_nos: [1], reference_only: true } } } as unknown as Message;
  const host = render(only, [only, done]);
  expect(host.querySelector('.ax-head')!.textContent).toContain('참고자료 기반 · 근거 법령 아님');
  expect(host.querySelector('.ax-ref')!.textContent).toContain('법령 조문이 아니라 참고자료(교재) 대목만으로');
  expect(host.querySelector('mark')).toBeNull();
  expect(host.textContent).not.toContain('답이 되는 문장을 표시했어요');

  const mixed = answer([src({}), guide]);
  const hl2 = { id: 'h2', type: 'answer_highlight', payload: { for: 'a1', state: 'ok', picks: [{ label: '1-1' }], notice: '원문 확인 필요',
    explanation: { state: 'ok', text: '경고장을 줄 수 있습니다. [1] 참고자료에 따르면 제척됩니다. [2]', reference_nos: [2] } } } as unknown as Message;
  const h2 = render(mixed, [mixed, hl2]);
  expect(h2.querySelector('.ax-ref')!.getAttribute('data-ref-nos')).toBe('2');
  expect(h2.querySelector('.ax-ref')!.textContent).toContain('근거 2번은 참고자료(교재)');
  expect(h2.querySelector('.ax-head')!.textContent).not.toContain('참고자료 기반');
  // 법령만 인용한 설명에는 교재 안내가 없다
  const hl3 = { ...hl2, payload: { ...(hl2 as any).payload, explanation: { state: 'ok', text: '경고장을 줄 수 있습니다. [1]', reference_nos: [] } } } as unknown as Message;
  expect(render(mixed, [mixed, hl3]).querySelector('.ax-ref')).toBeNull();
});

test('교재 대목에 답이 없다고 AI가 판단하면 대목을 접고 다시 물어 달라고 알린다(2026-12-16)', () => {
  const guide = { id: 'g1', doc_id: 'REF_GUIDE', document_name: '가상 교재', document_kind: '참고자료', article_locator: '제2장 > 가. 제척', title: '',
    quotes: ['피해자와 친족 관계에 있는 위원은 그 사건의 심의에서 제척된다.'], reference: true, reference_label: '참고자료 · 가상 교재(근거 법령 아님)' };
  const only = { id: 'a1', type: 'answer', payload: { status: 'cited', question: '주말 영화?', text: '교재에서 찾았어요.', sources: [guide], reference_only: true, highlight: 'pending' } } as unknown as Message;
  const hid = { id: 'h1', type: 'answer_highlight', payload: { for: 'a1', state: 'not_found', picks: [], reference_hidden: true } } as unknown as Message;
  const host = render(only, [only, hid]);
  expect(host.textContent).toContain('답하는 내용이 없다고 AI가 판단했어요');
  expect(host.textContent).not.toContain('딱 맞는 문장을 고르지 못했어요');
  const outer = host.querySelector('details.ref-hidden') as HTMLDetailsElement;
  expect(outer).not.toBeNull();
  expect(outer.open).toBe(false);
  expect((outer.querySelector('details[data-source]') as HTMLDetailsElement).open).toBe(false);
  // 법령 답의 not_found는 예전 그대로
  const law = { ...only, payload: { ...(only as any).payload, reference_only: false } } as unknown as Message;
  const h2 = render(law, [law, { ...hid, payload: { for: 'a1', state: 'not_found', picks: [] } } as unknown as Message]);
  expect(h2.textContent).toContain('딱 맞는 문장을 고르지 못했어요');
  expect(h2.querySelector('details.ref-hidden')).toBeNull();
});

test('AI 답변 준비 중에는 안내·경과 초·‘멈추기’, 멈춘 뒤에는 ‘다시 만들기’를 보인다(2026-12-16, 문구 2026-12-17)', () => {
  const m = answer([src({})]);
  const waiting = { ...hl, payload: { ...(hl as any).payload, explanation: { state: 'pending' } } } as unknown as Message;
  const host = render(m, [m, waiting]);
  expect(host.querySelector('.ax-wait')?.textContent).toContain('AI 답변을 준비 중입니다. 잠시만 기다려 주세요.');
  expect(host.querySelector('.ax-sec')?.textContent).toContain('0초');
  // 이 답변이 찾은 근거 조문 이름표(시안 5안 '읽는 조문', 2026-12-17)
  expect(host.querySelector('.axw-chips')?.textContent).toContain(m.payload.sources[0].document_name);
  expect([...host.querySelectorAll('button')].map((b) => b.textContent)).toContain('멈추기');
  // 설명 글은 검사 전에 보이지 않는다(흘려 보이지 않음)
  expect(host.querySelector('.ai-explain')).toBeNull();
  document.body.innerHTML = '';
  const stopped = { ...hl, payload: { ...(hl as any).payload, explanation: { state: 'cancelled', text: '' } } } as unknown as Message;
  const host2 = render(m, [m, stopped]);
  expect(host2.textContent).toContain('AI 답변 준비를 멈췄어요');
  expect([...host2.querySelectorAll('button')].map((b) => b.textContent)).toContain('다시 만들기');
  expect(host2.querySelector('mark')).not.toBeNull();  // 원문 강조는 그대로
});
