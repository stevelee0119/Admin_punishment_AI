import { useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import '../../styles/forms.css';
import { AiCtx, Blocks, FlashCtx, MarkCtx } from './HwpxBlocks';
import { fitLines, missingFonts, px, type Layout } from './hwpxStyle';
import { pageCuts, type PageCut } from './pageCuts';

/**
 * 서식 직접 그리기(사용자 결정 2026-11-30): 채운 HWPX의 배치 JSON을 원본의 글꼴·글자 크기·칸 너비대로 그린다.
 * - 원본 문단은 한글이 저장한 줄 나눔 위치를 그대로 쓰고, 값을 쓴 문단은 칸 너비 안에서 브라우저가 줄을 바꾼다(한글처럼 어절 단위).
 * - 서식 모양 유지: 표는 칸 너비 고정(table-layout: fixed), 빈칸은 글자 크기의 절반, 자간은 글자 폭에 비례, 대체 글꼴로 줄이 넘치면 그 줄만 가로로 줄인다.
 * - 기본은 패널 폭에 맞춘 A4 쪽(폭 맞춤). 도구줄에서 줄이기·키우기·폭 맞춤을 고른다(CSS zoom).
 * - 채울 칸인데 값이 없는 칸은 화면에서만 옅은 노란색으로 보여 준다(서식 파일에는 표시하지 않음, 사용자 결정 2026-12-02).
 */
const STEPS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
const CANVAS_PAD = 12;

/** 쪽 나눌 자리를 보이지 않는 사본에서 재고, 그린 쪽의 줄 너비를 맞춘다(글꼴을 늦게 불러오면 한 번 더). */
function usePageCuts(layout: Layout, contentH: number, zoom: number) {
  const pageRef = useRef<HTMLDivElement>(null);
  const measureRef = useRef<HTMLDivElement>(null);
  const [cuts, setCuts] = useState<PageCut[]>([{ start: 0, end: Infinity, splits: [] }]);
  useLayoutEffect(() => {
    const measure = () => {
      fitLines(measureRef.current);
      const next = pageCuts(measureRef.current, contentH);
      setCuts((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    };
    measure();
    let live = true;
    document.fonts?.ready.then(() => live && measure()).catch(() => undefined);
    return () => { live = false; };
  }, [layout, contentH]);
  useLayoutEffect(() => {
    fitLines(pageRef.current);
    let live = true;
    // 글꼴을 늦게 불러오면 줄 너비가 바뀌므로 한 번 더 맞춘다.
    document.fonts?.ready.then(() => live && fitLines(pageRef.current)).catch(() => undefined);
    return () => { live = false; };
  }, [layout, zoom, cuts]);
  return { pageRef, measureRef, cuts };
}

/** 배율 도구줄: 줄이기·키우기·폭 맞춤, 쪽수, 대체 글꼴 안내. */
function ZoomBar({ zoom, manual, setManual, pages, missing }: { zoom: number; manual: boolean; setManual: (z: number | null) => void; pages: number; missing: string[] }) {
  const bigger = STEPS.find((z) => z > zoom + 0.001);
  const smaller = [...STEPS].reverse().find((z) => z < zoom - 0.001);
  return (
    <div className="hwpx-bar" role="toolbar" aria-label="서식 보기 배율">
      <button type="button" className="hwpx-zb" aria-label="줄이기" disabled={!smaller} onClick={() => smaller && setManual(smaller)}>−</button>
      <span className="hwpx-pct" aria-live="polite">{Math.round(zoom * 100)}%</span>
      <button type="button" className="hwpx-zb" aria-label="키우기" disabled={!bigger} onClick={() => bigger && setManual(bigger)}>+</button>
      <button type="button" className={'hwpx-fit' + (manual ? '' : ' on')} aria-pressed={!manual} onClick={() => setManual(null)}>폭 맞춤</button>
      <span className="hwpx-sp" />
      {pages > 1 && <span className="hwpx-pages" data-testid="hwpx-pages">{pages}쪽</span>}
      {missing.length > 0 && (
        <span className="hwpx-font" role="note"
          title={`이 PC에 없는 글꼴(${missing.join(', ')})은 비슷한 글꼴로 보여 줘요. 한글로 열면 원래 글꼴로 나옵니다. 입력한 값의 줄바꿈 위치도 한글과 조금 다를 수 있어요.`}>
          <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" /><path d="M8 7v4M8 4.6v.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
          대체 글꼴로 표시
        </span>
      )}
    </div>
  );
}

export function HwpxPage({ layout, width, highlight = [], mark = [], showAi = true }: { layout: Layout; width: number; highlight?: string[]; mark?: string[]; showAi?: boolean }) {
  const pageW = px(layout.page.width);
  const fit = Math.max(0.2, Math.min(1.5, (width - CANVAS_PAD * 2) / pageW));
  const [manual, setManual] = useState<number | null>(null);
  const zoom = manual ?? fit;
  const missing = useMemo(() => missingFonts(layout.fonts), [layout.fonts]);
  const m = layout.page.margin;
  const contentH = px(layout.page.height - m.top - m.bottom);
  const { pageRef, measureRef, cuts } = usePageCuts(layout, contentH, zoom);
  // 한 기기 픽셀의 CSS 길이(배율·Windows 화면 배율 반영): 가는 테두리가 이보다 얇아지지 않게
  const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;
  const pageStyle = {
    width: px(layout.page.width - m.left - m.right), zoom, ['--hx-hair' as string]: `${(1 / (zoom * dpr)).toFixed(4)}px`,
    padding: `${px(m.top)}px ${px(m.right)}px ${px(m.bottom)}px ${px(m.left)}px`,
  } as CSSProperties;
  const multi = cuts.length > 1;
  const body = <AiCtx.Provider value={showAi}><MarkCtx.Provider value={mark}><Blocks blocks={layout.blocks} hl={highlight} /></MarkCtx.Provider></AiCtx.Provider>;
  // 측정용 사본에는 강조를 넣지 않는다(보이지 않는 사본의 강조가 화면 강조로 잡히지 않게, 모양은 같음)
  const measureBody = <FlashCtx.Provider value={false}><MarkCtx.Provider value={mark}><Blocks blocks={layout.blocks} hl={[]} /></MarkCtx.Provider></FlashCtx.Provider>;
  return (
    <div className="hwpx-view">
      <ZoomBar zoom={zoom} manual={manual !== null} setManual={setManual} pages={cuts.length} missing={missing} />
      <div className="hwpx-canvas" style={{ padding: CANVAS_PAD, position: 'relative' }}>
        {/* 측정용(보이지 않음, 100%): 쪽을 어디서 나눌지 정한다 */}
        <div className="hwpx-measure" aria-hidden="true">
          <div className="hwpx-page" style={{ width: px(layout.page.width - m.left - m.right), ['--hx-hair' as string]: '1px' } as CSSProperties}>
            <div ref={measureRef}>{measureBody}</div>
          </div>
        </div>
        <div ref={pageRef}>
          {cuts.map((c, k) => (
            <div key={k} className="hwpx-page" data-testid={k === 0 ? 'hwpx-page' : 'hwpx-page-more'}
              aria-hidden={k > 0 ? true : undefined}
              style={{ ...pageStyle, ...(multi ? { height: contentH } : { minHeight: contentH }), marginBottom: multi && k < cuts.length - 1 ? 16 / zoom : undefined }}>
              {multi ? (
                <div className="hwpx-slice" style={{ height: Number.isFinite(c.end) ? c.end - c.start : undefined }}>
                  <div style={{ marginTop: -c.start }}>{body}</div>
                  {/* 표가 쪽에서 나뉘면 나뉜 자리에 경계선을 그린다(한글 '자동으로 나눈 표의 경계선 설정'과 같게) */}
                  {c.splits.map((sp, i) => <div key={`b${i}`} className="hwpx-split" style={{ left: sp.left, width: sp.width, bottom: 0 }} />)}
                  {k > 0 && cuts[k - 1].splits.map((sp, i) => <div key={`t${i}`} className="hwpx-split" style={{ left: sp.left, width: sp.width, top: 0 }} />)}
                </div>
              ) : body}
              {multi && <div className="hwpx-pno">{k + 1} / {cuts.length}</div>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
