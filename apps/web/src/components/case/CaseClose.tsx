import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, invoke, newKey } from '../../lib/api';
import type { Case } from '../../lib/types';
import { useUi } from '../../lib/store';
import { COPY_NOTE, pendingNote } from './CaseDelete';
import { ErrorBanner } from '../ui';

/** 삭제 진행 단계(서버는 한 번에 지우므로 단계마다 실제 요청이 끝날 때 넘어간다). */
const STAGES = ['삭제할 범위를 확인하고 있어요', '사건 기록과 대화를 지우고 있어요', '문서 파일을 정리하고 있어요'];
/** 끝난 뒤 인사를 보여 주는 시간(밀리초). 그 뒤 사건 목록으로 간다. */
export const FAREWELL_MS = 2600;

/**
 * 10단계 '사건 종결'(2026-12-12 사용자 결정: 종결 = 이 사건 자료를 프로그램에서 영구 삭제).
 * 종결하기 전에 문서 전체를 zip 하나로 내려받을 수 있고, 종결하면 삭제 진행 팝업 뒤 '수고 많으셨습니다.' 인사를 보인다.
 */
export function CloseCard({ c }: { c: Case }) {
  const [saved, setSaved] = useState<{ file_name: string; count: number; skipped: string[] } | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<unknown>(null);
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const downloadAll = async () => {
    setSaving(true); setSaveErr(null);
    try {
      const r = await invoke<{ file_name: string; count: number; skipped: string[] }>('documents.exportAll', { params: { caseId: c.id }, body: {}, idempotencyKey: newKey() });
      setSaved(r.data);
    } catch (e) {
      if (!(e instanceof ApiError && e.code === 'CANCELLED')) setSaveErr(e);
    } finally { setSaving(false); }
  };

  return (
    <div className="card close-card">
      <b>사건 종결</b>
      <p className="nt">모든 조치가 끝났으면 사건을 종결해 주세요. <b>종결하면 이 사건의 대화·사건 정보·문서 초안이 프로그램에서 삭제되고 되돌릴 수 없어요.</b>{' '}
        이미 만든 백업과 내려받은 파일은 지워지지 않아요. 필요하면 먼저 이 사건에서 작성한 문서 전체를 내려받아 두세요.</p>
      {saveErr ? <ErrorBanner error={saveErr} /> : null}
      {saved && (
        <p className="nt ok-t" role="status">문서 {saved.count}개를 ‘{saved.file_name}’로 저장했어요.
          {saved.skipped.length > 0 && ` 만들지 못한 문서: ${saved.skipped.join(', ')}.`}</p>
      )}
      <div className="close-acts">
        <button className="btn sm" disabled={saving} onClick={downloadAll}>{saving ? '문서를 묶는 중…' : '문서 전체 내려받기(zip)'}</button>
        <button className="btn pri sm" disabled={c.lifecycle !== 'active' || deleting} onClick={() => setAsking(true)}>사건 종결</button>
      </div>
      {asking && <ConfirmClose c={c} downloaded={!!saved} onDownload={downloadAll} saving={saving}
        onCancel={() => setAsking(false)} onStart={() => { setAsking(false); setDeleting(true); }} />}
      {deleting && <DeleteProgress c={c} onFail={() => setDeleting(false)} />}
    </div>
  );
}

