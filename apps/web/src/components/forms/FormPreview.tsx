import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { DocIcon, EmptyDocs } from '../illustrations';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case, DocEntry } from '../../lib/types';
import { ErrorBanner, Skeleton } from '../ui';
import { HwpxPage } from './HwpxPage';
import type { Block, Layout } from './hwpxStyle';
import { WriterDialog, type Writer } from '../dialogue/WriterDialog';
import { DocEditDialog, type EditField } from './DocEditDialog';
import { LawText } from '../knowledge/LawText';

type LayoutRes = { type_id: string; title: string; available: boolean; reason: string | null; form_label: string; layout: Layout; missing: { path: string; label: string }[];
  editable?: string[]; writer?: Writer; edit_fields?: EditField[]; ai_marked?: boolean };

function texts(blocks: Block[], out: Set<string> = new Set()): Set<string> {
  for (const b of blocks) {
    if (b.type === 'p') b.runs.forEach((r) => r.text.trim() && out.add(r.text));
    else b.cells.forEach((c) => texts(c.blocks, out));
  }
  return out;
}

const deepText = (b: Block): string => (b.type === 'p' ? b.runs.map((r) => r.text).join('') : b.cells.map((c) => c.blocks.map(deepText).join('')).join(''));

/** 단계 보기(view.from): 그 글자가 처음 나오는 블록부터만 보여 준다(7단계: 별지 제9호 중 의결기록 쪽). 못 찾으면 전체. */
export function sliceFrom(layout: Layout, from: string | null | undefined): Layout {
  if (!from) return layout;
  const key = from.replace(/\s+/g, '');
  const i = layout.blocks.findIndex((b) => deepText(b).replace(/\s+/g, '').includes(key));
  return i <= 0 ? layout : { ...layout, blocks: layout.blocks.slice(i) };
}

