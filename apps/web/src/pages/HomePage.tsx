import { useNavigate } from 'react-router-dom';
import { ErrorBanner } from '../components/ui';
import { useCreateCase } from '../components/AppShell';
import { MinimumSpecNotice } from '../components/settings/SystemCard';
import { LegalOfficer } from '../components/illustrations';
import { BookIcon, ClockIcon, ListIcon, Plus, Warn } from '../components/icons';
import { useAuthStatus } from '../lib/auth';

/** /home 시작 화면 (시안 C, 의견 1). 사건 명단을 자동으로 펼치지 않는다.
 *  2026-12-02 정돈: AI 업무 도구의 시작 화면처럼 '무엇을 할지'를 고르는 카드 4개 + 사용 전 확인을 한 줄 안내로. */
export function HomePage() {
  const nav = useNavigate();
  const create = useCreateCase();
  const method = useAuthStatus().data?.recovery_method;
  const acts = [
    { key: 'new', icon: <Plus />, title: '새 사건 시작', desc: '대화로 사건 정보를 말하면 1~10단계 서식 초안을 채워 드려요.', primary: true, go: () => create.mutate() },
    { key: 'cases', icon: <ListIcon />, title: '저장된 사건 열기', desc: '진행 중인 사건을 이어서 처리합니다.', go: () => nav('/cases') },
    { key: 'rules', icon: <BookIcon />, title: '법령·서식 찾아보기', desc: '징계 관련 법령·훈령 원문과 별지 서식을 확인합니다.', go: () => nav('/knowledge') },
    { key: 'due', icon: <ClockIcon />, title: '기한·확인사항', desc: '사건별로 다가오는 기한과 확인할 일을 모아 봅니다.', go: () => nav('/reminders') },
  ];
  return (
    <main className="mn home">
      <section className="home-hero">
        <LegalOfficer size={72} />
        <div>
          <h1>무엇을 도와드릴까요?</h1>
          <p>병 징계 사건을 대화로 정리하고, 국방부 징계업무처리 훈령 별지 서식으로 초안을 만듭니다.</p>
        </div>
      </section>
      {method && method !== 'questions' && (
        <div className="card w-t" role="status" style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <Warn /> 본인 확인 질문이 아직 없어요. 등록해 두면 비밀번호를 잊었을 때 질문에 답해 다시 정할 수 있어요.
          <button className="btn sm" onClick={() => nav('/settings?sec=' + encodeURIComponent('비밀번호·본인 확인'))}>질문 등록하기</button>
        </div>
      )}
      <section className="home-acts" aria-label="시작하기">
        {acts.map((a) => (
          <button key={a.key} type="button" className={'home-act' + (a.primary ? ' pri' : '')} disabled={a.key === 'new' && create.isPending} onClick={a.go}>
            <span className="ha-ic" aria-hidden="true">{a.icon}</span>
            <b>{a.title}</b>
            <span className="ha-d">{a.desc}</span>
          </button>
        ))}
      </section>
      {create.error ? <ErrorBanner error={create.error} /> : null}
      <MinimumSpecNotice />
      <section className="home-note" aria-label="사용 전 확인">
        <b>사용 전 확인</b>
        <ul>
          <li>대화 정리·문장 다듬기·추천·규정 설명에 AI를 사용합니다. AI는 틀릴 수 있으니 반영 내용과 조문 원문을 확인하세요.</li>
          <li>개인정보와 사건 내용은 이 PC의 암호화 저장소에만 보관됩니다.</li>
          <li>피해자 이름·연락처는 입력하지 않습니다.</li>
          <li>화면의 안내와 초안은 업무 보조이며, 최종 판단은 사용자의 책임입니다.</li>
        </ul>
      </section>
    </main>
  );
}
