import { useState } from 'react';
import { AiReviewCard } from '../components/settings/AiReviewCard';
import { PEOPLE_FIELDS, PeopleFields, peopleChanges, type People } from '../components/settings/PeopleFields';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { Chip, ErrorBanner, Skeleton } from '../components/ui';
import { BackupCard } from '../components/settings/BackupCard';
import { RestoreCard } from '../components/settings/RestoreCard';
import { RoutesCard } from '../components/settings/RoutesCard';
import { SystemCard } from '../components/settings/SystemCard';
import { AppUpdateCard } from '../components/settings/AppUpdateCard';
import { UpdateCard } from '../components/settings/UpdateCard';
import { DiagnosticsCard } from '../components/settings/DiagnosticsCard';
import { UpdateManual } from '../components/settings/UpdateManual';
import { QuestionsCard } from '../components/settings/QuestionsCard';
import { useSearchParams } from 'react-router-dom';

type SettingsDto = {
  profile: string;
  operator?: boolean;
  auto_lock_minutes: number;
  values: Record<string, unknown>;
  ai: { available: boolean; kind: string; build_id: string; reason: string | null; user_off?: boolean; installed?: boolean };
  cipher_version: string;
  schema_version: number;
  backups: { id: string; created_at: string; kind: string; app_version: string; verified_state: string; file_name: string }[];
};

// 'AI 설명 검토'는 개발자·운영자에게만 보인다(2026-12-04 사용자 결정). '한글 열기' 설명 항목은 없앴다(문서마다 버튼이 있음).
const SECTIONS = ['자료·백업', '부대 정보', '수신처', 'AI·PC 사양', 'AI 설명 검토', '업데이트', '비밀번호·본인 확인'] as const;
const OPERATOR_ONLY: readonly string[] = ['AI 설명 검토'];

