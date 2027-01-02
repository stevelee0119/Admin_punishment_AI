import { expect, test } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { LawChanged } from './LawNotice';

test('근거 조문이 바뀐 글에만 알림을 붙인다', () => {
  expect(renderToStaticMarkup(<LawChanged />)).toBe('');
  expect(renderToStaticMarkup(<LawChanged names={['군인 징계령 제9조제1항']} />)).toContain('군인 징계령 제9조제1항');
});
