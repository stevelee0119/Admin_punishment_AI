import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { DocReader } from '../components/knowledge/DocReader';
import { FormReader } from '../components/knowledge/FormReader';
import { DocList, FormList, SearchResults } from '../components/knowledge/KnowledgeLists';
import type { Attachment, Doc } from '../components/knowledge/types';
import { useOpenTabs } from '../components/knowledge/useOpenTabs';
import '../styles/forms.css';
import '../components/knowledge/knowledge.css';

/** /knowledge 법령·서식 (2026-12-02 사용자 요청): 왼쪽은 자료 목록, 이름을 누르면 오른쪽 탭에서 자료 전체를 바로 본다.
 *  법령·규정은 전문(국가법령정보센터 모양), 서식·별표는 원본(HWPX는 앱이 그림, 없으면 공포된 PDF를 쪽마다 그림)을 보인다.
 *  법률·대통령령·국방부령·훈령은 공포된 원문이라 '검토 전' 표시 없이 종류만 보인다. 편람·통계·도로교통법은 참고 자료라 목록에 없다. */
export function KnowledgePage() {
  const [tab, setTab] = useState<'law' | 'form'>('law');
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const { tabs, active, setActive, open, close, cur } = useOpenTabs();

  const docs = useQuery({ queryKey: ['kn-docs'], queryFn: async () => (await invoke<Doc[]>('knowledge.documents')).data });
  const forms = useQuery({
    queryKey: ['kn-forms'], enabled: tab === 'form',
    queryFn: async () => (await invoke<{ attachments: Attachment[] }>('knowledge.forms')).data,
  });

  return (
    <main className="mn kn">
      <header className="hd"><h1>법령·서식</h1><span className="nt">자료 이름을 누르면 오른쪽에서 바로 열립니다. 징계 업무의 근거 법령·규정(공포된 원문)과 그 서식·별표입니다.</span></header>
      <div className="bd kn-bd">
        <aside className="card kn-list" aria-label="자료 목록">
          <form onSubmit={(e) => { e.preventDefault(); setSubmitted(q.trim()); setTab('law'); }} className="kn-search">
            <label className="sr-only" htmlFor="kq">조문 검색</label>
            <input id="kq" className="inp" placeholder="조문 검색 (예: 제60조의3, 출석통지서)" value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setSubmitted(''); }} />
            <button className="btn" type="submit">검색</button>
          </form>
          <div className="tabs" role="tablist">
            <button className="tab" role="tab" aria-selected={tab === 'law'} onClick={() => setTab('law')}>법령·규정</button>
            <button className="tab" role="tab" aria-selected={tab === 'form'} onClick={() => setTab('form')}>서식·별표</button>
          </div>
          <div className="kn-scroll">
            {tab === 'law' && submitted && <SearchResults submitted={submitted} open={open} onSearch={(v) => { setQ(v); setSubmitted(v); }} />}
            {tab === 'law' && !submitted && <DocList docs={docs} cur={cur} open={open} />}
            {tab === 'form' && <FormList forms={forms} docs={docs.data} cur={cur} open={open} />}
          </div>
        </aside>

        <section className="card kn-view" aria-label="자료 보기">
          {tabs.length > 0 && (
            <div className="kn-tabs" role="tablist" aria-label="열린 자료">
              {tabs.map((t) => (
                <div key={t.key} className={'kn-tab' + (t.key === active ? ' on' : '')}>
                  <button role="tab" aria-selected={t.key === active} onClick={() => setActive(t.key)} title={t.label}>
                    <span className={'kn-k ' + t.kind}>{t.kind === 'doc' ? '법령' : t.label.startsWith('별표') ? '별표' : '서식'}</span>{t.label}
                  </button>
                  <button className="kn-x" aria-label={`${t.label} 닫기`} onClick={() => close(t.key)}>×</button>
                </div>
              ))}
            </div>
          )}
          <div className="kn-body">
            {!cur ? (
              <div className="kn-empty">
                <h2>자료 보기</h2>
                <p className="nt">왼쪽 목록에서 법령·규정이나 서식·별표 이름을 누르면 여기에서 바로 열립니다. 여러 자료를 탭으로 열어 두고 오갈 수 있어요.</p>
                <p className="nt">법률·대통령령·국방부령·훈령은 국가법령정보센터에 공포된 원문을 그대로 담았습니다. 서식·별표는 공포된 원본 파일 모양 그대로 보여 줍니다.</p>
              </div>
            ) : cur.kind === 'doc' ? (
              <DocReader key={cur.key} docId={cur.id} focus={cur.focus} doc={docs.data?.find((d) => d.doc_id === cur.id)}
                onOpenForm={(id, label) => open({ kind: 'form', id, label })} />
            ) : (
              <FormReader key={cur.key} formId={cur.id} att={forms.data?.attachments.find((a) => a.id === cur.id)} />
            )}
          </div>
        </section>
      </div>
    </main>
  );
}