/** 우측 '문서 초안': 이 단계의 공식 서식을 현재 사건 정보로 채워 원본 모양대로 보여 준다(저장 없음). 바뀐 글자는 잠깐 강조. */
export function FormPreview({ c, docs }: { c: Case; docs: DocEntry[] }) {
  const usable = docs.filter((d) => d.available);
  const [sel, setSel] = useState<string | null>(null);
  const type = sel && usable.some((d) => d.type_id === sel) ? sel : usable[0]?.type_id;
  const view = usable.find((d) => d.type_id === type)?.view ?? null;
  const guide = !!view?.guide_only;  // 기재 위치 안내 전용(고치기·빈 내용 표시 없음)
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(480);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(240, el.clientWidth - 4)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const q = useQuery({
    queryKey: ['layout', c.id, type, c.revision], enabled: !!type,
    placeholderData: keepPreviousData,  // 값을 고칠 때 초안이 사라졌다 나타나지 않게 이전 그림을 유지
    queryFn: async () => (await invoke<LayoutRes>('documents.layout', { params: { caseId: c.id, typeId: type! } })).data,
  });
  const prev = useRef<{ type?: string; set: Set<string> }>({ set: new Set() });
  const [hl, setHl] = useState<string[]>([]);
  const [editWriter, setEditWriter] = useState(false);
  const [showMissing, setShowMissing] = useState(false);
  const [editDoc, setEditDoc] = useState(false);
  const editBtn = useRef<HTMLButtonElement>(null);
  const writerBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!q.data) return;
    const now = texts(q.data.layout.blocks);
    let timer: number | undefined;
    if (prev.current.type === q.data.type_id) {
      setHl([...now].filter((t) => !prev.current.set.has(t)));
      timer = window.setTimeout(() => setHl([]), 1800);  // 바뀐 글자는 잠깐만 강조
    } else setHl([]);
    prev.current = { type: q.data.type_id, set: now };
    return () => window.clearTimeout(timer);
  }, [q.data]);
  return (
    // 너비를 재는 상자는 서식이 없을 때도 항상 그려 둔다(나중에 서식이 생겨도 패널 폭에 맞게).
    <div ref={box} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {!usable.length && <div className="empty-docs"><EmptyDocs /><p className="nt">이 단계에서 쓰는 공식 서식은 아직 없어요. 필요한 서식은 대화가 진행되면 여기에 나타나요.</p></div>}
      {usable.length > 1 && (
        <div className="form-chips" role="tablist" aria-label="서식 선택">
          {usable.map((d) => (
            <button key={d.type_id} role="tab" aria-selected={d.type_id === type} className={'btn sm' + (d.type_id === type ? ' pri' : '')} onClick={() => setSel(d.type_id)}>{d.title}</button>
          ))}
        </div>
      )}
      {q.isLoading ? <Skeleton lines={8} /> : q.isError ? <ErrorBanner error={q.error} onRetry={() => q.refetch()} /> : q.data && (
        <>
          <div className="doc-head">
            <span className="doc-ic"><DocIcon /></span>
            <div className="doc-t"><b>{q.data.title}</b><span>{q.data.form_label}</span></div>
            {!guide && q.data.missing.length > 0 && (
              <button type="button" className="doc-fill todo" aria-expanded={showMissing} onClick={() => setShowMissing((x) => !x)}
                title="서식 파일에는 빈칸으로 두고 화면에서만 알려 줘요. 누르면 목록을 봅니다.">빈 내용 {q.data.missing.length}</button>
            )}
            {!guide && q.data.editable?.includes('writer') && c.lifecycle === 'active' && (
              <button ref={writerBtn} className="btn sm" onClick={() => setEditWriter(true)}>작성자 고치기</button>
            )}
            {!guide && !!q.data.edit_fields?.length && c.lifecycle === 'active' && (
              <button ref={editBtn} className="btn sm" onClick={() => setEditDoc(true)}
                title="서식 칸의 글을 이 사건의 이 문서에서만 직접 고칩니다">
                내용 고치기{q.data.edit_fields.some((f) => f.edited) ? ` (${q.data.edit_fields.filter((f) => f.edited).length})` : ''}</button>
            )}
          </div>
          {showMissing && q.data.missing.length > 0 && (
            <ul className="form-missing" aria-label="빈 내용">
              {q.data.missing.map((m) => <li key={m.path + m.label}>{m.label}</li>)}
            </ul>
          )}
          {editWriter && q.data.writer && (
            <WriterDialog c={c} current={q.data.writer} onClose={() => { setEditWriter(false); writerBtn.current?.focus(); }} />
          )}
          {editDoc && q.data.edit_fields && (
            <DocEditDialog c={c} typeId={q.data.type_id} title={q.data.title} fields={q.data.edit_fields}
              onClose={() => { setEditDoc(false); editBtn.current?.focus(); }} />
          )}
          {view?.caption && <p className="nt form-view-cap">{view.caption}</p>}
          {q.data.ai_marked && <p className="ai-legend"><mark>노란 표시</mark> AI가 문장을 정리한 부분이에요. 사실이 바뀌지 않았는지 확인해 주세요. 되돌리려면 ‘취소해 주세요’.</p>}
          <HwpxPage layout={view ? sliceFrom(q.data.layout, view.from) : q.data.layout} width={w} highlight={guide ? [] : hl} mark={view?.mark ?? []} />
          {view && view.articles.length > 0 && (
            <section className="form-view-arts" aria-label={view.articles_title || '관련 조문'}>
              <b>{view.articles_title || '관련 조문'}</b>
              {view.articles.map((a) => (
                <details key={a.id}>
                  <summary>{a.document_name} {a.article_locator}{a.title ? `(${a.title})` : ''}</summary>
                  <LawText text={a.text ?? ""} />
                </details>
              ))}
              <p className="nt">조문 원문입니다. 감경·유예 여부는 징계권자가 판단합니다.</p>
            </section>
          )}
        </>
      )}
    </div>
  );
}
