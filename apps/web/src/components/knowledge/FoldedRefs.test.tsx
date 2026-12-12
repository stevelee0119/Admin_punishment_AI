/** 의무 조항 질문의 '의무 조항 목록'(2026-12-12 사용자 요청): 처음에는 이름 하나만 보이고, 누르면 조문 목록을 펼친다. */
import { afterEach, beforeAll, expect, test } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { FoldedRefs } from './ArticleRefs';

beforeAll(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; });
afterEach(() => { document.body.innerHTML = ''; });

const LAW = '군인의 지위 및 복무에 관한 기본법';
const REFS = [
  { id: 'a20', document_name: LAW, article_locator: '제20조', title: '충성의 의무' },
  { id: 'a21', document_name: LAW, article_locator: '제21조', title: '성실의 의무' },
  { id: 'a34', document_name: LAW, article_locator: '제34조', title: '전쟁법 준수의 의무' },
];

test('처음에는 목록 이름만, 누르면 조문을 펼치고 다시 누르면 접는다', () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  act(() => {
    createRoot(host).render(
      <QueryClientProvider client={new QueryClient()}><FoldedRefs label="의무 조항 목록" refs={REFS} /></QueryClientProvider>,
    );
  });
  const btn = host.querySelector('button.fold-btn') as HTMLButtonElement;
  expect(btn.textContent).toContain('의무 조항 목록');
  expect(btn.getAttribute('aria-expanded')).toBe('false');
  expect(host.textContent).not.toContain('제20조(충성의 의무)');

  act(() => { btn.click(); });
  expect(btn.getAttribute('aria-expanded')).toBe('true');
  for (const s of ['제20조(충성의 의무)', '제21조(성실의 의무)', '제34조(전쟁법 준수의 의무)']) expect(host.textContent).toContain(`${LAW} ${s}`);

  act(() => { btn.click(); });
  expect(host.textContent).not.toContain('제20조(충성의 의무)');
});
