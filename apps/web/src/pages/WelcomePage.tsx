import { useEffect } from 'react';
import { SymbolArt } from '../components/illustrations';

/** 첫 화면 환영 인사(2026-12-05 사용자 요청): 비밀번호 화면 전에 손님을 맞이한다.
 * 인사하는 그림(사람·말풍선)을 누르면 다음 화면(최초 설정 또는 로그인)으로 간다. 인사하는 그림은 직접 그린 SVG.
 * (2026-12-06 사용자 선택 '배치 나') 상징물을 왼쪽에, 인사하는 군인을 오른쪽에 한 줄로 두고 이름은 그 위에 크게 적는다. */
export function WelcomePage({ onEnter, firstRun }: { onEnter: () => void; firstRun: boolean }) {
  const hour = new Date().getHours();
  // 자동 포커스 테두리 대신 Enter 키로도 넘어간다(마우스 없이 쓰는 경우).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Enter') onEnter(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onEnter]);
  const greet = hour < 11 ? '좋은 아침입니다' : hour < 18 ? '오늘도 수고 많으십니다' : '늦게까지 고생 많으십니다';
  return (
    <div className="app login-bg welcome">
      <main className="welcome-wrap">
        <div className="welcome-brand">징계업무보조 AI</div>
        <div className="welcome-row">
        <SymbolArt width={380} className="welcome-symbol" />
        <button type="button" className="welcome-scene" onClick={onEnter}
          aria-label={firstRun ? '인사를 받고 최초 설정 시작하기' : '인사를 받고 로그인 화면으로 가기'}>
          <svg viewBox="0 0 420 330" width="420" height="330" aria-hidden="true">
            <defs>
              <linearGradient id="wl-cap" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3E5A45" /><stop offset="1" stopColor="#2C4233" /></linearGradient>
              <linearGradient id="wl-coat" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#47664F" /><stop offset="1" stopColor="#36513F" /></linearGradient>
            </defs>
            {/* 바닥 그림자 */}
            <ellipse cx="150" cy="312" rx="92" ry="11" fill="#2C4233" opacity=".10" />
            {/* 말풍선 */}
            <g className="welcome-bubble">
              <path d="M236 40h150a20 20 0 0 1 20 20v62a20 20 0 0 1-20 20h-112l-26 22 6-22h-18a20 20 0 0 1-20-20V60a20 20 0 0 1 20-20z" fill="#fff" stroke="#E4DCCD" strokeWidth="2" />
              <text x="311" y="84" textAnchor="middle" fontSize="23" fontWeight="700" fill="#2C4233">어서 오세요!</text>
              <text x="311" y="114" textAnchor="middle" fontSize="15" fill="#5B6B5F">{greet}</text>
            </g>
            {/* 다리·구두 */}
            <rect x="122" y="236" width="22" height="66" rx="8" fill="#2F4636" />
            <rect x="156" y="236" width="22" height="66" rx="8" fill="#2F4636" />
            <path d="M116 300h32a6 6 0 0 1 0 12h-34a4 4 0 0 1-4-4 8 8 0 0 1 6-8z" fill="#1E1E24" />
            <path d="M152 300h32a8 8 0 0 1 6 8 4 4 0 0 1-4 4h-34a6 6 0 0 1 0-12z" fill="#1E1E24" />
            {/* 몸통(제복) */}
            <path d="M100 168c0-22 22-36 50-36s50 14 50 36v78H100z" fill="url(#wl-coat)" />
            <path d="M136 134l14 22 14-22" fill="#F7F7F2" />
            <path d="M147 146l3 24 3-24-3-4z" fill="#1B2A55" />
            <circle cx="150" cy="190" r="3" fill="#E8B64A" />
            <circle cx="150" cy="212" r="3" fill="#E8B64A" />
            <rect x="112" y="176" width="22" height="5" rx="2.5" fill="#E8B64A" opacity=".9" />
            <rect x="100" y="228" width="100" height="10" rx="3" fill="#2C4233" />
            {/* 왼팔(내린 팔) */}
            <path d="M104 160c-12 10-16 36-12 62" stroke="url(#wl-coat)" strokeWidth="22" strokeLinecap="round" fill="none" />
            <circle cx="92" cy="226" r="10" fill="#F2C9A5" />
            {/* 오른팔(흔드는 손) */}
            <g className="welcome-wave">
              <path d="M194 160c14-6 26-24 32-46" stroke="url(#wl-coat)" strokeWidth="22" strokeLinecap="round" fill="none" />
              <path d="M222 92c-2-8 2-12 6-10l2 10 2-14c4-2 7 0 6 4l-1 12 4-10c4-1 6 2 5 5l-4 12c-2 8-8 12-16 10-6-2-8-8-6-19z" fill="#F7D6B8" />
            </g>
            {/* 목·얼굴 */}
            <rect x="140" y="114" width="20" height="22" rx="7" fill="#F2C9A5" />
            <ellipse cx="150" cy="92" rx="31" ry="33" fill="#F7D6B8" />
            <ellipse cx="119" cy="95" rx="5.5" ry="8" fill="#F2C9A5" />
            <ellipse cx="181" cy="95" rx="5.5" ry="8" fill="#F2C9A5" />
            <path d="M120 82c3-14 15-22 30-22s27 8 30 22c-8-5-17-7-30-7s-22 2-30 7z" fill="#2B2B33" />
            {/* 웃는 눈·입·볼 */}
            <path d="M131 92q6-6 12 0M157 92q6-6 12 0" stroke="#2B2B33" strokeWidth="3" fill="none" strokeLinecap="round" />
            <path d="M138 106q12 10 24 0" stroke="#C2654D" strokeWidth="3" fill="#fff" strokeLinecap="round" />
            <ellipse cx="128" cy="103" rx="6" ry="3.4" fill="#F4A9A0" opacity=".6" />
            <ellipse cx="172" cy="103" rx="6" ry="3.4" fill="#F4A9A0" opacity=".6" />
            {/* 정모 */}
            <path d="M114 64c0-20 16-32 36-32s36 12 36 32z" fill="url(#wl-cap)" />
            <rect x="111" y="59" width="78" height="10" rx="4" fill="#24372A" />
            <path d="M116 69c10 6 58 6 68 0l-3 6c-12 4-50 4-62 0z" fill="#1E2B22" />
            <rect x="118" y="62" width="64" height="3" rx="1.5" fill="#E8B64A" />
            <circle cx="150" cy="46" r="9" fill="#E8B64A" />
            <path d="M150 40v12M144 43.5h12M144 43.5l-2 5h4zM156 43.5l-2 5h4z" stroke="#7A5A12" strokeWidth="1.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        </div>
        <h1 className="welcome-title">반갑습니다. 징계 업무, 함께 차근차근 해요.</h1>
        <p className="welcome-sub">말씀하시듯 적어 주시면 절차마다 필요한 문서 초안을 준비해 드릴게요.</p>
        <p className="welcome-hint">인사하는 그림을 누르면 {firstRun ? '처음 설정을 시작해요' : '로그인 화면으로 넘어가요'}.</p>
      </main>
    </div>
  );
}
