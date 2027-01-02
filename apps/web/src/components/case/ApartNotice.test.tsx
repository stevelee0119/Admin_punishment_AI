import { expect, test } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { ApartNotice } from './ApartNotice';

test('알릴 것이 없으면 아무것도 그리지 않고, 있으면 항목을 모두 보인다', () => {
  expect(renderToStaticMarkup(<ApartNotice title="t" items={[]} />)).toBe('');
  expect(renderToStaticMarkup(<ApartNotice title="t" />)).toBe('');
  const html = renderToStaticMarkup(<ApartNotice title="이미 전달한 문서" items={['가', '나']} hint="다시 전달" />);
  expect(html).toContain('이미 전달한 문서');
  expect(html.match(/<li>/g)).toHaveLength(2);
  expect(html).toContain('다시 전달');
});
