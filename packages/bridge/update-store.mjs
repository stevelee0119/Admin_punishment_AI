// 업데이트가 기억하는 것(<데이터 폴더>/update/state.json). 사건 내용은 없다.
// seen: 마지막으로 받아들인 목록, checkedAt: 마지막 확인, target·notes: 목록의 프로그램 판, ready: 다 받은 판,
// attempts: {판: 설치를 시작한 횟수}, installing: 시작한 설치, models: 이 프로그램이 받은 모델 폴더
import fs from 'node:fs';
import path from 'node:path';

const EMPTY = { seen: { sequence: 0, spareUsed: null }, checkedAt: null, target: null, notes: [], ready: null, attempts: {}, installing: null, models: [] };

export function createStore(dir) {
  const file = path.join(dir, 'state.json');
  let state = { ...EMPTY };
  try { state = { ...EMPTY, ...JSON.parse(fs.readFileSync(file, 'utf8')) }; } catch { /* 처음이거나 쓰다 끊긴 파일: 처음부터 */ }
  return {
    dir,
    get: () => state,
    set(patch) {
      state = { ...state, ...patch };
      fs.mkdirSync(dir, { recursive: true });
      const tmp = `${file}.tmp`;
      fs.writeFileSync(tmp, JSON.stringify(state), 'utf8');
      fs.renameSync(tmp, file);
    },
  };
}
