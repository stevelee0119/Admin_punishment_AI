import { invoke } from './api';

type Source = 'render' | 'error' | 'rejection';

/** 오류에서 남겨도 되는 것만 뽑는다: 종류 이름과 코드 위치(파일:줄:칸). 오류 문장에는 사건 내용이 섞일 수 있어 보내지 않는다(2026-12-17). */
export function errorFacts(err: unknown): { name: string; where: string[] } {
  const e = err instanceof Error ? err : null;
  const name = e && /^[A-Za-z]{1,40}$/.test(e.name) ? e.name : 'Unknown';
  const where = [...String(e?.stack ?? '').matchAll(/^\s*at .*?([A-Za-z0-9_.-]{1,80}\.[a-z]{2,4})(?:\?[^:\s)]*)?:(\d{1,7}):(\d{1,7})\)?$/gm)]
    .slice(0, 12).map((m) => `${m[1]}:${m[2]}:${m[3]}`);
  return { name, where };
}

/** 지금 화면 이름(주소의 첫 마디만, 사건 번호 제외). */
const screenName = () => /^#\/([a-z]{1,20})/.exec(window.location.hash)?.[1] ?? '';

let sent = 0;
/** 화면 오류를 로그에 남긴다. 보내지 못해도 화면 사용을 막지 않는다. */
export function reportError(source: Source, err: unknown) {
  if (sent >= 20) return;  // 되풀이되는 오류
  sent += 1;
  invoke('system.clientError', { body: { source, ...errorFacts(err), screen: screenName() } }).catch(() => { /* 로컬 서비스가 꺼진 경우 */ });
}

export function watchErrors() {
  window.addEventListener('error', (e) => { if (e.error) reportError('error', e.error); });
  window.addEventListener('unhandledrejection', (e) => reportError('rejection', e.reason));
}
