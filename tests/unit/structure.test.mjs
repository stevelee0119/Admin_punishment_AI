// 화면·데스크톱 코드의 크기와 서로 부르는 방향(2026-12-27 구조 부채 2차). 사용: node --test tests/unit/structure.test.mjs
// 넘으면 상한을 올리지 말고 하는 일별로 나눈다.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]));
const web = walk('apps/web/src').filter((f) => /\.tsx?$/.test(f) && !/\.test\./.test(f) && !f.endsWith('.d.ts'));
const css = walk('apps/web/src').filter((f) => f.endsWith('.css'));
const desktop = ['apps/desktop/main.mjs', ...walk('apps/desktop/main'), ...walk('packages/bridge').filter((f) => f.endsWith('.mjs'))];
const lines = (f) => fs.readFileSync(f, 'utf8').split('\n').length;

/** 서로를 부르는 파일 묶음이 있으면 그 길을 돌려준다. */
function cycle(files) {
  const known = new Set(files);
  const deps = new Map(files.map((f) => [f, [...fs.readFileSync(f, 'utf8').matchAll(/from '(\.[^']+)'/g)]
    .flatMap(([, p]) => ['', '.ts', '.tsx'].map((x) => path.join(path.dirname(f), p) + x)).filter((x) => known.has(x))]));
  const done = new Set();
  const visit = (f, trail) => {
    if (trail.includes(f)) return [...trail.slice(trail.indexOf(f)), f];
    if (done.has(f)) return null;
    for (const d of deps.get(f)) { const c = visit(d, [...trail, f]); if (c) return c; }
    done.add(f);
    return null;
  };
  for (const f of files) { const c = visit(f, []); if (c) return c; }
  return null;
}

test('화면·스타일·데스크톱 파일은 작게', () => {
  assert.ok(web.length > 50 && css.length > 10 && desktop.length > 6);
  assert.deepEqual([...web, ...css, ...desktop].filter((f) => lines(f) > 260), []);
});

test('화면·데스크톱 파일은 한 방향으로만 부른다', () => {
  assert.equal(cycle(web), null);
  assert.equal(cycle(desktop), null);
});

test('스타일 구역은 app.css가 정한 순서로 모두 불러온다', () => {
  const listed = [...fs.readFileSync('apps/web/src/styles/app.css', 'utf8').matchAll(/@import "\.\/app\/(.+?)\.css"/g)].map((m) => m[1]);
  assert.equal(listed[0], 'base');
  assert.deepEqual([...listed].sort(), fs.readdirSync('apps/web/src/styles/app').map((f) => f.replace('.css', '')).sort());
});

test('데스크톱 조각은 모두 설치본에 들어간다', () => {
  const files = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8')).build.files;
  assert.ok(files.includes('main.mjs') && files.includes('main/*.mjs'));
  assert.ok(fs.readdirSync('apps/desktop/main').every((f) => f.endsWith('.mjs')));
});

test('업데이트 검증 코드와 공개키는 확인값이 걸린 프로그램 묶음 안에 둔다', () => {
  const { files, extraResources, electronFuses: fuse } = JSON.parse(fs.readFileSync('apps/desktop/package.json', 'utf8')).build;
  const inside = files.filter((f) => f.from).map((f) => `${f.from} → ${f.to}`);
  assert.deepEqual(inside, ['../../packages/bridge → bridge', '../../packages/contracts → contracts', '../../packages/content → contracts']);
  assert.ok(extraResources.every((r) => !['bridge', 'contracts'].includes(r.to.split('/')[0])));
  assert.deepEqual(fuse, { runAsNode: false, enableNodeOptionsEnvironmentVariable: false, enableNodeCliInspectArguments: false,
    enableEmbeddedAsarIntegrityValidation: true, onlyLoadAppFromAsar: true });
});
