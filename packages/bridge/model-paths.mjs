// 설치된 모델 찾기. 모델 폴더 이름에 확인값을 넣어(예: models/embed-15f644fa9173) 판마다 섞이지 않게 하고,
// 이 프로그램 버전에 고정한 모델(packages/content/models.json)과 확인값이 같은 것만 쓴다(2027-01-03 자동 업데이트 설계 9절).
import path from 'node:path';

export const MANIFEST = 'model-manifest.json';

// 예전 위치: AI 모델은 models/ax4, 검색용 모델은 pilot.524까지 설치 폴더의 resources/…, 개발 저장소는 models/…
const LEGACY = { llm: ['models/ax4'], embed: ['resources/embed', 'models/e5'], rerank: ['resources/rerank', 'models/rerank'] };

export const modelFolder = (role, sha256) => `${role}-${sha256.slice(0, 12)}`;

/** 찾을 곳: 모든 폴더의 새 위치 다음에 예전 위치. */
export function modelCandidates(role, pin, roots) {
  return [`models/${modelFolder(role, pin)}`, ...LEGACY[role]].flatMap((rel) => roots.map((r) => path.join(r, rel, MANIFEST)));
}

function shaOf(file, fs) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\ufeff/, '')).sha256; } catch { return undefined; }
}

/** 고정값과 확인값이 같은 첫 번째 모델의 목록 파일 위치. 없으면 null. 모델 파일 자체의 확인은 백엔드가 한다. */
export const modelManifest = (role, pin, roots, fs) => modelCandidates(role, pin, roots).find((f) => shaOf(f, fs) === pin) ?? null;
