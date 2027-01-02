// 업데이트가 기억하는 것(<데이터 폴더>/update/state.json). 사건 내용은 없다.
// seen: 마지막으로 받아들인 목록, checkedAt: 마지막 확인, target·notes: 목록의 프로그램 판, ready·readySha: 다 받은 판과 설치 파일의 확인값,
// attempts: {판: 설치를 시작한 횟수}, turn: {key, at} 큰 파일을 받을 차례(시각), installing: 시작한 설치, models: 이 프로그램이 받은 모델 폴더
import fs from 'node:fs';
import path from 'node:path';

const EMPTY = { seen: { sequence: 0, spareUsed: null }, checkedAt: null, target: null, notes: [], ready: null, readySha: null, attempts: {}, turn: null, installing: null, models: [] };

const pause = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

export function createStore(dir, log = () => {}) {
  const file = path.join(dir, 'state.json');
  let state = { ...EMPTY };
  try { state = { ...EMPTY, ...JSON.parse(fs.readFileSync(file, 'utf8')) }; } catch { /* 처음이거나 쓰다 끊긴 파일: 처음부터 */ }
  function write() {
    fs.mkdirSync(dir, { recursive: true });
    const tmp = `${file}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(state), { encoding: 'utf8', flush: true }); // 정전에도 반쯤 쓴 파일이 남지 않게
    for (let i = 0; ; i += 1) {
      try { fs.renameSync(tmp, file); return; } catch (e) { if (i === 4) throw e; pause(50); }
    }
  }
  return {
    dir,
    get: () => state,
    set(patch) {
      state = { ...state, ...patch };
      // 파일에 쓰지 못해도(백신이 잡고 있음, 디스크 가득 참) 프로그램은 계속한다. 이번 실행 동안은 기억하고 다음에 다시 쓴다.
      try { write(); } catch { log('업데이트 상태를 파일에 쓰지 못함'); }
    },
  };
}
