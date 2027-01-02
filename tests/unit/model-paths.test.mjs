// 설치된 모델 찾기(packages/bridge/model-paths.mjs). 사용: node --test tests/unit/model-paths.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { modelCandidates, modelFolder, modelManifest } from '../../packages/bridge/model-paths.mjs';

const PIN = 'ab'.repeat(32);
const OTHER = 'cd'.repeat(32);

function put(root, rel, sha256) {
  const dir = path.join(root, rel);
  fs.mkdirSync(dir, { recursive: true });
  const f = path.join(dir, 'model-manifest.json');
  fs.writeFileSync(f, typeof sha256 === 'string' ? JSON.stringify({ file: 'm.gguf', sha256 }) : sha256);
  return f;
}
const roots = () => ['da-m1-', 'da-m2-'].map((n) => fs.mkdtempSync(path.join(os.tmpdir(), n)));

test('폴더 이름에 역할과 확인값 앞 12자를 넣는다', () => {
  assert.equal(modelFolder('embed', PIN), 'embed-abababababab');
});

test('새 위치가 어느 폴더에 있든 예전 위치보다 먼저', () => {
  const [a, b] = roots();
  put(a, 'resources/embed', PIN);
  const fresh = put(b, 'models/embed-abababababab', PIN);
  assert.equal(modelManifest('embed', PIN, [a, b], fs), fresh);
});

test('고정값이 다르거나 읽을 수 없는 폴더는 건너뛴다', () => {
  const [a, b] = roots();
  put(a, 'models/rerank-abababababab', OTHER);
  put(a, 'resources/rerank', Buffer.from('{깨짐'));
  const old = put(b, 'resources/rerank', PIN);
  assert.equal(modelManifest('rerank', PIN, [a, b], fs), old);
});

test('BOM이 붙은 목록도 읽는다(Windows PowerShell 5.1)', () => {
  const [a] = roots();
  const f = put(a, 'models/ax4', Buffer.from(`\ufeff${JSON.stringify({ sha256: PIN })}`));
  assert.equal(modelManifest('llm', PIN, [a], fs), f);
});

test('아무것도 없으면 null, 찾을 곳은 새 위치부터 알려 준다', () => {
  const [a] = roots();
  assert.equal(modelManifest('llm', PIN, [a], fs), null);
  assert.deepEqual(modelCandidates('llm', PIN, [a]), ['llm-abababababab', 'ax4'].map((d) => path.join(a, 'models', d, 'model-manifest.json')));
});
