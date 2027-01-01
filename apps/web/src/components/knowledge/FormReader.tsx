import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Article } from '../../lib/types';
import { HwpxPage } from '../forms/HwpxPage';
import type { Layout } from '../forms/hwpxStyle';
import { Chip, ErrorBanner, Skeleton } from '../ui';
import { attachmentName } from './lawTextParse';
import { PdfView } from './PdfView';
import { cleanTitle, type Attachment } from './types';

/** 서식·별표 원본: HWPX 원본이 있으면 앱이 그대로 그리고, 없으면 공포된 PDF 원본을 쪽마다 그린다(둘 다 있으면 바꿔 볼 수 있음).
 *  원본 파일이 하나도 없으면 이유와 함께 추출한 글자(있으면)를 보인다. */
export function FormReader({ formId, att }: { formId: string; att?: Attachment }) {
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
