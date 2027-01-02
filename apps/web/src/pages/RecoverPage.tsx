import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { useAuthStatus } from '../lib/auth';
import { ErrorBanner, Skeleton } from '../components/ui';
import { RestoreCard } from '../components/settings/RestoreCard';
import type { BackupRow } from '../components/settings/BackupCard';

type Recovery = { backups: (BackupRow & { questions: string[] })[] };

/** 무슨 일이 있었고 무엇을 하면 되는지(vault.code별). */
const SITUATION: Record<string, { title: string; what: string }> = {
  header_damaged: { title: '저장소를 여는 파일이 깨졌어요', what: '사건 자료는 그대로 있어요. 이 PC의 백업을 만들 때 쓰던 비밀번호로 다시 열 수 있어요.' },
  header_missing: { title: '저장소를 여는 파일이 없어요', what: '사건 자료나 백업은 남아 있어요. 백업을 만들 때 쓰던 비밀번호로 다시 열거나, 백업에서 복원해 주세요.' },
  db_missing: { title: '사건 자료 파일이 없어요', what: '백업에서 복원하면 백업한 때의 자료로 돌아가요.' },
  db_damaged: { title: '사건 자료 파일이 깨졌어요', what: '비밀번호는 맞지만 자료를 읽을 수 없어요. 백업에서 복원하면 백업한 때의 자료로 돌아가요.' },
  pages_damaged: { title: '사건 자료 일부가 깨졌어요', what: '읽히는 사건은 계속 볼 수 있지만 더 깨질 수 있어요. 필요한 문서를 먼저 저장하고, 백업에서 복원해 주세요.' },
};
const START = { title: '백업으로 시작하기', what: '다른 PC에서 쓰던 자료를 백업 파일로 가져와요. 백업 당시 비밀번호가 필요해요.' };

/** 여는 파일만 깨졌을 때: 백업 당시 비밀번호로 지금 자료를 그대로 다시 연다. */
function ReopenCard({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState('');
  const open = useMutation({
    mutationFn: async () => (await invoke('recovery.reopen', { body: { password: pw } })).data,
    onSuccess: onDone,
    onSettled: () => setPw(''),
  });
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); open.mutate(); }}>
      <b>비밀번호로 다시 열기</b>
      <p className="nt">지금 자료를 잃지 않는 방법이에요. 먼저 해 보세요.</p>
      <div className="rc-row">
        <div className="f"><label htmlFor="rc-pw">공용 비밀번호</label>
          <input id="rc-pw" className="inp" type="password" autoFocus autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></div>
        <button className="btn pri" type="submit" disabled={!pw || open.isPending}>다시 열기</button>
      </div>
      {open.error ? <ErrorBanner error={open.error} /> : null}
    </form>
  );
}

/** 백업도 없을 때. 남은 파일은 지우지 않고 옮겨 둔다. */
function StartOverCard({ onDone }: { onDone: () => void }) {
  const [ack, setAck] = useState(false);
  const over = useMutation({ mutationFn: async () => (await invoke<{ folder: string }>('recovery.startOver', { body: { ack } })).data });
  if (over.data) {
    return (
      <div className="card" role="status">
        <b>남은 파일을 옮겨 두었어요</b>
        <p className="nt">데이터 폴더의 ‘{over.data.folder}’에 그대로 있어요. 프로그램이 지우지 않아요.</p>
        <button className="btn pri" type="button" onClick={onDone}>처음 설정으로 가기</button>
      </div>
    );
  }
  return (
    <details className="card rc-over">
      <summary>되살릴 백업이 없나요?</summary>
      <p className="nt">깨진 저장소와 이 PC의 백업을 다른 폴더로 옮기고 처음부터 다시 설정해요. 옮긴 파일은 지우지 않지만 지금까지의 사건은 프로그램에 보이지 않아요.</p>
      <label className="rc-ack"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />사건이 비어 있는 상태로 새로 시작합니다.</label>
      {over.error ? <ErrorBanner error={over.error} /> : null}
      <button className="btn dg sm" type="button" disabled={!ack || over.isPending} onClick={() => over.mutate()}>새로 시작</button>
    </details>
  );
}

/** /recover 저장소가 깨졌거나 새 PC일 때 로그인 전에 쓰는 복구 화면(2027-01-02). 저장소가 멀쩡하면 서버가 막는다. */
export function RecoverPage() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const auth = useAuthStatus().data;
  const q = useQuery({ queryKey: ['recovery'], queryFn: async () => (await invoke<Recovery>('recovery.view')).data, gcTime: 0 });
  const code = auth?.vault?.code ?? '';
  const now = SITUATION[code] ?? START;
  const go = async (to: string) => { await qc.invalidateQueries({ queryKey: ['auth'] }); nav(to, { replace: true }); };
  const backups = q.data?.backups ?? [];
  return (
    <div className="app login-bg">
      <main className="rc-wrap">
        <header>
          <h1>{now.title}</h1>
          <p>{now.what}</p>
        </header>
        {q.isLoading ? <Skeleton /> : q.error ? <ErrorBanner error={q.error} onRetry={() => q.refetch()} /> : (
          <>
            {code.startsWith('header') && backups.length > 0 && <ReopenCard onDone={() => go('/home')} />}
            <RestoreCard backups={backups} before />
            {code && code !== 'pages_damaged' && <StartOverCard onDone={() => go('/setup')} />}
          </>
        )}
        {!code && <p className="nt"><Link to="/setup">처음부터 설정하기</Link></p>}
        {code === 'pages_damaged' && <p className="nt"><Link to={auth?.unlocked ? '/home' : '/unlock'}>{auth?.unlocked ? '사건으로 돌아가기' : '지금 자료로 로그인하기'}</Link></p>}
      </main>
    </div>
  );
}
