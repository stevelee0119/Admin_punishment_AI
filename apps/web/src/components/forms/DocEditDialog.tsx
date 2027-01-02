import { useEffect, useRef, useState } from 'react';
import type { Case } from '../../lib/types';
import { useSaveFacts } from '../case/hooks';
import { ErrorBanner } from '../ui';

export type EditField = { key: string; label: string; value: string; auto: string; edited: boolean };

/**
 * 문서 초안 직접 고치기(2026-12-03 사용자 요청 ⑥): 서식 칸마다 글을 바꿔 이 사건의 이 문서에만 쓴다(case/doc_overrides).
 * 혐의사실(붙임)·결재칸·징계권자의 조치란은 고칠 수 없다(사실은 혐의사실 스냅샷을 그대로, 조치란은 징계권자가 직접 적음).
 * 비워 두거나 '자동 값으로'를 누르면 사건 정보에서 만든 값으로 돌아간다.
 */
export function DocEditDialog({ c, typeId, title, fields, onClose }: { c: Case; typeId: string; title: string; fields: EditField[]; onClose: () => void }) {
  const [vals, setVals] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, f.value])));
  const [own, setOwn] = useState<Record<string, boolean>>(() => Object.fromEntries(fields.map((f) => [f.key, f.edited])));
  const first = useRef<HTMLTextAreaElement>(null);
  const save = useSaveFacts(c, onClose);
  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  function submit() {
    let all: Record<string, Record<string, string>> = {};
    try {
      const raw = c.case_fields.doc_overrides?.value;
      const parsed = raw ? JSON.parse(String(raw)) : {};
      if (parsed && typeof parsed === 'object') all = parsed;
    } catch { all = {}; }
    const mine: Record<string, string> = {};
    for (const f of fields) {
      const v = (vals[f.key] ?? '').replace(/\r/g, '');
      if (own[f.key] && v.trim() && v !== f.auto) mine[f.key] = v;
    }
    const next = { ...all };
    if (Object.keys(mine).length) next[typeId] = mine; else delete next[typeId];
    save.mutate([{ path: '/case/doc_overrides', value: Object.keys(next).length ? JSON.stringify(next) : null, knowledge_state: Object.keys(next).length ? 'known' : 'unknown' }]);
  }
  return (
    <div className="ov" role="presentation" onClick={onClose}>
      <div className="dlg doc-edit" role="dialog" aria-modal="true" aria-label="문서 내용 고치기" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <h3 className="tt" style={{ flex: 1 }}>{title} — 내용 고치기</h3>
          <button type="button" className="btn sm ghost" aria-label="닫기" onClick={onClose}>×</button>
        </div>
        <p className="nt">이 사건의 이 문서에만 반영돼요. 사건 정보가 바뀌어도 직접 고친 칸은 그대로 남고, 어긋나면 초안 위와 작성 완료 때 알려 드려요. 혐의사실은 대화에서 고치고, 결재칸·징계권자의 조치란은 고칠 수 없어요.</p>
        <form onSubmit={(e) => { e.preventDefault(); submit(); }} style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: '60vh', overflowY: 'auto' }}>
          {fields.map((f, i) => (
            <div className="f" key={f.key}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <label htmlFor={'de-' + f.key} style={{ flex: 1 }}>{f.label}{own[f.key] && <span style={{ marginLeft: 6, fontSize: 11, color: "var(--ok)" }}>· 직접 고침</span>}</label>
                {own[f.key] && (
                  <button type="button" className="btn sm ghost" onClick={() => { setVals({ ...vals, [f.key]: f.auto }); setOwn({ ...own, [f.key]: false }); }}>자동 값으로</button>
                )}
              </div>
              <textarea id={'de-' + f.key} ref={i === 0 ? first : undefined} className="inp" maxLength={2000}
                rows={Math.min(6, Math.max(1, (vals[f.key] ?? '').split('\n').length))} value={vals[f.key] ?? ''}
                placeholder={f.auto ? undefined : '비어 있음(사건 정보에 값이 없어요)'}
                onChange={(e) => { setVals({ ...vals, [f.key]: e.target.value }); setOwn({ ...own, [f.key]: true }); }} />
            </div>
          ))}
          {save.error ? <ErrorBanner error={save.error} /> : null}
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', position: 'sticky', bottom: 0, background: 'var(--bg-1, inherit)', paddingTop: 6 }}>
            <button type="button" className="btn" onClick={onClose}>닫기</button>
            <button type="submit" className="btn pri" disabled={save.isPending}>문서에 반영</button>
          </div>
        </form>
      </div>
    </div>
  );
}
