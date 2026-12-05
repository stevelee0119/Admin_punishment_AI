import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { invoke, newKey } from '../../lib/api';
import { caseName, type CaseRow } from '../../lib/types';
import { Check, Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';

export type BackupRow = { id: string; created_at: string; kind: string; app_version: string; verified_state: string; file_name: string };
const KIND: Record<string, string> = { daily: '자동', manual: '수동·종료 시', pre_update: '업데이트 전 안전', pre_restore: '복원 전 안전' };
/** 데스크톱 앱이면 OS 파일 선택 창을 연다(main이 고른 파일에만 권한을 준다). 개발용 웹 화면은 데이터 폴더의 파일 이름을 적는다. */
export const IS_DESKTOP = typeof window !== 'undefined' && !!(window as any).da;

function useIdem<T>(op: string) {
  const key = useRef(newKey());
  return useMutation({
    mutationFn: async (req: { params?: any; body: any }) => (await invoke<T>(op, { ...req, idempotencyKey: key.current })).data,
    onSuccess: () => { key.current = newKey(); },
  });
}

/** 백업 목록·만들기·내보내기 (§12.3~12.4, 2026-12-04 사용자 결정: 30분 사용마다 자동 백업, 직전 백업은 지움). */
export function BackupCard({ backups }: { backups: BackupRow[] }) {
  const qc = useQueryClient();
  const create = useIdem<{ file_name: string }>('backups.create');
  const exp = useIdem<{ file_name: string; notice: string }>('backups.export');
  return (
    <div className="card">
      <b>백업</b>
      <p className="nt">사건 내용은 입력하는 즉시 암호화되어 저장돼요. 백업은 그 저장소를 통째로 복사해 두는 것이에요.
        잠금되지 않은 채 30분 넘게 쓰면 바뀐 내용이 있을 때 자동으로 백업하고, 프로그램을 끌 때 마지막 백업 뒤 바뀐 내용이 있으면 백업할지 물어요.
        새 백업이 끝나면 직전 백업은 지워서 가장 새 백업 하나만 남겨요(업데이트 전·복원 전 안전 백업은 종류별로 하나씩 따로 남겨요).
        디스크 고장에 대비해 ‘내보내기’로 다른 저장장치에도 보관하세요. 내보낸 파일은 앱이 지우지 않아요.</p>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th>만든 때</th><th>종류</th><th>파일</th><th><span className="sr-only">작업</span></th></tr></thead>
        <tbody>{backups.length === 0 ? <tr><td colSpan={4}><Chip tone="w">아직 없음</Chip></td></tr> : backups.map((b) => (
          <tr key={b.id}><td>{new Date(b.created_at).toLocaleString('ko-KR', { hour12: false })}</td><td>{KIND[b.kind] ?? b.kind}</td><td className="nt">{b.file_name}</td>
            <td><button className="btn sm" disabled={exp.isPending} onClick={() => exp.mutate({ params: { backupId: b.id }, body: {} })}>내보내기</button></td></tr>
        ))}</tbody>
      </table></div>
      {(create.error || exp.error) ? <ErrorBanner error={create.error || exp.error} /> : null}
      {exp.data && <p className="nt ok-t">내보냈습니다: {exp.data.file_name}. {exp.data.notice}</p>}
      {create.data && <p className="nt ok-t">백업 파일을 만들었습니다: {create.data.file_name}</p>}
      <div style={{ marginTop: 8 }}><button className="btn" disabled={create.isPending}
        onClick={() => create.mutate({ body: {} }, { onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }) })}>지금 백업 만들기</button></div>
    </div>
  );
}

/** 복원(2026-12-04 사용자 요청: 내보낸 파일 불러오기 메뉴를 분명히): 백업 고르기(이 PC 목록 또는 [백업 파일 선택]) → 당시 비밀번호/복구키로 검사
 * → 미리보기 → ‘현재 자료 대체’ 확인 → 안전 백업 후 교체 → 다시 잠금 해제. */
