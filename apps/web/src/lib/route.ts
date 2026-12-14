import type { Case } from './types';

/** 진행 경로(2026-12-13 사용자 결정, 시안 1안): 기본은 표준 10단계. 칸 이름·'해당 없음'은 **징계권자의 최종 결정**(authority_referral)이
 *  있을 때만 바뀐다 — 징계간사의 4단계 건의(referral_decision)가 '불요구'여도 막대는 표준 그대로다.
 *  - hearing: 표준(징계의결요구, 또는 불요구 건의 뒤 징계권자 결정 전)
 *  - nonref: 징계권자 결정 '징계의결불요구' → 4단계 다음 10단계 결과 정리(5~9단계 해당 없음)
 *  - warning: 징계권자 결정 '징계의결불요구(서면경고)' → 6·9단계 해당 없음
 *  불요구 경로도 10단계 결과 정리(징계사건기록·결과보고)는 거친다(2026-12-14 사용자 결정).
 *  - withdrawn: 7단계에서 서면경고 철회 → 8단계도 해당 없음
 *  판단은 백엔드 domain/route.py와 같은 값(known인 값만)을 본다. */
export type RouteKind = 'hearing' | 'nonref' | 'warning' | 'withdrawn';

export type StepRoute = {
  kind: RouteKind;
  badge: string | null;
  titles: Record<number, string>;
  na: number[];
  announce: string;
};

function val(c: Case, k: string): unknown {
  const cell = c.case_fields?.[k];
  return cell && cell.knowledge_state === 'known' ? cell.value : undefined;
}

const HEARING: StepRoute = { kind: 'hearing', badge: null, titles: {}, na: [], announce: '' };

export function stepRoute(c: Case): StepRoute {
  const decided = val(c, 'authority_referral');
  if (decided === 'warning') {
    const titles = { 5: '불요구 사유서·사전통지', 7: '징계권자 조치(유지·철회)', 8: '경고장 수여' };
    if (val(c, 'warning_decision') === 'withdraw') {
      return {
        kind: 'withdrawn', badge: '서면경고 철회', titles: { ...titles, 7: '서면경고 철회' }, na: [6, 8, 9],
        announce: '서면경고를 철회해 경고장은 만들지 않아요. 6·8·9단계는 해당 없고 10단계에서 결과를 정리해요.',
      };
    }
    return {
      kind: 'warning', badge: '서면경고', titles, na: [6, 9],
      announce: '징계권자가 징계의결불요구(서면경고)로 결정해 진행 단계가 바뀌었어요. 위원회를 열지 않아 6·9단계는 해당 없고 10단계에서 결과를 정리해요.',
    };
  }
  if (decided === 'not_required') {
    return {
      kind: 'nonref', badge: '징계의결불요구', titles: {}, na: [5, 6, 7, 8, 9],
      announce: '징계권자가 징계의결불요구로 결정해 진행 단계가 바뀌었어요. 5~9단계는 해당 없고 4단계 다음은 10단계 결과 정리예요.',
    };
  }
  return HEARING;
}
