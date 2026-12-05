import { useEffect, useRef, useState, type RefObject } from 'react';

/** 본문 찾기(2026-12-05 사용자 요청: 법령 보기에서 Ctrl+F로 본문 검색이 안 됨 — Electron에는 브라우저 찾기 창이 없다).
 *  화면 DOM은 건드리지 않고 CSS Custom Highlight API로 찾은 곳을 칠한다. Ctrl+F(⌘F)로 열고, Enter/Shift+Enter로 다음/이전, Esc로 닫는다. */
type HL = { set: (k: string, v: unknown) => void; delete: (k: string) => void };
const highlights = (): HL | null => (typeof CSS !== 'undefined' && (CSS as unknown as { highlights?: HL }).highlights) || null;
const HighlightCtor = (globalThis as unknown as { Highlight?: new (...r: Range[]) => unknown }).Highlight;

export function findRanges(root: HTMLElement, query: string): Range[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const out: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const t = (n.nodeValue || '').toLowerCase();
    for (let i = t.indexOf(q); i >= 0; i = t.indexOf(q, i + q.length)) {
      const r = document.createRange();
      r.setStart(n, i);
      r.setEnd(n, i + q.length);
      out.push(r);
    }
  }
  return out;
}

export function FindBar({ target, deps }: { target: RefObject<HTMLElement | null>; deps?: unknown }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [idx, setIdx] = useState(0);
  const [ranges, setRanges] = useState<Range[]>([]);
  const inp = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'f') {
        e.preventDefault();
        setOpen(true);
        setTimeout(() => { inp.current?.focus(); inp.current?.select(); }, 0);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    const root = target.current;
    const rs = open && root ? findRanges(root, q) : [];
    setRanges(rs);
    setIdx(0);
  }, [q, open, target, deps]);

  useEffect(() => {
    const h = highlights();
    if (!h || !HighlightCtor) return undefined;
    if (!ranges.length) { h.delete('kn-find'); h.delete('kn-find-cur'); return undefined; }
    h.set('kn-find', new HighlightCtor(...ranges));
    const cur = ranges[Math.min(idx, ranges.length - 1)];
    h.set('kn-find-cur', new HighlightCtor(cur));
    (cur.startContainer.parentElement as HTMLElement | null)?.scrollIntoView({ block: 'center' });
    return () => { h.delete('kn-find'); h.delete('kn-find-cur'); };
  }, [ranges, idx]);

  const step = (d: number) => ranges.length && setIdx((i) => (i + d + ranges.length) % ranges.length);
  if (!open) {
    return <button className="btn sm kn-find-open" onClick={() => { setOpen(true); setTimeout(() => inp.current?.focus(), 0); }} title="본문에서 찾기 (Ctrl+F)">본문 찾기</button>;
  }
  return (
    <div className="kn-find" role="search">
      <label className="sr-only" htmlFor="kn-find-q">본문에서 찾기</label>
      <input id="kn-find-q" ref={inp} className="inp" value={q} placeholder="본문에서 찾기 (Enter 다음, Shift+Enter 이전)"
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') { e.preventDefault(); step(e.shiftKey ? -1 : 1); }
          if (e.key === 'Escape') { setOpen(false); setQ(''); }
        }} />
      <span className="nt kn-find-n" aria-live="polite">{q.trim() ? (ranges.length ? `${idx + 1} / ${ranges.length}` : '없음') : ''}</span>
      <button className="btn sm" onClick={() => step(-1)} disabled={!ranges.length} aria-label="이전 찾기">▲</button>
      <button className="btn sm" onClick={() => step(1)} disabled={!ranges.length} aria-label="다음 찾기">▼</button>
      <button className="btn sm" onClick={() => { setOpen(false); setQ(''); }} aria-label="찾기 닫기">×</button>
    </div>
  );
}
