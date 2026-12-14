import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import type { Article } from '../lib/types';
import { Chip, ErrorBanner, Skeleton } from '../components/ui';
import { HwpxPage } from '../components/forms/HwpxPage';
import type { Layout } from '../components/forms/hwpxStyle';
import { LawText } from '../components/knowledge/LawText';
import { FindBar } from '../components/knowledge/FindBar';
import { PdfView } from '../components/knowledge/PdfView';
import { attachmentName, attachmentOrder, kindLabel } from '../components/knowledge/lawTextParse';
import '../styles/forms.css';
import '../components/knowledge/knowledge.css';

type TermHint = { term: string; current: string; kind: string; note: string; source: string; review_state: string };
type Doc = { doc_id: string; name: string; kind: string; in_force_as_of: string; promulgation: string; article_count: number;
  package_version: string; review_state: string; notice?: string; url: string; listed?: boolean; label?: string; reference?: boolean };
type Attachment = { id: string; doc_id: string; document_name: string; kind: string; number: string; title: string; files: Record<string, string>;
  originals?: string[] };
type FullArticle = Article & { text: string };
/** 오른쪽에 열린 자료 탭: 법령·규정 전문 또는 서식 원본 */
type Open = { key: string; kind: 'doc' | 'form'; id: string; label: string; focus?: string };

