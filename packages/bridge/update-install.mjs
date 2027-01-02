// 새 판 설치·되살리기·정리(2027-01-03 자동 업데이트 설계 8절 5~8항). Windows에 시키는 일(os)은 밖에서 받는다.
import fs from 'node:fs';
import path from 'node:path';
import { isNewer } from './update-feed.mjs';
import { modelFolder } from './model-paths.mjs';

// Windows는 로그인할 때 RunOnce의 명령을 한 번 실행한다. 이름이 '!'로 시작하면 실행이 끝난 뒤에 지워져, 도중에 또 꺼져도 다음 로그인 때 다시 한다.
export const RESUME_NAME = '!DisciplineAssistantUpdate';
export const RESUME_SHORTCUT = '징계업무보조 AI 설치 이어서 하기';
const RUN_ONCE_MAX = 260; // RunOnce 명령의 한도(Microsoft 문서)
const INSTALL_MS = 10 * 60_000;

/** 설치 파일에 줄 인수. relaunch: 설치가 끝나면 프로그램을 켠다. */
export const installArgs = (relaunch) => ['/S', '--updated', '/currentuser', ...(relaunch ? ['--force-run'] : [])];
// 되살리는 실행임을 알린다. 이때 설치 파일은 자기를 실행한 예약을 지우지 않는다(installer.nsh customInstall).
const resumeArgs = (relaunch) => [...installArgs(relaunch), '--da-resume'].join(' ');

/**
 * os: {reserve(name, command), unreserve(name), shortcut(name, file, args), removeShortcut(name), run(file, args) → 프로세스 번호}
 * 모두 기다릴 수 있고, 안 되면 오류를 낸다.
 */
export function createInstaller({ os, store, log, now = Date.now, alive }) {
  const undo = async () => {
    for (const f of [() => os.unreserve(RESUME_NAME), () => os.removeShortcut(RESUME_SHORTCUT)]) {
      try { await f(); } catch { /* 이미 없음 */ }
    }
  };

  /** 프로그램이 끝나기 직전에 부른다. 돌려줌: 설치를 시작했는지. */
  async function begin({ version, setup, relaunch }) {
    const command = `"${setup}" ${resumeArgs(false)}`;
    const { attempts } = store.get();
    store.set({ attempts: { ...attempts, [version]: (attempts[version] ?? 0) + 1 } }); // 시작하지 못한 것도 센다: 막힌 PC에서 끝없이 되묻지 않게
    try {
      if (command.length > RUN_ONCE_MAX) throw new Error('command too long');
      await os.reserve(RESUME_NAME, command);
    } catch {
      log(`설치를 시작하지 않음(${version}): 되살리기 예약 실패`);
      return false;
    }
    try { await os.shortcut(RESUME_SHORTCUT, setup, resumeArgs(true)); } catch { log('이어서 하기 바로 가기를 만들지 못함'); }
    try {
      const pid = await os.run(setup, installArgs(relaunch));
      store.set({ installing: { version, pid, at: now() } });
      log(`설치 시작: ${version}`);
      return true;
    } catch {
      log(`설치 파일을 실행하지 못함: ${version}`);
      await undo();
      return false;
    }
  }

  /** 시작한 설치가 아직 도는 중인지. 새 판이 켜졌으면(current) 설치는 끝난 것이다. */
  function running(current) {
    const i = store.get().installing;
    return !!i && isNewer(i.version, current) && now() - i.at < INSTALL_MS && alive(i.pid);
  }

  /** 프로그램이 켜진 뒤: 시작했던 설치의 결과를 보고 정리한다. */
  async function finishAfterStart(current) {
    const { installing, attempts } = store.get();
    if (!installing) return;
    await undo();
    if (isNewer(installing.version, current)) {
      log(`설치되지 않음: ${installing.version}(${attempts[installing.version]}번째), 지금 ${current}`);
      store.set({ installing: null });
      return;
    }
    // 설치 파일은 막 끝나는 중이라 잠겨 있을 수 있다. 남으면 다음 확인 때 지운다(updater.clean).
    try { fs.rmSync(path.join(store.dir, 'app', installing.version), { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* 다음 확인 때 */ }
    store.set({ installing: null, attempts: {}, ready: null, readySha: null });
    log(`새 판으로 켜짐: ${current}`);
  }

  return { begin, running, finishAfterStart };
}

function shaIn(dir) {
  try { return JSON.parse(fs.readFileSync(path.join(dir, 'model-manifest.json'), 'utf8').replace(/^\ufeff/, '')).sha256; } catch { return null; }
}

/** 설치 폴더 안의 모델은 업데이트 때 함께 지워진다. 밖으로 옮긴다. 돌려줌: 이제 설치해도 되는지. */
export function moveModels(from, to, rename = fs.renameSync) {
  try {
    if (!fs.existsSync(from)) return true;
    fs.mkdirSync(to, { recursive: true });
    for (const name of fs.readdirSync(from)) {
      const src = path.join(from, name);
      const sha = shaIn(src);
      const dest = path.join(to, name === 'ax4' && sha ? modelFolder('llm', sha) : name);
      if (fs.existsSync(dest) && shaIn(dest) === sha) continue;
      fs.rmSync(dest, { recursive: true, force: true }); // 받다 만 것
      rename(src, dest);
    }
    fs.rmSync(from, { recursive: true });
    return true;
  } catch {
    return false;
  }
}
