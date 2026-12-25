import { useEffect, useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { ErrorBanner } from './ui';

/** 안내 문구를 바꾸면 판을 올린다 — 예전 판을 확인한 사용자에게 다시 한 번 보인다. */
export const AI_NOTICE_VERSION = '2026-12-25';

/**
 * AI 사용 안내(2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-1-a — 인공지능 기본법 제31조 제1항 근거 '의무' 항목):
 * 서비스 이용 전에 AI가 쓰인다는 사실과 실수할 수 있다는 점을 문구로 알리고, 확인을 받은 뒤 시작한다.
 * 잠금 해제 뒤 처음 한 번(확인한 판은 암호화 저장소의 설정에 남김). Esc·바깥 누르기로 닫히지 않는다.
 */
export function AiNotice() {
  const qc = useQueryClient();
  const s = useQuery({ queryKey: ['settings'], queryFn: async () => (await invoke<{ values: Record<string, unknown> }>('settings.get')).data });
  const ack = useMutation({
    mutationFn: async () => invoke('settings.patch', { body: { values: { 'notice.ai_ack': AI_NOTICE_VERSION } } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
  });
  const btn = useRef<HTMLButtonElement>(null);
  const open = !!s.data && s.data.values['notice.ai_ack'] !== AI_NOTICE_VERSION;
  useEffect(() => { if (open) btn.current?.focus(); }, [open]);
  if (!open) return null;
  return (
    <div className="ov" role="presentation">
      <div className="dlg ai-notice" role="dialog" aria-modal="true" aria-labelledby="ai-notice-t" aria-describedby="ai-notice-d">
        <h2 id="ai-notice-t" className="tt">이 프로그램은 AI를 사용해요</h2>
        <ul id="ai-notice-d">
          <li><b>AI가 하는 일</b> — 입력한 말을 읽어 사건 정보로 정리하고, 징계혐의사실 문장을 다듬고, 의무 조항·징계건명을 추천하고, 규정 질문에 ‘AI 설명’을 붙여요. AI는 이 PC 안에서만 실행되고 입력한 내용은 밖으로 나가지 않아요.</li>
          <li><b>AI는 실수할 수 있어요</b> — 날짜·숫자·사람이 바뀌지 않았는지 반영 알림과 우측 초안에서 확인하고, 규정은 조문 원문으로 확인해 주세요. 중요한 사항은 법무 검토를 받으세요.</li>
          <li><b>결정은 사람이 해요</b> — 만든 문서는 초안이에요. 징계 여부·종류·절차의 적법성은 프로그램이 판단하지 않고 담당자·징계권자·징계위원회가 정해요.</li>
          <li><b>AI 없이도 쓸 수 있어요</b> — ‘설정 › AI·PC 사양’에서 AI 사용을 끄면 규칙만으로 처리해요. 문서는 ‘내용 고치기’나 한글에서 직접 고칠 수 있어요.</li>
        </ul>
        {ack.error ? <ErrorBanner error={ack.error} /> : null}
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button ref={btn} type="button" className="btn pri" disabled={ack.isPending} onClick={() => ack.mutate()}>확인했어요, 시작할게요</button>
        </div>
      </div>
    </div>
  );
}
