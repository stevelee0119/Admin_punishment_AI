import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AsOfChip, AsOfNote, type AsOf } from './AsOfNote';

afterEach(cleanup);

const src = { document_name: '군인사법', article_locator: '제60조의3' };
const show = (a?: AsOf) => render(<QueryClientProvider client={new QueryClient()}><AsOfChip a={a} /><AsOfNote a={a} source={src} /></QueryClientProvider>);
const rule = { law: '법률 제20538호', effective: '2024-12-03', title: '부칙 제3조(징계시효 연장에 관한 경과조치)', text: '종전의 규정에 따른다.' };

test('행위 당시 글이면 시행 기간·부칙 원문·지금 글을 함께 보인다', () => {
  show({ state: 'old', act_day: '2024-06-01', from: '2021-10-14', to: '2024-12-02', now: 'LAW_MPA:제60조의3', rules: [rule] });
  expect(screen.getByText('행위 당시 글')).toBeTruthy();
  expect(screen.getByRole('note').textContent).toContain('2021. 10. 14. ~ 2024. 12. 2.');
  expect(screen.getByRole('note').textContent).toContain('종전의 규정에 따른다.');
  expect(screen.getByRole('button', { name: /지금 시행 중인 글/ })).toBeTruthy();
});

test('행위 당시 글이 자료에 없으면 없다고 밝힌다', () => {
  show({ state: 'unknown', act_day: '2020-12-01', since: '2021-06-23', rules: [] });
  expect(screen.getByRole('note').textContent).toContain('이 자료에 없어요');
});

test('알릴 것이 없으면 아무것도 그리지 않는다', () => {
  show({ state: 'same', act_day: '2026-11-01', rules: [] });
  expect(screen.queryByRole('note')).toBeNull();
});
