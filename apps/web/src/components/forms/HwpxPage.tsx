import { useMemo, useState, type CSSProperties } from 'react';
import '../../styles/forms.css';
import { alignCss, borderCss, fontStack, missingFonts, paraRatio, px, sliceRuns, type Block, type Cell, type Layout, type Para, type Run, type Table } from './hwpxStyle';

/**
 * 서식 직접 그리기(사용자 결정 2026-11-30): 채운 HWPX의 배치 JSON을 원본의 글꼴·글자 크기·칸 너비대로 그린다.
 * - 원본 문단은 한글이 저장한 줄 나눔 위치를 그대로 쓰고, 값을 쓴 문단은 칸 너비 안에서 브라우저가 줄을 바꾼다.
 * - 기본은 패널 폭에 맞춘 A4 쪽(폭 맞춤). 도구줄에서 줄이기·키우기·폭 맞춤을 고른다(CSS zoom).
 * - 채울 칸인데 값이 없는 칸은 화면에서만 옅은 노란색으로 보여 준다(서식 파일에는 표시하지 않음, 사용자 결정 2026-12-02).
 */
const STEPS = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
const CANVAS_PAD = 12;

export function HwpxPage({ layout, width, highlight = [] }: { layout: Layout; width: number; highlight?: string[] }) {
  const pageW = px(layout.page.width);
  const fit = Math.max(0.2, Math.min(1.5, (width - CANVAS_PAD * 2) / pageW));
  const [manual, setManual] = useState<number | null>(null);
  const zoom = manual ?? fit;
  const missing = useMemo(() => missingFonts(layout.fonts), [layout.fonts]);
  const m = layout.page.margin;
  const bigger = STEPS.find((z) => z > zoom + 0.001);
  const smaller = [...STEPS].reverse().find((z) => z < zoom - 0.001);
  return (
    <div className="hwpx-view">
      <div className="hwpx-bar" role="toolbar" aria-label="서식 보기 배율">
        <button type="button" className="hwpx-zb" aria-label="줄이기" disabled={!smaller} onClick={() => smaller && setManual(smaller)}>−</button>
        <span className="hwpx-pct" aria-live="polite">{Math.round(zoom * 100)}%</span>
        <button type="button" className="hwpx-zb" aria-label="키우기" disabled={!bigger} onClick={() => bigger && setManual(bigger)}>+</button>
        <button type="button" className={'hwpx-fit' + (manual === null ? ' on' : '')} aria-pressed={manual === null} onClick={() => setManual(null)}>폭 맞춤</button>
        <span className="hwpx-sp" />
        {missing.length > 0 && (
          <span className="hwpx-font" role="note"
            title={`이 PC에 없는 글꼴(${missing.join(', ')})은 비슷한 글꼴로 보여 줘요. 한글로 열면 원래 글꼴로 나옵니다. 입력한 값의 줄바꿈 위치도 한글과 조금 다를 수 있어요.`}>
            <svg width="12" height="12" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" strokeWidth="1.5" /><path d="M8 7v4M8 4.6v.1" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" /></svg>
            대체 글꼴로 표시
          </span>
        )}
      </div>
      <div className="hwpx-canvas" style={{ padding: CANVAS_PAD }}>
        <div className="hwpx-page" data-testid="hwpx-page" style={{
          width: px(layout.page.width - m.left - m.right), minHeight: px(layout.page.height - m.top - m.bottom), zoom,
          padding: `${px(m.top)}px ${px(m.right)}px ${px(m.bottom)}px ${px(m.left)}px`,
        } as CSSProperties}>
          <Blocks blocks={layout.blocks} hl={highlight} />
        </div>
      </div>
    </div>
  );
}

function Blocks({ blocks, hl }: { blocks: Block[]; hl: string[] }) {
  return <>{blocks.map((b, i) => (b.type === 'table' ? <TableView key={i} t={b} hl={hl} /> : <ParaView key={i} p={b} hl={hl} />))}</>;
}

