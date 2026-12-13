import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { STEP_TITLES, type Case } from '../../lib/types';
import { stepRoute, type RouteKind } from '../../lib/route';

/** 상단 10단계 (PRD §3.2·§3.3). 진행률은 ‘현재 안내 단계 N/10’이며 법적 업무 완료율이 아니다.
 *  지난 단계는 다시 열어 정정할 수 있고, 미래 단계는 미리보기만 제공한다.
 *  4단계 건의가 불요구·서면경고면 10칸은 그대로 두고 칸 이름을 바꾸거나 '해당 없음'으로 흐리게 한다(2026-12-13 시안 1안).
 *  경로가 바뀌는 순간에는 한 번만 전환 모션(칸 접힘·주황 고리·배지 미끄러짐·색 바래기·안내 띠, 사용자 선택)을 보인다(움직임 줄이기 설정이면 움직임 없음). */
const SHIFT_MS = 3200; // 모션은 약 2초, 막대 아래 안내 띠는 3초쯤 보인 뒤 접힌다

export function StepProgress({ c, viewing }: { c: Case; viewing: number }) {
  const nav = useNavigate();
  const ref = useRef<HTMLOListElement>(null);
  const route = stepRoute(c);
  const prev = useRef<{ id: string; kind: RouteKind } | null>(null);
  const [shift, setShift] = useState<{ n: number; kind: RouteKind } | null>(null);
  useEffect(() => {
    ref.current?.querySelector('[data-current="true"]')?.scrollIntoView({ inline: 'center', block: 'nearest' });
  }, [c.current_step]);
  useEffect(() => {
    const p = prev.current;
    prev.current = { id: c.id, kind: route.kind };
    if (!p || p.id !== c.id || p.kind === route.kind) return; // 처음 그릴 때·다른 사건으로 바뀔 때는 움직이지 않는다
    setShift((s) => ({ n: (s?.n ?? 0) + 1, kind: route.kind }));
    const t = window.setTimeout(() => setShift(null), SHIFT_MS);
    return () => window.clearTimeout(t);
  }, [c.id, route.kind]);
  const na = new Set(route.na);
  let order = 0;
  return (
    <section className={'card st' + (shift ? ' route-shift' : '')} aria-label="진행 단계" data-route={route.kind}>
      <b>
        진행 단계<span className="frac">{c.current_step}/10</span>
        {route.badge && <span key={route.kind} className="route-badge" data-kind={route.kind}>{route.badge}</span>}
      </b>
      <ol ref={ref}>
        {STEP_TITLES.map((base, i) => {
          const n = i + 1;
          const st = c.steps.find((s) => s.step === n);
          const t = route.titles[n] ?? base;
          const off = na.has(n);
          const renamed = n in route.titles;
          const done = !off && st && (st.state === 'advanced' || st.state === 'advanced_with_exception');
          const cls = [n === viewing ? 'on' : done ? 'dn' : '', off ? 'na' : '', renamed ? 'renamed' : ''].filter(Boolean).join(' ');
          const future = n > c.current_step;
          const open = off ? [] : st?.open_items ?? [];
          // 전환 모션의 순서(흐려지는 칸·이름이 바뀌는 칸만, 왼쪽부터 차례로)
          const delay = off || renamed ? order++ : 0;
          return (
            <li key={n} className={cls + (open.length ? ' has-open' : '')} data-current={n === c.current_step}
                style={{ ['--i' as string]: delay }}>
              <button
                type="button"
                disabled={future || off}
                aria-current={n === viewing ? 'step' : undefined}
                aria-disabled={off || undefined}
                title={off ? `${base} — 이 사건(${route.badge})에서는 해당 없음` : future ? `${t} — 앞 단계를 진행한 뒤 열 수 있습니다` : open.length ? `${t} — 확인할 항목: ${open.join(', ')}` : t}
                onClick={() => nav(`/cases/${c.id}/steps/${n}`)}
              >
                <span className="dot">{n}</span>
                <span className="t" key={t}>{n === 1 ? <>사건 등록·<br />기초검토</> : t}</span>
                {off && <span className="rv na-tag">해당 없음</span>}
                {open.length > 0 && <span className="rv open" aria-label={`확인할 항목 ${open.length}건: ${open.join(', ')}`}>확인 {open.length}</span>}
                {!off && open.length === 0 && st?.state === 'advanced_with_exception' && <span className="rv">예외 진행</span>}
                {!off && st?.needs_review && <span className="rv">재검토</span>}
              </button>
            </li>
          );
        })}
      </ol>
      <div className={'route-band' + (shift && route.announce ? ' show' : '')} role="status" aria-live="polite">
        {shift && route.announce ? <div>{route.announce}</div> : null}
      </div>
    </section>
  );
}