/** /settings 설정 (시안 I, PRD §12). */
export function SettingsPage() {
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const initial = SECTIONS.find((x) => x === params.get('sec')) ?? '자료·백업';
  const [sec, setSec] = useState<(typeof SECTIONS)[number]>(initial);
  const s = useQuery({ queryKey: ['settings'], queryFn: async () => (await invoke<SettingsDto>('settings.get')).data });
  const [unit, setUnit] = useState<string | null>(null);
  const [people, setPeople] = useState<People | null>(null);
  const saveSetting = useMutation({
    mutationFn: async (values: Record<string, unknown>) => invoke('settings.patch', { body: { values } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['settings'] }),
  });
  const [pw, setPw] = useState({ cur: '', next: '' });
  const changePw = useMutation({
    mutationFn: async () => invoke('auth.changePassword', { body: { current_password: pw.cur, new_password: pw.next } }),
    onSuccess: () => setPw({ cur: '', next: '' }),
  });

  if (s.isLoading) return <main className="mn"><Skeleton lines={6} /></main>;
  const savedPeople: People = Object.fromEntries(PEOPLE_FIELDS.map((f) => [f.key, String(s.data?.values[f.key] ?? '')]));
  if (s.isError) return <main className="mn"><ErrorBanner error={s.error} onRetry={() => s.refetch()} /></main>;
  const d = s.data!;

  return (
    <main className="mn">
      <header className="hd"><h1>설정</h1><span className="sp" /></header>
      <div className="bd">
        <nav className="card" style={{ width: 200, flex: 'none' }} aria-label="설정 항목">
          {SECTIONS.filter((x) => d.operator || !OPERATOR_ONLY.includes(x)).map((x) => (
            <button key={x} className={'nb' + (sec === x ? ' cur' : '')} style={sec === x ? { width: '100%' } : { width: '100%', color: 'var(--text)' }}
              aria-current={sec === x ? 'page' : undefined} onClick={() => setSec(x)}>{x}</button>
          ))}
        </nav>
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10, minWidth: 0 }}>
          {sec === '자료·백업' && (
            <>
              <BackupCard backups={d.backups} />
              <RestoreCard backups={d.backups} />
              <p className="nt">저장소: SQLCipher {d.cipher_version} · 스키마 v{d.schema_version}</p>
            </>
          )}
          {sec === '수신처' && (
            <RoutesCard values={(d.values['recipient.routes'] as { purpose: string; destination: string }[]) ?? []}
              onSave={(v) => saveSetting.mutate({ 'recipient.routes': v })} pending={saveSetting.isPending} error={saveSetting.error} />
          )}
          {sec === '업데이트' && <AppUpdateCard />}
          {sec === '업데이트' && <UpdateCard />}
          {sec === '업데이트' && <UpdateManual />}
          {sec === '부대 정보' && (
            <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="f"><label htmlFor="unit">부대명</label>
                <input id="unit" className="inp" value={unit ?? String(d.values['unit.name'] ?? '')} onChange={(e) => setUnit(e.target.value)} /></div>
              <p className="nt">부대 설정을 바꿔도 기존 사건에 자동 반영하지 않습니다. 부대명에서 징계권자·수신처를 추정하지 않습니다.</p>
              <PeopleFields values={people ?? savedPeople} onChange={setPeople} />
              {saveSetting.error ? <ErrorBanner error={saveSetting.error} /> : null}
              {saveSetting.isSuccess && unit === null && people === null ? <p className="nt ok-t">저장했어요.</p> : null}
              <div><button className="btn pri" disabled={(unit === null && people === null) || saveSetting.isPending}
                onClick={() => saveSetting.mutate({ ...(unit !== null ? { 'unit.name': unit.trim() } : {}), ...(people ? peopleChanges(people, savedPeople, true) : {}) },
                  { onSuccess: () => { setUnit(null); setPeople(null); } })}>저장</button></div>
            </div>
          )}
          {sec === 'AI·PC 사양' && <SystemCard />}
          {sec === 'AI 설명 검토' && d.operator && <AiReviewCard />}
          {sec === 'AI·PC 사양' && (
            <div className="card">
              <table className="tbl"><tbody>
                {/* AI 사용 여부 선택(2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-4-a): 끄면 규칙만으로 처리하고 언제든 다시 켠다 */}
                <tr><td><label htmlFor="ai-use">AI 사용</label></td><td>
                  <label className="ai-switch"><input id="ai-use" type="checkbox" checked={!d.ai.user_off} disabled={saveSetting.isPending}
                    onChange={(e) => saveSetting.mutate({ 'ai.enabled': e.target.checked })} />
                    {d.ai.user_off ? '사용 안 함 — 대화는 규칙으로만 읽고, 문장 정리·추천·AI 설명을 만들지 않아요' : '사용함'}</label>
                </td></tr>
                <tr><td>상태</td><td>{d.ai.available
                  ? <Chip tone={d.ai.kind === 'mock' ? 'w' : 'ok'}>{d.ai.kind === 'mock' ? '개발용 Mock (실제 AI 아님)' : '로컬 모델 사용'}</Chip>
                  : d.ai.user_off ? <Chip tone="w">꺼 둠{d.ai.installed ? ' · 켜면 바로 사용' : ''}</Chip>
                  : <Chip tone="w">사용 불가 · 규칙만으로 처리</Chip>}</td></tr>
                <tr><td>모델</td><td>{d.ai.build_id}</td></tr>
                {d.ai.reason && <tr><td>참고</td><td>{d.ai.reason}</td></tr>}
              </tbody></table>
              <p className="nt" style={{ marginTop: 6 }}>AI는 입력한 말을 읽어 사건 정보로 정리하고, 혐의사실 문장을 다듬고, 의무 조항·징계건명을 추천합니다. AI가 정리한 값은 원문과 대조해 맞을 때만 바로 반영되고, 반영 알림의 ‘되돌리기’나 ‘취소해 주세요’로 되돌릴 수 있습니다. 단계 진행·문서 완료·법적 판단은 하지 않으며, 클라우드 AI로 자동 전환하지 않습니다. AI를 꺼도 혐의사실 문장 만들기·서식 초안·근거 검색은 그대로 쓸 수 있고, 규칙이 읽지 못한 말은 다시 묻습니다. AI가 결과를 만드는 방식은 도움말의 ‘AI는 이렇게 결과를 만들어요’에서 볼 수 있습니다.</p>
            </div>
          )}
          {sec === 'AI·PC 사양' && <DiagnosticsCard />}
          {sec === '비밀번호·본인 확인' && <QuestionsCard />}
          {sec === '비밀번호·본인 확인' && (
            <form className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 520 }} onSubmit={(e) => { e.preventDefault(); changePw.mutate(); }}>
              <div className="f"><label htmlFor="cpw">현재 비밀번호</label>
                <input id="cpw" className="inp" type="password" autoComplete="current-password" value={pw.cur} onChange={(e) => setPw({ ...pw, cur: e.target.value })} /></div>
              <div className="f"><label htmlFor="npw">새 비밀번호 (12자 이상)</label>
                <input id="npw" className="inp" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></div>
              <p className="nt">비밀번호를 바꾼 뒤에도 이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원합니다.</p>
              {changePw.error ? <ErrorBanner error={changePw.error} /> : null}
              {changePw.isSuccess && <p className="nt ok-t">비밀번호를 바꾸었습니다.</p>}
              <div><button className="btn pri" type="submit" disabled={!pw.cur || pw.next.length < 12 || changePw.isPending}>비밀번호 변경</button></div>
            </form>
          )}
          {d.profile === 'development' && (
            <div className="card" style={{ borderStyle: 'dashed' }}>
              <b>개발 프로필 전용</b>
              <p className="nt">예외 진행 흐름을 시험하기 위한 개발용 차단 규칙입니다. 운영 빌드에는 없습니다.</p>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 6 }}>
                <label htmlFor="demo">개발용 시연 차단 단계</label>
                <select id="demo" className="inp" style={{ width: 160 }} value={String(d.values['dev.demo_block_step'] ?? '')}
                  onChange={(e) => saveSetting.mutate({ 'dev.demo_block_step': e.target.value ? Number(e.target.value) : null })}>
                  <option value="">끄기</option>
                  {Array.from({ length: 10 }, (_, i) => <option key={i} value={i + 1}>{i + 1}단계</option>)}
                </select>
              </div>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}
