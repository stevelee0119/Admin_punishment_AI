import type { ReactNode } from 'react';
import type { AdviceItem } from '../../lib/types';
import { Chip } from '../ui';
import { LegalOfficer, ShieldIcon } from '../illustrations';

/** 챗봇 아바타(자체 제작 중립 아이콘, PRD §3.2: 장식은 선택이며 외부 자산을 쓰지 않음). */
export function BotAvatar() {
  return (
    <span className="avatar bot-av" aria-hidden="true">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
        <rect x="4" y="7" width="16" height="12" rx="5" /><path d="M12 3v4M9 12.5h.01M15 12.5h.01M9.5 16h5" />
      </svg>
    </span>
  );
}

export function UserAvatar() {
  return (
    <span className="avatar user-av" aria-hidden="true">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7z" /></svg>
    </span>
  );
}

/** 챗봇 말풍선. 법무관 캐릭터 얼굴을 옆에 둔다. cont: 바로 앞도 챗봇 말이면 얼굴을 생략해 한 사람이 이어 말하는 것처럼 묶는다. */
export function BotSay({ children, num, wide, cont, tone }: { children: ReactNode; num?: number; wide?: boolean; cont?: boolean; tone?: 'ask' | 'ok' | 'advice' | 'intro' }) {
  return (
    <div className={'bot-row' + (cont ? ' cont' : '')}>
      {cont ? <span className="avatar-gap" aria-hidden="true" /> : <span className="officer"><LegalOfficer size={38} /></span>}
      <div className={'bot-bubble' + (wide ? ' wide' : '') + (tone ? ' ' + tone : '')}>
        {num ? <span className="qnum" aria-label={`질문 ${num}`}>{num}</span> : null}
        {children}
      </div>
    </div>
  );
}

/** 챗봇이 답을 쓰는 중임을 보여 준다(대화가 이어지는 느낌, 화면 낭독기에는 상태로 알림). */
export function BotTyping() {
  return (
    <div className="bot-row">
      <span className="officer"><LegalOfficer size={38} /></span>
      <div className="bot-bubble typing" role="status" aria-label="답을 정리하는 중"><i /><i /><i /></div>
    </div>
  );
}

export function UserSay({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="user-row">
      <div className="me">{children}{action && <div style={{ marginTop: 4, textAlign: 'right' }}>{action}</div>}</div>
    </div>
  );
}

/** 절차별 유의사항을 챗봇이 조언한다. 근거 조문을 함께 밝힌다(공포된 법령은 검토 전 표시를 하지 않음, 2026-12-02 사용자 의견). */
export function AdviceSay({ a, cont }: { a: AdviceItem; cont?: boolean }) {
  return (
    <BotSay cont={cont} tone="advice">
      <div className="advice-card">
        <span className={'adv-ic' + (a.level === 'caution' ? ' caution' : '')}><ShieldIcon /></span>
        <div>
          <div className="adv-head"><span className="adv-tag">유의사항</span><b>{a.title}</b></div>
          <p className="adv-text">{a.text}</p>
          {a.sources.length > 0 && (
            <div className="adv-src">
              {a.sources.map((s) => <span key={s.id} className="src-pill">{s.document_name} {s.article_locator}</span>)}
              <Chip>법령 원문</Chip>
            </div>
          )}
        </div>
      </div>
    </BotSay>
  );
}
