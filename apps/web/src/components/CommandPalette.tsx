import { useEffect, useMemo, useRef, useState } from 'react';
import { useMatch, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { STEP_TITLES, caseName, type Case, type CaseRow } from '../lib/types';
import { useUi } from '../lib/store';

type Item = { id: string; group: string; label: string; hint?: string; run: () => void };

/**
 * 검색·이동(Ctrl+K). 업무 도구(Linear 등)의 명령 팔레트 방식: 메뉴 위치를 몰라도 이름을 쳐서 바로 간다.
 * 사건·단계·메뉴·동작을 한곳에서 찾는다. 입력한 검색어는 화면 상태에만 두고 저장하지 않는다.
 */
export function CommandPalette({ onNewCase, onLock }: { onNewCase: () => void; onLock: () => void }) {
  const open = useUi((s) => s.paletteOpen);
  const setOpen = useUi((s) => s.setPalette);
  const nav = useNavigate();
  const inCase = useMatch('/cases/:caseId/steps/:step');
  const caseId = inCase?.params.caseId;
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const back = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setOpen(!useUi.getState().paletteOpen); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [setOpen]);
  useEffect(() => {
    if (open) { back.current = document.activeElement as HTMLElement; setQ(''); setSel(0); window.setTimeout(() => input.current?.focus(), 0); }
    else back.current?.focus?.();
  }, [open]);

  const cases = useQuery({ queryKey: ['cases', 'palette'], enabled: open,
    queryFn: async () => (await invoke<CaseRow[]>('cases.list', { query: {} })).data });
  const cur = useQuery({ queryKey: ['case', caseId], enabled: open && !!caseId,
    queryFn: async () => (await invoke<Case>('cases.get', { params: { caseId: caseId! } })).data });

  const items: Item[] = useMemo(() => {
    const go = (to: string) => () => nav(to);
    const out: Item[] = [
      { id: 'new', group: '동작', label: '새 사건 시작', run: onNewCase },
      { id: 'lock', group: '동작', label: '잠금', hint: '화면을 잠그고 비밀번호로 다시 열기', run: onLock },
    ];
    const c = cur.data;
    if (c) {
      STEP_TITLES.forEach((t, i) => {
        const n = i + 1;
        if (n <= c.current_step) out.push({ id: `step${n}`, group: '이 사건의 단계', label: `${n}단계 ${t}`, hint: n === c.current_step ? '지금 단계' : '지난 단계', run: go(`/cases/${c.id}/steps/${n}`) });
      });
    }
    for (const r of cases.data ?? []) {
      out.push({ id: `case-${r.id}`, group: '사건', label: caseName(r), hint: `${r.internal_number}, ${r.current_step}단계`, run: go(`/cases/${r.id}/steps/${r.current_step}`) });
    }
    out.push(
      { id: 'list', group: '메뉴', label: '사건 목록', run: go('/cases') },
      { id: 'rem', group: '메뉴', label: '기한·확인사항', run: go('/reminders') },
      { id: 'kn', group: '메뉴', label: '법령·서식 찾기', run: go('/knowledge') },
      { id: 'set', group: '메뉴', label: '설정', run: go('/settings') },
      { id: 'help', group: '메뉴', label: '도움말', run: go('/help') },
    );
    return out;
  }, [cases.data, cur.data, nav, onNewCase, onLock]);

  const shown = useMemo(() => {
    const k = q.replace(/\s+/g, '');
    return k ? items.filter((it) => (it.label + (it.hint ?? '')).replace(/\s+/g, '').includes(k)) : items;
  }, [items, q]);
  useEffect(() => { setSel(0); }, [q]);

  if (!open) return null;
  const pick = (it: Item | undefined) => { if (!it) return; setOpen(false); it.run(); };
  let lastGroup = '';
  return (
    <div className="cp-back" onMouseDown={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
      <div className="cp" role="dialog" aria-modal="true" aria-label="검색·이동">
        <input ref={input} className="cp-in" value={q} placeholder="사건, 단계, 메뉴를 찾아 이동해요" aria-label="검색어"
          role="combobox" aria-expanded="true" aria-controls="cp-list" aria-activedescendant={shown[sel] ? `cp-${shown[sel].id}` : undefined}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setSel((s) => Math.min(s + 1, shown.length - 1)); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
            else if (e.key === 'Enter') { e.preventDefault(); pick(shown[sel]); }
            else if (e.key === 'Escape') { e.preventDefault(); setOpen(false); }
          }} />
        <ul id="cp-list" className="cp-list" role="listbox">
          {shown.length === 0 && <li className="cp-empty">찾는 항목이 없어요. 다른 낱말로 찾아보세요.</li>}
          {shown.map((it, i) => {
            const head = it.group !== lastGroup ? <li className="cp-group" role="presentation">{it.group}</li> : null;
            lastGroup = it.group;
            return [head,
              <li key={it.id} id={`cp-${it.id}`} role="option" aria-selected={i === sel} className={'cp-item' + (i === sel ? ' on' : '')}
                onMouseEnter={() => setSel(i)} onMouseDown={(e) => { e.preventDefault(); pick(it); }}>
                <span>{it.label}</span>{it.hint && <span className="cp-hint">{it.hint}</span>}
              </li>];
          })}
        </ul>
        <div className="cp-foot"><kbd>↑</kbd><kbd>↓</kbd> 고르기 <kbd>Enter</kbd> 이동 <kbd>Esc</kbd> 닫기</div>
      </div>
    </div>
  );
}
