import { useUi } from '../../lib/store';
import type { AdviceItem, Case, DocEntry, Evaluation, StepInfo } from '../../lib/types';
import { ChecklistIcon, DocIcon, GuideIcon } from '../illustrations';
import { CheckTab, DocsTab, SourcesTab } from './PanelTabs';

export function SidePanel({ c, docs, docsLoading, ev, tab, setTab, footer, advice = [], briefing, precedents, redeliver }: {
  c: Case; docs: DocEntry[] | undefined; docsLoading: boolean; redeliver?: string[]; ev: Evaluation | undefined; advice?: AdviceItem[];
  tab: 'docs' | 'check' | 'src'; setTab: (t: 'docs' | 'check' | 'src') => void; footer: React.ReactNode;
  briefing?: StepInfo['briefing']; precedents?: StepInfo['precedents'];
}) {
  const open = useUi((s) => s.drawerOpen);
  const setDrawer = useUi((s) => s.setDrawer);
  // 아래 서식 단추와 같은 수(조건이 맞지 않아 이 사건에 쓰지 않는 서식은 세지 않음, 2026-12-13 사용자 지적: 3건인데 '서식 5종')
  const usableDocs = (docs ?? []).filter((d) => d.available).length;
  const todoCount =(briefing?.tasks ?? []).filter((t: any) => t.status === 'todo').length + (ev?.needs_confirmation ?? 0);
  return (
    <aside className={'rp card' + (open ? ' open' : '')} aria-label="문서·점검·근거">
      <div className="row" style={{ minHeight: 0 }}>
        {/* 2026-12-02 사용자 의견: 단조로운 글자 탭 대신 색·그림이 있는 카드형 탭(문서=청람, 할 일=호박색, 근거=청록) */}
        <div className="tabs rp-tabs" role="tablist" style={{ flex: 1 }}>
          <button className="tab rt docs" role="tab" aria-selected={tab === 'docs'} onClick={() => setTab('docs')}>
            <span className="rt-ic" aria-hidden="true"><DocIcon /></span>
            <span className="rt-t"><b>문서 초안</b><small>{usableDocs ? `서식 ${usableDocs}종` : '이 단계 서식'}</small></span>
          </button>
          <button className="tab rt check" role="tab" aria-selected={tab === 'check'} onClick={() => setTab('check')}>
            <span className="rt-ic" aria-hidden="true"><ChecklistIcon /></span>
            <span className="rt-t"><b>할 일</b><small>{todoCount > 0 ? `${todoCount}건 남음` : '모두 확인'}</small></span>
            {todoCount > 0 && <span className="cnt" aria-label={`${todoCount}건`}>{todoCount}</span>}
          </button>
          <button className="tab rt src" role="tab" aria-selected={tab === 'src'} onClick={() => setTab('src')}>
            <span className="rt-ic" aria-hidden="true"><GuideIcon /></span>
            <span className="rt-t"><b>근거</b><small>{advice.length > 0 ? `유의사항 ${advice.length}건` : '법령·유의사항'}</small></span>
            {advice.length > 0 && <span className="cnt" aria-label={`${advice.length}건`}>{advice.length}</span>}
          </button>
        </div>
        <button className="btn sm rp-close" aria-label="패널 닫기" onClick={() => setDrawer(false)}>닫기</button>
      </div>
      <div className={'scroll' + (tab === 'docs' ? '' : ' rp-plex')}>
        {tab === 'docs' && <DocsTab c={c} docs={docs} loading={docsLoading} redeliver={redeliver} />}
        {tab === 'check' && <CheckTab briefing={briefing} ev={ev} />}
        {tab === 'src' && <SourcesTab c={c} ev={ev} advice={advice} precedents={precedents} />}
      </div>
      {footer}
    </aside>
  );
}
