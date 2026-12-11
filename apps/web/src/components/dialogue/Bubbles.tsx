import type { ReactNode } from 'react';
import type { AdviceItem } from '../../lib/types';
import { Chip } from '../ui';
import { LegalOfficer, ShieldIcon } from '../illustrations';
import { ArticleRefs } from '../knowledge/ArticleRefs';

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
          <ArticleRefs refs={a.sources} tail={<Chip>법령 원문</Chip>} />
        </div>
      </div>
    </BotSay>
  );
}
