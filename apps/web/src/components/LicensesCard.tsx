import { useState } from 'react';

/** 라이선스·고지(사용자 결정 2026-12-01: 배포본·설치 시험본 모두 포함). 원문은 apps/web/licenses(빌드 때 scripts/collect_licenses.py가 모음),
 *  설치 폴더의 resources\licenses에도 같은 파일이 들어간다. 큰 목록은 열 때 불러온다. */
const files = import.meta.glob('../../licenses/**/*.{txt,md}', { query: '?raw', import: 'default' }) as Record<string, () => Promise<string>>;
const NAMES: [string, string][] = [
  ['README.txt', '글꼴·AI 모델 고지(요약)'],
  ['models/ax4/NOTICE', 'A.X 4.0 Light 고지'],
  ['models/ax4/SOURCE_LICENSE', 'A.X 4.0 Light 라이선스 전문(Apache-2.0)'],
  ['models/e5/NOTICE', 'multilingual-e5-base 고지'],
  ['models/e5/SOURCE_LICENSE', 'multilingual-e5-base 라이선스 전문(MIT)'],
  ['native/llama.cpp_LICENSE.txt', 'llama.cpp·ggml 라이선스 전문(MIT, AI 실행 엔진)'],
  ['native/sqlcipher_LICENSE.txt', 'SQLCipher 라이선스 전문(BSD, 암호화 데이터베이스)'],
  ['python-packages.txt', '백엔드 Python 패키지 라이선스'],
  ['npm-packages.txt', '화면 npm 패키지 라이선스'],
];

function Entry({ path, label }: { path: string; label: string }) {
  const key = Object.keys(files).find((k) => k.endsWith(`/licenses/${path}`) || k.endsWith(`/licenses/${path}.txt`));
  const [text, setText] = useState<string | null>(null);
  if (!key) return <li className="nt">{label} — 이 빌드에 없음(빌드 때 scripts/collect_licenses.py로 생성)</li>;
  return (
    <li>
      <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open && text === null) files[key]().then(setText).catch(() => setText('불러오지 못했어요.')); }}>
        <summary style={{ cursor: 'pointer' }}>{label}</summary>
        <pre className="lic-pre">{text ?? '불러오는 중…'}</pre>
      </details>
    </li>
  );
}

export function LicensesCard() {
  return (
    <div className="card">
      <b>라이선스·고지</b>
      <p className="nt" style={{ fontSize: 14 }}>이 프로그램에 들어 있는 글꼴·AI 모델·소프트웨어의 라이선스와 고지입니다. 같은 파일이 설치 폴더의 resources 아래 licenses 폴더에도 있고,
        AI 모델 묶음(models 아래 ax4 폴더)에도 모델 라이선스 파일이 함께 들어 있습니다.</p>
      <ul style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 4 }}>
        {NAMES.map(([p, l]) => <Entry key={p} path={p} label={l} />)}
      </ul>
    </div>
  );
}
