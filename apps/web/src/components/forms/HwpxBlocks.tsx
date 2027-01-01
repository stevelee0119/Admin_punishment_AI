import { Fragment, createContext, useContext, type CSSProperties } from 'react';
import { alignCss, borderCss, fontStack, lineHeightPx, paraRatio, ptPx, px, segments, segStyle, sliceRuns, spaceWidth, type Block, type Cell, type Para, type Run, type Table } from './hwpxStyle';

// 서식 본문 그리기: 문단·줄·글자 묶음·표(HwpxPage가 쪽에 담는다).

/** 계속 음영으로 보여 줄 글자(단계 안내용, 2026-12-05): 그 글자가 든 줄과, 표 칸이면 그 칸과 바로 아래 칸(서명란)을 칠한다. */
export const MarkCtx = createContext<string[]>([]);
export const AiCtx = createContext<boolean>(true);  // AI 정리 노란 표시를 보일지(반영 뒤 10초, FormPreview)
// 칸의 글자(안쪽 표는 빼고)에서 띄어쓰기를 없앤 것. 칸 전체가 표시 글자와 같을 때만 칸을 칠한다(큰 칸 전체가 칠해지지 않게).
const cellText = (bs: Block[]): string => bs.map((b) => (b.type === 'p' ? b.runs.map((r) => r.text).join('') : '')).join('').replace(/\s+/g, '');

export function Blocks({ blocks, hl }: { blocks: Block[]; hl: string[] }) {
  return <>{blocks.map((b, i) => (
    <Fragment key={i}>
      {(b as { page_break?: boolean }).page_break && <div className="hwpx-pb" data-pb="1" />}
      {b.type === 'table' ? <TableView t={b} hl={hl} /> : <ParaView p={b} hl={hl} />}
    </Fragment>
  ))}</>;
}

/** 측정용(보이지 않는) 사본에서는 바뀐 글자 강조를 그리지 않는다(화면 강조로 잡히지 않게). */
export const FlashCtx = createContext(true);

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
