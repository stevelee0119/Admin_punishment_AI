import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, test, vi } from 'vitest';
import { UpdateNotice } from './UpdateNotice';
import { AppUpdateCard } from './settings/AppUpdateCard';

const base = { enabled: true, reason: null, server: 'http://srv.example/da', current: '0.1.524', content: '2027.110.1', checkedAt: Date.parse('2027-01-10T00:12:00Z'),
  phase: 'idle', target: null, notes: [] as string[], percent: null as number | null, operator: false };
const calls: [string, any][] = [];

function desktop(status: object, over: Record<string, unknown> = {}, values: object = {}) {
  calls.length = 0;
  const reply: Record<string, unknown> = { 'update.status': { ...base, ...status }, 'update.check': { ...base, ...status }, 'settings.get': { values }, ...over };
  (window as any).da = { invoke: vi.fn(async (op: string, p: any) => { calls.push([op, p?.body]); return { status: 200, body: { data: reply[op] ?? {} } }; }) };
}
const show = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
afterEach(() => { cleanup(); delete (window as any).da; });

test('새 판이 준비되면 알리고 바뀐 점을 펼쳐 볼 수 있다', async () => {
  desktop({ phase: 'ready', target: '0.1.530', notes: ['가상 변경 하나', '가상 변경 둘'] });
  show(<UpdateNotice />);
  expect(await screen.findByText('새 판(0.1.530)이 준비됐어요. 프로그램을 끄면 설치돼요.')).toBeTruthy();
  expect(screen.queryByText('가상 변경 하나')).toBeNull();
  fireEvent.click(screen.getByText('바뀐 점'));
  expect(screen.getByText('가상 변경 둘')).toBeTruthy();
});

test('[지금 설치하고 다시 켜기]를 누르면 설치를 부탁하고, 백업에 실패하면 까닭을 보인다', async () => {
  desktop({ phase: 'ready', target: '0.1.530' }, { 'update.installNow': { started: false, reason: 'backup', why: '빈 공간이 없습니다.' } });
  show(<UpdateNotice />);
  fireEvent.click(await screen.findByText('지금 설치하고 다시 켜기'));
  expect(await screen.findByText(/백업하지 못해 설치하지 않았어요.*빈 공간이 없습니다\./)).toBeTruthy();
  expect(calls.some(([op]) => op === 'update.installNow')).toBe(true);
});

test('할 일이 없으면 아무것도 보이지 않는다', async () => {
  for (const phase of ['idle', 'downloading']) {
    desktop({ phase, target: '0.1.530' });
    const r = show(<UpdateNotice />);
    await waitFor(() => expect(calls.some(([op]) => op === 'update.status')).toBe(true));
    await new Promise((res) => setTimeout(res, 20));
    expect(r.container.textContent).toBe('');
    cleanup();
  }
});

test.each([['failed', /새 판\(0\.1\.530\) 설치에 두 번 실패/, '담당자'], ['no_space', /빈 공간이 모자라/, '비워'], ['blocked', /AI 모델을 옮기지 못해/, '다시 켜']])('%s이면 까닭과 할 일을 알리고 접을 수 있다', async (phase, why, todo) => {
  desktop({ phase, target: '0.1.530' });
  show(<UpdateNotice />);
  const text = await screen.findByText(why);
  expect(text.textContent).toContain(todo);
  fireEvent.click(screen.getByText('나중에'));
  expect(screen.queryByText(why)).toBeNull();
});

test('자료가 바뀌면 한 번 알리고, 확인하면 다시 보이지 않는다', async () => {
  const applied = { version: '2027.201.1', added: 3, changed: 2, removed: 1 };
  desktop({}, {}, { 'updates.last_applied': applied });
  show(<UpdateNotice />);
  expect(await screen.findByText('법령·자료가 새 판으로 바뀌었어요(추가 3·변경 2·삭제 1).')).toBeTruthy();
  fireEvent.click(screen.getByText('확인'));
  await waitFor(() => expect(calls).toContainEqual(['settings.patch', { values: { 'notice.content_ack': '2027.201.1' } }]));
  cleanup();
  desktop({}, {}, { 'updates.last_applied': applied, 'notice.content_ack': '2027.201.1' });
  const r = show(<UpdateNotice />);
  await waitFor(() => expect(calls.some(([op]) => op === 'settings.get')).toBe(true));
  await new Promise((res) => setTimeout(res, 20));
  expect(r.container.textContent).toBe('');
});

test('설정: 지금 판·자료 판·마지막 확인·받는 정도를 보이고 지금 확인한다', async () => {
  desktop({ phase: 'downloading', target: '0.1.530', percent: 62 });
  show(<AppUpdateCard />);
  expect(await screen.findByText('0.1.524 → 0.1.530 내려받는 중 62%')).toBeTruthy();
  expect(screen.getByText('2027.110.1')).toBeTruthy();
  expect(screen.getByText('http://srv.example/da')).toBeTruthy();
  expect(screen.getByText(/2027\. 1\. 10\./)).toBeTruthy();
  fireEvent.click(screen.getByText('지금 확인'));
  await waitFor(() => expect(calls.some(([op]) => op === 'update.check')).toBe(true));
  expect(screen.queryByText('주소 저장')).toBeNull(); // 서버 주소는 운영자 모드에서만 고친다
});

test('설정: 최신이면 그렇게 말하고, 한 번도 확인하지 못했으면 그것도 말한다', async () => {
  desktop({ checkedAt: null });
  show(<AppUpdateCard />);
  expect(await screen.findByText('아직 확인하지 못했어요')).toBeTruthy();
  cleanup();
  desktop({});
  show(<AppUpdateCard />);
  expect(await screen.findByText('0.1.524 (최신)')).toBeTruthy();
});

test.each([['no_server', /서버 주소가 없어/], ['no_key', /공개키가 들어 있지 않아/]])('설정: 꺼져 있으면 까닭을 말한다(%s)', async (reason, why) => {
  desktop({ enabled: false, reason, server: null });
  show(<AppUpdateCard />);
  expect(await screen.findByText(why)).toBeTruthy();
  expect((screen.getByText('지금 확인') as HTMLButtonElement).disabled).toBe(true);
});

test('설정: 운영자 모드에서는 서버 주소를 고친다', async () => {
  desktop({ operator: true }, { 'update.setServer': { saved: false } });
  show(<AppUpdateCard />);
  fireEvent.change(await screen.findByLabelText('서버 주소'), { target: { value: 'srv' } });
  fireEvent.click(screen.getByText('주소 저장'));
  expect(await screen.findByText(/http:\/\/ 또는 https:\/\//)).toBeTruthy();
  expect(calls).toContainEqual(['update.setServer', { server: 'srv' }]);
});

test('개발용 웹 화면에서는 데스크톱 앱에서 확인하라고 한다', () => {
  show(<AppUpdateCard />);
  expect(screen.getByText(/데스크톱 앱에서 확인/)).toBeTruthy();
});
