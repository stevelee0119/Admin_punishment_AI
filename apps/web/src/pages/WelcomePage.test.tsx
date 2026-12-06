/** 상징물 적용(2026-12-06 사용자 선택): 환영 화면은 상징물과 인사하는 군인을 한 줄에 두고, 이름 글자를 키운다. 사이드바 표지는 금색 휘장. */
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { WelcomePage } from './WelcomePage';
import { LogoMark, SymbolArt } from '../components/illustrations';

let root: Root | null = null;
let host: HTMLElement | null = null;

beforeAll(() => { (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true; });
afterEach(() => { act(() => root?.unmount()); host?.remove(); root = host = null; });

function mount(node: React.ReactNode) {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root!.render(node));
  return host;
}

test('환영 화면: 상징물과 인사하는 군인이 한 줄에 있고 이름에는 작은 표지가 없다', () => {
  const el = mount(<WelcomePage onEnter={() => {}} firstRun={false} />);
  const row = el.querySelector('.welcome-row')!;
  const kids = Array.from(row.children);
  expect(kids.map((k) => k.tagName)).toEqual(['IMG', 'BUTTON']);          // 왼쪽 상징물, 오른쪽 인사하는 군인
  expect(kids[0].classList.contains('welcome-symbol')).toBe(true);
  expect((kids[0] as HTMLImageElement).alt).toBe('');                      // 장식 그림은 화면 낭독에서 뺀다
  const brand = el.querySelector('.welcome-brand')!;
  expect(brand.textContent).toBe('징계업무보조 AI');
  expect(brand.querySelector('svg, img')).toBeNull();
});

test('환영 화면: 인사하는 군인을 누르거나 Enter를 누르면 다음 화면으로 간다(기존 동작 유지)', () => {
  const onEnter = vi.fn();
  const el = mount(<WelcomePage onEnter={onEnter} firstRun={false} />);
  const btn = el.querySelector('button.welcome-scene') as HTMLButtonElement;
  expect(btn.getAttribute('aria-label')).toBe('인사를 받고 로그인 화면으로 가기');
  act(() => btn.click());
  act(() => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })); });
  expect(onEnter).toHaveBeenCalledTimes(2);
});

test('처음 실행이면 버튼 이름이 최초 설정 안내다', () => {
  const el = mount(<WelcomePage onEnter={() => {}} firstRun />);
  expect(el.querySelector('button.welcome-scene')!.getAttribute('aria-label')).toBe('인사를 받고 최초 설정 시작하기');
});

test('표지(LogoMark)는 금색 휘장 그림, 상징물(SymbolArt)은 폭에 맞춘 그림이다', () => {
  const el = mount(<><LogoMark size={38} /><SymbolArt width={190} className="login-symbol" /></>);
  const [mark, sym] = Array.from(el.querySelectorAll('img'));
  expect(mark.className).toBe('logo-mark');
  expect([mark.width, mark.height]).toEqual([38, 38]);
  expect(mark.getAttribute('src')).toMatch(/emblem/);
  expect(sym.className).toBe('login-symbol');
  expect(sym.width).toBe(190);
  expect(sym.getAttribute('src')).toMatch(/symbol/);
  expect([mark.alt, sym.alt]).toEqual(['', '']);
});
