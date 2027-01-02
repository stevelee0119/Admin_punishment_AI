// renderer ↔ 로컬 백엔드 중계 (PRD §5.2).
// Electron main과 개발용 Vite 서버가 같은 구현을 쓴다.
// - 허용 목록에 있는 작업만 통과시킨다. 경로 인자·쿼리 키를 검증한다.
// - 프로세스 토큰과 로그인 세션은 여기서만 보관하고 renderer에 돌려주지 않는다.
// - 파일 경로는 renderer가 넘기지 못한다. 저장 위치는 host가 OS 대화상자로 고르고 capability로 바꾼다.
import { randomUUID } from 'node:crypto';

const PARAM_RE = /^[0-9A-Za-z가-힣:_\-.@]{1,128}$/;

// 한 요청을 기다리는 최대 시간(2026-12-12 감사 T3). 예전에는 끝없이 기다려 백엔드가 멈추면 화면도 멈췄다.
// AI 설명(차례 기다리기 최대 2분 + 생성)·백업·복원처럼 오래 걸리는 정상 요청보다 넉넉하게 둔다.
export const REQUEST_TIMEOUT_MS = 10 * 60_000;

export function createBridge({ operations, getBackend, chooseExportDir, chooseExportFile, chooseImportFile, openPath, local, timeoutMs = REQUEST_TIMEOUT_MS }) {
  let session = null;

  async function call(method, path, { query, body, idem } = {}) {
    const { port, token } = await getBackend();
    const url = new URL(`http://127.0.0.1:${port}${path}`);
    for (const [k, v] of Object.entries(query || {})) if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v));
    const headers = { 'X-DA-Token': token, 'X-Request-Id': randomUUID() };
    if (session) headers['X-DA-Session'] = session;
    if (idem) headers['Idempotency-Key'] = idem;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    let res;
    try {
      res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(timeoutMs) });
    } catch (e) {
      if (e?.name !== 'TimeoutError') throw e; // 연결 실패 등은 부른 쪽(BACKEND_UNAVAILABLE)으로
      return { status: 504, body: { error: { code: 'BACKEND_TIMEOUT', message: '로컬 서비스가 오래 응답하지 않아 요청을 멈췄습니다. 입력 내용은 유지됩니다. 잠시 뒤 다시 시도해 주세요.', retryable: true } } };
    }
    let json;
    try { json = await res.json(); } catch { json = { error: { code: 'BAD_RESPONSE', message: '응답을 읽지 못했습니다.' } }; }
    return { status: res.status, body: json };
  }

  function buildPath(template, params) {
    return template.replace(/\{(\w+)\}/g, (_, k) => {
      const v = params?.[k];
      if (typeof v !== 'string' && typeof v !== 'number') throw new Error(`missing param ${k}`);
      const s = String(v);
      // '.'·'..'는 경로 한 칸을 가리켜(…/cases/../auth/…) 허용 목록 밖 경로로 갈 수 있다(2026-12-15 외부 감사)
      if (!PARAM_RE.test(s) || /^\.+$/.test(s)) throw new Error(`bad param ${k}`);
      return encodeURIComponent(s);
    });
  }

  async function invoke(op, payload = {}) {
    const spec = operations[op];
    if (!spec) return { status: 400, body: { error: { code: 'OP_NOT_ALLOWED', message: '허용되지 않은 작업입니다.' } } };
    if (payload === null || typeof payload !== 'object') return badPayload();
    const { params = {}, query = {}, body, idempotencyKey } = payload;
    for (const k of Object.keys(query)) if (!(spec.query || []).includes(k)) return badPayload();
    if (body !== undefined && (body === null || typeof body !== 'object' || Array.isArray(body))) return badPayload();
    if (spec.idem && !(typeof idempotencyKey === 'string' && /^[0-9a-f-]{36}$/.test(idempotencyKey))) return badPayload();
    // 프로그램 업데이트: 백엔드와 상관없이 데스크톱이 맡는다(2027-01-03).
    if (spec.bridge === 'local') {
      if (!local?.[op]) return { status: 501, body: { error: { code: 'DESKTOP_ONLY', message: '데스크톱 앱에서 확인할 수 있습니다.' } } };
      return { status: 200, body: { data: await local[op](body ?? {}) } };
    }
    let path;
    try { path = buildPath(spec.path, params); } catch { return badPayload(); }

    // '한글로 열기': 백엔드가 현재 초안을 데이터 폴더의 열기용 폴더에 새 이름으로 쓰고, host가 OS 기본 연결 프로그램(한컴 한글)으로 연다.
    // 경로는 renderer에 돌려주지 않는다.
    if (spec.bridge === 'open_copy') {
      if (!openPath) return { status: 501, body: { error: { code: 'OPEN_UNAVAILABLE', message: '이 환경(개발용 웹 화면)에서는 한글로 열 수 없습니다. 데스크톱 앱에서 이용해 주세요.' } } };
      const r = await call(spec.method, path, { body: body ?? {}, idem: idempotencyKey });
      if (r.status !== 200) return r;
      const { path: filePath, file_name, notice } = r.body.data;
      let err;
      try { err = await openPath(filePath); } catch (e) { err = String(e?.message || e); }
      return err
        ? { status: 502, body: { error: { code: 'OPEN_FAILED', message: `파일을 열지 못했습니다. HWPX 파일을 열 프로그램(한컴 한글 2018 이상)이 설치·연결되어 있는지 확인해 주세요. ‘HWPX 저장’으로 저장한 뒤 직접 열 수도 있습니다. (${err})`, details: { file_name } } } }
        : { status: 200, body: { data: { opened: true, file_name, notice } } };
    }

    let outBody = body ?? (spec.method === 'GET' ? undefined : {});
    // HWPX 저장: 백엔드가 정한 기본 이름('YYMMDD 문서명(계급 성명).hwpx')으로 OS 저장 대화상자를 열고, 고른 파일 경로에만 capability를 발급한다.
    if (spec.capability === 'export_file' && chooseExportFile) {
      let suggested;
      let caseFolder;
      if (spec.suggest_name) {
        const n = await call('GET', buildPath(spec.suggest_name, params));
        if (n.status !== 200) return n;
        suggested = n.body.data.file_name;
        caseFolder = n.body.data.case_folder;
      }
      const file = await chooseExportFile(suggested, caseFolder, spec.file_kind);  // file_kind 'zip': 문서 전체 일괄 내려받기(2026-12-12)
      if (!file) return { status: 499, body: { error: { code: 'CANCELLED', message: '저장을 취소했습니다.' } } };
      const cap = await call('POST', '/v1/internal/capabilities', { body: { kind: 'export_file', path: file } });
      if (cap.status !== 200) return cap;
      outBody = { ...outBody, capability_id: cap.body.data.capability_id };
    }
    if (spec.capability === 'export_dir' && chooseExportDir) {
      const dir = await chooseExportDir();
      if (!dir) return { status: 499, body: { error: { code: 'CANCELLED', message: '저장을 취소했습니다.' } } };
      const cap = await call('POST', '/v1/internal/capabilities', { body: { kind: 'export_dir', path: dir } });
      if (cap.status !== 200) return cap;
      outBody = { ...outBody, capability_id: cap.body.data.capability_id };
    }
    // 백업·업데이트 파일 선택(이 PC 백업 목록에서 고른 backup_id는 대화상자 없이): main이 OS 대화상자로 고른 파일에만 만료형 capability를 발급한다(renderer는 경로를 모름).
    if (spec.capability === 'import_file' && chooseImportFile && !outBody?.inspect_token && !outBody?.backup_id) {
      const file = await chooseImportFile(spec.file_kind);
      if (!file) return { status: 499, body: { error: { code: 'CANCELLED', message: '파일 선택을 취소했습니다.' } } };
      const cap = await call('POST', '/v1/internal/capabilities', { body: { kind: 'import_file', path: file } });
      if (cap.status !== 200) return cap;
      const { file_name: _f, ...rest } = outBody || {};
      outBody = { ...rest, capability_id: cap.body.data.capability_id };
    }

    const r = await call(spec.method, path, { query, body: outBody, idem: spec.idem ? idempotencyKey : undefined });
    if (spec.session === 'capture' && r.status < 300 && r.body?.data?.session) {
      session = r.body.data.session;
      const { session: _s, ...rest } = r.body.data; // 세션은 renderer에 넘기지 않는다
      r.body = { ...r.body, data: rest };
    }
    if (spec.session === 'clear' || r.status === 401) {
      if (spec.session === 'clear' || r.body?.error?.code === 'LOCKED') session = null;
    }
    return r;
  }

  return { invoke, clearSession: () => { session = null; } };
}

function badPayload() {
  return { status: 400, body: { error: { code: 'BAD_PAYLOAD', message: '요청 형식이 올바르지 않습니다.' } } };
}
