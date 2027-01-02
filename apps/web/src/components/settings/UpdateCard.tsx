import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { Check } from '../icons';
import { ErrorBanner } from '../ui';
import { IS_DESKTOP, useIdem } from './shared';

/** 서명된 자료 업데이트(§13.2). [파일 선택]으로 받은 .daup 파일을 고르면 바로 서명·내용을 검사한다(2026-12-04 사용자 요청). */
export function UpdateCard() {
  const [devName, setDevName] = useState('');
  const inspect = useMutation({ mutationFn: async () => (await invoke<any>('updates.inspect', { body: IS_DESKTOP ? {} : { file_name: devName.trim() } })).data });
  const commit = useIdem<any>('updates.commit');
  const pick = () => { commit.reset(); inspect.mutate(); };
  return (
    <div className="card">
      <b>파일로 자료 업데이트(법령·참고자료)</b>
      <p className="nt">업데이트 서버에 연결되지 않는 PC에서 써요. 운영자에게 받은 업데이트 파일(.daup)을 <b>[파일 선택]</b>으로 고르면 발행자 서명과 내용을 먼저 검사해요. 검사 결과를 보고 <b>[업데이트 적용]</b>을 누르면 반영돼요.
        적용 전에 자동으로 안전 백업하고, 이미 만든 문서와 사건별 수신처는 바꾸지 않아요.</p>
      {IS_DESKTOP ? (
        <div><button className="btn pri" disabled={inspect.isPending} onClick={pick}>{inspect.isPending ? '검사 중…' : '파일 선택'}</button></div>
      ) : (
        <form style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); pick(); }}>
          <div className="f" style={{ flex: 1 }}><label htmlFor="up-file">패키지 파일 이름(개발용 웹 화면: 데이터 폴더/updates에 둔 파일)</label>
            <input id="up-file" className="inp" value={devName} onChange={(e) => setDevName(e.target.value)} placeholder="예: content-2027-01.daup" /></div>
          <button className="btn pri" type="submit" disabled={!devName.trim() || inspect.isPending}>파일 선택</button>
        </form>
      )}
      {inspect.error && (inspect.error as any)?.code !== 'CANCELLED' ? <ErrorBanner error={inspect.error} /> : null}
      {inspect.data && (
        <div className="check-box" style={{ marginTop: 6 }}>
          <p style={{ margin: 0 }}><Check /> 서명 확인({inspect.data.signing_key_id}) · {inspect.data.package_id} {inspect.data.previous_version ?? '(새로 설치)'} → {inspect.data.version}
            · 조문 추가 {inspect.data.changes.added} · 변경 {inspect.data.changes.changed} · 삭제 {inspect.data.changes.removed} · 검토 상태 {inspect.data.review_state}</p>
          <p className="nt" style={{ margin: 0 }}>{inspect.data.notice}</p>
          {commit.error ? <ErrorBanner error={commit.error} /> : null}
          {commit.data ? <p className="nt ok-t">적용했습니다(안전 백업: {commit.data.safety_backup}).</p>
            : <button className="btn pri sm" style={{ marginTop: 6 }} disabled={commit.isPending} onClick={() => commit.mutate({ body: { inspect_token: inspect.data.inspect_token } })}>업데이트 적용</button>}
        </div>
      )}
    </div>
  );
}