function ConfirmClose({ c, downloaded, onDownload, saving, onCancel, onStart }: {
  c: Case; downloaded: boolean; onDownload: () => void; saving: boolean; onCancel: () => void; onStart: () => void;
}) {
  const [ok, setOk] = useState(false);
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => { first.current?.focus(); }, []);
  return (
    <div className="pp-back" role="presentation" onKeyDown={(e) => { if (e.key === 'Escape') onCancel(); }}>
      <div className="pp-box close-ask" role="alertdialog" aria-modal="true" aria-labelledby="cc-title" aria-describedby="cc-desc">
        <h2 id="cc-title">사건을 종결할까요?</h2>
        <p id="cc-desc">‘{c.title}’의 대화·사건 정보·문서 초안을 이 프로그램에서 삭제합니다. 삭제하면 되돌릴 수 없어요.
          {COPY_NOTE} 이미 만든 백업과 내려받은 파일은 남아요(백업을 복원하면 이 사건이 다시 나타날 수 있어요).</p>
        {!downloaded && (
          <p className="close-warn">아직 문서를 내려받지 않았어요.{' '}
            <button type="button" className="btn sm" disabled={saving} onClick={onDownload}>{saving ? '묶는 중…' : '문서 전체 내려받기(zip)'}</button>
          </p>
        )}
        <label className="close-ok"><input ref={first} type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} /> 이 사건 자료가 삭제되며 되돌릴 수 없음을 확인했습니다</label>
        <div className="close-acts end">
          <button type="button" className="btn sm" onClick={onCancel}>취소</button>
          <button type="button" className="btn pri sm danger" disabled={!ok || saving} onClick={onStart}>종결하고 삭제</button>
        </div>
      </div>
    </div>
  );
}

function DeleteProgress({ c, onFail }: { c: Case; onFail: () => void }) {
  const [stage, setStage] = useState(0);
  const [done, setDone] = useState(false);
  const [left, setLeft] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const qc = useQueryClient();
  const nav = useNavigate();
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    (async () => {
      try {
        const p = (await invoke<any>('cases.deletionPreviewMany', { body: { case_ids: [c.id] } })).data;
        setStage(1);
        const r = await invoke<{ open_copies?: { pending: number } }>('cases.deleteMany', { body: { case_ids: [c.id], preview_token: p.preview_token, confirm_text: p.confirm_text,
          expected_revisions: { [c.id]: c.revision } }, idempotencyKey: newKey() });
        const note = pendingNote(r.data.open_copies?.pending);
        setLeft(note);
        setStage(2);
        await new Promise((r) => setTimeout(r, 500));
        setDone(true);
        if (useUi.getState().lastCaseId === c.id) useUi.getState().setLastCase(null);
        window.setTimeout(() => {
          qc.removeQueries({ queryKey: ['case', c.id] });
          qc.invalidateQueries({ queryKey: ['cases'] });
          nav('/cases', { replace: true });
        }, note ? FAREWELL_MS + 5000 : FAREWELL_MS);  // 남은 사본 안내를 읽을 시간
      } catch (e) { setErr(e); }
    })();
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const pct = done ? 100 : [15, 55, 85][stage];
  return (
    <div className="pp-back" role="presentation">
      <div className="pp-box" role="alertdialog" aria-modal="true" aria-labelledby="dp-title" aria-describedby="dp-desc">
        <div className="pp-icon" aria-hidden="true">{done ? '✓' : err ? '!' : <span className="pp-spin" />}</div>
        <h2 id="dp-title">{done ? '수고 많으셨습니다.' : err ? '삭제하지 못했어요' : '사건 자료를 삭제하고 있어요'}</h2>
        <p id="dp-desc">{done ? '사건을 종결하고 이 사건의 자료를 삭제했어요. 사건 목록으로 이동할게요.' : err ? '사건 자료는 그대로 있어요. 다시 시도해 주세요.' : STAGES[stage]}</p>
        {done && left && <p className="close-warn" role="status">{left}</p>}
        {err ? <><ErrorBanner error={err} /><div className="close-acts end"><button className="btn sm" onClick={onFail}>닫기</button></div></> : (
          <>
            <div className="pp-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="삭제 진행률"><i style={{ width: `${pct}%` }} /></div>
            <div className="pp-meta"><span>{pct}%</span><span>{done ? '완료' : `${stage + 1} / ${STAGES.length}`}</span></div>
          </>
        )}
      </div>
    </div>
  );
}
