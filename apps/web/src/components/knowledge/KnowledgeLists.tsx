import { useQuery, type UseQueryResult } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Article } from '../../lib/types';
import { Chip, ErrorBanner, Skeleton } from '../ui';
import { attachmentName, attachmentOrder, kindLabel } from './lawTextParse';
import { cleanTitle, KIND_ORDER, kindRank, kindTone, type Attachment, type Doc, type Open, type TermHint } from './types';

// 법령·서식 화면 왼쪽 목록 셋: 검색 결과, 법령·규정, 서식·별표.
type OpenFn = (o: Omit<Open, 'key'>) => void;

/** 조문 검색 결과와 구법 용어 안내. onSearch('')는 목록으로 돌아가기. */
export function SearchResults({ submitted, open, onSearch }: { submitted: string; open: OpenFn; onSearch: (q: string) => void }) {
  const results = useQuery({
    queryKey: ['kn-search', submitted],
    queryFn: async () => (await invoke<Article[]>('knowledge.search', { query: { q: submitted, scope: 'browse' } })).data,
  });
  // 구법 용어 안내(영창→군기교육 등). 검토 전이면 검색어를 바꾸지 않고 안내만 한다.
  const hints = useQuery({
    queryKey: ['kn-terms', submitted],
    queryFn: async () => (await invoke<TermHint[]>('knowledge.terms', { query: { q: submitted } })).data,
  });
  return (
    <>
      <div className="row kn-res-head"><b>‘{submitted}’ 검색 결과</b><span className="sp" />
        <button className="btn sm plain" onClick={() => onSearch('')}>목록으로</button></div>
      {(hints.data ?? []).map((h) => (
        <div key={h.term} className="banner" role="note" style={{ display: 'block' }}>
          <p style={{ margin: 0 }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요.
            {' '}<Chip tone="w">구법</Chip>{/* 구법 용어 안내 표시(2026-12-15 사용자 요청: '법무 검토 전' 대신 '구법') */}</p>
          <p className="nt" style={{ margin: '2px 0' }}>{h.note} 출처: {h.source}</p>
          <button className="btn sm" onClick={() => onSearch(h.current)}>{h.current}으로 찾기</button>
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
  
  );
}

/** 법령·규정 이름 목록(법령 체계 순서). */
export function DocList({ docs, cur, open }: { docs: UseQueryResult<Doc[]>; cur: Open | null; open: OpenFn }) {
  const shownDocs = (docs.data ?? []).filter((d) => d.listed !== false && d.doc_id !== 'FORM_TEXT')
    .map((d, i) => ({ d, i })).sort((a, b) => kindRank(a.d.kind) - kindRank(b.d.kind) || a.i - b.i).map((x) => x.d);
  return docs.isLoading ? <Skeleton /> : docs.isError ? <ErrorBanner error={docs.error} /> : (
              shownDocs.length === 0 ? <p className="nt">설치된 자료 패키지가 없습니다.</p> :
              shownDocs.map((d) => (
                <button key={d.doc_id} className="list-btn" aria-current={cur?.kind === 'doc' && cur.id === d.doc_id}
                  onClick={() => open({ kind: 'doc', id: d.doc_id, label: d.name })}>
                  <span><b style={{ fontSize: 14 }}>{d.name}</b><br /><span className="nt">{d.promulgation || d.kind} · 시행 {d.in_force_as_of}</span></span>
                  <Chip tone={kindTone(d.kind)}>{d.label ?? kindLabel(d.kind)}</Chip>
                </button>
              ))
            );
}

/** 서식·별표 목록(법령마다 별표 → 별지). */
export function FormList({ forms, docs, cur, open }: { forms: UseQueryResult<{ attachments: Attachment[] }>; docs?: Doc[]; cur: Open | null; open: OpenFn }) {
  const formGroups = (forms.data?.attachments ?? []).reduce<Record<string, Attachment[]>>((g, x) => {
    (g[x.document_name] ||= []).push(x); return g;
  }, {});
  const formRank = (list: Attachment[]) => {
    const d = docs?.find((x) => x.doc_id === list[0].doc_id);
    return (list[0].doc_id === 'ADM_3084' ? -1 : 0) + (d ? kindRank(d.kind) : KIND_ORDER.length) * 0.01;
  };
  const openForm = (x: { id: string; kind: string; number: string }) => open({ kind: 'form', id: x.id, label: attachmentName(x.kind, x.number) });
  return forms.isLoading ? <Skeleton /> : forms.isError ? <ErrorBanner error={forms.error} /> : (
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
            );
}