const MAX_TABS = 6;
const cleanTitle = (t: string) => t.replace(/\s*\[!\[.*$/, '').trim();

function kindTone(kind: string): 'brand' | 'w' {
  return /참고|통계/.test(kind) ? 'w' : 'brand';
}
// 대한민국 법령 체계 순서(법률 → 대통령령 → 국방부령 → 훈령)
const KIND_ORDER = ['법률', '대통령령', '국방부령', '국방부훈령'];
const kindRank = (k: string) => { const i = KIND_ORDER.indexOf(kindLabel(k)); return i < 0 ? KIND_ORDER.length : i; };

/** /knowledge 법령·서식 (2026-12-02 사용자 요청): 왼쪽은 자료 목록, 이름을 누르면 오른쪽 탭에서 자료 전체를 바로 본다.
 *  법령·규정은 전문(국가법령정보센터 모양), 서식·별표는 원본(HWPX는 앱이 그림, 없으면 공포된 PDF를 쪽마다 그림)을 보인다.
 *  법률·대통령령·국방부령·훈령은 공포된 원문이라 '검토 전' 표시 없이 종류만 보인다. 편람·통계·도로교통법은 참고 자료라 목록에 없다. */
export function KnowledgePage() {
  const [tab, setTab] = useState<'law' | 'form'>('law');
  const [q, setQ] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [tabs, setTabs] = useState<Open[]>([]);
  const [active, setActive] = useState<string | null>(null);

  const docs = useQuery({ queryKey: ['kn-docs'], queryFn: async () => (await invoke<Doc[]>('knowledge.documents')).data });
  const results = useQuery({
    queryKey: ['kn-search', submitted], enabled: submitted.length > 0,
    queryFn: async () => (await invoke<Article[]>('knowledge.search', { query: { q: submitted, scope: 'browse' } })).data,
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
  const formGroups = (forms.data?.attachments ?? []).reduce<Record<string, Attachment[]>>((g, x) => {
    (g[x.document_name] ||= []).push(x); return g;
  }, {});
  const formRank = (list: Attachment[]) => {
    const d = docs.data?.find((x) => x.doc_id === list[0].doc_id);
    return (list[0].doc_id === 'ADM_3084' ? -1 : 0) + (d ? kindRank(d.kind) : KIND_ORDER.length) * 0.01;
  };
  const shownDocs = (docs.data ?? []).filter((d) => d.listed !== false && d.doc_id !== 'FORM_TEXT')
    .map((d, i) => ({ d, i })).sort((a, b) => kindRank(a.d.kind) - kindRank(b.d.kind) || a.i - b.i).map((x) => x.d);
  const openForm = (x: { id: string; kind: string; number: string }) => open({ kind: 'form', id: x.id, label: attachmentName(x.kind, x.number) });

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
            {tab === 'law' && submitted && (
              <>
                <div className="row kn-res-head"><b>‘{submitted}’ 검색 결과</b><span className="sp" />
                  <button className="btn sm plain" onClick={() => { setQ(''); setSubmitted(''); }}>목록으로</button></div>
                {(hints.data ?? []).map((h) => (
                  <div key={h.term} className="banner" role="note" style={{ display: 'block' }}>
                    <p style={{ margin: 0 }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요.
                      {' '}<Chip tone="w">구법</Chip>{/* 구법 용어 안내 표시(2026-12-15 사용자 요청: '법무 검토 전' 대신 '구법') */}</p>
                    <p className="nt" style={{ margin: '2px 0' }}>{h.note} 출처: {h.source}</p>
                    <button className="btn sm" onClick={() => { setQ(h.current); setSubmitted(h.current); }}>{h.current}으로 찾기</button>
                  </div>
                ))}
                {results.isLoading ? <Skeleton /> : results.isError ? <ErrorBanner error={results.error} /> : results.data!.length === 0
                  ? <p className="nt">검색 결과가 없습니다. 다른 낱말이나 조문 번호로 찾아보세요.</p>
                  : results.data!.map((r) => (
                    <button key={r.id} className="list-btn" onClick={() => (r.doc_id === 'FORM_TEXT'
                      ? open({ kind: 'form', id: r.id.replace(/^FORM_TEXT:/, ''), label: r.article_locator })
                      : open({ kind: 'doc', id: r.doc_id, label: r.document_name, focus: r.id }))}>
                      <span style={{ minWidth: 0 }}>
                        <b style={{ fontSize: 14 }}>{r.document_name} {r.article_locator}</b> {r.title && <span>({r.title})</span>}
                        <br /><span className="nt">{r.snippet}</span>
                      </span>
                      <Chip tone={kindTone(r.document_kind)}>{kindLabel(r.document_kind)}</Chip>
                    </button>
                  ))}
              </>
            )}
            {tab === 'law' && !submitted && (docs.isLoading ? <Skeleton /> : docs.isError ? <ErrorBanner error={docs.error} /> : (
              shownDocs.length === 0 ? <p className="nt">설치된 자료 패키지가 없습니다.</p> :
              shownDocs.map((d) => (
                <button key={d.doc_id} className="list-btn" aria-current={cur?.kind === 'doc' && cur.id === d.doc_id}
                  onClick={() => open({ kind: 'doc', id: d.doc_id, label: d.name })}>
                  <span><b style={{ fontSize: 14 }}>{d.name}</b><br /><span className="nt">{d.promulgation || d.kind} · 시행 {d.in_force_as_of}</span></span>
                  <Chip tone={kindTone(d.kind)}>{d.label ?? kindLabel(d.kind)}</Chip>
                </button>
              ))
            ))}
            {tab === 'form' && (forms.isLoading ? <Skeleton /> : forms.isError ? <ErrorBanner error={forms.error} /> : (
              // 징계업무처리 훈령(현행 초안의 기준 서식)을 맨 위에, 그다음 법령 체계 순서. 법령마다 별표 → 별지 순(국가법령정보센터와 같음)
              Object.entries(formGroups).sort(([, a], [, b]) => formRank(a) - formRank(b)).map(([name, list]) => (
                <section key={name} className="kn-group">
                  <h3>{name}</h3>
                  {(['별표', '별지'] as const).map((k) => {
                    const items = list.filter((x) => x.kind === k).sort((a, b) => attachmentOrder(a.number) - attachmentOrder(b.number));
                    return items.length === 0 ? null : (
                      <div key={k}>
                        <p className="kn-sub-h">{k === '별표' ? '별표' : '별지 서식'} {items.length}건</p>
                        {items.map((x) => (
                          <button key={x.id} className="list-btn" aria-current={cur?.kind === 'form' && cur.id === x.id} onClick={() => openForm(x)}>
                            <span><b style={{ fontSize: 14 }}>{attachmentName(x.kind, x.number)}</b><br /><span className="nt">{cleanTitle(x.title)}</span></span>
                            {(x.originals ?? []).length === 0 && <Chip tone="w">글자만</Chip>}
                          </button>
                        ))}
                      </div>
                    );
                  })}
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

/** 법령·규정 전문: 조문을 순서대로 모두 보이고, 바로가기로 원하는 조문으로 이동한다. */
function DocReader({ docId, focus, doc, onOpenForm }: { docId: string; focus?: string; doc?: Doc; onOpenForm: (id: string, label: string) => void }) {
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
          <p className="nt">{doc?.promulgation || doc?.kind || list[0]?.document_kind}{doc?.in_force_as_of ? ` · 시행 ${doc.in_force_as_of}` : ''}
            {doc?.package_version ? ` · 자료 패키지 ${doc.package_version}` : ''}</p>
        </div>
        <Chip tone={kindTone(doc?.kind ?? list[0]?.document_kind ?? '')}>{doc?.label ?? kindLabel(doc?.kind ?? list[0]?.document_kind)}</Chip>
        <label className="sr-only" htmlFor="kn-jump">조문 바로가기</label>
        <select id="kn-jump" className="inp kn-jump" value={hl ?? ''} onChange={(e) => e.target.value && go(e.target.value)}>
          <option value="">조문 바로가기</option>
          {list.map((a) => <option key={a.id} value={a.id}>{a.article_locator}{a.title ? ` ${a.title}` : ''}</option>)}
        </select>
      </div>
      {doc?.reference && doc?.notice && <div className="banner w">{doc.notice}</div>}
      <FindBar target={box} deps={list} />
      <div className="kn-arts" ref={box}>
        {list.length === 0 && <p className="nt">이 자료에 들어 있는 조문이 없습니다.</p>}
        {list.map((a) => {
          const ch = a.chapter && a.chapter !== chapter ? a.chapter : null;
          if (a.chapter) chapter = a.chapter;
          const table = a.chapter === '별표';
          const formId = table ? `${docId}:${a.article_locator.replace(/\s+/g, '')}` : null;
          return (
            <div key={a.id}>
              {ch && <h3 className="kn-ch kn-ch-law">{ch}</h3>}
              <article className={'kn-art' + (hl === a.id ? ' on' : '')} data-art={a.id}>
                <h4 className="kn-ah"><span className="kn-at">{table ? `[${a.article_locator.replace(/^별표\s*/, '별표 ')}] ${a.title.length > 80 ? a.title.slice(0, 79) + '…' : a.title}` : `${a.article_locator}${a.title ? `(${a.title})` : ''}`}</span>
                  {(a.effective_from || a.effective_to) && <span className="kn-eff">{a.effective_from ?? ''} ~ {a.effective_to ?? ''}</span>}
                  {formId && <> <button className="btn sm" onClick={() => onOpenForm(formId, a.article_locator.replace(/^별표\s*/, '별표 '))}>원본 보기</button></>}</h4>
                {table ? <p className="kn-tbl">{a.text}</p> : <LawText text={a.text} />}
              </article>
            </div>
          );
        })}
        {list[0]?.source_url && <p className="nt kn-src">출처: {list[0].source_url} (수집 {list[0].retrieved_at})</p>}
      </div>
    </div>
  );
}

/** 서식·별표 원본: HWPX 원본이 있으면 앱이 그대로 그리고, 없으면 공포된 PDF 원본을 쪽마다 그린다(둘 다 있으면 바꿔 볼 수 있음).
 *  원본 파일이 하나도 없으면 이유와 함께 추출한 글자(있으면)를 보인다. */
function FormReader({ formId, att }: { formId: string; att?: Attachment }) {
  const lay = useQuery({
    queryKey: ['kn-form-layout', formId],
    queryFn: async () => (await invoke<{ id: string; layout: Layout | null; reason: string | null; has_pdf?: boolean }>('knowledge.formLayout', { params: { formId } })).data,
  });
  const [mode, setMode] = useState<'hwpx' | 'pdf' | null>(null);
  const shown: 'hwpx' | 'pdf' | 'text' | null = !lay.data ? null
    : mode ?? (lay.data.layout ? 'hwpx' : lay.data.has_pdf ? 'pdf' : 'text');
  const text = useQuery({
    queryKey: ['kn-article', 'FORM_TEXT:' + formId], enabled: shown === 'text',
    retry: false,
    queryFn: async () => (await invoke<Article & { text: string }>('knowledge.article', { params: { articleId: 'FORM_TEXT:' + formId } })).data,
  });
  const wrap = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    const el = wrap.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(() => setW(Math.max(260, Math.min(900, el.clientWidth - 24))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [lay.data, shown]);
  const name = att ? attachmentName(att.kind, att.number) : formId;
  return (
    <div className="kn-doc">
      <div className="kn-doc-head">
        <div>
          <h2>{att ? `${att.document_name} [${name}]` : formId}</h2>
          {att && <p className="nt">{cleanTitle(att.title)}</p>}
        </div>
        {lay.data?.layout && lay.data.has_pdf && (
          <span className="kn-mode" role="group" aria-label="보기 방식">
            <button className={'btn sm' + (shown === 'hwpx' ? '' : ' plain')} aria-pressed={shown === 'hwpx'} onClick={() => setMode('hwpx')}>서식 그리기</button>
            <button className={'btn sm' + (shown === 'pdf' ? '' : ' plain')} aria-pressed={shown === 'pdf'} onClick={() => setMode('pdf')}>PDF 원본</button>
          </span>
        )}
        <Chip>{att?.kind ?? '서식'}</Chip>
      </div>
      {lay.isLoading ? <Skeleton lines={8} /> : lay.isError ? <ErrorBanner error={lay.error} /> : shown === 'hwpx' ? (
        <div ref={wrap} className="kn-form"><HwpxPage layout={lay.data!.layout!} width={w} /></div>
      ) : shown === 'pdf' ? (
        <div ref={wrap} className="kn-form"><PdfView formId={formId} width={w} /></div>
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
