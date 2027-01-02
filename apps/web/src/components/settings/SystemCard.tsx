import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';

type SysItem = { key: string; label: string; value: number | boolean | string | null; minimum: string; recommended: string; meets_min: boolean | null; ok: boolean | null };
/** 최소·권장 사양 안내와 현재 PC 점검(사용자 결정 2026-11-30). AI는 사양과 관계없이 켜 둔다(2026-12-01: A.X 4.0 Light 하나로 통합). */
export function SystemCard() {
  const q = useQuery({ queryKey: ['system'], queryFn: async () => (await invoke<any>('system.check')).data });
  if (!q.data) return q.error ? <ErrorBanner error={q.error} /> : null;
  const d = q.data;
  const show = (v: SysItem['value'], k: string) => (v === null ? '확인 불가' : typeof v === 'boolean' ? (v ? '지원' : '미지원') : k === 'ram_gb' || k === 'free_disk_gb' ? `${v}GB` : String(v));
  const verdict = (i: SysItem) => (i.meets_min === null ? <Chip tone="w">확인 불가</Chip> : !i.meets_min ? <Chip tone="w">최소 미달</Chip>
    : i.ok === false ? <Chip tone="brand">권장 미달</Chip> : <Chip tone="ok">충족</Chip>);
  return (
    <div className="card">
      <b>이 PC 점검 · 최소/권장 사양</b>
      <p className="nt">AI(A.X 4.0 Light: 정보 정리·문장 고르기·AI 설명, 의미 검색)는 모두 이 PC 안에서만 실행돼요. 최소 사양: {d.minimum.text}. 권장 사양: {d.recommended.text}. {d.recommended.note}</p>
      <table className="tbl"><thead><tr><th>항목</th><th>이 PC</th><th>최소</th><th>권장</th><th>판정</th></tr></thead>
        <tbody>
          <tr><td>운영체제</td><td>{d.os}</td><td colSpan={2}>{d.recommended.os}</td><td /></tr>
          {d.items.filter((i: SysItem) => i.key !== 'avx2').map((i: SysItem) => (
            <tr key={i.key}><td>{i.label}</td><td>{show(i.value, i.key)}</td><td>{i.minimum}</td><td>{i.recommended}</td><td>{verdict(i)}</td></tr>
          ))}
          <tr><td>AI 모델</td><td colSpan={4}>{d.ai.available ? (d.ai.kind === 'mock' ? '개발용 Mock(실제 AI 아님)' : `사용 중 · ${d.ai.build_id}`) : `사용 불가 — ${d.ai.reason ?? '모델 파일 확인 필요'}`}
            {d.ai.available && d.ai.reason ? <div className="nt w-t">{d.ai.reason}</div> : null}</td></tr>
          {(d.models ?? []).map((m: { key: string; label: string; available: boolean; note: string | null }) => (
            <tr key={m.key}><td>{m.label}</td><td colSpan={4}>{m.available ? <Chip tone="ok">사용 중</Chip> : <><Chip tone="w">없음</Chip> <span className="nt">{m.note}</span></>}</td></tr>
          ))}
        </tbody></table>
      <p className={'nt' + (d.meets_recommended ? ' ok-t' : ' w-t')} style={{ marginTop: 6 }}>{d.message}</p>
    </div>
  );
}

/** 최소 사양 미달 PC에서 첫 화면에 한 번 알린다(AI는 끄지 않음). */
export function MinimumSpecNotice() {
  const q = useQuery({ queryKey: ['system'], queryFn: async () => (await invoke<any>('system.check')).data, staleTime: Infinity });
  if (!q.data || q.data.meets_minimum) return null;
  return (
    <div className="banner w" role="status" style={{ width: 'min(560px, 100%)' }}>
      <Warn />
      <span style={{ flex: 1 }}>{q.data.message} 최소 사양: {q.data.minimum.text}. 자세한 점검 결과는 ‘설정 › AI·PC 사양’에서 볼 수 있어요.</span>
    </div>
  );
}
