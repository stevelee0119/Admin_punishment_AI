import { useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { STEP_TITLES, type Case } from '../../lib/types';

/** 상단 10단계 (PRD §3.2·§3.3). 진행률은 ‘현재 안내 단계 N/10’이며 법적 업무 완료율이 아니다.
 *  지난 단계는 다시 열어 정정할 수 있고, 미래 단계는 미리보기만 제공한다. */
export function StepProgress({ c, viewing }: { c: Case; viewing: number }) {
  const nav = useNavigate();
  const ref = useRef<HTMLOListElement>(null);
  useEffect(() => {
    ref.current?.querySelector('[data-current="true"]')?.scrollIntoView({ inline: 'center', block: 'nearest' });
  }, [c.current_step]);
  return (
    <section className="card st" aria-label="진행 단계">
      <b>진행 단계<span className="frac">{c.current_step}/10</span></b>
      <ol ref={ref}>
        {STEP_TITLES.map((t, i) => {
          const n = i + 1;
          const st = c.steps.find((s) => s.step === n);
          const done = st && (st.state === 'advanced' || st.state === 'advanced_with_exception');
          const cls = n === viewing ? 'on' : done ? 'dn' : '';
          const future = n > c.current_step;
          const open = st?.open_items ?? [];
          return (
            <li key={t} className={cls + (open.length ? ' has-open' : '')} data-current={n === c.current_step}>
              <button
                type="button"
                disabled={future}
                aria-current={n === viewing ? 'step' : undefined}
                title={future ? `${t} — 앞 단계를 진행한 뒤 열 수 있습니다` : open.length ? `${t} — 확인할 항목: ${open.join(', ')}` : t}
                onClick={() => nav(`/cases/${c.id}/steps/${n}`)}
              >
                <span className="dot">{n}</span>
                <span className="t">{n === 1 ? <>사건 등록·<br />기초검토</> : t}</span>
                {open.length > 0 && <span className="rv open" aria-label={`확인할 항목 ${open.length}건: ${open.join(', ')}`}>확인 {open.length}</span>}
                {open.length === 0 && st?.state === 'advanced_with_exception' && <span className="rv">예외 진행</span>}
                {st?.needs_review && <span className="rv">재검토</span>}
              </button>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
