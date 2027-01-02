import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { DocIcon, EmptyDocs } from '../illustrations';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import type { Case, DocEntry } from '../../lib/types';
import { ErrorBanner, Skeleton } from '../ui';
import { HwpxPage } from './HwpxPage';
import type { Block, Layout } from './hwpxStyle';
import { nextFlashes, paraTexts, withFlash, type Flashes } from './flash';
import { WriterDialog, type Writer } from '../dialogue/WriterDialog';
import { DocEditDialog, type EditField } from './DocEditDialog';
import { ApartNotice } from '../case/ApartNotice';
import { LawText } from '../knowledge/LawText';

type LayoutRes = { type_id: string; title: string; available: boolean; reason: string | null; form_label: string; layout: Layout; missing: { path: string; label: string }[];
  editable?: string[]; writer?: Writer; edit_fields?: EditField[]; disagree?: string[]; ai_marked?: boolean;
  hangul?: { version_id: string; current: boolean } | null };

/** 반영된 글자의 형광 표시를 보이는 시간(2026-12-12 사용자 요청: 반영 시점부터 10초, 모든 단계·AI 정리 표시 공통). */
export const HIGHLIGHT_MS = 10_000;

/** AI가 정리한 글자(노란 표시)의 묶음 서명: 새로 정리되면 바뀐다. */
function aiTexts(blocks: Block[], out: string[] = []): string[] {
  for (const b of blocks) {
    if (b.type === 'p') b.runs.forEach((r) => r.ai && out.push(r.text));
    else b.cells.forEach((c) => aiTexts(c.blocks, out));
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
  // 바뀐 글자 강조: 문단 글로 견주어 바뀐 범위만, 문단마다 처음 보인 때부터 10초(flash.ts, 2026-12-12)
  const prev = useRef<{ type?: string; paras: string[] }>({ paras: [] });
  const [flashes, setFlashes] = useState<Flashes>(() => new Map());
  // 사건 정보가 바뀐 뒤에도 한글에서 저장한 파일을 이 문서로 계속 쓰기(2026-12-12)
  const qc = useQueryClient();
  const [adopting, setAdopting] = useState(false);
  const adopt = async (versionId: string) => {
    setAdopting(true);
    try {
      await invoke('documents.hangulAdopt', { params: { versionId }, body: {}, idempotencyKey: newKey() });
      await Promise.all([qc.invalidateQueries({ queryKey: ['layout', c.id] }), qc.invalidateQueries({ queryKey: ['step', c.id] })]);
    } finally { setAdopting(false); }
  };
  // AI 정리 표시도 처음 보인 때부터 10초만(같은 정리 결과를 다시 불러와도 다시 켜지지 않게 서명으로 가림)
  const aiSig = q.data ? aiTexts(q.data.layout.blocks).join('\u0001') : '';
  const aiSeen = useRef<Map<string, number>>(new Map());
  const [, setTick] = useState(0);
  if (aiSig && !aiSeen.current.has(aiSig)) aiSeen.current.set(aiSig, Date.now());
  const aiLeft = aiSig ? HIGHLIGHT_MS - (Date.now() - (aiSeen.current.get(aiSig) ?? 0)) : 0;
  const showAi = aiLeft > 0;
  useEffect(() => {
    if (!showAi) return undefined;
    const t = window.setTimeout(() => setTick((n) => n + 1), aiLeft + 20);
    return () => window.clearTimeout(t);
  }, [aiSig, showAi]);
  const [editWriter, setEditWriter] = useState(false);
  const [showMissing, setShowMissing] = useState(false);
  const [editDoc, setEditDoc] = useState(false);
  const editBtn = useRef<HTMLButtonElement>(null);
  const writerBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!q.data) return;
    const now = paraTexts(q.data.layout.blocks);
    const t = Date.now();
    if (prev.current.type === q.data.type_id) {
      const paras = prev.current.paras;
      setFlashes((old) => nextFlashes(old, paras, now, t, HIGHLIGHT_MS));  // 바뀐 것이 없으면 남은 시간까지 유지
    } else if (flashes.size) setFlashes(new Map());
    prev.current = { type: q.data.type_id, paras: now };
  }, [q.data]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!flashes.size) return undefined;
    const next = Math.min(...[...flashes.values()].map((v) => v.until));
    const timer = window.setTimeout(() => setFlashes((old) => {
      const t = Date.now();
      return new Map([...old].filter(([, v]) => v.until > t));
    }), Math.max(0, next - Date.now()) + 20);
    return () => window.clearTimeout(timer);
  }, [flashes]);
  const shown = q.data ? (guide ? q.data.layout.blocks : withFlash(q.data.layout.blocks, new Map([...flashes].map(([k, v]) => [k, v.spans])))) : null;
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
            <div className="doc-t"><b>{q.data.title}</b></div>{/* 서식 설명(붙임 「…」 — … · 공식 양식 없음…)은 2026-12-12 사용자 요청으로 지움 */}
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
          <ApartNotice title="직접 고친 칸이 사건 정보와 달라요" items={q.data.disagree}
            hint="사건 정보를 따르려면 ‘내용 고치기’에서 ‘자동 값으로’를 누르고, 고친 글이 맞으면 사건 정보를 대화로 고쳐 주세요." />
          {view?.caption && <p className="nt form-view-cap">{view.caption}</p>}
          {q.data.hangul?.current && <p className="nt hangul-note">한글에서 저장한 파일을 보여 주고 있어요. 고친 혐의사실·징계혐의자 정보는 이후 단계 문서에도 쓰여요.</p>}
          {q.data.hangul && !q.data.hangul.current && (
            <div className="nt hangul-note">사건 정보가 바뀌어 새 초안을 보여 주고 있어요. 한글에서 고친 서식 밖 내용(문구·줄·글자 모양)은 이 초안에 없어요.{' '}
              <button className="btn sm" disabled={adopting} onClick={() => adopt(q.data!.hangul!.version_id)}>한글 수정본 계속 쓰기</button>
            </div>
          )}
          {q.data.ai_marked && showAi && <p className="ai-legend"><mark>노란 표시</mark> AI가 문장을 정리한 부분이에요. 사실이 바뀌지 않았는지 확인해 주세요. 되돌리려면 ‘취소해 주세요’.</p>}
          {/* 노란 표시가 사라진 뒤에도 AI가 정리한 문장이 들어 있음을 계속 알리고, 눌러서 다시 볼 수 있게 한다
              (2026-12-25, 가이드라인 UJ 4-3-a: AI 생성 결과를 일관되게 표시; 10초 뒤 표시가 사라지는 것은 12-12 결정 그대로) */}
          {q.data.ai_marked && !showAi && aiSig && (
            <p className="ai-legend ai-legend-kept">AI가 정리한 문장이 들어 있는 초안이에요.{' '}
              <button type="button" className="btn plain sm link-btn" onClick={() => { aiSeen.current.set(aiSig, Date.now()); setTick((n) => n + 1); }}>AI가 정리한 부분 다시 보기</button>
            </p>
          )}
          <HwpxPage layout={view ? sliceFrom({ ...q.data.layout, blocks: shown! }, view.from) : { ...q.data.layout, blocks: shown! }} width={w} mark={view?.mark ?? []} showAi={showAi} />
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
