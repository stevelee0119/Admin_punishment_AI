/**
 * 프로그램 버전 표시(2026-12-12 사용자 요청): 좌하단에 'v.0.1.0 pilot284(2026.12.12.)'처럼 보인다.
 * 빌드 때 vite가 설치본 태그(DA_BUILD_TAG, 예: v0.1.0-pilot.284)와 빌드 날짜(한국 시간)를 넣는다.
 * 태그가 없으면(개발 실행) package.json 버전과 pilot000으로 보인다.
 */
declare const __APP_TAG__: string;
declare const __APP_VERSION__: string;
declare const __BUILD_DATE__: string;

export function formatVersion(tag: string, pkgVersion: string, date: string): string {
  const m = /^v?(\d+\.\d+\.\d+)(?:-pilot\.(\d+))?/.exec(tag || '');
  const ver = m ? m[1] : pkgVersion;
  const pilot = String(m?.[2] ?? '0').padStart(3, '0');
  const [y, mo, d] = date.split('-');
  return `v.${ver} pilot${pilot}(${y}.${mo}.${d}.)`;
}

export const appVersion = (): string =>
  formatVersion(typeof __APP_TAG__ === 'string' ? __APP_TAG__ : '', typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : '0.0.0',
    typeof __BUILD_DATE__ === 'string' ? __BUILD_DATE__ : '0000-00-00');
