import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { useUpdateStatus, type InstallResult, type UpdateStatus } from '../lib/update';

const PROBLEM: Partial<Record<UpdateStatus['phase'], (v: string) => string>> = {
  failed: (v) => `새 판(${v}) 설치에 두 번 실패해 멈췄어요. 지금 판은 그대로 쓸 수 있어요. 담당자에게 알려 주세요. 다음 새 판이 나오면 다시 설치해요.`,
  no_space: () => '디스크에 빈 공간이 모자라 새 판을 받지 못했어요. 쓰지 않는 파일을 비워 주세요. 한 시간 뒤에 다시 받아요.',
  blocked: () => '설치 폴더 안의 AI 모델을 옮기지 못해 새 판 설치를 미뤘어요. 프로그램을 모두 끄고 다시 켜 주세요. 계속 보이면 담당자에게 알려 주세요.',
};

const REFUSED = {
  backup: '백업하지 못해 설치하지 않았어요.',
  newer: '그사이 더 새 판이 나와 새로 받고 있어요. 다 받으면 다시 알려 드려요.',
  gone: '서버에서 이 판을 거둬들였거나 받아 둔 파일이 바뀌어 설치하지 않았어요.',
};

function Ready({ s }: { s: UpdateStatus }) {
  const [open, setOpen] = useState(false);
  const go = useMutation({ mutationFn: async () => (await invoke<InstallResult>('update.installNow')).data });
  const r = go.data;
  return (
    <div className="banner info update-note" role="status">
      <div style={{ flex: 1 }}>
        <div>{`새 판(${s.target})이 준비됐어요. 프로그램을 끄면 설치돼요.`}</div>
        {open && <ul>{s.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        {r && !r.started && <div>{REFUSED[r.reason ?? 'gone']}{r.why ? ` ${r.why}` : ''}</div>}
        {go.error ? <div>설치를 시작하지 못했어요. 프로그램을 끄면 다시 물어요.</div> : null}
      </div>
      {s.notes.length > 0 && <button type="button" className="btn sm" aria-expanded={open} onClick={() => setOpen(!open)}>바뀐 점</button>}
      <button type="button" className="btn sm" disabled={go.isPending || r?.started} onClick={() => go.mutate()}>{go.isPending || r?.started ? '설치 준비 중…' : '지금 설치하고 다시 켜기'}</button>
    </div>
  );
}

type Applied = { version: string; added: number; changed: number; removed: number };

/** 자료가 바뀌었다는 알림은 [확인]을 누를 때까지 한 번만(확인한 번호는 암호화 저장소의 설정에 남김). */
function ContentNotice() {
  const qc = useQueryClient();
  const s = useQuery({ queryKey: ['settings'], queryFn: async () => (await invoke<{ values: Record<string, unknown> }>('settings.get')).data });
  const a = s.data?.values?.['updates.last_applied'] as Applied | undefined;
  const ack = useMutation({
    mutationFn: async (version: string) => invoke('settings.patch', { body: { values: { 'notice.content_ack': version } } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
  });
  if (!a || s.data?.values['notice.content_ack'] === a.version) return null;
  return (
    <div className="banner info" role="status">
      <span style={{ flex: 1 }}>{`법령·자료가 새 판으로 바뀌었어요(추가 ${a.added}·변경 ${a.changed}·삭제 ${a.removed}).`}</span>
      <button type="button" className="btn sm" disabled={ack.isPending} onClick={() => ack.mutate(a.version)}>확인</button>
    </div>
  );
}

/** 화면 위의 업데이트 알림(2027-01-03 자동 업데이트 설계 8절). 입력 중인 글은 건드리지 않는다. */
export function UpdateNotice() {
  const s = useUpdateStatus().data;
  const [later, setLater] = useState<string | null>(null);
  const problem = s && PROBLEM[s.phase];
  return (
    <>
      {s?.phase === 'ready' && <Ready s={s} />}
      {problem && later !== s.phase && (
        <div className="banner w" role="status">
          <span style={{ flex: 1 }}>{problem(s.target ?? '')}</span>
          <button type="button" className="btn sm" onClick={() => setLater(s.phase)}>나중에</button>
        </div>
      )}
      <ContentNotice />
    </>
  );
}
