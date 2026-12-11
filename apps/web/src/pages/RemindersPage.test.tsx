/** 배포 빌드(StrictMode 없음)에서 기간 아치가 그려지는지(2026-12-06 사용자 점검: 설치본에서 아치가 비어 보임). */
import { afterEach, beforeAll, expect, test } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { PhaseArcs } from './RemindersPage';

const KEYS = ['referral', 'attend', 'notice', 'victim', 'hearing', 'action', 'delivered', 'order', 'report'];

beforeAll(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get() { return 1000; } });
  HTMLElement.prototype.getBoundingClientRect = function () {
    const i = KEYS.indexOf((this as HTMLElement).dataset?.k ?? '');
    const left = i < 0 ? 0 : 100 + i * 100;
    return { left, top: 0, right: left + 90, bottom: 20, width: 90, height: 20, x: left, y: 0, toJSON() {} } as DOMRect;
  };
});
afterEach(() => { document.body.innerHTML = ''; });

test('열 머리글 줄이 뒤에 있어도 StrictMode 없이 한 번 렌더로 아치를 그린다', () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  act(() => {
    createRoot(host).render(
      <table><thead>
        <tr className="phase"><th /><PhaseArcs /></tr>
        <tr className="cols"><th>사건</th>{KEYS.map((k) => <th key={k} data-k={k}>{k}</th>)}</tr>
      </thead></table>,
    );
  });
  const svg = host.querySelector('.rm-arcs svg');
  expect(svg).not.toBeNull();
  expect(Array.from(host.querySelectorAll('.rm-arcs .tag .lbl')).map((t) => t.textContent))
    .toEqual(['30일 이내', '3일 전 도달', '3일 전 안내', '최장 25일']);
  expect(Array.from(host.querySelectorAll('.rm-arcs .phase text')).map((t) => t.textContent))
    .toEqual(['요구·통지', '심의', '조치·처분', '보고']);
});
