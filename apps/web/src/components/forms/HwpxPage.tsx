import { Fragment, createContext, useContext, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import '../../styles/forms.css';
import { alignCss, borderCss, fitLines, fontStack, lineHeightPx, missingFonts, paraRatio, ptPx, px, segments, segStyle, sliceRuns, spaceWidth, type Block, type Cell, type Layout, type Para, type Run, type Table } from './hwpxStyle';

/**
 * 서식 직접 그리기(사용자 결정 2026-11-30): 채운 HWPX의 배치 JSON을 원본의 글꼴·글자 크기·칸 너비대로 그린다.
 * - 원본 문단은 한글이 저장한 줄 나눔 위치를 그대로 쓰고, 값을 쓴 문단은 칸 너비 안에서 브라우저가 줄을 바꾼다(한글처럼 어절 단위).
 * - 서식 모양 유지: 표는 칸 너비 고정(table-layout: fixed), 빈칸은 글자 크기의 절반, 자간은 글자 폭에 비례, 대체 글꼴로 줄이 넘치면 그 줄만 가로로 줄인다.
 * - 기본은 패널 폭에 맞춘 A4 쪽(폭 맞춤). 도구줄에서 줄이기·키우기·폭 맞춤을 고른다(CSS zoom).
 * - 채울 칸인데 값이 없는 칸은 화면에서만 옅은 노란색으로 보여 준다(서식 파일에는 표시하지 않음, 사용자 결정 2026-12-02).
 */
const STEPS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
const CANVAS_PAD = 12;

/** 계속 음영으로 보여 줄 글자(단계 안내용, 2026-12-05): 그 글자가 든 줄과, 표 칸이면 그 칸과 바로 아래 칸(서명란)을 칠한다. */
const MarkCtx = createContext<string[]>([]);
const AiCtx = createContext<boolean>(true);  // AI 정리 노란 표시를 보일지(반영 뒤 10초, FormPreview)
// 칸의 글자(안쪽 표는 빼고)에서 띄어쓰기를 없앤 것. 칸 전체가 표시 글자와 같을 때만 칸을 칠한다(큰 칸 전체가 칠해지지 않게).
const cellText = (bs: Block[]): string => bs.map((b) => (b.type === 'p' ? b.runs.map((r) => r.text).join('') : '')).join('').replace(/\s+/g, '');

/** 쪽 나눔(2026-12-05 사용자 요청): 한 쪽 본문 높이를 넘으면 줄·표 행 경계에서 잘라 쪽마다 따로 보여 준다. */
type PageCut = { start: number; end: number; splits: { left: number; width: number }[] };
const SLACK = 1.03;

/** 100% 크기로 그린 본문(측정용)에서 쪽을 나눌 위치를 고른다. 줄·문단·표 행의 아래 경계 중 쪽 높이 안에서 가장 아래. */
export function pageCuts(root: HTMLElement | null, contentH: number): PageCut[] {
  if (!root || contentH <= 0) return [{ start: 0, end: Infinity, splits: [] }];
  const base = root.getBoundingClientRect();
  const total = root.scrollHeight;
  // 화면 그림은 한글과 줄 높이가 조금 다르다: 한 쪽 서식이 3% 안쪽으로 넘치면 거의 빈 둘째 쪽을 만들지 않는다(출석통지서 등, 2026-12-05)
  if (total <= contentH * SLACK && !root.querySelector('[data-pb]')) return [{ start: 0, end: Infinity, splits: [] }];
  const cand = new Set<number>();
  root.querySelectorAll<HTMLElement>('.hwpx-line, .hwpx-p, tr').forEach((el) => {
    const r = el.getBoundingClientRect();
    cand.add(Math.round((r.bottom - base.top) * 100) / 100);
    if (el.classList.contains('hwpx-p') && !el.querySelector('.hwpx-line')) {  // 줄 정보가 없는 문단: 줄 높이마다 자를 수 있음
      const lh = parseFloat(getComputedStyle(el).lineHeight);
      if (lh > 0) for (let y = r.top + lh; y < r.bottom - 1; y += lh) cand.add(Math.round((y - base.top) * 100) / 100);
    }
  });
  const sorted = [...cand].filter((y) => y > 0).sort((a, b) => a - b);
  const tables = [...root.querySelectorAll<HTMLElement>('.hwpx-table')].map((t) => {
    const r = t.getBoundingClientRect();
    return { top: r.top - base.top, bottom: r.bottom - base.top, left: r.left - base.left, width: r.width };
  });
  // 서식이 쪽을 나눈 자리(한글 '쪽 나누기')는 반드시 새 쪽으로
  // 표 칸 안 문단의 쪽 나누기 표시는 쓰지 않는다(표 바로 앞 표시와 겹쳐 빈 조각 쪽·제목 잘림이 생김: 별지 제24호 항고심 기록, 2026-12-05)
  const forced = [...new Set([...root.querySelectorAll<HTMLElement>('[data-pb]')].filter((el) => !el.closest('.hwpx-table'))
    .map((el) => Math.round((el.getBoundingClientRect().top - base.top) * 100) / 100))].filter((y) => y > 1).sort((a, b) => a - b);
  const out: PageCut[] = [];
  let start = 0;
  for (let guard = 0; guard < 80 && (total - start > contentH + 1 || forced.some((f) => f > start + 1)); guard++) {
    const limit = start + contentH;
    const f = forced.find((y) => y > start + 1);
    let cut = 0;
    if (f !== undefined && f <= limit) cut = f;
    else {
      for (const y of sorted) { if (y > start + 1 && y <= limit) cut = y; }
      if (cut - start < contentH * 0.3) cut = limit;  // 알맞은 경계가 없으면 쪽 높이에서 자른다
    }
    out.push({ start, end: cut, splits: tables.filter((t) => t.top < cut - 1 && t.bottom > cut + 1).map((t) => ({ left: t.left, width: t.width })) });
    start = cut;
  }
  if (out.length && total - start <= contentH * (SLACK - 1) && !forced.some((f) => f >= start - 1)) {
    out[out.length - 1] = { ...out[out.length - 1], end: Infinity, splits: [] };  // 마지막에 남은 몇 줄 높이 미만 조각은 앞 쪽에 붙인다
    return out;
  }
  out.push({ start, end: Infinity, splits: [] });
  return out;
}

export function HwpxPage({ layout, width, highlight = [], mark = [], showAi = true }: { layout: Layout; width: number; highlight?: string[]; mark?: string[]; showAi?: boolean }) {
  const pageW = px(layout.page.width);
  const fit = Math.max(0.2, Math.min(1.5, (width - CANVAS_PAD * 2) / pageW));
  const [manual, setManual] = useState<number | null>(null);
  const zoom = manual ?? fit;
  const missing = useMemo(() => missingFonts(layout.fonts), [layout.fonts]);
  const m = layout.page.margin;
  const contentH = px(layout.page.height - m.top - m.bottom);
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
  const bigger = STEPS.find((z) => z > zoom + 0.001);
  const smaller = [...STEPS].reverse().find((z) => z < zoom - 0.001);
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
      <div className="hwpx-bar" role="toolbar" aria-label="서식 보기 배율">
        <button type="button" className="hwpx-zb" aria-label="줄이기" disabled={!smaller} onClick={() => smaller && setManual(smaller)}>−</button>
        <span className="hwpx-pct" aria-live="polite">{Math.round(zoom * 100)}%</span>
        <button type="button" className="hwpx-zb" aria-label="키우기" disabled={!bigger} onClick={() => bigger && setManual(bigger)}>+</button>
        <button type="button" className={'hwpx-fit' + (manual === null ? ' on' : '')} aria-pressed={manual === null} onClick={() => setManual(null)}>폭 맞춤</button>
        <span className="hwpx-sp" />
        {multi && <span className="hwpx-pages" data-testid="hwpx-pages">{cuts.length}쪽</span>}
        {missing.length > 0 && (
          <span className="hwpx-font" role="note"
            title={`이 PC에 없는 글꼴(${missing.join(', ')})은 비슷한 글꼴로 보여 줘요. 한글로 열면 원래 글꼴로 나옵니다. 입력한 값의 줄바꿈 위치도 한글과 조금 다를 수 있어요.`}>
            <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" /><path d="M8 7v4M8 4.6v.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
            대체 글꼴로 표시
          </span>
        )}
      </div>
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

function Blocks({ blocks, hl }: { blocks: Block[]; hl: string[] }) {
  return <>{blocks.map((b, i) => (
    <Fragment key={i}>
      {(b as { page_break?: boolean }).page_break && <div className="hwpx-pb" data-pb="1" />}
      {b.type === 'table' ? <TableView t={b} hl={hl} /> : <ParaView p={b} hl={hl} />}
    </Fragment>
  ))}</>;
}

/** 측정용(보이지 않는) 사본에서는 바뀐 글자 강조를 그리지 않는다(화면 강조로 잡히지 않게). */
const FlashCtx = createContext(true);

function RunView({ r, hl }: { r: Run; hl: string[] }) {
  const flashOn = useContext(FlashCtx);
  const flash = flashOn && (r.flash || (r.text.trim() && hl.some((h) => h && r.text.includes(h))));  // r.flash: 바뀐 글자 범위(flash.ts)
  const marks = useContext(MarkCtx);
  const showAi = useContext(AiCtx);
  const marked = r.text.trim() && marks.some((h) => h && r.text.includes(h));
  const stack = fontStack(r.font);
  const sizePx = ptPx(r.size / 100);
  const segs = segments(r.text);
  const spW = segs.some((g) => g.kind === 'sp') ? spaceWidth(stack, sizePx, r.bold) : null;
  return (
    <span className={[flash ? 'hwpx-flash' : '', marked ? 'hwpx-mark' : '', r.ai && showAi ? 'hwpx-ai' : ''].join(' ').trim() || undefined} style={{
      fontFamily: stack, fontSize: `${r.size / 100}pt`, fontWeight: r.bold ? 700 : 400,
      fontStyle: r.italic ? 'italic' : 'normal', textDecoration: r.underline ? 'underline' : 'none',
      color: r.color || '#000', letterSpacing: 0, wordSpacing: 0,
    }}>{segs.map((g, i) => <span key={i} style={segStyle(g.kind, r.spacing, sizePx, spW)}>{g.text}</span>)}</span>
  );
}

function ParaView({ p, hl }: { p: Para; hl: string[] }) {
  const ratio = paraRatio(p) / 100;
  // 한글의 들여쓰기(양수)는 첫 줄만 안으로, 내어쓰기(음수)는 둘째 줄부터 안으로 들어간다.
  const hang = Math.max(0, -p.margin.indent);
  const maxSize = Math.max(...p.runs.map((r) => r.size), 1000);
  const base: CSSProperties = {
    ...alignCss(p.align), marginLeft: px(p.margin.left), marginRight: px(p.margin.right), paddingLeft: px(hang),
    textIndent: px(p.margin.indent), marginTop: px(p.margin.prev), marginBottom: px(p.margin.next),
    // 문단 자체의 글꼴·크기를 가장 큰 글자에 맞춰 둔다(줄 상자 기준선이 앱 글꼴 때문에 어긋나 줄이 높아지지 않게).
    fontSize: `${maxSize / 100}pt`, fontFamily: fontStack((p.runs.find((r) => r.size === maxSize) ?? p.runs[0])?.font ?? ''), letterSpacing: 0,
  };
  if (p.lines && p.lines.length) {
    const text = p.runs.map((r) => r.text).join('');
    return (
      <div className="hwpx-p" style={base}>
        {p.lines.map((ln, i) => {
          const end = i + 1 < p.lines!.length ? p.lines![i + 1].start : text.length;
          return (
            <div key={i} className="hwpx-line" style={{ height: px(ln.vertsize + ln.spacing), lineHeight: `${px(ln.vertsize)}px`, whiteSpace: 'pre', textIndent: i === 0 ? base.textIndent : 0 }}>
              <span className="hwpx-lc" data-ratio={ratio} style={ratio !== 1 ? { transform: `scaleX(${ratio})` } : undefined}>
                {sliceRuns(p.runs, ln.start, end).map((r, k) => <RunView key={k} r={r} hl={hl} />)}
              </span>{'\u200b'}
            </div>
          );
        })}
      </div>
    );
  }
  const lh = lineHeightPx(p.line_spacing, maxSize / 100);
  // 한글은 줄 간격의 남는 높이를 글자 아래에 둔다(글자 상자 = 글자 크기, 그 아래 간격). CSS는 위아래로 나누므로
  // 남는 높이의 절반만큼 글자를 위로 올려 한글과 같은 자리에 놓는다(문단 높이는 그대로).
  const lift = Math.max(0, (lh - ptPx(maxSize / 100)) / 2);
  const squeeze: CSSProperties = ratio !== 1 ? { transform: `scaleX(${ratio})`, transformOrigin: '0 0', width: `${100 / ratio}%` } : {};
  return (
    <div className="hwpx-p" style={{
      ...base, lineHeight: `${lh}px`, minHeight: lh, whiteSpace: 'pre-wrap', ...(lift > 0.5 ? { position: 'relative', top: -lift } : {}),
      wordBreak: p.keep_word === false ? 'normal' : 'keep-all', overflowWrap: 'anywhere', ...squeeze,
    }}>
      {p.runs.map((r, k) => <RunView key={k} r={r} hl={hl} />)}{'\u200b'}
    </div>
  );
}

function TableView({ t, hl }: { t: Table; hl: string[] }) {
  const rows: Cell[][] = t.rows.map(() => []);
  for (const c of t.cells) rows[c.row]?.push(c);
  for (const r of rows) r.sort((a, b) => a.col - b.col);
  const marks = useContext(MarkCtx);
  const hit = new Set<string>();
  if (marks.length) {
    for (const c of t.cells) {
      if (marks.some((m) => m && cellText(c.blocks) === m.replace(/\s+/g, ''))) {
        hit.add(`${c.row}-${c.col}`);
        const below = t.cells.find((d) => d.col === c.col && d.row === c.row + c.rowspan);
        if (below) hit.add(`${below.row}-${below.col}`);
      }
    }
  }
  return (
    <table className="hwpx-table" style={{ width: px(t.width), tableLayout: 'fixed', borderCollapse: 'collapse' }}>
      <colgroup>{t.cols.map((w, i) => <col key={i} style={{ width: px(w) }} />)}</colgroup>
      <tbody>
        {rows.map((cells, ri) => (
          <tr key={ri} style={{ height: px(t.rows[ri]) }}>
            {cells.map((c) => (
              <td key={`${c.row}-${c.col}`} rowSpan={c.rowspan} colSpan={c.colspan}
                className={[c.blank ? 'hwpx-blank' : '', hit.has(`${c.row}-${c.col}`) ? 'hwpx-mark-cell' : ''].join(' ').trim() || undefined} title={c.blank ? '아직 채울 값이 없는 칸(서식 파일에는 빈칸으로 저장)' : undefined} style={{
                padding: `${px(c.margin.top)}px ${px(c.margin.right)}px ${px(c.margin.bottom)}px ${px(c.margin.left)}px`,
                verticalAlign: c.valign === 'CENTER' ? 'middle' : c.valign === 'BOTTOM' ? 'bottom' : 'top',
                borderLeft: borderCss(c.border.left), borderRight: borderCss(c.border.right),
                borderTop: borderCss(c.border.top), borderBottom: borderCss(c.border.bottom),
                background: c.blank ? undefined : c.fill ?? undefined, overflow: 'hidden',
              }}>
                <Blocks blocks={c.blocks} hl={hl} />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
