import { useQueryClient } from '@tanstack/react-query';
import { Chip, ErrorBanner } from '../ui';
import { useIdem } from './shared';

export type BackupRow = { id: string; created_at: string; kind: string; app_version: string; verified_state: string; file_name: string };
export const KIND: Record<string, string> = { daily: '자동', manual: '수동·종료 시', pre_update: '업데이트 전 안전', pre_restore: '복원 전 안전' };

/** 백업 목록·만들기·내보내기 (§12.3~12.4, 2026-12-04 사용자 결정: 30분 사용마다 자동 백업 / 2026-12-31: 가장 새 것 + 앞선 날의 것 하나). */
export function BackupCard({ backups }: { backups: BackupRow[] }) {
  const qc = useQueryClient();
  const create = useIdem<{ file_name: string }>('backups.create');
  const exp = useIdem<{ file_name: string; notice: string }>('backups.export');
  return (
    <div className="card">
      <b>백업</b>
      <p className="nt">사건 내용은 입력하는 즉시 암호화되어 저장돼요. 백업은 그 저장소를 통째로 복사해 두는 것이에요.
        잠금되지 않은 채 30분 넘게 쓰면 바뀐 내용이 있을 때 자동으로 백업하고, 프로그램을 끌 때 마지막 백업 뒤 바뀐 내용이 있으면 백업할지 물어요.
        새 백업은 다시 열어 확인한 뒤, 가장 새 백업과 앞선 날의 마지막 백업 하나만 남기고 지워요(업데이트 전·복원 전 안전 백업은 종류별로 하나씩 따로 남겨요).
        디스크 고장에 대비해 ‘내보내기’로 다른 저장장치에도 보관하세요. 내보낸 파일은 앱이 지우지 않아요.</p>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th>만든 때</th><th>종류</th><th>파일</th><th><span className="sr-only">작업</span></th></tr></thead>
        <tbody>{backups.length === 0 ? <tr><td colSpan={4}><Chip tone="w">아직 없음</Chip></td></tr> : backups.map((b) => (
          <tr key={b.id}><td>{new Date(b.created_at).toLocaleString('ko-KR', { hour12: false })}</td><td>{KIND[b.kind] ?? b.kind}</td><td className="nt">{b.file_name}</td>
            <td><button className="btn sm" disabled={exp.isPending} onClick={() => exp.mutate({ params: { backupId: b.id }, body: {} }, { onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }) })}>내보내기</button></td></tr>
        ))}</tbody>
      </table></div>
      {(create.error || exp.error) ? <ErrorBanner error={create.error || exp.error} /> : null}
      {exp.data && <p className="nt ok-t">내보냈습니다: {exp.data.file_name}. {exp.data.notice}</p>}
      {create.data && <p className="nt ok-t">백업 파일을 만들었습니다: {create.data.file_name}</p>}
      <div style={{ marginTop: 8 }}><button className="btn" disabled={create.isPending}
        onClick={() => create.mutate({ body: {} }, { onSettled: () => qc.invalidateQueries({ queryKey: ['settings'] }) })}>지금 백업 만들기</button></div>
    </div>
  );
}
