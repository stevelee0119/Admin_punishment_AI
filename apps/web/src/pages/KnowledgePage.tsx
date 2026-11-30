import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import type { Article } from '../lib/types';

type TermHint = { term: string; current: string; kind: string; note: string; source: string; review_state: string };
import { Chip, ErrorBanner, Skeleton, reviewLabel } from '../components/ui';

type Doc = { doc_id: string; name: string; kind: string; in_force_as_of: string; promulgation: string; article_count: number;
  package_version: string; review_state: string; notice?: string; url: string };
type Attachment = { id: string; document_name: string; kind: string; number: string; title: string; files: Record<string, string> };
type Mapping = { notice: string; candidates: { d_id: string; title: string; public_forms: string[]; status: string; note?: string }[] };

function kindTone(kind: string): 'brand' | 'w' {
  return /참고|통계/.test(kind) ? 'w' : 'brand';
}

/** /knowledge 법령·서식 (시안 H, PRD §3.7). 원문·시행일·검토 상태·버전을 함께 보여준다. */
export function KnowledgePage() {
  const [tab, setTab] = useState<'law' | 'form'>('law');
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [docFilter, setDocFilter] = useState('');
  const [sel, setSel] = useState<string | null>(null);
  const [openDoc, setOpenDoc] = useState<string | null>(null);  // 목차를 펼친 자료
  const [formInfo, setFormInfo] = useState<Attachment | null>(null);  // 원문 텍스트가 없는 서식
  const toc = useQuery({
    queryKey: ['kn-toc', openDoc], enabled: !!openDoc,
    queryFn: async () => (await invoke<{ id: string; article_locator: string; title: string; chapter: string | null }[]>('knowledge.toc', { params: { docId: openDoc! } })).data,
  });
  const formToc = useQuery({
    queryKey: ['kn-toc', 'FORM_TEXT'], enabled: tab === 'form',
    queryFn: async () => new Set((await invoke<{ id: string }[]>('knowledge.toc', { params: { docId: 'FORM_TEXT' } })).data.map((x) => x.id)),
  });
  const pick = (id: string) => { setFormInfo(null); setSel(id); };
  const docs = useQuery({ queryKey: ['kn-docs'], queryFn: async () => (await invoke<Doc[]>('knowledge.documents')).data });
  const results = useQuery({
    queryKey: ['kn-search', submitted, docFilter],
    enabled: submitted.length > 0,
    queryFn: async () => (await invoke<Article[]>('knowledge.search', { query: { q: submitted, doc_id: docFilter || undefined } })).data,
  });
  // 구법 용어 안내(영창→군기교육 등). 검토 전이면 검색어를 바꾸지 않고 안내만 한다.
  const hints = useQuery({
    queryKey: ['kn-terms', submitted], enabled: submitted.length > 0,
    queryFn: async () => (await invoke<TermHint[]>('knowledge.terms', { query: { q: submitted } })).data,
  });
  const article = useQuery({
    queryKey: ['kn-article', sel],
    enabled: !!sel,
    queryFn: async () => (await invoke<Article>('knowledge.article', { params: { articleId: sel! } })).data,
  });
  const forms = useQuery({
    queryKey: ['kn-forms'], enabled: tab === 'form',
    queryFn: async () => (await invoke<{ attachments: Attachment[]; mapping: Mapping }>('knowledge.forms')).data,
  });
  const a = article.data;

  return (
    <main className="mn">
      <header className="hd"><h1>법령·서식</h1><span className="sp" /></header>
      <div className="bd" style={{ minHeight: 0 }}>
        <div className="card" style={{ flex: 38, display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0, overflow: 'auto' }}>
          <form onSubmit={(e) => { e.preventDefault(); setSubmitted(q.trim()); setTab('law'); }} style={{ display: 'flex', gap: 6 }}>
            <label className="sr-only" htmlFor="kq">조문·서식 검색</label>
            <input id="kq" className="inp" placeholder="조문·서식 검색 (예: 제60조의3, 출석통지서)" value={q} onChange={(e) => setQ(e.target.value)} />
            <button className="btn" type="submit">검색</button>
          </form>
          <label className="sr-only" htmlFor="kdoc">자료 선택</label>
          <select id="kdoc" className="inp" value={docFilter} onChange={(e) => setDocFilter(e.target.value)}>
            <option value="">모든 자료</option>
            {docs.data?.map((d) => <option key={d.doc_id} value={d.doc_id}>{d.name}</option>)}
          </select>
          <div className="tabs" role="tablist">
            <button className="tab" role="tab" aria-selected={tab === 'law'} onClick={() => setTab('law')}>법령·규정</button>
            <button className="tab" role="tab" aria-selected={tab === 'form'} onClick={() => setTab('form')}>서식</button>
          </div>
          {tab === 'law' && (
            <>
              {!submitted && openDoc && (
                <>
                  <div className="row" style={{ minHeight: 0, gap: 6 }}>
                    <button className="btn sm" onClick={() => { setOpenDoc(null); setDocFilter(''); }}>← 자료 목록</button>
                    <b style={{ fontSize: 14 }}>{docs.data?.find((d) => d.doc_id === openDoc)?.name}</b>
                  </div>
                  {toc.isLoading ? <Skeleton /> : toc.isError ? <ErrorBanner error={toc.error} /> : toc.data!.length === 0 ? <p className="nt">이 자료에 들어 있는 조문이 없습니다.</p> :
                    toc.data!.map((r) => (
                      <button key={r.id} className="list-btn" aria-current={sel === r.id} onClick={() => pick(r.id)}>
                        <span><b style={{ fontSize: 14 }}>{r.article_locator}</b> {r.title && <span>{r.title}</span>}{r.chapter && <><br /><span className="nt">{r.chapter}</span></>}</span>
                      </button>
                    ))}
                </>
              )}
              {!submitted && !openDoc && (docs.isLoading ? <Skeleton /> : docs.isError ? <ErrorBanner error={docs.error} /> : (
                docs.data!.length === 0 ? <p className="nt">설치된 자료 패키지가 없습니다.</p> :
                docs.data!.map((d) => (
                  <button key={d.doc_id} className="list-btn" onClick={() => { setDocFilter(d.doc_id); setOpenDoc(d.doc_id); }} aria-current={docFilter === d.doc_id}>
                    <span><b style={{ fontSize: 14 }}>{d.name}</b><br /><span className="nt">{d.kind} · {d.in_force_as_of} · {d.article_count}개</span></span>
                    <Chip tone="w">{reviewLabel(d.review_state)}</Chip>
                  </button>
                ))
              ))}
              {submitted && (hints.data ?? []).map((h) => (
                <div key={h.term} className="banner" role="note" style={{ display: 'block' }}>
                  <p style={{ margin: 0 }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요.
                    {h.review_state !== 'reviewed' && <> <Chip tone="w">법무 검토 전</Chip></>}</p>
                  <p className="nt" style={{ margin: '2px 0' }}>{h.note} 출처: {h.source}</p>
                  <button className="btn sm" onClick={() => { setQ(h.current); setSubmitted(h.current); }}>{h.current}으로 찾기</button>
                </div>
              ))}
              {submitted && (results.isLoading ? <Skeleton /> : results.isError ? <ErrorBanner error={results.error} /> : (
                results.data!.length === 0 ? <p className="nt">검색 결과가 없습니다. 다른 낱말이나 조문 번호로 찾아보세요.</p> :
                results.data!.map((r) => (
                  <button key={r.id} className="list-btn" aria-current={sel === r.id} onClick={() => pick(r.id)}>
                    <span style={{ minWidth: 0 }}>
                      <b style={{ fontSize: 14 }}>{r.document_name} {r.article_locator}</b> {r.title && <span>({r.title})</span>}
                      <br /><span className="nt">{r.snippet}</span>
                    </span>
                    <Chip tone={kindTone(r.document_kind)}>{/참고|통계/.test(r.document_kind) ? '참고' : reviewLabel(r.review_state)}</Chip>
                  </button>
                ))
              ))}
            </>
          )}
          {tab === 'form' && (forms.isLoading ? <Skeleton /> : forms.isError ? <ErrorBanner error={forms.error} /> : (
            <>
              <p className="nt">{forms.data!.mapping.notice}</p>
              {forms.data!.attachments.filter((x) => x.kind === '별지' && (!docFilter || x.id.startsWith(docFilter))).map((x) => {
                const has = formToc.data?.has('FORM_TEXT:' + x.id);
                return (
                  <button key={x.id} className="list-btn" aria-current={sel === 'FORM_TEXT:' + x.id || formInfo?.id === x.id}
                    onClick={() => { if (has) pick('FORM_TEXT:' + x.id); else { setSel(null); setFormInfo(x); } }}>
                    <span><b style={{ fontSize: 14 }}>{x.document_name}</b><br /><span className="nt">{x.kind} {x.number} · {x.title}</span></span>
                    <Chip tone={has ? 'brand' : 'w'}>{has ? '원문 보기' : '원문 텍스트 없음'}</Chip>
                  </button>
                );
              })}
            </>
          ))}
        </div>
        <div className="card" style={{ flex: 62, display: 'flex', flexDirection: 'column', gap: 8, minWidth: 0, overflow: 'auto' }}>
          {!sel && formInfo ? (
            <>
              <h2 style={{ margin: 0, fontSize: 18 }}>{formInfo.document_name} {formInfo.kind} 제{formInfo.number}호</h2>
              <p style={{ margin: 0 }}>{formInfo.title}</p>
              <div className="banner w">이 서식은 공개 원문에서 글자를 추출한 자료가 없어 화면에 원문을 보여 드릴 수 없습니다. 원문은 출처(국가법령정보센터 등)의 첨부 서식 파일에서 확인해 주세요.</div>
            </>
          ) : !sel ? (
            <>
              <h2 style={{ margin: 0, fontSize: 18 }}>자료 안내</h2>
              <p className="nt" style={{ fontSize: 14 }}>
                조문을 검색하거나 서식을 고르면 원문 발췌, 발행기관, 시행일, 검토 상태가 표시됩니다.
                모든 자료는 공개 원문을 수집한 ‘검토 전 원문’이며, 법무 검토를 마치기 전에는 프로그램이 적법 여부를 판단하는 근거로 쓰지 않습니다.
              </p>
              {tab === 'form' && forms.data && (
                <div className="tbl-wrap"><table className="tbl">
                  <thead><tr><th>앱 문서</th><th>공개 서식 후보</th><th>상태</th></tr></thead>
                  <tbody>{forms.data.mapping.candidates.map((c) => (
                    <tr key={c.d_id}><td>{c.d_id} {c.title}</td><td>{c.public_forms.join(', ') || '—'}{c.note && <div className="nt">{c.note}</div>}</td><td>{c.status}</td></tr>
                  ))}</tbody>
                </table></div>
              )}
            </>
          ) : article.isLoading ? <Skeleton lines={6} /> : article.isError ? <ErrorBanner error={article.error} /> : a && (
            <>
              <h2 style={{ margin: 0, fontSize: 18 }}>{a.document_name} {a.article_locator}{a.title ? ` (${a.title})` : ''}</h2>
              <table className="tbl"><tbody>
                <tr><td style={{ width: 160 }}>자료 종류</td><td>{a.document_kind}</td></tr>
                <tr><td>시행일 / 적용 기간</td><td>{a.effective_from || a.effective_to
                  ? `${a.effective_from ?? '—'} ~ ${a.effective_to ?? ''}`
                  : docs.data?.find((d) => d.doc_id === a.doc_id)?.in_force_as_of ?? '자료 기준일 확인'}</td></tr>
                <tr><td>검토 상태 / 패키지</td><td><Chip tone="w">{reviewLabel(a.review_state)}</Chip> {docs.data?.find((d) => d.doc_id === a.doc_id)?.package_version}</td></tr>
                <tr><td>출처</td><td style={{ wordBreak: 'break-all' }}>{a.source_url} (수집 {a.retrieved_at})</td></tr>
              </tbody></table>
              {docs.data?.find((d) => d.doc_id === a.doc_id)?.notice && <div className="banner w">{docs.data.find((d) => d.doc_id === a.doc_id)!.notice}</div>}
              <b>원문 발췌</b>
              <div className="quote">{a.text}</div>
            </>
          )}
        </div>
      </div>
    </main>
  );
}
