import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { useUpdateStatus, type UpdateStatus } from '../../lib/update';
import { ErrorBanner } from '../ui';

const OFF = {
  no_server: '업데이트 서버 주소가 없어 새 판을 자동으로 받지 않아요. 담당자가 설치본 폴더의 update-server.txt에 주소를 적고 install_all.cmd를 실행하면 켜져요.',
  no_key: '이 판에는 서명 공개키가 들어 있지 않아 새 판을 자동으로 받지 않아요. 공개키를 넣은 판을 한 번 직접 설치하면 켜져요.',
};

function programLine(s: UpdateStatus): string {
  const to = `${s.current} → ${s.target}`;
  switch (s.phase) {
    case 'ready': return `${to} 준비됨(프로그램을 끄면 설치돼요)`;
    case 'failed': return `${to} 설치 실패(두 번)`;
    case 'blocked': return `${to} 설치 미룸(AI 모델을 옮기지 못함)`;
    case 'no_space': return `${to} 빈 공간이 모자라 받지 못함`;
    case 'downloading': return s.target ? `${to} 내려받는 중 ${s.percent}%` : `${s.current} (자료·모델 내려받는 중 ${s.percent}%)`;
    default: return s.target ? `${to} 곧 내려받아요` : s.checkedAt ? `${s.current} (최신)` : s.current;
  }
}

function ServerForm({ server }: { server: string | null }) {
  const qc = useQueryClient();
  const [text, setText] = useState(server ?? '');
  const save = useMutation({ mutationFn: async () => (await invoke<{ saved: boolean }>('update.setServer', { body: { server: text.trim() } })).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['update'] }) });
  return (
    <form style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <div className="f" style={{ flex: 1 }}><label htmlFor="up-server">서버 주소</label>
        <input id="up-server" className="inp" value={text} onChange={(e) => setText(e.target.value)} /></div>
      <button className="btn" type="submit" disabled={!text.trim() || save.isPending}>주소 저장</button>
      {save.data && <span className="nt" role="status">{save.data.saved ? '저장했어요.' : '저장하지 못했어요. http:// 또는 https://로 시작하는 주소를 적어 주세요.'}</span>}
    </form>
  );
}

/** 설정 › 업데이트: 프로그램·자료의 판과 자동 업데이트 상태(2027-01-03 자동 업데이트 설계 8절). */
export function AppUpdateCard() {
  const qc = useQueryClient();
  const q = useUpdateStatus(true);
  const check = useMutation({ mutationFn: async () => (await invoke<UpdateStatus>('update.check')).data, onSettled: () => qc.invalidateQueries({ queryKey: ['update'] }) });
  const s = q.data;
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <b>프로그램·자료 자동 업데이트</b>
      {!window.da && <p className="nt">개발용 웹 화면에는 업데이트 기능이 없어요. 데스크톱 앱에서 확인해 주세요.</p>}
      {q.error ? <ErrorBanner error={q.error} /> : null}
      {s && (
        <>
          <p className="nt">하루에 한 번 업데이트 서버를 확인해 새 판을 받아 둬요. 프로그램은 끌 때나 켤 때 물어본 뒤 설치하고, 법령·자료는 잠금을 풀 때 바뀌어요. 이 PC의 정보나 사건 내용은 서버로 보내지 않아요.</p>
          {s.reason && <p className="nt">{OFF[s.reason]}</p>}
          <table className="tbl"><tbody>
            <tr><td>프로그램</td><td>{programLine(s)}</td></tr>
            <tr><td>자료</td><td>{s.content ?? '번호 없음'}</td></tr>
            <tr><td>마지막 확인</td><td>{s.checkedAt ? new Date(s.checkedAt).toLocaleString('ko-KR', { hour12: false }) : '아직 확인하지 못했어요'}</td></tr>
            {!s.operator && s.server && <tr><td>서버 주소</td><td>{s.server}</td></tr>}
          </tbody></table>
          {s.operator && <ServerForm server={s.server} />}
          <div><button type="button" className="btn" disabled={!s.enabled || check.isPending} onClick={() => check.mutate()}>{check.isPending ? '확인 중…' : '지금 확인'}</button></div>
        </>
      )}
    </div>
  );
}
