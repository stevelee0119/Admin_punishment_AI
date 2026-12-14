/** 진행 막대(2026-12-13 사용자 결정, 시안 1안): 10칸은 그대로, 4단계 건의가 불요구·서면경고면 칸 이름을 바꾸고 해당 없는 칸을 흐리게 한다.
 *  경로가 바뀌는 순간에만 전환 모션(route-shift)을 한 번 보인다. */
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { StepProgress } from './StepProgress';
import type { Case, Cell } from '../../lib/types';

let root: Root | null = null;
let host: HTMLElement | null = null;

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  Element.prototype.scrollIntoView = () => {}; // jsdom에 없음
});
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = host = null; vi.useRealTimers(); });

const known = (value: unknown): Cell => ({ value, knowledge_state: 'known', revision: 1 });

function mkCase(fields: Record<string, Cell>, step = 4): Case {
  return {
    id: 'c1', internal_number: 'N1', title: 't', official_number: null, current_step: step, lifecycle: 'active', revision: 1,
    updated_at: '', subject: {}, case_fields: fields, acts: [], parties: [], materials: [], awards: [], members: [], votes: [],
    lifecycle_reason: null, lifecycle_since: null, closed_at: null, close_reason: null, allegation_snapshot: null,
    steps: Array.from({ length: 10 }, (_, i) => ({ step: i + 1, state: i + 1 < step ? 'advanced' : 'open', needs_review: false })),
  };
}

function render(c: Case) {
  act(() => root!.render(<MemoryRouter><StepProgress c={c} viewing={c.current_step} /></MemoryRouter>));
  return host!;
}

function mount(c: Case) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  return render(c);
}

const items = (el: HTMLElement) => Array.from(el.querySelectorAll('li'));

test('징계간사가 불요구를 건의만 하고 징계권자 결정 전이면 표준 10단계 그대로(2026-12-13 사용자 결정)', () => {
  const el = mount(mkCase({ referral_decision: known('not_required'), warning_planned: known('yes') }));
  expect(el.querySelector('.route-badge')).toBeNull();
  expect(el.querySelectorAll('li.na')).toHaveLength(0);
  expect(items(el)[4].textContent).toContain('의결요구·통지');
});

test('위원회 경로: 예전 그대로(배지·해당 없음 없음)', () => {
  const el = mount(mkCase({ referral_decision: known('request') }));
  expect(el.querySelector('.route-badge')).toBeNull();
  expect(el.querySelectorAll('li.na')).toHaveLength(0);
  expect(items(el)[4].textContent).toContain('의결요구·통지');
});

test('서면경고: 10칸 유지, 6·9 해당 없음(10단계 결과 정리는 거침, 2026-12-14), 5·7·8 이름 바뀜, 첫 화면에는 모션 없음', () => {
  const el = mount(mkCase({ referral_decision: known('not_required'), authority_referral: known('warning') }));
  expect(items(el)).toHaveLength(10);
  expect(el.querySelector('.frac')!.textContent).toBe('4/10');
  expect(el.querySelector('.route-badge')!.textContent).toBe('서면경고');
  const na = items(el).map((li, i) => (li.classList.contains('na') ? i + 1 : 0)).filter(Boolean);
  expect(na).toEqual([6, 9]);
  expect(items(el)[4].textContent).toContain('불요구 사유서·사전통지');
  expect(items(el)[6].textContent).toContain('징계권자 조치(유지·철회)');
  expect(items(el)[7].textContent).toContain('경고장 수여');
  expect(items(el)[5].querySelector('button')!.disabled).toBe(true);
  expect(el.querySelector('.st')!.classList.contains('route-shift')).toBe(false);
});

test('4단계에서 건의가 바뀌는 순간 전환 모션을 한 번 보이고 알림 문구를 읽어 준다', () => {
  vi.useFakeTimers();
  const el = mount(mkCase({ referral_decision: known('request') }));
  render(mkCase({ referral_decision: known('not_required'), authority_referral: known('warning') }));
  const st = el.querySelector('.st')!;
  expect(st.classList.contains('route-shift')).toBe(true);
  const band = el.querySelector('.route-band')!;
  expect(band.classList.contains('show')).toBe(true);
  expect(band.getAttribute('role')).toBe('status');
  expect(band.textContent).toContain('6·9단계는 해당 없고 10단계에서 결과를 정리해요');
  act(() => { vi.advanceTimersByTime(3500); });
  expect(st.classList.contains('route-shift')).toBe(false);
  expect(band.classList.contains('show')).toBe(false);
});

test('경고 없는 불요구는 5~9단계 해당 없음, 철회는 8단계도 해당 없음(둘 다 10단계는 거침)', () => {
  let el = mount(mkCase({ referral_decision: known('not_required'), authority_referral: known('not_required') }));
  expect(el.querySelector('.route-badge')!.textContent).toBe('징계의결불요구');
  expect(el.querySelectorAll('li.na')).toHaveLength(5);
  act(() => root!.unmount()); host!.remove();
  el = mount(mkCase({ referral_decision: known('not_required'), authority_referral: known('warning'), warning_decision: known('withdraw') }, 7));
  const na = items(el).map((li, i) => (li.classList.contains('na') ? i + 1 : 0)).filter(Boolean);
  expect(na).toEqual([6, 8, 9]);
  expect(items(el)[6].textContent).toContain('서면경고 철회');
});
