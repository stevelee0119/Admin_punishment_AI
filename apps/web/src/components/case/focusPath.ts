import { useUi } from '../../lib/store';

export function focusPath(path: string, label?: string) {
  // 빠진 항목·확인할 항목을 누르면 대화 입력창으로 간다(모든 값은 대화로 넣는다).
  // 예전 입력 카드의 칸 id를 찾던 코드는 그 카드가 없어진 뒤 아무 일도 하지 않았다(2026-12-15 외부 감사).
  useUi.getState().setDrawer(false);
  if (label) useUi.getState().setFillHint(label);
  window.setTimeout(() => {
    const t = document.getElementById('dialogue-input');
    if (t) { t.scrollIntoView?.({ block: 'nearest' }); (t as HTMLTextAreaElement).focus(); }
  }, 0);
  void path;
}
