// 디자인 시안의 선 아이콘. 장식용은 aria-hidden, 의미 전달은 옆 문구로 한다(색상만으로 상태를 나타내지 않음).
type P = { className?: string; size?: number };
const base = (size = 16) => ({ width: size, height: size, viewBox: '0 0 16 16', 'aria-hidden': true as const, fill: 'none', stroke: 'currentColor' });

export const Check = ({ className = 'i', size }: P) => (
  <svg className={className} {...base(size)} strokeWidth={2}><path d="M3 8.5l3 3 7-7" /></svg>
);
export const Warn = ({ className = 'i', size }: P) => (
  <svg className={className} {...base(size)} strokeWidth={1.6}><path d="M8 2l6.5 11.5h-13z M8 6.5v3 M8 11.5v.5" /></svg>
);
const nav = (d: string) => ({ className = 'i', size = 18 }: P) => (
  <svg className={className} {...base(size)} strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
);
export const Plus = nav('M8 3v10M3 8h10');
export const CaseIcon = nav('M2.5 5h11v8h-11zM6 5V3h4v2');
export const ListIcon = nav('M5 4h8M5 8h8M5 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01');
export const ClockIcon = nav('M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 0 0 0-11zM8 5v3.2l2 1.3');
export const BookIcon = nav('M3 3h4a1.5 1.5 0 0 1 1 1v9a1.5 1.5 0 0 0-1-1H3zM13 3H9a1.5 1.5 0 0 0-1 1v9a1.5 1.5 0 0 1 1-1h4z');
export const GearIcon = nav('M8 5.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5zM8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M3.4 12.6l1.4-1.4M11.2 4.8l1.4-1.4');
export const SearchIcon = nav('M7 2.5a4.5 4.5 0 1 0 0 9a4.5 4.5 0 0 0 0-9zM10.4 10.4l3.1 3.1');
export const LockIcon = nav('M4 7h8v6.5H4zM5.5 7V5a2.5 2.5 0 0 1 5 0v2');
export const PanelIcon = nav('M2.5 3h11v10h-11zM6 3v10');
export const HelpIcon = nav('M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 0 0 0-11zM6.3 6.3a1.8 1.8 0 1 1 2.4 1.7c-.5.2-.7.6-.7 1.1v.4M8 11.3v.01');
export const Emblem = () => (
  // 사용권이 확인된 엠블럼이 없으므로 중립 아이콘(저울)을 쓴다(PRD §3.1).
  <svg width="72" height="72" viewBox="0 0 72 72" aria-hidden="true">
    <circle cx="36" cy="36" r="34" fill="#EDE9FE" />
    <path d="M36 16v36M22 52h28M20 26h32M20 26l-6 14h12zM52 26l-6 14h12z" fill="none" stroke="#6D28D9" strokeWidth="3" />
  </svg>
);