export function RestoreCard({ backups }: { backups: BackupRow[] }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [src, setSrc] = useState<'list' | 'file'>(backups.length ? 'list' : 'file');
  const [bid, setBid] = useState(backups[0]?.id ?? '');
  const [devName, setDevName] = useState('');
  const [mode, setMode] = useState<'password' | 'answers' | 'recovery'>('password');
  const [secret, setSecret] = useState('');
  // 본인 확인 답: 처음엔 지금 질문을 보이고, 백업 당시 질문이 다르면 서버가 알려 준 당시 질문으로 바꾼다.
  const cur = useQuery({ queryKey: ['auth', 'questions'], queryFn: async () => (await invoke<{ questions: string[] }>('auth.questions')).data });
  const [bkQuestions, setBkQuestions] = useState<string[] | null>(null);
  const questions = bkQuestions ?? cur.data?.questions ?? [];
  const [answers, setAnswers] = useState<string[]>(['', '', '']);
  const [ack, setAck] = useState(false);
  const inspect = useMutation({
    mutationFn: async () => (await invoke<any>('restores.inspect', { body: {
      ...(src === 'list' ? { backup_id: bid } : IS_DESKTOP ? {} : { file_name: devName.trim() }),
      ...(mode === 'answers' ? { answers } : { [mode === 'password' ? 'password' : 'recovery_key']: secret }) } })).data,
    onSettled: () => { setSecret(''); setAnswers(['', '', '']); },
    onError: (e) => {
      const qs = (e as any)?.details?.questions;
      if (Array.isArray(qs) && qs.length) setBkQuestions(qs);
    },
  });
  const commit = useMutation({
    mutationFn: async () => (await invoke<any>('restores.commit', { body: { inspect_token: inspect.data.inspect_token, replace_ack: true } })).data,
    onSuccess: () => { qc.clear(); nav('/unlock', { replace: true }); },
  });
  const hasSecret = mode === 'answers' ? questions.length > 0 && answers.slice(0, questions.length).every((a) => a.trim()) : !!secret;
  const ready = hasSecret && (src === 'list' ? !!bid : IS_DESKTOP || !!devName.trim());
  return (
    <div className="card">
      <b>백업에서 복원</b>
      <p className="nt">이 PC의 백업이나, ‘내보내기’로 다른 곳에 저장해 둔 백업 파일(.dabk)을 불러와 복원해요. 다른 PC에서 만든 백업도 돼요.
        백업 당시 비밀번호나 당시 본인 확인 답(예전 백업은 당시 복구키)이 필요해요. 복원 전에 현재 자료를 자동으로 안전 백업하고, 실패하면 현재 자료로 되돌려요.</p>
      <div style={{ display: 'flex', gap: 6 }} role="radiogroup" aria-label="복원할 백업">
        <button type="button" role="radio" aria-checked={src === 'list'} disabled={!backups.length} className={'btn sm' + (src === 'list' ? ' pri' : '')}
          onClick={() => { setSrc('list'); inspect.reset(); setBkQuestions(null); }}>이 PC의 백업</button>
        <button type="button" role="radio" aria-checked={src === 'file'} className={'btn sm' + (src === 'file' ? ' pri' : '')}
          onClick={() => { setSrc('file'); inspect.reset(); setBkQuestions(null); }}>내보낸 백업 파일</button>
      </div>
      {src === 'list' ? (
        <div className="f" style={{ marginTop: 6 }}><label htmlFor="rs-file">이 PC의 백업</label>
          <select id="rs-file" className="inp" value={bid} onChange={(e) => { setBid(e.target.value); inspect.reset(); setBkQuestions(null); }}>
            {backups.map((b) => <option key={b.id} value={b.id}>{new Date(b.created_at).toLocaleString('ko-KR', { hour12: false })} · {KIND[b.kind] ?? b.kind}</option>)}
          </select></div>
      ) : IS_DESKTOP ? (
        <p className="nt" style={{ marginTop: 6 }}>아래에서 비밀번호를 넣고 <b>[백업 파일 선택·검사]</b>를 누르면 파일 선택 창이 열려요. USB 등에 내보내 둔 .dabk 파일을 고르세요.</p>
      ) : (
        <div className="f" style={{ marginTop: 6 }}><label htmlFor="rs-dev">백업 파일 이름(개발용 웹 화면: 데이터 폴더/backups에 둔 파일)</label>
          <input id="rs-dev" className="inp" value={devName} onChange={(e) => setDevName(e.target.value)} placeholder="예: backup-2026-12-04-xxxxxxxx.dabk" /></div>
      )}
      <div style={{ display: 'flex', gap: 6, marginTop: 6 }} role="radiogroup" aria-label="해제 방법">
        <button type="button" role="radio" aria-checked={mode === 'password'} className={'btn sm' + (mode === 'password' ? ' pri' : '')} onClick={() => setMode('password')}>당시 비밀번호</button>
        <button type="button" role="radio" aria-checked={mode === 'answers'} className={'btn sm' + (mode === 'answers' ? ' pri' : '')} onClick={() => setMode('answers')}>당시 본인 확인 답</button>
        <button type="button" role="radio" aria-checked={mode === 'recovery'} className={'btn sm' + (mode === 'recovery' ? ' pri' : '')} onClick={() => setMode('recovery')}>당시 복구키(예전 백업)</button>
      </div>
      <form style={{ display: 'flex', gap: 8, alignItems: 'flex-end', marginTop: 6, flexWrap: 'wrap' }} onSubmit={(e) => { e.preventDefault(); inspect.mutate(); }}>
        {mode === 'answers' ? (
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 6, minWidth: 260 }}>
            {bkQuestions && <p className="nt w-t" style={{ margin: 0 }}>이 백업은 당시 질문이 지금과 달라요. 아래 당시 질문에 답해 주세요.</p>}
            {!questions.length && <p className="nt" style={{ margin: 0 }}>본인 확인 질문이 없어요. 백업 당시 비밀번호로 열어 주세요.</p>}
            {questions.map((q, i) => (
              <div className="f" key={q}><label htmlFor={`rs-a${i}`}>{q}</label>
                <input id={`rs-a${i}`} className="inp" type="password" autoComplete="off" value={answers[i] ?? ''}
                  onChange={(e) => setAnswers(answers.map((a, j) => (j === i ? e.target.value : a)))} /></div>
            ))}
          </div>
        ) : (
          <div className="f" style={{ flex: 1 }}><label htmlFor="rs-secret">{mode === 'password' ? '백업 당시 비밀번호' : '백업 당시 복구키'}</label>
            <input id="rs-secret" className="inp" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} /></div>
        )}
        <button className="btn" type="submit" disabled={!ready || inspect.isPending}>{src === 'file' && IS_DESKTOP ? '백업 파일 선택·검사' : '검사'}</button>
      </form>
      {inspect.error && (inspect.error as any)?.code !== 'CANCELLED' ? <ErrorBanner error={inspect.error} /> : null}
      {inspect.data && (
        <div className="check-box" style={{ marginTop: 6 }}>
          <p style={{ margin: 0 }}><Check /> 검사 통과 · 만든 때 {inspect.data.created_at} · 앱 {inspect.data.app_version} · 사건 {inspect.data.case_count}건 · 보관 파일 {inspect.data.blob_count}개</p>
          {inspect.data.notices.map((n: string) => <p key={n} className="nt" style={{ margin: 0 }}>· {n}</p>)}
          <label style={{ display: 'flex', gap: 6, marginTop: 6 }}><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />현재 자료를 이 백업으로 대체합니다.</label>
          {commit.error ? <ErrorBanner error={commit.error} /> : null}
          <button className="btn dg sm" style={{ marginTop: 6 }} disabled={!ack || commit.isPending} onClick={() => commit.mutate()}>현재 자료 대체</button>
        </div>
      )}
    </div>
  );
}

