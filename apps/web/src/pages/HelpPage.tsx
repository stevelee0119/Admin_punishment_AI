import type { ReactNode } from 'react';
import { LicensesCard } from '../components/LicensesCard';
import { LegalOfficer } from '../components/illustrations';

/** /help 도움말. 2026-12-12 사용자 요청: 실제로 쓰는 데 도움이 되는 내용(대화 요령·한글 수정·한계)을 그림과 함께. */

/** 징계혐의사실 초안이 만들어지는 길(실제 순서라 번호를 붙인다). */
const ROUTE: { title: string; text: string; icon: ReactNode }[] = [
  { title: '말로 답하기', text: '질문에 있었던 일을 그대로 말해요', icon: <IcoChat /> },
  { title: '우측 초안 확인', text: '반영된 글자가 10초 동안 형광으로 보여요', icon: <IcoDoc /> },
  { title: 'AI 문장 정리', text: '1단계 마지막에 문장을 한 번 더 다듬어요', icon: <IcoSpark /> },
  { title: '한글에서 고치기', text: '열어서 고치고 Ctrl+S로 저장해요', icon: <IcoPen /> },
  { title: '이후 단계 문서', text: '고친 내용으로 고지서·의결서가 만들어져요', icon: <IcoStack /> },
];

const TALK: { topic: string; ok: string; hard: string; why: string }[] = [
  { topic: '일시', ok: '2026년 11월 3일 14시경이에요', hard: '지난주 화요일 오후요', why: '연도·날짜를 짐작하지 않아 다시 물어요' },
  { topic: '행위', ok: '후임병 이서현의 뺨을 손바닥으로 2회 때렸어요', hard: '부적절한 언행을 했어요', why: '실제로 한 말·행동을 다시 물어요' },
  { topic: '여러 일', ok: '11월 3일에는 …했고, 11월 5일에는 …했어요', hard: '날짜 없이 여러 일을 이어 말하기', why: '날짜가 없는 일은 언제인지 다시 물어요' },
  { topic: '상대방', ok: '피해자 A(후임 일병)에게', hard: '걔한테요', why: '‘걔’가 그대로 적혀요. 계급·관계로 말해 주세요' },
  { topic: '고치기', ok: '횟수가 2회가 아니라 3회였어요 · ‘손바닥’을 ‘주먹’으로 바꿔 줘', hard: '그거 고쳐 줘', why: '무엇을 무엇으로 바꿀지 없으면 다시 물어요' },
  { topic: '말하다 고치기', ok: '2번이요. 아 아니에요 1번으로 할게요', hard: '6일이요. 아 5일입니다', why: '‘아니에요’ 같은 말 없이 고치면 앞에 말한 값이 적혀요' },
  { topic: '나중에 고치기', ok: '처분일은 2026. 12. 19.로 정정합니다 · 계급은 병장으로 변경', hard: '날짜를 12월 9일로 고쳐 주세요', why: '날짜·장소는 여러 개예요. 항목 이름이 없으면 바꾸지 않고 다시 물어요' },
  { topic: '한꺼번에 적기', ok: '의결요구일 2026. 12. 6., 징계권자 여단장, 위원회 장소 여단 소회의실', hard: '12. 6., 여단장, 소회의실', why: '항목 이름을 앞에 적으면 한 번에 여러 칸에 넣어요. 값만 늘어놓으면 빠지거나 다른 칸에 들어갈 수 있어요' },
  { topic: '모를 때', ok: '모름 · 피해자 A 진술서는 2026년 12월 2일이고 나머지는 몰라요', hard: '원본 가져올게요', why: '찾아보겠다는 말은 적지 않고 다시 물어요. 모르면 ‘모름’이라고 해 주세요' },
  { topic: '질문', ok: '징계시효는 몇 년인가요?', hard: '시효가 어떻게 되는지 좀…', why: '끝을 흐리면 답으로 저장될 수 있어요' },
];

const DEST: { from: string; to: string; tone: 'all' | 'case' | 'doc' | 'file' }[] = [
  { from: '혐의사실 문장', to: '혐의사실 자체가 바뀌어 이후 모든 문서에 쓰여요', tone: 'all' },
  { from: '징계혐의자 계급·성명·소속·직책·군번', to: '사건 정보가 바뀌어 모든 문서에 쓰여요', tone: 'case' },
  { from: '그 밖의 서식 칸', to: '그 문서에만 반영돼요', tone: 'doc' },
  { from: '서식 칸 밖(문구·줄·글자 모양)', to: '저장한 파일을 그 문서로 써요', tone: 'file' },
];

