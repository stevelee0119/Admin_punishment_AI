import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import type { Article } from '../lib/types';
import { Chip, ErrorBanner, Skeleton, reviewLabel } from '../components/ui';
import { HwpxPage } from '../components/forms/HwpxPage';
import type { Layout } from '../components/forms/hwpxStyle';
import '../styles/forms.css';

type TermHint = { term: string; current: string; kind: string; note: string; source: string; review_state: string };
type Doc = { doc_id: string; name: string; kind: string; in_force_as_of: string; promulgation: string; article_count: number;
  package_version: string; review_state: string; notice?: string; url: string };
type Attachment = { id: string; doc_id: string; document_name: string; kind: string; number: string; title: string; files: Record<string, string> };
type FullArticle = Article & { text: string };
/** 오른쪽에 열린 자료 탭: 법령·규정 전문 또는 서식 원본 */
type Open = { key: string; kind: 'doc' | 'form'; id: string; label: string; focus?: string };

const MAX_TABS = 6;
const cleanTitle = (t: string) => t.replace(/\s*\[!\[.*$/, '').trim();

function kindTone(kind: string): 'brand' | 'w' {
  return /참고|통계/.test(kind) ? 'w' : 'brand';
}

/** /knowledge 법령·서식 (2026-12-02 사용자 요청): 왼쪽은 자료 목록, 이름을 누르면 오른쪽 탭에서 자료 전체를 바로 본다.
 *  법령·규정은 전문(조문 순서대로), 서식은 원본 HWPX를 화면에 그대로 그린다. 모든 자료는 검토 전 원문이다. */
export function KnowledgePage() {
  const [tab, setTab] = useState<'law' | 'form'>('law');
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [tabs, setTabs] = useState<Open[]>([]);
  const [active, setActive] = useState<string | null>(null);

  const docs = useQuery({ queryKey: ['kn-docs'], queryFn: async () => (await invoke<Doc[]>('knowledge.documents')).data });
  const results = useQuery({
    queryKey: ['kn-search', submitted], enabled: submitted.length > 0,
    queryFn: async () => (await invoke<Article[]>('knowledge.search', { query: { q: submitted } })).data,
  });
  // 구법 용어 안내(영창→군기교육 등). 검토 전이면 검색어를 바꾸지 않고 안내만 한다.
  const hints = useQuery({
    queryKey: ['kn-terms', submitted], enabled: submitted.length > 0,
    queryFn: async () => (await invoke<TermHint[]>('knowledge.terms', { query: { q: submitted } })).data,
  });
  const forms = useQuery({
    queryKey: ['kn-forms'], enabled: tab === 'form',
    queryFn: async () => (await invoke<{ attachments: Attachment[] }>('knowledge.forms')).data,
  });

  function open(o: Omit<Open, 'key'>) {
    const key = `${o.kind}:${o.id}`;
    setTabs((cur) => {
      const has = cur.find((t) => t.key === key);
      if (has) return cur.map((t) => (t.key === key ? { ...t, focus: o.focus } : t));
      const next = [...cur, { ...o, key }];
      return next.length > MAX_TABS ? next.slice(next.length - MAX_TABS) : next;
    });
    setActive(key);
  }
  function close(key: string) {
    setTabs((cur) => {
      const i = cur.findIndex((t) => t.key === key);
      const next = cur.filter((t) => t.key !== key);
      if (active === key) setActive(next[Math.max(0, i - 1)]?.key ?? null);
      return next;
    });
  }
  const cur = tabs.find((t) => t.key === active) ?? null;
  const formGroups = (forms.data?.attachments ?? []).filter((x) => x.kind === '별지').reduce<Record<string, Attachment[]>>((g, x) => {
    (g[x.document_name] ||= []).push(x); return g;
  }, {});

  return (
    <main className="mn kn">
      <header className="hd"><h1>법령·서식</h1><span className="nt">자료 이름을 누르면 오른쪽에서 바로 열립니다. 모든 자료는 법무 검토 전 공개 원문입니다.</span></header>
      <div className="bd kn-bd">
        <aside className="card kn-list" aria-label="자료 목록">
          <form onSubmit={(e) => { e.preventDefault(); setSubmitted(q.trim()); setTab('law'); }} className="kn-search">
            <label className="sr-only" htmlFor="kq">조문 검색</label>
            <input id="kq" className="inp" placeholder="조문 검색 (예: 제60조의3, 출석통지서)" value={q} onChange={(e) => { setQ(e.target.value); if (!e.target.value) setSubmitted(''); }} />
            <button className="btn" type="submit">검색</button>
          </form>
          <div className="tabs" role="tablist">
            <button className="tab" role="tab" aria-selected={tab === 'law'} onClick={() => setTab('law')}>법령·규정</button>
            <button className="tab" role="tab" aria-selected={tab === 'form'} onClick={() => setTab('form')}>서식</button>
          </div>
          <div className="kn-scroll">
            {tab === 'law' && submitted && (
              <>
                <div className="row kn-res-head"><b>‘{submitted}’ 검색 결과</b><span className="sp" />
                  <button className="btn sm plain" onClick={() => { setQ(''); setSubmitted(''); }}>목록으로</button></div>
                {(hints.data ?? []).map((h) => (
                  <div key={h.term} className="banner" role="note" style={{ display: 'block' }}>
                    <p style={{ margin: 0 }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요.
                      {h.review_state !== 'reviewed' && <> <Chip tone="w">법무 검토 전</Chip></>}</p>
                    <p className="nt" style={{ margin: '2px 0' }}>{h.note} 출처: {h.source}</p>
                    <button className="btn sm" onClick={() => { setQ(h.current); setSubmitted(h.current); }}>{h.current}으로 찾기</button>
                  </div>
                ))}
                {results.isLoading ? <Skeleton /> : results.isError ? <ErrorBanner error={results.error} /> : results.data!.length === 0
                  ? <p className="nt">검색 결과가 없습니다. 다른 낱말이나 조문 번호로 찾아보세요.</p>
                  : results.data!.map((r) => (
                    <button key={r.id} className="list-btn" onClick={() => open({ kind: 'doc', id: r.doc_id, label: r.document_name, focus: r.id })}>
                      <span style={{ minWidth: 0 }}>
                        <b style={{ fontSize: 14 }}>{r.document_name} {r.article_locator}</b> {r.title && <span>({r.title})</span>}
                        <br /><span className="nt">{r.snippet}</span>
                      </span>
                      <Chip tone={kindTone(r.document_kind)}>{/참고|통계/.test(r.document_kind) ? '참고' : reviewLabel(r.review_state)}</Chip>
                    </button>
                  ))}
              </>
            )}
            {tab === 'law' && !submitted && (docs.isLoading ? <Skeleton /> : docs.isError ? <ErrorBanner error={docs.error} /> : (
              docs.data!.length === 0 ? <p className="nt">설치된 자료 패키지가 없습니다.</p> :
              docs.data!.filter((d) => d.doc_id !== 'FORM_TEXT').map((d) => (
                <button key={d.doc_id} className="list-btn" aria-current={cur?.kind === 'doc' && cur.id === d.doc_id}
                  onClick={() => open({ kind: 'doc', id: d.doc_id, label: d.name })}>
                  <span><b style={{ fontSize: 14 }}>{d.name}</b><br /><span className="nt">{d.kind} · {d.in_force_as_of} · {d.article_count}개</span></span>
                  <Chip tone={kindTone(d.kind)}>{/참고|통계/.test(d.kind) ? '참고' : reviewLabel(d.review_state)}</Chip>
                </button>
              ))
            ))}
            {tab === 'form' && (forms.isLoading ? <Skeleton /> : forms.isError ? <ErrorBanner error={forms.error} /> : (
              // 징계업무처리 훈령(현행 초안의 기준 서식)을 맨 위에
              Object.entries(formGroups).sort(([, a], [, b]) => Number(b[0].doc_id === 'ADM_3084') - Number(a[0].doc_id === 'ADM_3084')).map(([name, list]) => (
                <section key={name} className="kn-group">
                  <h3>{name}</h3>
                  {list.map((x) => (
                    <button key={x.id} className="list-btn" aria-current={cur?.kind === 'form' && cur.id === x.id}
                      onClick={() => open({ kind: 'form', id: x.id, label: `${x.kind} 제${x.number.replace(/^제|호서식$/g, '')}호` })}>
                      <span><b style={{ fontSize: 14 }}>{x.kind} 제{x.number.replace(/^제|호서식$/g, '')}호</b><br /><span className="nt">{cleanTitle(x.title)}</span></span>
                    </button>
                  ))}
                </section>
              ))
            ))}
          </div>
        </aside>

        <section className="card kn-view" aria-label="자료 보기">
          {tabs.length > 0 && (
            <div className="kn-tabs" role="tablist" aria-label="열린 자료">
              {tabs.map((t) => (
                <div key={t.key} className={'kn-tab' + (t.key === active ? ' on' : '')}>
                  <button role="tab" aria-selected={t.key === active} onClick={() => setActive(t.key)} title={t.label}>
                    <span className={'kn-k ' + t.kind}>{t.kind === 'doc' ? '법령' : '서식'}</span>{t.label}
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
                <p className="nt">왼쪽 목록에서 법령·규정이나 서식 이름을 누르면 여기에서 바로 열립니다. 여러 자료를 탭으로 열어 두고 오갈 수 있어요.</p>
                <p className="nt">모든 자료는 공개 원문을 수집한 ‘검토 전 원문’이며, 법무 검토를 마치기 전에는 프로그램이 적법 여부를 판단하는 근거로 쓰지 않습니다.</p>
              </div>
            ) : cur.kind === 'doc' ? (
              <DocReader key={cur.key} docId={cur.id} focus={cur.focus} doc={docs.data?.find((d) => d.doc_id === cur.id)} />
            ) : (
              <FormReader key={cur.key} formId={cur.id} att={forms.data?.attachments.find((a) => a.id === cur.id)} />
            )}
          </div>
        </section>
      </div>
    </main>
  );
}

/** 법령·규정 전문: 조문을 순서대로 모두 보이고, 바로가기로 원하는 조문으로 이동한다. */
function DocReader({ docId, focus, doc }: { docId: string; focus?: string; doc?: Doc }) {
  const arts = useQuery({
    queryKey: ['kn-full', docId],
    queryFn: async () => (await invoke<FullArticle[]>('knowledge.toc', { params: { docId }, query: { full: '1' } })).data,
  });
  const box = useRef<HTMLDivElement>(null);
  const [hl, setHl] = useState<string | undefined>(focus);
  const go = (id: string) => {
    setHl(id);
    box.current?.querySelector(`[data-art="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'start' });
  };
  useEffect(() => { if (focus && arts.data) go(focus); }, [focus, arts.data]); // eslint-disable-line react-hooks/exhaustive-deps
  if (arts.isLoading) return <Skeleton lines={8} />;
  if (arts.isError) return <ErrorBanner error={arts.error} />;
  const list = arts.data!;
  let chapter: string | null = null;
  return (
    <div className="kn-doc">
      <div className="kn-doc-head">
        <div>
          <h2>{doc?.name ?? list[0]?.document_name}</h2>
          <p className="nt">{doc?.kind ?? list[0]?.document_kind}{doc?.in_force_as_of ? ` · 기준일 ${doc.in_force_as_of}` : ''} · {list.length}개 조문
            {doc?.package_version ? ` · 자료 패키지 ${doc.package_version}` : ''}</p>
        </div>
        <Chip tone="w">{reviewLabel(doc?.review_state ?? list[0]?.review_state ?? 'unreviewed')}</Chip>
        <label className="sr-only" htmlFor="kn-jump">조문 바로가기</label>
        <select id="kn-jump" className="inp kn-jump" value={hl ?? ''} onChange={(e) => e.target.value && go(e.target.value)}>
          <option value="">조문 바로가기</option>
          {list.map((a) => <option key={a.id} value={a.id}>{a.article_locator}{a.title ? ` ${a.title}` : ''}</option>)}
        </select>
      </div>
      {doc?.notice && <div className="banner w">{doc.notice}</div>}
      <div className="kn-arts" ref={box}>
        {list.length === 0 && <p className="nt">이 자료에 들어 있는 조문이 없습니다.</p>}
        {list.map((a) => {
          const ch = a.chapter && a.chapter !== chapter ? a.chapter : null;
          if (a.chapter) chapter = a.chapter;
          return (
            <div key={a.id}>
              {ch && <h3 className="kn-ch">{ch}</h3>}
              <article className={'kn-art' + (hl === a.id ? ' on' : '')} data-art={a.id}>
                <h4>{a.article_locator}{a.title ? ` (${a.title})` : ''}
                  {(a.effective_from || a.effective_to) && <span className="kn-eff">{a.effective_from ?? ''} ~ {a.effective_to ?? ''}</span>}</h4>
                <p>{a.text}</p>
              </article>
            </div>
          );
        })}
        {list[0]?.source_url && <p className="nt kn-src">출처: {list[0].source_url} (수집 {list[0].retrieved_at})</p>}
      </div>
    </div>
  );
}

/** 서식 원본: HWPX 원본이 있으면 화면에 그대로 그리고, 없으면 이유와 함께 추출한 글자(있으면)를 보인다. */
function FormReader({ formId, att }: { formId: string; att?: Attachment }) {
  const lay = useQuery({
    queryKey: ['kn-form-layout', formId],
    queryFn: async () => (await invoke<{ id: string; layout: Layout | null; reason: string | null }>('knowledge.formLayout', { params: { formId } })).data,
  });
  const text = useQuery({
    queryKey: ['kn-article', 'FORM_TEXT:' + formId], enabled: lay.data?.layout === null,
    retry: false,
    queryFn: async () => (await invoke<Article & { text: string }>('knowledge.article', { params: { articleId: 'FORM_TEXT:' + formId } })).data,
  });
  const wrap = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => setW(Math.max(260, el.clientWidth - 4)));
    ro.observe(el);
    return () => ro.disconnect();
  }, [lay.data]);
  return (
    <div className="kn-doc">
      <div className="kn-doc-head">
        <div>
          <h2>{att ? `${att.document_name} ${att.kind} 제${att.number.replace(/^제|호서식$/g, '')}호` : formId}</h2>
          {att && <p className="nt">{cleanTitle(att.title)}</p>}
        </div>
        <Chip tone="w">검토 전 원본</Chip>
      </div>
      {lay.isLoading ? <Skeleton lines={8} /> : lay.isError ? <ErrorBanner error={lay.error} /> : lay.data!.layout ? (
        <div ref={wrap} className="kn-form"><HwpxPage layout={lay.data!.layout} width={w} /></div>
      ) : (
        <>
          <div className="banner w">{lay.data!.reason}</div>
          {text.data ? <div className="quote">{text.data.text}</div>
            : !text.isLoading && <p className="nt">추출한 글자 자료도 없습니다. 원문은 출처(국가법령정보센터 등)의 첨부 서식 파일에서 확인해 주세요.</p>}
        </>
      )}
    </div>
  );
}
