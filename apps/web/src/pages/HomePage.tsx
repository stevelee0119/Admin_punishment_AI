import { useNavigate } from 'react-router-dom';
import { Emblem } from '../components/icons';
import { ErrorBanner } from '../components/ui';
import { useCreateCase } from '../components/AppShell';
import { MinimumSpecNotice } from '../components/settings/DataSections';

/** /home 시작 안내 (시안 C, 의견 1). 사건 명단을 자동으로 펼치지 않는다. */
export function HomePage() {
  const nav = useNavigate();
  const create = useCreateCase();
  return (
    <main className="mn cc" style={{ flexDirection: 'column', gap: 16 }}>
      <Emblem />
      <h1 style={{ margin: 0 }}>징계업무 보조 AI</h1>
      <p className="nt" style={{ fontSize: 15 }}>채팅으로 사건정보를 정리하면 누락 항목과 근거를 안내하고 HWPX 초안을 만듭니다.</p>
      <div className="card" style={{ width: 'min(560px, 100%)' }}>
        <b>사용 전 확인해 주세요</b>
        <ul className="nt" style={{ fontSize: 14, paddingLeft: 18, margin: '6px 0 0' }}>
          <li>개인정보와 사건 내용은 이 PC의 암호화 저장소에만 보관됩니다.</li>
          <li>피해자 이름·연락처는 입력하지 않습니다.</li>
          <li>화면의 안내와 초안은 업무 보조이며, 최종 판단은 사용자의 책임입니다.</li>
        </ul>
      </div>
      <MinimumSpecNotice />
      {create.error ? <ErrorBanner error={create.error} /> : null}
      <div style={{ display: 'flex', gap: 10 }}>
        <button className="btn pri lg" disabled={create.isPending} onClick={() => create.mutate()}>새 사건 시작</button>
        <button className="btn lg" onClick={() => nav('/cases')}>저장된 사건 열기</button>
      </div>
    </main>
  );
}