const LIMITS: { icon: ReactNode; text: string }[] = [
  { icon: <IcoEar />, text: '대화 인식은 완벽하지 않아요. 일부러 까다롭게 만든 시험 문장은 열 개 중 두 개쯤을 놓치거나 다른 칸에 넣었어요. 반영 알림과 우측 초안을 그때그때 확인해 주세요.' },
  { icon: <IcoSpark />, text: 'AI가 정리한 문장과 ‘AI 설명’은 틀릴 수 있어요. 일시·숫자·사람이 바뀌지 않았는지, 조문 원문과 맞는지 확인하세요.' },
  { icon: <IcoList />, text: '의무 조항·징계건명은 추천 후보예요. 적용 여부는 담당자가 정해요.' },
  { icon: <IcoScale />, text: '징계시효·징계권자·통지 기한·위원회 구성과 출석·적법성심사·처분 기간은 군 법무관 검토를 받은 기준으로 계산해 ‘확인됨·미충족·확인 필요’로 보여 줘요. 처분 수위(양정)와 ‘부득이한 경우’ 같은 판단은 하지 않고, ‘미충족’이어도 다음 단계로 갈 수는 있으니 조문과 함께 확인하세요.' },
  { icon: <IcoDoc />, text: '만든 문서는 초안이에요. ‘작성 완료’는 필수값이 채워졌다는 뜻이지 결재·교부가 끝났다는 뜻이 아니에요.' },
];

const HOW: { what: string; how: string }[] = [
  { what: '말 읽기', how: '입력한 말에서 어느 칸의 내용인지를 AI가 고르고, 값은 입력한 말에 글자 그대로 있는 구절만 써요. 말에 없는 날짜·숫자·사람은 넣지 않아요.' },
  { what: '혐의사실 문장 정리', how: '규칙이 만든 문장을 AI가 다듬어요. 날짜·숫자·인용한 말이 바뀌거나 부정이 뒤집히거나 없는 내용이 더해지면 버리고 처음 문장을 써요.' },
  { what: '의무 조항·징계건명 추천', how: '사실 문장을 보고 군인복무기본법 조문 목록과 훈령 별표 7·8의 공식 건명 목록 안에서만 골라요. 목록 밖의 답은 버리고, 규칙이 찾은 후보와 합쳐 보여 줘요.' },
  { what: '규정 질문의 강조와 AI 설명', how: '낱말·의미 검색으로 찾은 조문 원문에서 답이 되는 문장을 고르고, 그 원문만 근거로 설명을 써요. 원문에 없는 숫자·조문 번호·단정이 있으면 설명을 숨겨요.' },
  { what: '달라진 점 반영(4단계)', how: '어느 구절을 무엇으로 고칠지 AI가 읽고, 옛 구절이 기록에 있고 새 구절이 입력한 말에 있을 때만 고쳐요.' },
];

