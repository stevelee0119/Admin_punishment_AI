// 창을 닫을 때: 바뀐 내용을 백업할지, 새 판이 있으면 설치할지 묻는다.
// 종료 확인(2026-12-04 사용자 요청): 사건 내용은 입력 즉시 암호화 저장되므로, 끌 때는 '마지막 백업 뒤 바뀐 내용을 백업할지' 묻는다.
// 잠겨 있거나 바뀐 내용이 없으면 묻지 않는다. 백업은 가장 새 것과 앞선 날의 것 하나를 남긴다(백엔드).
import { dialog } from 'electron';
import { randomUUID } from 'node:crypto';
import { SMOKE, log, shell } from './env.mjs';
import { readyUpdate, recheckUpdate } from './updates.mjs';

const TITLE = '징계업무보조 AI 종료';
const NOT_NOW = { newer: '그사이 더 새 판이 나왔어요. 다음에 켜면 새로 받아 둘게요.', gone: '서버에서 이 판을 거둬들였거나 받아 둔 파일이 바뀌었어요.' };
let closeConfirmed = false;

/** 마지막 백업 뒤에 바뀐 내용이 있는지. 잠겨 있거나 백엔드가 없으면 거짓. */
async function hasChanges() {
  try {
    const st = await shell.bridge.invoke('backups.status', {});
    return st.status === 200 && !!st.body?.data?.has_changes;
  } catch { return false; }
}

/** 백업한다. 안 되면 까닭을 돌려준다. */
async function backup() {
  const b = await shell.bridge.invoke('backups.create', { body: { kind: 'exit' }, idempotencyKey: randomUUID() }).catch(() => null);
  return b && b.status < 300 ? null : b?.body?.error?.message || '로컬 서비스가 응답하지 않았습니다. 입력한 내용은 저장소에 남아 있습니다.';
}

async function askAfterFailure(why, more = '') {
  const again = await dialog.showMessageBox(shell.win, {
    type: 'warning', title: '백업 실패', message: `백업하지 못했습니다. ${more}그래도 종료할까요?`, detail: why,
    buttons: ['종료', '취소'], defaultId: 1, cancelId: 1, noLink: true,
  });
  return again.response === 0;
}

async function confirmBackup() {
  const r = await dialog.showMessageBox(shell.win, {
    type: 'question', title: TITLE,
    message: '마지막 백업 뒤에 바뀐 내용이 있습니다. 백업하고 종료할까요?',
    detail: '입력한 내용은 이미 이 PC에 암호화되어 저장되어 있습니다. 백업하면 저장소를 한 번 더 복사해 둡니다(가장 새 백업과 앞선 날의 마지막 백업을 보관).',
    buttons: ['백업하고 종료', '백업하지 않고 종료', '취소'], defaultId: 0, cancelId: 2, noLink: true,
  });
  if (r.response === 2) return false;
  if (r.response === 1) return true;
  const why = await backup();
  return why ? askAfterFailure(why) : true;
}

/** 새 판 설치를 준비한다: 바뀐 내용을 백업하고, 설치 직전 확인을 한다. 실제 설치는 프로그램이 끝날 때(installIfChosen). */
async function prepareInstall(relaunch) {
  const why = (await hasChanges()) ? await backup() : null;
  if (why) return { started: false, reason: 'backup', why };
  const r = await recheckUpdate();
  if (r.refusal) return { started: false, reason: r.refusal };
  shell.install = { ...r, relaunch };
  return { started: true };
}

async function confirmInstall(changed) {
  const r = await dialog.showMessageBox(shell.win, {
    type: 'question', title: TITLE, message: '새 판을 설치하고 종료할까요?',
    detail: `${changed ? '바뀐 내용은 먼저 백업해요. ' : ''}설치에는 1분쯤 걸려요.`,
    buttons: ['설치하고 종료', '설치하지 않고 종료', '취소'], defaultId: 0, cancelId: 2, noLink: true,
  });
  if (r.response === 2) return false;
  if (r.response === 1) return changed ? confirmBackup() : true;
  const p = await prepareInstall(false);
  if (p.reason === 'backup') return askAfterFailure(p.why, '이번에는 새 판을 설치하지 않습니다. ');
  if (!p.started) await dialog.showMessageBox(shell.win, { type: 'info', title: TITLE, message: '이번에는 설치하지 않고 종료해요.', detail: NOT_NOW[p.reason], buttons: ['확인'], noLink: true });
  return true;
}

async function confirmClose() {
  const changed = await hasChanges();
  if (readyUpdate()) return confirmInstall(changed);
  return changed ? confirmBackup() : true;
}

function closeNow() { closeConfirmed = true; shell.win?.close(); }

export function confirmBeforeClose(win) {
  let asking = false;
  win.on('close', (e) => {
    if (closeConfirmed || SMOKE || !shell.bridge) return;
    e.preventDefault();
    if (asking) return;
    asking = true;
    confirmClose().then((ok) => { if (ok) closeNow(); }, (err) => { log(`종료 확인 오류: ${err.name}`); closeNow(); }).finally(() => { asking = false; });
  });
}

// 화면의 [지금 설치하고 다시 켜기]
shell.local['update.installNow'] = async () => {
  if (!readyUpdate()) return { started: false, reason: 'gone' };
  const r = await prepareInstall(true);
  if (r.started) setTimeout(closeNow, 300); // 화면이 답을 받은 뒤에 닫는다
  return r;
};
