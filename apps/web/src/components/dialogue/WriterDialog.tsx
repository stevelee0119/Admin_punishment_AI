import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import type { Case } from '../../lib/types';
import { useSaveFacts } from '../case/hooks';
import { ErrorBanner } from '../ui';

export type Writer = { unit: string; position: string; rank: string; name: string };
const FIELDS: [keyof Writer, string][] = [['unit', '소속'], ['position', '직책'], ['rank', '계급'], ['name', '성명']];

/**
 * 작성자란 고치기(대본 §1.1·§3.2): 이 사건의 문서에 쓸 작성자를 바꾸고(case/writer_override),
 * 이어서 “다음 문서에도 이 정보로 할까요?”를 물어 ‘예’면 설정값도 바꾼다.
 */
export function WriterDialog({ c, current, onClose }: { c: Case; current: Writer; onClose: () => void }) {
  const qc = useQueryClient();
  const [w, setW] = useState<Writer>(current);
  const [asked, setAsked] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const first = useRef<HTMLInputElement>(null);
  const save = useSaveFacts(c, () => setAsked(true));
  useEffect(() => {
    first.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  const clean = (v: string) => v.replace(/\|/g, ' ').trim();
  async function alsoSettings() {
    setErr(null);
    try {
      await invoke('settings.patch', { body: { values: Object.fromEntries(FIELDS.map(([k]) => [`writer.${k}`, clean(w[k])])) } });
      await qc.invalidateQueries({ queryKey: ['settings'] });
      onClose();
    } catch (e) { setErr(e); }
  }
  return (
    <div className="ov" role="presentation" onClick={onClose}>
      <div className="dlg" role="dialog" aria-modal="true" aria-label="작성자 고치기" onClick={(e) => e.stopPropagation()}>
        <h3 className="tt">작성자 고치기</h3>
        {!asked ? (
          <form onSubmit={(e) => { e.preventDefault(); save.mutate([{ path: '/case/writer_override', value: FIELDS.map(([k]) => clean(w[k])).join('|'), knowledge_state: 'known' }]); }}
            style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <p className="nt">이 사건의 문서 작성자란에 들어가요.</p>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 6 }}>
              {FIELDS.map(([k, label], i) => (
                <div className="f" key={k}><label htmlFor={'wr-' + k}>{label}</label>
                  <input id={'wr-' + k} ref={i === 0 ? first : undefined} className="inp" maxLength={40} value={w[k]} onChange={(e) => setW({ ...w, [k]: e.target.value })} /></div>
              ))}
            </div>
            {save.error ? <ErrorBanner error={save.error} /> : null}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button type="button" className="btn" onClick={onClose}>닫기</button>
              <button type="submit" className="btn pri" disabled={save.isPending || !FIELDS.some(([k]) => clean(w[k]))}>이 사건에 반영</button>
            </div>
          </form>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <p style={{ margin: 0 }}>반영했어요. 다음 문서에도 이 정보로 할까요?</p>
            {err ? <ErrorBanner error={err} /> : null}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button className="btn" onClick={onClose}>이 사건만</button>
              <button className="btn pri" onClick={alsoSettings}>네, 다음 문서에도</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
