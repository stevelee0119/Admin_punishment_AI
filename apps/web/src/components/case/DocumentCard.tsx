import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '../../lib/api';
import type { Case, DocEntry } from '../../lib/types';
import { Chip, ErrorBanner } from '../ui';
import { Check } from '../icons';
import { focusPath } from './focusPath';
import { MismatchNotice } from './MismatchNotice';
import { useIdemMutation } from './hooks';
import { watchHangul } from './useHangulSync';

export function DocumentCard({ c, d, plain = false }: { c: Case; d: DocEntry; plain?: boolean }) {
  const qc = useQueryClient();
  const v = d.latest_version;
  const [note, setNote] = useState<string | null>(null);
  const done = () => Promise.all([qc.invalidateQueries({ queryKey: ['step', c.id] }), qc.invalidateQueries({ queryKey: ['case', c.id] })]);
  // 2026-12-05 사용자 결정: '초안 만들기' 버튼을 없앤다(우측 미리보기가 이미 초안). 파일 저장·한글에서 수정·작성 완료는
  // 고정된 판(버전)이 필요하므로, 아직 판이 없으면 누를 때 먼저 현재 사건 정보로 판을 만든 뒤 이어서 실행한다.
  const create = useIdemMutation<void, any>('documents.create', () => ({ params: { caseId: c.id }, body: { type_id: d.type_id, expected_revision: c.revision } }), done);
  const exp = useIdemMutation<string, any>('documents.export', (id) => ({ params: { versionId: id }, body: {} }),
    (r) => setNote(`저장했습니다: ${r.file_name}. ${r.notice}`));
  const complete = useIdemMutation<{ id: string; accept?: boolean }, any>('documents.complete', ({ id, accept }) => ({ params: { versionId: id }, body: { expected_revision: c.revision, acknowledged: true, ...(accept ? { accept_mismatch: true } : {}) } }),
    (r) => { if (r?.allegation_snapshot_version) setNote(`작성 완료했습니다. 이 내용으로 혐의사실 v${r.allegation_snapshot_version}을 확정했어요.`); return done(); });
  // 한글에서 수정(옛 이름 '한글로 열기'): 저장 위치를 묻지 않고 현재 초안을 열기용 사본(새 이름)으로 만들어 설치된 한컴 한글로 연다(main이 OS 기본 연결 프로그램 사용).
  const openHangul = useIdemMutation<string, any>('documents.openInHangul', (id) => ({ params: { versionId: id }, body: {} }),
    (r) => { watchHangul(c.id); setNote(`한글에서 열었습니다: ${r.file_name}. ${r.notice ?? ''}`); });
  const withVersion = async (run: (id: string) => unknown) => {
    setNote(null);
    try {
      // 판이 없거나 사건 정보가 바뀐 뒤의 옛 판이면 지금 사건 정보로 새 판을 만들어 쓴다(우측 미리보기와 같은 내용).
      // 그래서 따로 누르던 '수정 내용 반영' 버튼은 지웠다(2026-12-12 사용자 요청: 한글 저장 반영과 기능 중복).
      const stale = !v || v.review_required || v.case_revision !== c.revision;
      const id = stale ? (await create.mutateAsync()).id : v.id;
      run(id);
    } catch { /* 오류는 create.error로 보인다 */ }
  };
  const openErr = openHangul.error instanceof ApiError && openHangul.error.code === 'OPEN_UNAVAILABLE' ? null : openHangul.error;
  const mismatch = complete.error instanceof ApiError && complete.error.code === 'MISMATCH_UNRESOLVED' ? (complete.error.details.mismatches as string[] ?? [complete.error.message]) : null;
  const completeErr = mismatch ? null : complete.error;
  const publicForm = useIdemMutation<void, any>('publicForms.export', () => ({ params: { caseId: c.id, formId: d.public_form! }, body: {} }),
    (r) => setNote(`${r.file_name} 저장. ${r.notice}`));
  if (!d.available) {
    return (
      <div className="dc compact" style={{ opacity: 0.85 }}>
        <span className="hw" aria-label="HWPX 문서">HWPX</span><b style={{ fontSize: 14 }}>{d.type_id} {d.title}</b><span className="sp" />
        <Chip tone="w">{d.optional ? '조건부' : '해당 시'}</Chip>
        <span className="nt" style={{ flexBasis: '100%' }}>{d.unavailable_reason}</span>
      </div>
    );
  }
  const missing = v ? v.missing.length : d.missing_now.length;
  const statusChip = !v ? <Chip>초안</Chip>
    : v.status === 'completed' ? <Chip tone="ok">작성 완료 v{v.version_no}</Chip>
    : <Chip tone="w">초안 v{v.version_no}</Chip>;
  return (
    <div className="dc">
      <div className="row" style={{ minHeight: 26 }}>
        <span className="hw" aria-label="HWPX 문서">HWPX</span><b>{d.type_id} {d.title}</b>{d.optional && <Chip>선택</Chip>}<span className="sp" />{statusChip}
      </div>
      {/* 서식 설명 줄('필수 누락 없음 · 붙임 「…」 — … · 검토 전 원문')은 2026-12-12 사용자 요청으로 지움. 빈 내용은 아래 목록, 재검토는 그대로 알림 */}
      {/* 공식 서식이 아닌 문서는 그 사실만 짧게 남긴다(지침: 공식 서식이 없으면 '공식 서식 아님' 표시) */}
      {(d.origin === 'development_sample' || d.origin === 'pending_form') && <p className="nt">{d.origin === 'development_sample' ? '개발용 예시 · 공식 서식 아님' : '공식 서식 아님'}</p>}
      {v?.review_required && <p className="nt"><span className="w-t">현재 정보와 달라 재검토 필요</span></p>}
      {(create.error || exp.error || completeErr || openErr) ? <ErrorBanner error={create.error || exp.error || completeErr || openErr} /> : null}
      {mismatch && <MismatchNotice items={mismatch} pending={complete.isPending || create.isPending} onAccept={() => withVersion((id) => complete.mutate({ id, accept: true }))} />}
      {note && <p className="nt">{note}</p>}
      {openHangul.error instanceof ApiError && openHangul.error.code === 'OPEN_UNAVAILABLE' ? <p className="nt">{openHangul.error.message}</p> : null}
      {publicForm.error ? <ErrorBanner error={publicForm.error} /> : null}
      {(
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {/* 2026-12-04 사용자 요청: 버튼 이름을 하는 일에 맞춤(HWPX 저장→파일 저장, 한글로 열기→한글에서 수정). '수정 내용 반영'은 2026-12-12 삭제(위 withVersion이 새 판을 만듦) */}
          <button className="btn sm" disabled={exp.isPending || create.isPending} title="저장 위치와 파일 이름을 골라 HWPX 파일로 저장합니다" onClick={() => withVersion((id) => exp.mutate(id))}>파일 저장</button>
          <button className="btn sm" disabled={openHangul.isPending || create.isPending} title="현재 초안을 한컴 한글로 엽니다. 한글에서 고친 뒤 저장(Ctrl+S)하면 우측 초안과 이후 단계 문서에 반영돼요" onClick={() => withVersion((id) => openHangul.mutate(id))}>한글에서 수정</button>
          {/* 2026-12-03 사용자 요청: 작성 완료 여부를 버튼 모양으로 구분(완료 전: 강조 버튼, 완료: 초록 확인 표시) */}
          {v && v.status === 'completed' && !v.review_required ? (
            <span className="btn sm done-b" role="status" aria-label="작성 완료됨"><Check /> 작성 완료됨</span>
          ) : (
            <button className="btn pri sm" disabled={complete.isPending || create.isPending} onClick={() => withVersion((id) => complete.mutate({ id }))} title="빈 내용·최신 여부를 확인한 뒤 작성 완료로 표시합니다">작성 완료</button>
          )}
          {/* 2026-12-05: 육군규정 서식 대기 문서(진술서·진술조서 등)도 빈 문서를 저장할 수 있게(공식 서식 아님 표시 포함) */}
          {d.public_form && (d.origin === 'pending_form'
            ? <button className="btn sm" disabled={publicForm.isPending} title="육군규정 서식을 받기 전의 빈 문서(공식 서식 아님)를 HWPX로 저장합니다" onClick={() => publicForm.mutate()}>빈 서식 저장</button>
            : <button className="btn sm" disabled={publicForm.isPending} title={`빈 원본 서식: ${d.form_label ?? d.title}`} onClick={() => publicForm.mutate()}>빈 원본 서식 저장</button>)}
        </div>
      )}
      {missing > 0 && (
        <ul className="nt" style={{ margin: 0, paddingLeft: 18 }}>
          {(v ? v.missing : d.missing_now).slice(0, 5).map((m) => (
            <li key={m.path}>{plain ? m.label : <button className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => focusPath(m.path, m.label)}>{m.label}</button>}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