/** 사건 삭제(§12.6): 종결과 분리된 별도 동작. 여러 사건을 골라(2026-12-04 사용자 요청) 미리보기 → 확인 문구 한 번 → 일괄 삭제. */
export function DeleteCaseCard() {
  const qc = useQueryClient();
  const cases = useQuery({ queryKey: ['cases', 'all-for-delete'], queryFn: async () => (await invoke<CaseRow[]>('cases.list', { query: {} })).data });
  const [sel, setSel] = useState<string[]>([]);
  const [text, setText] = useState('');
  // 삭제 완료 안내는 미리보기와 따로 둔다(2026-12-03 사용자 보고: 결과를 남겨 두면 다음 삭제 버튼이 꺼져 있었다).
  const [done, setDone] = useState('');
  const preview = useMutation({ mutationFn: async () => (await invoke<any>('cases.deletionPreviewMany', { body: { case_ids: sel } })).data });
  const del = useIdem<any>('cases.deleteMany');
  const rows = cases.data ?? [];
  const reset = () => { preview.reset(); del.reset(); setText(''); setDone(''); };
  const toggle = (id: string) => { setSel(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]); reset(); };
  const all = rows.length > 0 && sel.length === rows.length;
  return (
    <div className="card danger">
      <b className="e-t">사건 삭제</b>
      <p className="nt">종결한 사건은 삭제되지 않고 보관돼요. 삭제는 이 화면에서만 할 수 있어요. 여러 사건을 골라 한 번에 지울 수 있어요. 이미 만든 백업과 내보낸 HWPX는 지워지지 않으며, 백업을 복원하면 삭제한 사건이 다시 나타날 수 있어요.</p>
      {rows.length === 0 ? <p className="nt">삭제할 사건이 없어요.</p> : (
        <div className="tbl-wrap" style={{ maxHeight: 260, overflowY: 'auto' }}><table className="tbl">
          <thead><tr>
            <th style={{ width: 36 }}><input type="checkbox" aria-label="모두 선택" checked={all} onChange={() => { setSel(all ? [] : rows.map((c) => c.id)); reset(); }} /></th>
            <th>번호</th><th>사건명</th></tr></thead>
          <tbody>{rows.map((c) => (
            <tr key={c.id} onClick={() => toggle(c.id)} style={{ cursor: 'pointer' }}>
              <td><input type="checkbox" aria-label={`${c.title} 선택`} checked={sel.includes(c.id)} onChange={() => toggle(c.id)} onClick={(e) => e.stopPropagation()} /></td>
              <td className="nt">{c.internal_number}</td><td>{caseName(c)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 6 }}>
        <span className="nt" style={{ flex: 1 }}>{sel.length ? `${sel.length}건 선택` : '삭제할 사건을 고르세요.'}</span>
        <button className="btn" disabled={!sel.length || preview.isPending} onClick={() => preview.mutate()}>삭제 범위 확인</button>
      </div>
      {preview.error ? <ErrorBanner error={preview.error} /> : null}
      {done && !preview.data && <p className="nt ok-t">{done}</p>}
      {preview.data && (
        <div className="check-box" style={{ marginTop: 6 }}>
          <p style={{ margin: 0 }}><Warn /> <b>사건 {preview.data.cases.length}건</b> — 대화 {preview.data.counts.messages}건, 문서 {preview.data.counts.documents}종({preview.data.counts.document_versions}개 버전), 예외 기록 {preview.data.counts.exceptions}건, 상태 기록 {preview.data.counts.events}건</p>
          <ul className="nt" style={{ margin: '4px 0', paddingLeft: 18 }}>
            {preview.data.cases.map((c: any) => <li key={c.case_id}>{c.internal_number} · {c.title}</li>)}
          </ul>
          {preview.data.notices.map((n: string) => <p key={n} className="nt" style={{ margin: 0 }}>· {n}</p>)}
          <div className="f" style={{ marginTop: 6 }}><label htmlFor="del-text">확인 문구 ‘{preview.data.confirm_text}’를 입력하세요</label>
            <input id="del-text" className="inp" value={text} onChange={(e) => setText(e.target.value)} /></div>
          {del.error ? <ErrorBanner error={del.error} /> : null}
          <button className="btn dg sm" disabled={text !== preview.data.confirm_text || del.isPending}
            onClick={() => del.mutate({ body: { case_ids: sel, preview_token: preview.data.preview_token, confirm_text: text,
              expected_revisions: Object.fromEntries(rows.filter((c) => sel.includes(c.id)).map((c) => [c.id, c.revision])) } },
              { onSuccess: (r: any) => { qc.invalidateQueries({ queryKey: ['cases'] }); setSel([]); setText(''); preview.reset(); del.reset(); setDone(r?.notice ?? '사건을 삭제했어요.'); } })}>
            선택한 사건 {preview.data.cases.length}건 삭제</button>
        </div>
      )}
    </div>
  );
}

/** 서명된 자료 업데이트(§13.2). [파일 선택]으로 받은 .daup 파일을 고르면 바로 서명·내용을 검사한다(2026-12-04 사용자 요청). */
export function UpdateCard() {
  const [devName, setDevName] = useState('');
  const inspect = useMutation({ mutationFn: async () => (await invoke<any>('updates.inspect', { body: IS_DESKTOP ? {} : { file_name: devName.trim() } })).data });
  const commit = useIdem<any>('updates.commit');
  const pick = () => { commit.reset(); inspect.mutate(); };
  return (
    <div className="card">
      <b>자료 업데이트(법령·서식 원문)</b>
      <p className="nt">운영자에게 받은 업데이트 파일(.daup)을 <b>[파일 선택]</b>으로 고르면 발행자 서명과 내용을 먼저 검사해요. 검사 결과를 보고 <b>[업데이트 적용]</b>을 누르면 반영돼요.
        적용 전에 자동으로 안전 백업하고, 이미 만든 문서와 사건별 수신처는 바꾸지 않아요. 앱 실행파일 업데이트는 설치 프로그램으로 해요.</p>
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

type SysItem = { key: string; label: string; value: number | boolean | string | null; minimum: string; recommended: string; meets_min: boolean | null; ok: boolean | null };
/** 최소·권장 사양 안내와 현재 PC 점검(사용자 결정 2026-11-30). AI는 사양과 관계없이 켜 둔다(2026-12-01: A.X 4.0 Light 하나로 통합). */
export function SystemCard() {
  const q = useQuery({ queryKey: ['system'], queryFn: async () => (await invoke<any>('system.check')).data });
  if (!q.data) return q.error ? <ErrorBanner error={q.error} /> : null;
  const d = q.data;
  const show = (v: SysItem['value'], k: string) => (v === null ? '확인 불가' : typeof v === 'boolean' ? (v ? '지원' : '미지원') : k === 'ram_gb' || k === 'free_disk_gb' ? `${v}GB` : String(v));
  const verdict = (i: SysItem) => (i.meets_min === null ? <Chip tone="w">확인 불가</Chip> : !i.meets_min ? <Chip tone="w">최소 미달</Chip>
    : i.ok === false ? <Chip tone="brand">권장 미달</Chip> : <Chip tone="ok">충족</Chip>);
  return (
    <div className="card">
      <b>이 PC 점검 · 최소/권장 사양</b>
      <p className="nt">AI(A.X 4.0 Light: 정보 정리·문장 고르기·AI 설명, 의미 검색)는 모두 이 PC 안에서만 실행돼요. 최소 사양: {d.minimum.text}. 권장 사양: {d.recommended.text}. {d.recommended.note}</p>
      <table className="tbl"><thead><tr><th>항목</th><th>이 PC</th><th>최소</th><th>권장</th><th>판정</th></tr></thead>
        <tbody>
          <tr><td>운영체제</td><td>{d.os}</td><td colSpan={2}>{d.recommended.os}</td><td /></tr>
          {d.items.filter((i: SysItem) => i.key !== 'avx2').map((i: SysItem) => (
            <tr key={i.key}><td>{i.label}</td><td>{show(i.value, i.key)}</td><td>{i.minimum}</td><td>{i.recommended}</td><td>{verdict(i)}</td></tr>
          ))}
          <tr><td>AI 모델</td><td colSpan={4}>{d.ai.available ? (d.ai.kind === 'mock' ? '개발용 Mock(실제 AI 아님)' : `사용 중 · ${d.ai.build_id}`) : `사용 불가 — ${d.ai.reason ?? '모델 파일 확인 필요'}`}
            {d.ai.available && d.ai.reason ? <div className="nt w-t">{d.ai.reason}</div> : null}</td></tr>
          {(d.models ?? []).map((m: { key: string; label: string; available: boolean; note: string | null }) => (
            <tr key={m.key}><td>{m.label}</td><td colSpan={4}>{m.available ? <Chip tone="ok">사용 중</Chip> : <><Chip tone="w">없음</Chip> <span className="nt">{m.note}</span></>}</td></tr>
          ))}
        </tbody></table>
      <p className={'nt' + (d.meets_recommended ? ' ok-t' : ' w-t')} style={{ marginTop: 6 }}>{d.message}</p>
    </div>
  );
}

/** 최소 사양 미달 PC에서 첫 화면에 한 번 알린다(AI는 끄지 않음). */
export function MinimumSpecNotice() {
  const q = useQuery({ queryKey: ['system'], queryFn: async () => (await invoke<any>('system.check')).data, staleTime: Infinity });
  if (!q.data || q.data.meets_minimum) return null;
  return (
    <div className="banner w" role="status" style={{ width: 'min(560px, 100%)' }}>
      <Warn />
      <span style={{ flex: 1 }}>{q.data.message} 최소 사양: {q.data.minimum.text}. 자세한 점검 결과는 ‘설정 › AI·PC 사양’에서 볼 수 있어요.</span>
    </div>
  );
}

/** 수신처 후보 등록(§4.12). 검증된 디렉터리가 아니라 사용자가 확인한 값이다. */
export function RoutesCard({ values, onSave, pending, error }: { values: { purpose: string; destination: string }[]; onSave: (v: { purpose: string; destination: string }[]) => void; pending: boolean; error: unknown }) {
  const P: Record<string, string> = { approval: '승인 건의', order: '인사명령 통보', edu: '입소 의뢰', report: '결과보고', numbering: '징계번호 부여', appeal: '항고 접수' };
  const [rows, setRows] = useState(values.length ? values : [{ purpose: 'report', destination: '' }]);
  return (
    <div className="card">
      <b>자주 쓰는 수신처</b>
      <p className="nt">부대 이름에서 수신처를 추정하지 않아요. 여기 등록한 값은 ‘사용자가 확인한 후보’로만 보이고, 사건마다 확인한 뒤 문서에 들어가요. 등록을 바꿔도 기존 사건·문서는 바뀌지 않아요.</p>
      {rows.map((r, i) => (
        <div key={i} className="row" style={{ minHeight: 0, gap: 6, marginTop: 4 }}>
          <label className="sr-only" htmlFor={`rt-p-${i}`}>목적</label>
          <select id={`rt-p-${i}`} className="inp" style={{ width: 160 }} value={r.purpose} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, purpose: e.target.value } : x)))}>
            {Object.entries(P).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <label className="sr-only" htmlFor={`rt-d-${i}`}>수신처</label>
          <input id={`rt-d-${i}`} className="inp" style={{ flex: 1 }} maxLength={200} value={r.destination} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, destination: e.target.value } : x)))} />
          <button className="btn sm" onClick={() => setRows(rows.filter((_, j) => j !== i))}>빼기</button>
        </div>
      ))}
      {error ? <ErrorBanner error={error} /> : null}
      <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
        <button className="btn sm" onClick={() => setRows([...rows, { purpose: 'report', destination: '' }])}>줄 추가</button>
        <button className="btn pri sm" disabled={pending} onClick={() => onSave(rows.filter((r) => r.destination.trim()))}>저장</button>
      </div>
    </div>
  );
}
