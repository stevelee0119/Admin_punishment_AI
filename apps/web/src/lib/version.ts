/**
 * 프로그램 버전 표시: 좌하단에 'v.0.1.530(2027.01.10.)'처럼 보인다(2027-01-02 번호 정리 — 예전 꼴은 'v.0.1.0 pilot284(…)').
 * 빌드 때 vite가 packages/content/app-version.json의 버전과 빌드 날짜(한국 시간)를 넣는다. 개발 실행은 0.1.0이다.
 */
declare const __APP_VERSION__: string;
declare const __BUILD_DATE__: string;

export const formatVersion = (version: string, date: string): string => `v.${version}(${date.replaceAll('-', '.')}.)`;

export const appVersion = (): string => formatVersion(__APP_VERSION__, __BUILD_DATE__);
