/** 기한·확인사항 머리의 기간 아치(2026-12-05 사용자 승인: 시안 2 수정안, 피해자 안내 3일 포함·항상 표시).
 *  그림은 절차 사이 기간만 설명한다. 사건별 기한 날짜는 계산하지 않는다.
 *  - 30일: 훈령 제38조①(징계의결 요구일부터 30일 이내 의결; 단서 연장·②항 중지 기간 제외는 원문에서 확인)
 *  - 3일 전 도달: 훈령 제25조①(출석통지서가 개최일 3일 전까지 도달; 요구 고지서 기한이 아님)
 *  - 3일 전 안내: 훈령 제27조①(피해자 개최일시 안내, NOTE-0002) — 신청한 사건에만 해당하지만 머리 그림은 항상 보인다
 *  - 최장 25일: 훈령 제39조(의결서 송부 10일) + 제44조①(의결서를 받은 날부터 15일 안에 조치) — 고정 일수가 아니라 최장 */

export type ArcKey = 's30' | 's3' | 's3v' | 's25';
export type ArcSpec = {
  key: ArcKey; from: string; to: string; label: string; law: string; title: string;
  /** 끝(위원회 개최일)에서 거꾸로 세는 기한은 점선 */
  backward: boolean;
  /** 꼭대기 높이(px)와 이름표 위치(호 위 0~1) */
  height: number; at: number;
};

// 그리는 순서 = 겹칠 때 위에 오는 순서(긴 호 먼저)
export const ARCS: ArcSpec[] = [
  { key: 's30', from: 'referral', to: 'hearing', label: '30일 이내', law: '훈령 제38조①', backward: false, height: 70, at: 0.3,
    title: '징계의결 요구일부터 30일 이내에 의결(훈령 제38조제1항)' },
  { key: 's3', from: 'attend', to: 'hearing', label: '3일 전 도달', law: '훈령 제25조①', backward: true, height: 38, at: 0.5,
    title: '출석통지서는 위원회 개최일 3일 전까지 도달(훈령 제25조제1항)' },
  { key: 's3v', from: 'victim', to: 'hearing', label: '3일 전 안내', law: '훈령 제27조①', backward: true, height: 22, at: 0.5,
    title: '피해자가 신청하면 위원회 개최 3일 전까지 개최일시 안내(훈령 제27조제1항)' },
  { key: 's25', from: 'hearing', to: 'action', label: '최장 25일', law: '훈령 제39조·제44조①', backward: false, height: 22, at: 0.55,
    title: '의결서 송부 10일(훈령 제39조) + 의결서를 받은 날부터 15일 안에 조치(훈령 제44조제1항)' },
];

/** 단계 이름 줄의 기준선 y. 아치는 이 선에서 위로 솟는다. */
export const BASE = 104;
export const HEIGHT = BASE + 10;

export type ArcShape = { spec: ArcSpec; d: string; x0: number; x1: number; tagX: number; tagY: number };

/** 칸 시작 x(글자 시작 = 칸 왼쪽 + 10)로 호 모양과 이름표 자리를 계산한다. 칸이 없으면 그리지 않는다. */
export function arcShapes(textX: Record<string, number>, base = BASE): ArcShape[] {
  const out: ArcShape[] = [];
  for (const spec of ARCS) {
    const a = textX[spec.from], b = textX[spec.to];
    if (a === undefined || b === undefined) continue;
    const x0 = a + 3, x1 = b + 3, m = (x0 + x1) / 2, h = spec.height, t = spec.at;
    out.push({
      spec, x0, x1,
      d: `M${x0} ${base} Q${m} ${base - h * 2} ${x1} ${base}`,
      tagX: x0 + (x1 - x0) * t,
      tagY: base - h * 2 * 2 * t * (1 - t),  // 2차 베지어 위의 점(조절점 높이 2h → 꼭대기 h)
    });
  }
  return out;
}
