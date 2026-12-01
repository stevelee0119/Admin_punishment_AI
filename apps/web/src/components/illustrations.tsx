/**
 * 화면 그림(2026-12-01). 외부 이미지를 쓰지 않고 직접 그린 SVG만 쓴다(저작권·오프라인).
 * 색은 화면 토큰(신호색 청람)을 따른다. 장식 그림은 aria-hidden으로 화면 낭독에서 뺀다.
 */

/** 로고: 저울(공정한 판단). */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id="lg-logo" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#2F5BFF" /><stop offset="1" stopColor="#19C3E6" /></linearGradient>
      </defs>
      <rect x="0" y="0" width="32" height="32" rx="9" fill="url(#lg-logo)" />
      <g fill="none" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
        <path d="M16 7v17M11 24h10M8.5 10.5h15" />
        <path d="M8.5 10.5l-3 6.5h6zM23.5 10.5l-3 6.5h6z" />
        <circle cx="16" cy="7" r="1.4" fill="#fff" stroke="none" />
      </g>
    </svg>
  );
}

/** 챗봇 얼굴(단계 시작 안내 카드). */
export function RobotFace({ size = 64 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id="rb-head" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#FFFFFF" /><stop offset="1" stopColor="#DDE5FF" /></linearGradient>
        <linearGradient id="rb-visor" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#1B2A55" /><stop offset="1" stopColor="#2F5BFF" /></linearGradient>
      </defs>
      <ellipse cx="32" cy="58" rx="16" ry="3" fill="#2F5BFF" opacity=".12" />
      <line x1="32" y1="6" x2="32" y2="13" stroke="#8EA4FF" strokeWidth="2" strokeLinecap="round" />
      <circle cx="32" cy="5" r="3" fill="#19C3E6" />
      <rect x="9" y="25" width="6" height="14" rx="3" fill="#C3D0FF" />
      <rect x="49" y="25" width="6" height="14" rx="3" fill="#C3D0FF" />
      <rect x="12" y="12" width="40" height="40" rx="16" fill="url(#rb-head)" stroke="#C3D0FF" strokeWidth="1.5" />
      <rect x="18" y="22" width="28" height="18" rx="9" fill="url(#rb-visor)" />
      <circle cx="26" cy="31" r="3.2" fill="#7FE7FF" />
      <circle cx="38" cy="31" r="3.2" fill="#7FE7FF" />
      <path d="M27 45.5q5 3 10 0" fill="none" stroke="#8EA4FF" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/** 점검표와 의사봉(단계 시작 안내 카드 오른쪽). */
export function ClipboardGavel({ width = 150 }: { width?: number }) {
  return (
    <svg width={width} height={width * 0.72} viewBox="0 0 150 108" aria-hidden="true">
      <defs>
        <linearGradient id="cg-board" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#FFFFFF" /><stop offset="1" stopColor="#E8EEFF" /></linearGradient>
        <linearGradient id="cg-gavel" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#2F5BFF" /><stop offset="1" stopColor="#5B7CFF" /></linearGradient>
      </defs>
      <ellipse cx="78" cy="101" rx="56" ry="5" fill="#2F5BFF" opacity=".10" />
      <g transform="rotate(-8 60 52)">
        <rect x="26" y="10" width="64" height="84" rx="8" fill="url(#cg-board)" stroke="#B9C7FF" strokeWidth="1.5" />
        <rect x="44" y="4" width="28" height="12" rx="4" fill="#5B7CFF" />
        {[30, 48, 66].map((y) => (
          <g key={y}>
            <rect x="36" y={y} width="10" height="10" rx="2.5" fill="#fff" stroke="#9FB3FF" strokeWidth="1.3" />
            <path d={`M38.2 ${y + 5.2}l2.2 2.2 4-4.6`} fill="none" stroke="#19A974" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            <rect x="52" y={y + 2} width="28" height="3" rx="1.5" fill="#C9D5FF" />
            <rect x="52" y={y + 7} width="18" height="2.4" rx="1.2" fill="#DCE4FF" />
          </g>
        ))}
      </g>
      <g transform="rotate(-32 112 64)">
        <rect x="88" y="54" width="44" height="18" rx="5" fill="url(#cg-gavel)" />
        <rect x="84" y="52" width="8" height="22" rx="3" fill="#1B2A55" />
        <rect x="128" y="52" width="8" height="22" rx="3" fill="#1B2A55" />
        <rect x="107" y="70" width="6" height="34" rx="3" fill="#8C6A4A" />
      </g>
      <rect x="96" y="92" width="40" height="8" rx="3" fill="#1B2A55" opacity=".85" />
    </svg>
  );
}

/** 사이드바 아래 풍경: 언덕, 깃발, 장병 두 명의 실루엣(옅게). */
export function OutpostScene() {
  return (
    <svg className="sb-scene" viewBox="0 0 240 120" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <defs>
        <linearGradient id="os-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#F8F9FB" stopOpacity="0" /><stop offset="1" stopColor="#E3EAFF" /></linearGradient>
      </defs>
      <rect x="0" y="0" width="240" height="120" fill="url(#os-sky)" />
      <path d="M0 88 Q50 62 104 78 T240 70 V120 H0z" fill="#C9D6FF" opacity=".55" />
      <path d="M0 100 Q70 74 130 92 T240 88 V120 H0z" fill="#9FB3FF" opacity=".55" />
      <g fill="#5B7CFF" opacity=".55">
        {/* 깃발 */}
        <rect x="150" y="38" width="2" height="54" rx="1" />
        <path d="M152 39 q14 -5 24 2 q-10 7 -24 3z" />
        {/* 장병 1 */}
        <circle cx="62" cy="72" r="4" />
        <path d="M57 70.5 q5 -6 10 0z" />
        <path d="M58 77 h8 l1.5 14 h-3 l-1.5 -8 l-1.5 8 h-3z" />
        <rect x="66.5" y="74" width="1.6" height="15" rx=".8" transform="rotate(14 67 81)" />
        {/* 장병 2 */}
        <circle cx="84" cy="75" r="4" />
        <path d="M79 73.5 q5 -6 10 0z" />
        <path d="M80 80 h8 l1.5 13 h-3 l-1.5 -7 l-1.5 7 h-3z" />
      </g>
    </svg>
  );
}

/** 빈 상태: 서식이 아직 없을 때. */
export function EmptyDocs({ width = 140 }: { width?: number }) {
  return (
    <svg width={width} height={width * 0.6} viewBox="0 0 140 84" aria-hidden="true">
      <ellipse cx="70" cy="78" rx="44" ry="4" fill="#2F5BFF" opacity=".08" />
      <rect x="40" y="10" width="44" height="58" rx="6" fill="#fff" stroke="#C9D5FF" strokeWidth="1.5" transform="rotate(-6 62 39)" />
      <rect x="54" y="6" width="44" height="58" rx="6" fill="#F5F8FF" stroke="#9FB3FF" strokeWidth="1.5" />
      <rect x="62" y="18" width="28" height="3" rx="1.5" fill="#C9D5FF" />
      <rect x="62" y="26" width="22" height="3" rx="1.5" fill="#DCE4FF" />
      <rect x="62" y="34" width="26" height="3" rx="1.5" fill="#DCE4FF" />
      <circle cx="96" cy="58" r="11" fill="#fff" stroke="#2F5BFF" strokeWidth="2" />
      <path d="M96 53v6M96 62.5v.01" stroke="#2F5BFF" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}

/** 작은 아이콘(탭·다음 단계 안내). */
const ic = (d: string) => () => (
  <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
);
export const DocIcon = ic('M4.5 2.5h6l3 3v10h-9zM10.5 2.5v3h3M7 9.5h4.5M7 12.5h4.5');
export const ChecklistIcon = ic('M3 3.5h12v11H3zM6 9l2 2 4-4.5');
export const GuideIcon = ic('M2.5 4h4.5a2 2 0 0 1 2 2v9a1.6 1.6 0 0 0-1.6-1.6H2.5zM15.5 4H11a2 2 0 0 0-2 2v9a1.6 1.6 0 0 1 1.6-1.6h4.9z');
export function BulbIcon() {
  return (
    <span className="bulb" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 22 22"><path d="M11 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2V17h5.2v-1.2c0-.8.4-1.5 1-2A6 6 0 0 0 11 3z" fill="#FFD66B" stroke="#E8A33A" strokeWidth="1.2" /><path d="M9 19.5h4" stroke="#E8A33A" strokeWidth="1.4" strokeLinecap="round" /></svg>
    </span>
  );
}

/** 법무관 캐릭터(챗봇 얼굴). 정모와 저울 휘장, 제복 깃. 직접 그린 그림. size 36이면 말풍선 옆 얼굴, 크게 쓰면 시작 안내. */
export function LegalOfficer({ size = 36, ring = true }: { size?: number; ring?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id="lo-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#EAF0FF" /><stop offset="1" stopColor="#D7F3FB" /></linearGradient>
        <linearGradient id="lo-cap" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3E5A45" /><stop offset="1" stopColor="#2C4233" /></linearGradient>
        <clipPath id="lo-clip"><circle cx="32" cy="32" r="32" /></clipPath>
      </defs>
      {ring && <circle cx="32" cy="32" r="32" fill="url(#lo-bg)" />}
      <g clipPath="url(#lo-clip)">
        {/* 제복 */}
        <path d="M10 66c2-12 10-18 22-18s20 6 22 18z" fill="#3E5A45" />
        <path d="M26 48l6 9 6-9" fill="#F7F7F2" />
        <path d="M30.5 52l1.5 9 1.5-9-1.5-2z" fill="#1B2A55" />
        <circle cx="22" cy="55" r="2.2" fill="#E8B64A" />
        <circle cx="42" cy="55" r="2.2" fill="#E8B64A" />
        {/* 목·얼굴 */}
        <rect x="28" y="40" width="8" height="9" rx="3" fill="#F2C9A5" />
        <ellipse cx="32" cy="32" rx="12.5" ry="13.5" fill="#F7D6B8" />
        <ellipse cx="19.8" cy="33" rx="2.2" ry="3.2" fill="#F2C9A5" />
        <ellipse cx="44.2" cy="33" rx="2.2" ry="3.2" fill="#F2C9A5" />
        {/* 머리카락 */}
        <path d="M19.5 28c1-6 6-9 12.5-9s11.5 3 12.5 9c-3-2-7-3-12.5-3s-9.5 1-12.5 3z" fill="#2B2B33" />
        {/* 눈·눈썹·입·볼 */}
        <path d="M24.5 30.5q2.5-1.6 5 0M34.5 30.5q2.5-1.6 5 0" stroke="#2B2B33" strokeWidth="1.4" fill="none" strokeLinecap="round" />
        <ellipse cx="27" cy="34" rx="1.6" ry="1.9" fill="#2B2B33" />
        <ellipse cx="37" cy="34" rx="1.6" ry="1.9" fill="#2B2B33" />
        <circle cx="27.5" cy="33.4" r=".5" fill="#fff" />
        <circle cx="37.5" cy="33.4" r=".5" fill="#fff" />
        <path d="M28.5 39.5q3.5 2.6 7 0" stroke="#C2654D" strokeWidth="1.5" fill="none" strokeLinecap="round" />
        <ellipse cx="23.5" cy="38" rx="2.2" ry="1.3" fill="#F4A9A0" opacity=".55" />
        <ellipse cx="40.5" cy="38" rx="2.2" ry="1.3" fill="#F4A9A0" opacity=".55" />
        {/* 정모 */}
        <path d="M17 22c0-8 7-13 15-13s15 5 15 13z" fill="url(#lo-cap)" />
        <rect x="16" y="20.5" width="32" height="4.5" rx="2" fill="#24372A" />
        <path d="M18 25c4 2.6 24 2.6 28 0l-1.5 2.6c-5 1.8-20 1.8-25 0z" fill="#1E2B22" />
        <rect x="19" y="21.6" width="26" height="1.4" rx=".7" fill="#E8B64A" />
        {/* 저울 휘장 */}
        <circle cx="32" cy="15.5" r="4.2" fill="#E8B64A" />
        <path d="M32 12.6v5.6M29.3 14.3h5.4M29.3 14.3l-1 2.2h2zM34.7 14.3l-1 2.2h2z" stroke="#7A5A12" strokeWidth=".8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}

/** 작은 그림 아이콘(그래픽 카드용). */
export const ShieldIcon = ic('M9 2.5l5.5 2v4.2c0 3.4-2.3 5.8-5.5 6.8-3.2-1-5.5-3.4-5.5-6.8V4.5zM9 6.5v3.2M9 12v.01');
export const SparkIcon = ic('M9 2.5v3M9 12.5v3M2.5 9h3M12.5 9h3M4.4 4.4l2 2M11.6 11.6l2 2M4.4 13.6l2-2M11.6 6.4l2-2');
export const TaskIcons = [
  ic('M9 3a3 3 0 1 1 0 6a3 3 0 0 1 0-6zM3.5 15.5c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5'),
  ic('M4.5 2.5h6l3 3v10h-9zM7 9.5h4.5M7 12.5h4.5'),
  ic('M8 3a5 5 0 1 1 0 10a5 5 0 0 1 0-10zM11.6 11.6l3.4 3.4'),
  ic('M3 15.5h12M5 15.5V8l4-4 4 4v7.5M7.5 15.5v-4h3v4'),
  ic('M3 4.5h12v9H3zM3 4.5l6 5 6-5'),
];
