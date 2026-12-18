import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';
import { caseName, type CaseRow } from '../../lib/types';
import { useUi } from '../../lib/store';
import { ErrorBanner } from '../ui';

/** 삭제 확인 창의 한글 사본 안내와, 한글에서 열려 있어 바로 지우지 못했을 때의 안내(2026-12-17). */
export const COPY_NOTE = '‘한글에서 수정’으로 연 사본도 함께 지워요. 한글에서 열어 둔 문서는 먼저 닫아 주세요.';
export const pendingNote = (n: number | undefined) =>
  n ? `한글에서 열려 있는 사본 ${n}개는 아직 지우지 못했어요. 한글을 닫은 뒤 프로그램을 잠그거나 다시 열면 지워요.` : null;

type Preview = { preview_token: string; confirm_text: string; counts: { messages: number; documents: number; document_versions: number }; notices: string[] };

/**
 * 사건 목록의 '삭제'(2026-12-14 사용자 요청: 설정이 아니라 목록의 '이어서 작업' 옆에서 지움).
 * 실수로 지우지 않도록 '정말로 삭제하시겠습니까?' 확인 창을 거친다 — 기본 초점은 '취소', 지울 범위(대화·문서 수)를 보여 준다.
 */
export function DeleteCaseButton({ c }: { c: CaseRow }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="btn sm dg" onClick={() => setOpen(true)} aria-label={`${caseName(c)} 삭제`}>삭제</button>
      {open && <ConfirmDelete c={c} onClose={() => setOpen(false)} />}
    </>
  );
}

function ConfirmDelete({ c, onClose }: { c: CaseRow; onClose: () => void }) {
  const qc = useQueryClient();
  const [pv, setPv] = useState<Preview | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState<string | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    cancel.current?.focus();
    invoke<Preview>('cases.deletionPreviewMany', { body: { case_ids: [c.id] } }).then((r) => setPv(r.data), setErr);
  }, [c.id]);
  const remove = async () => {
    if (!pv) return;
    setBusy(true); setErr(null);
    try {
      const r = await invoke<{ open_copies?: { pending: number } }>('cases.deleteMany', { body: { case_ids: [c.id], preview_token: pv.preview_token, confirm_text: pv.confirm_text,
        expected_revisions: { [c.id]: c.revision } }, idempotencyKey: newKey() });
      if (useUi.getState().lastCaseId === c.id) useUi.getState().setLastCase(null);
      qc.removeQueries({ queryKey: ['case', c.id] });
      const note = pendingNote(r.data.open_copies?.pending);
      if (note) { setLeft(note); return; }  // 목록을 새로 읽으면 이 창도 사라지므로 '닫기'를 누를 때 읽는다
      await qc.invalidateQueries({ queryKey: ['cases'] });
      onClose();
    } catch (e) { setErr(e); setBusy(false); }
  };
  const finish = () => { onClose(); qc.invalidateQueries({ queryKey: ['cases'] }); };
  if (left) return (
    <div className="pp-back" role="presentation">
      <div className="pp-box close-ask" role="alertdialog" aria-modal="true" aria-labelledby="cd-left" aria-describedby="cd-left-d">
        <h2 id="cd-left">사건을 삭제했어요</h2>
        <p id="cd-left-d">{left}</p>
        <div className="close-acts end"><button type="button" autoFocus className="btn pri sm" onClick={finish}>닫기</button></div>
      </div>
    </div>
  );
  return (
    <div className="pp-back" role="presentation" onKeyDown={(e) => { if (e.key === 'Escape' && !busy) onClose(); }}>
      <div className="pp-box close-ask" role="alertdialog" aria-modal="true" aria-labelledby="cd-title" aria-describedby="cd-desc">
        <h2 id="cd-title">정말로 삭제하시겠습니까?</h2>
        <p id="cd-desc">‘{caseName(c)}’ 사건의 대화·사건 정보·문서 초안을 이 프로그램에서 삭제합니다. <b>삭제하면 되돌릴 수 없어요.</b>{' '}
          {COPY_NOTE} 이미 만든 백업과 내려받은 파일은 남아요(백업을 복원하면 이 사건이 다시 나타날 수 있어요).</p>
        {pv && <p className="nt" style={{ margin: 0 }}>지울 내용: 대화 {pv.counts.messages}건, 문서 {pv.counts.documents}종({pv.counts.document_versions}개 판)</p>}
        {err ? <ErrorBanner error={err} /> : null}
        <div className="close-acts end">
          <button ref={cancel} type="button" className="btn sm" disabled={busy} onClick={onClose}>취소</button>
          <button type="button" className="btn pri sm danger" disabled={!pv || busy} onClick={remove}>{busy ? '삭제하는 중…' : '삭제'}</button>
        </div>
      </div>
    </div>
  );
}
