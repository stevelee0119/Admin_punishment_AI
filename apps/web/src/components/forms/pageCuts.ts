/** 쪽 나눔(2026-12-05 사용자 요청): 한 쪽 본문 높이를 넘으면 줄·표 행 경계에서 잘라 쪽마다 따로 보여 준다. */
export type PageCut = { start: number; end: number; splits: { left: number; width: number }[] };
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