export function HelpPage() {
  return (
    <main className="mn hp">
      <header className="hd"><h1>도움말</h1><span className="sp" /></header>

      <section className="card hp-hero" aria-labelledby="hp-route">
        <div className="hp-hero-head">
          <h2 id="hp-route">징계혐의사실 초안은 이렇게 만들어져요</h2>
          <p>질문에 답하는 것만으로 완성하지 않아도 돼요. 어색한 곳은 말로 고치거나 한글에서 직접 고치면 돼요.</p>
        </div>
        <ol className="hp-route">
          {ROUTE.map((r, i) => (
            <li key={r.title}>
              <span className="hp-pin" aria-hidden="true">{r.icon}<b>{i + 1}</b></span>
              <strong>{r.title}</strong>
              <span>{r.text}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="card" aria-labelledby="hp-talk">
        <div className="hp-sec-head">
          <LegalOfficer size={44} />
          <div>
            <h2 id="hp-talk">이렇게 말하면 잘 알아들어요</h2>
            <p>한 번에 한 가지를, 있었던 일 그대로. 말한 내용은 확인 없이 바로 반영되고 ‘취소해 주세요’로 되돌려요. AI가 읽는 동안 잘못 보낸 것을 알았으면 보내기 자리의 ‘멈추기’를 누르세요. 저장하지 않고 쓴 글은 입력창에 남아요.</p>
          </div>
        </div>
        <div className="hp-talk">
          {TALK.map((t) => (
            <div className="hp-pair" key={t.topic}>
              <span className="hp-topic">{t.topic}</span>
              <p className="hp-bubble ok"><IcoCheck />{t.ok}</p>
              <p className="hp-bubble hard"><IcoWarn />{t.hard}<small>{t.why}</small></p>
            </div>
          ))}
        </div>
        <p className="hp-foot">‘만약 …라면’처럼 가정하는 말은 질문으로 보고 사건 정보를 바꾸지 않아요. ‘잠깐만요’는 저장하지 않고 기다려요. 추천 목록은 숫자 ‘1’만 말해도 골라져요. 답을 알아듣지 못한 질문은 두 번까지만 묻고 ‘모름’(확인 필요)으로 둔 뒤 넘어가요(있었던 일을 묻는 첫 질문은 빼고).</p>
      </section>

      <div className="g2">
        <section className="card" aria-labelledby="hp-hangul">
          <h2 id="hp-hangul" className="hp-h2">한글에서 고쳐 저장하면</h2>
          <p className="hp-lead">우측 문서의 ‘한글에서 수정’으로 열어 고친 뒤 <kbd>Ctrl</kbd>+<kbd>S</kbd>. 몇 초 안에 이렇게 나눠 반영돼요.</p>
          <div className="hp-dest">
            <HangulFile />
            <ul>
              {DEST.map((d) => (
                <li key={d.from} className={`t-${d.tone}`}>
                  <b>{d.from}</b>
                  <span>{d.to}</span>
                </li>
              ))}
            </ul>
          </div>
          <p className="hp-foot">혐의사실 문장을 직접 고친 뒤 일시·장소 등을 고쳐 말하면 그 문장의 옛 값도 함께 바꿔요. 바꿀 자리를 정하지 못하면 물어보고, 남은 차이는 ‘작성 완료’를 누를 때 알려요.</p>
          <p className="hp-foot">사건 정보가 바뀌면 새 초안이 보이고, ‘한글 수정본 계속 쓰기’로 되살릴 수 있어요. 프로그램을 끈 동안 저장한 것은 그사이 사건 정보가 바뀌지 않았으면 다음에 그 사건을 열 때 반영돼요. ‘다른 이름으로 저장’한 파일은 반영되지 않아요.</p>
        </section>

        <section className="card" aria-labelledby="hp-limit">
          <h2 id="hp-limit" className="hp-h2">프로그램이 못 하는 것 — 직접 확인해 주세요</h2>
          <ul className="hp-limits">
            {LIMITS.map((l, i) => <li key={i}><span aria-hidden="true">{l.icon}</span>{l.text}</li>)}
          </ul>
        </section>
      </div>

      {/* AI가 결과를 만드는 기준과 방식(2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 4-4-b) */}
      <section className="card" aria-labelledby="hp-how">
        <h2 id="hp-how" className="hp-h2">AI는 이렇게 결과를 만들어요</h2>
        <p className="hp-lead">이 프로그램의 AI는 이 PC 안에서 실행되는 언어 모델이에요. 확정되거나 검증된 사실을 꺼내 오는 것이 아니라, 배운 글의 통계적 경향으로 그럴듯한 답을 추론해요. 그래서 같은 말에도 결과가 달라지거나 틀릴 수 있고, 프로그램이 결과를 아래처럼 검사한 뒤에만 써요.</p>
        <ul className="hp-how">
          {HOW.map((h) => <li key={h.what}><b>{h.what}</b><span>{h.how}</span></li>)}
        </ul>
        <p className="hp-foot">AI가 만든 것에는 ‘AI 설명’, ‘AI 추천 포함’, 초안의 ‘AI가 정리한 문장’ 표시가 붙어요. 조문 원문·사용자 확인 해석·규칙이 계산한 안내와 구분해 보세요. AI를 쓰고 싶지 않으면 ‘설정 › AI·PC 사양’에서 끌 수 있어요.</p>
      </section>

      <div className="g2">
        <section className="card">
          <h2 className="hp-h2">근거 자료와 규정 질문</h2>
          <p className="hp-lead">규정을 물으면 조문 원문을 찾아 보여 주고 답이 되는 문장을 강조해요. 법률·대통령령·국방부령·훈령은 효력이 서로 다르고, 편람·교재 같은 참고자료는 근거 법령이 아니라고 표시해요. 법령 없이 교재만 찾았는데 그 대목에 답이 없다고 AI가 보면, 대목을 접어 두고 질문을 바꿔 물어 달라고 해요.</p>
          <h2 className="hp-h2">새 판 설치</h2>
          <p className="hp-lead">부대 업데이트 서버가 정해져 있으면 새 판을 스스로 받아 둬요. 준비되면 화면 위에 알리고, 프로그램을 끄거나 켤 때 물어본 뒤 설치해요(1분쯤). 바뀐 내용은 먼저 백업해요. 미루고 계속 써도 돼요. 법령·자료만 바뀌면 설치 없이 다음에 잠금을 풀 때 바뀌어요. 이 PC의 정보나 사건 내용은 서버로 보내지 않아요. 상태는 ‘설정 › 업데이트’에서 볼 수 있어요.</p>
          <h2 className="hp-h2">사양과 지원 정보</h2>
          <p className="hp-lead">인터넷 없이 동작해요. 권장 사양은 AVX2 지원 CPU, 4코어 이상, 메모리 16GB, 여유 공간 15GB, Windows 11 64비트예요. 이 PC의 점검 결과는 ‘설정 › AI·PC 사양’에서 볼 수 있어요.</p>
        </section>
        <LicensesCard />
      </div>
    </main>
  );
}

/* ---------- 그림(직접 그린 SVG, 외부 그림 없음) ---------- */

function Svg({ children }: { children: ReactNode }) {
  return <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{children}</svg>;
}
function IcoChat() { return <Svg><path d="M4 5h16v11H9l-4 3v-3H4z" /><path d="M8 9.5h8M8 12.5h5" /></Svg>; }
function IcoDoc() { return <Svg><path d="M6 3h9l3 3v15H6z" /><path d="M15 3v3h3M9 10h6M9 13h6M9 16h4" /></Svg>; }
function IcoSpark() { return <Svg><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /><path d="M18.5 16.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z" /></Svg>; }
function IcoPen() { return <Svg><path d="M4 20l1-4L16 5l3 3L8 19z" /><path d="M14 7l3 3" /></Svg>; }
function IcoStack() { return <Svg><path d="M8 3h9l2 2v12H8z" /><path d="M5 7v14h11" /><path d="M11 9h5M11 12h5" /></Svg>; }
function IcoEar() { return <Svg><path d="M7 10a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-6 0" /><path d="M10 10a2 2 0 0 1 4 0" /></Svg>; }
function IcoList() { return <Svg><path d="M9 6h11M9 12h11M9 18h11" /><circle cx="4.5" cy="6" r="1" /><circle cx="4.5" cy="12" r="1" /><circle cx="4.5" cy="18" r="1" /></Svg>; }
function IcoScale() { return <Svg><path d="M12 4v16M7 20h10M5 7h14" /><path d="M5 7l-3 6a3 3 0 0 0 6 0zM19 7l-3 6a3 3 0 0 0 6 0z" /></Svg>; }
function IcoCheck() { return <svg viewBox="0 0 20 20" width="16" height="16" role="img" aria-label="잘 알아듣는 말"><circle cx="10" cy="10" r="9" fill="var(--ok)" /><path d="M6 10.2l2.7 2.6L14 7.5" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>; }
function IcoWarn() { return <svg viewBox="0 0 20 20" width="16" height="16" role="img" aria-label="어려워하는 말"><path d="M10 2l9 16H1z" fill="#E7A530" /><path d="M10 8v4.5M10 15.2v.1" stroke="#fff" strokeWidth="2" strokeLinecap="round" /></svg>; }

/** 한글 파일 한 장(형광 줄 = 고친 곳)에서 저장 확인 표시까지. */
function HangulFile() {
  return (
    <svg className="hp-file" viewBox="0 0 120 150" aria-hidden="true">
      <path d="M14 8h66l26 26v108H14z" fill="#fff" stroke="var(--brand-strong)" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M80 8v26h26" fill="var(--signal-tint)" stroke="var(--brand-strong)" strokeWidth="2.5" strokeLinejoin="round" />
      <rect x="26" y="22" width="40" height="18" rx="4" fill="var(--brand)" />
      <text x="46" y="35.5" textAnchor="middle" fontSize="11" fontWeight="700" fill="#fff">HWPX</text>
      <rect x="26" y="52" width="68" height="9" rx="2" fill="#FFE27A" />
      <rect x="26" y="68" width="40" height="7" rx="2" fill="var(--signal-tint)" stroke="var(--brand)" strokeWidth="1" />
      <rect x="70" y="68" width="24" height="7" rx="2" fill="var(--line)" />
      <rect x="26" y="83" width="68" height="5" rx="2" fill="var(--line)" />
      <rect x="26" y="94" width="56" height="5" rx="2" fill="var(--line)" />
      <rect x="26" y="105" width="62" height="5" rx="2" fill="var(--line)" />
      <circle cx="98" cy="128" r="14" fill="var(--ok)" />
      <path d="M91 128l5 5 9-10" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
