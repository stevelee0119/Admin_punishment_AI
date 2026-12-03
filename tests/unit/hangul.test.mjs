// 설치된 한글 중 가장 새 판 찾기(2026-12-03: 연결 프로그램이 한글 2014(HOffice9)라 HWPX를 열다 R6025로 멈춘 사례)
import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { findHangul, officeVersion } from '../../apps/desktop/hangul.mjs';

test('officeVersion', () => {
  assert.equal(officeVersion('HOffice9'), 9);
  assert.equal(officeVersion('HOffice96'), 9.6);
  assert.equal(officeVersion('HOffice100'), 10);
  assert.equal(officeVersion('HOffice120'), 12);
  assert.equal(officeVersion('Office NEO'), null);
});

test('findHangul은 가장 새 판을 먼저 돌려준다', () => {
  const J = path.win32.join;
  const tree = {
    [J('C:\\Program Files (x86)', 'HNC')]: ['HOffice9', 'Office NEO'],
    [J('C:\\Program Files (x86)', 'HNC', 'Office NEO')]: ['HOffice96'],
    [J('C:\\Program Files', 'HNC')]: ['Office 2018'],
    [J('C:\\Program Files', 'HNC', 'Office 2018')]: ['HOffice100'],
  };
  const exes = new Set([
    J('C:\\Program Files (x86)', 'HNC', 'HOffice9', 'Bin', 'Hwp.exe'),
    J('C:\\Program Files (x86)', 'HNC', 'Office NEO', 'HOffice96', 'Bin', 'Hwp.exe'),
    J('C:\\Program Files', 'HNC', 'Office 2018', 'HOffice100', 'Bin', 'Hwp.exe'),
  ]);
  const fsImpl = { readdirSync: (d) => { if (!tree[d]) throw new Error('ENOENT'); return tree[d]; }, existsSync: (p) => exes.has(p) };
  const r = findHangul({ ProgramFiles: 'C:\\Program Files', 'ProgramFiles(x86)': 'C:\\Program Files (x86)' }, fsImpl);
  assert.deepEqual(r.map((x) => x.version), [10, 9.6, 9]);
  assert.ok(r[0].path.endsWith(J('HOffice100', 'Bin', 'Hwp.exe')));
  assert.deepEqual(findHangul({}, fsImpl), []);
});
