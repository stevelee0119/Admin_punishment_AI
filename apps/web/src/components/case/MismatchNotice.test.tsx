import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { MismatchNotice } from './MismatchNotice';

/** 작성 완료 때 남은 불일치 알림(2027-01-01 사용자 결정). */
test('불일치를 줄마다 보이고 확인한 뒤에만 그대로 완료한다', () => {
  const accept = vi.fn();
  render(<MismatchNotice items={['1항 혐의사실 문장에 고친 내용(‘2회’→‘3회’)이 들어가 있지 않아요.', '1항 징계건명은 별표 7에 없어요.']} pending={false} onAccept={accept} />);
  expect(screen.getByRole('alert').textContent).toContain('‘2회’→‘3회’');
  expect(screen.getAllByRole('listitem')).toHaveLength(2);
  expect(accept).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: '그대로 작성 완료' }));
  expect(accept).toHaveBeenCalledTimes(1);
});
