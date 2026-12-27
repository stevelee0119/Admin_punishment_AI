import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { Chip, ErrorBanner, Skeleton } from '../ui';
import { FindBar } from './FindBar';
import { LawText } from './LawText';
import { kindLabel } from './lawTextParse';
import { kindTone, type Doc, type FullArticle } from './types';

/** 법령·규정 전문: 조문을 순서대로 모두 보이고, 바로가기로 원하는 조문으로 이동한다. */
export function DocReader({ docId, focus, doc, onOpenForm }: { docId: string; focus?: string; doc?: Doc; onOpenForm: (id: string, label: string) => void }) {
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
