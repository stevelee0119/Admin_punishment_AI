import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { LawText } from './LawText';

type Ref = { id: string; document_name: string; article_locator: string; title?: string | null };
type Full = Ref & { text?: string; effective_from?: string | null };

/** 조문 원문(전문)을 불러와 보여 준다. 줄이지 않는다. */
function ArticleBody({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useQuery({
    queryKey: ['article', id],
    queryFn: async () => (await invoke<Full>('knowledge.article', { params: { articleId: id } })).data,
    staleTime: Infinity,
  });
  return (
    <div className="art-open" role="region" aria-label="조문 원문">
      <div className="art-open-h">
        <b>{q.data ? `${q.data.document_name} ${q.data.article_locator}${q.data.title ? `(${q.data.title})` : ''}` : '조문 원문'}</b>
        <button type="button" className="btn plain sm" onClick={onClose} aria-label="조문 닫기">닫기</button>
      </div>
      {q.isLoading ? <p className="nt">불러오는 중…</p> : q.isError || !q.data?.text ? <p className="nt">조문 원문을 찾지 못했어요.</p> : <LawText text={q.data.text} />}
      {q.data?.effective_from && <p className="nt" style={{ margin: '4px 0 0' }}>시행 {q.data.effective_from} · 법령 원문</p>}
    </div>
  );
}

/** 조문 목록을 이름 하나로 접어 두고, 누르면 펼친다(2026-12-12 사용자 요청: 의무 조항 질문의 '의무 조항 목록'). */
export function FoldedRefs({ label, refs }: { label: string; refs: Ref[] }) {
  const [shown, setShown] = useState(false);
  if (!refs.length) return null;
  return (
    <div className="fold-refs">
      <button type="button" className={'src-pill art-ref fold-btn' + (shown ? ' on' : '')} aria-expanded={shown}
        onClick={() => setShown((x) => !x)}>
        <span aria-hidden="true">{shown ? '▾' : '▸'}</span> {label} <span className="nt">({refs.length})</span>
      </button>
      {shown && <ArticleRefs refs={refs} />}
    </div>
  );
}

/** 챗봇이 밝힌 근거 조문 표시. 누르면 그 자리에서 조문 원문을 펼친다(2026-12-05 사용자 요청: 유의사항 조문을 눌러 내용 확인). */
export function ArticleRefs({ refs, tail }: { refs: Ref[]; tail?: React.ReactNode }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!refs.length) return null;
  return (
    <>
      <div className="adv-src">
        {refs.map((s) => (
          <button key={s.id} type="button" className={'src-pill art-ref' + (open === s.id ? ' on' : '')} aria-expanded={open === s.id}
            title="눌러서 조문 원문 보기" onClick={() => setOpen((x) => (x === s.id ? null : s.id))}>
            {s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}
          </button>
        ))}
        {tail}
      </div>
      {open && <ArticleBody id={open} onClose={() => setOpen(null)} />}
    </>
  );
}
