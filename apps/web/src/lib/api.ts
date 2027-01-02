/**
 * renderer → bridge 호출. renderer는 HTTP 주소·토큰·세션을 모른다(PRD §5.2).
 * - Electron: preload가 노출한 window.da.invoke
 * - 개발 서버: /__bridge (vite dev plugin, 같은 bridge.mjs)
 */
export type Payload = {
  params?: Record<string, string | number>;
  query?: Record<string, string | number | undefined>;
  body?: Record<string, unknown>;
  idempotencyKey?: string;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
    public fieldErrors: { path: string }[] = [],
    public retryable = false,
  ) {
    super(message);
  }
}

declare global {
  interface Window {
    da?: { invoke: (op: string, payload: Payload) => Promise<{ status: number; body: any }> };
  }
}

async function transport(op: string, payload: Payload) {
  if (window.da) return window.da.invoke(op, payload);
  const r = await fetch('/__bridge', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op, payload }) });
  return r.json();
}

let onLocked: (() => void) | null = null;
export function setLockedHandler(fn: () => void) {
  onLocked = fn;
}

let onDamaged: (() => void) | null = null;
export function setDamagedHandler(fn: () => void) {
  onDamaged = fn;
}

export async function invoke<T = any>(op: string, payload: Payload = {}): Promise<{ data: T; meta: any }> {
  let r: { status: number; body: any };
  try {
    r = await transport(op, payload);
  } catch {
    throw new ApiError(503, 'BACKEND_UNAVAILABLE', '로컬 서비스와 연결하지 못했습니다. 입력 내용은 유지됩니다. 다시 시도해 주세요.', {}, [], true);
  }
  if (r.status >= 200 && r.status < 300) return r.body;
  const e = r.body?.error || {};
  if (r.status === 401 && e.code === 'LOCKED') onLocked?.();
  if (e.code === 'VAULT_DAMAGED') onDamaged?.();
  throw new ApiError(r.status, e.code || 'UNKNOWN', e.message || '요청을 처리하지 못했습니다.', e.details || {}, e.field_errors || [], !!e.retryable);
}

export const newKey = () => crypto.randomUUID();