function RunView({ r, hl }: { r: Run; hl: string[] }) {
  const flash = r.text.trim() && hl.some((h) => h && r.text.includes(h));
  return (
    <span className={flash ? 'hwpx-flash' : undefined} style={{
      fontFamily: fontStack(r.font), fontSize: `${r.size / 100}pt`, fontWeight: r.bold ? 700 : 400,
      fontStyle: r.italic ? 'italic' : 'normal', textDecoration: r.underline ? 'underline' : 'none',
      color: r.color || '#000', letterSpacing: r.spacing ? `${r.spacing / 100}em` : undefined,
    }}>{r.text}</span>
  );
}

function ParaView({ p, hl }: { p: Para; hl: string[] }) {
  const ratio = paraRatio(p) / 100;
  // 한글의 들여쓰기(양수)는 첫 줄만 안으로, 내어쓰기(음수)는 둘째 줄부터 안으로 들어간다.
  const hang = Math.max(0, -p.margin.indent);
  const base: CSSProperties = {
    ...alignCss(p.align), marginLeft: px(p.margin.left), marginRight: px(p.margin.right), paddingLeft: px(hang),
    textIndent: px(p.margin.indent), marginTop: px(p.margin.prev), marginBottom: px(p.margin.next),
  };
  const squeeze: CSSProperties = ratio !== 1 ? { transform: `scaleX(${ratio})`, transformOrigin: '0 0', width: `${100 / ratio}%` } : {};
  const maxSize = Math.max(...p.runs.map((r) => r.size), 1000);
  if (p.lines && p.lines.length) {
    const text = p.runs.map((r) => r.text).join('');
    return (
      <div className="hwpx-p" style={base}>
        {p.lines.map((ln, i) => {
          const end = i + 1 < p.lines!.length ? p.lines![i + 1].start : text.length;
          return (
            <div key={i} className="hwpx-line" style={{ height: px(ln.vertsize + ln.spacing), lineHeight: `${px(ln.vertsize)}px`, whiteSpace: 'pre', ...squeeze, textIndent: i === 0 ? base.textIndent : 0 }}>
              {sliceRuns(p.runs, ln.start, end).map((r, k) => <RunView key={k} r={r} hl={hl} />)}{'​'}
            </div>
          );
        })}
      </div>
    );
  }
  const ls = p.line_spacing;
  const lineHeight = ls.type === 'PERCENT' ? String(ls.value / 100) : ls.type === 'FIXED' ? `${px(ls.value)}px` : String(1.6);
  return (
    <div className="hwpx-p" style={{ ...base, lineHeight, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', minHeight: `${(maxSize / 100) * 1.33}px`, ...squeeze }}>
      {p.runs.map((r, k) => <RunView key={k} r={r} hl={hl} />)}{'​'}
    </div>
  );
}

function TableView({ t, hl }: { t: Table; hl: string[] }) {
  const rows: Cell[][] = t.rows.map(() => []);
  for (const c of t.cells) rows[c.row]?.push(c);
  for (const r of rows) r.sort((a, b) => a.col - b.col);
  return (
    <table className="hwpx-table" style={{ width: px(t.width), tableLayout: 'fixed', borderCollapse: 'collapse' }}>
      <colgroup>{t.cols.map((w, i) => <col key={i} style={{ width: px(w) }} />)}</colgroup>
      <tbody>
        {rows.map((cells, ri) => (
          <tr key={ri} style={{ height: px(t.rows[ri]) }}>
            {cells.map((c) => (
              <td key={`${c.row}-${c.col}`} rowSpan={c.rowspan} colSpan={c.colspan}
                className={c.blank ? 'hwpx-blank' : undefined} title={c.blank ? '아직 채울 값이 없는 칸(서식 파일에는 빈칸으로 저장)' : undefined} style={{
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
