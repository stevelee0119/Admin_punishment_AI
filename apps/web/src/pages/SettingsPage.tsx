import { useState } from 'react';
import { AiReviewCard } from '../components/settings/AiReviewCard';
import { PEOPLE_FIELDS, PeopleFields, peopleChanges, type People } from '../components/settings/PeopleFields';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { invoke } from '../lib/api';
import { Chip, ErrorBanner, Skeleton } from '../components/ui';
import { BackupCard, DeleteCaseCard, RestoreCard, RoutesCard, SystemCard, UpdateCard } from '../components/settings/DataSections';

type SettingsDto = {
  profile: string;
  auto_lock_minutes: number;
  values: Record<string, unknown>;
  ai: { available: boolean; kind: string; build_id: string; reason: string | null };
  cipher_version: string;
  schema_version: number;
  backups: { id: string; created_at: string; kind: string; app_version: string; verified_state: string; file_name: string }[];
};

const SECTIONS = ['자료·백업', '부대 정보', '수신처', 'AI·PC 사양', 'AI 설명 검토', '자료 업데이트', '한글 열기', '비밀번호'] as const;

/** /settings 설정 (시안 I, PRD §12). */
export function SettingsPage() {
  const qc = useQueryClient();
  const [sec, setSec] = useState<(typeof SECTIONS)[number]>('자료·백업');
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
          {SECTIONS.map((x) => (
            <button key={x} className={'nb' + (sec === x ? ' cur' : '')} style={sec === x ? { width: '100%' } : { width: '100%', color: 'var(--text)' }}
              aria-current={sec === x ? 'page' : undefined} onClick={() => setSec(x)}>{x}</button>
          ))}
        </nav>
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10, minWidth: 0 }}>
          {sec === '자료·백업' && (
            <>
              <BackupCard backups={d.backups} />
              {d.backups.length > 0 && <RestoreCard backups={d.backups} />}
              <p className="nt">저장소: SQLCipher {d.cipher_version} · 스키마 v{d.schema_version}</p>
              <DeleteCaseCard />
            </>
          )}
          {sec === '수신처' && (
            <RoutesCard values={(d.values['recipient.routes'] as { purpose: string; destination: string }[]) ?? []}
              onSave={(v) => saveSetting.mutate({ 'recipient.routes': v })} pending={saveSetting.isPending} error={saveSetting.error} />
          )}
          {sec === '자료 업데이트' && <UpdateCard />}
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
          {sec === 'AI 설명 검토' && <AiReviewCard />}
          {sec === 'AI·PC 사양' && (
            <div className="card">
              <table className="tbl"><tbody>
                <tr><td>상태</td><td>{d.ai.available
                  ? <Chip tone={d.ai.kind === 'mock' ? 'w' : 'ok'}>{d.ai.kind === 'mock' ? '개발용 Mock (실제 AI 아님)' : '로컬 모델 사용'}</Chip>
                  : <Chip tone="w">사용 불가 · 직접 입력으로 계속</Chip>}</td></tr>
                <tr><td>모델</td><td>{d.ai.build_id}</td></tr>
                {d.ai.reason && <tr><td>참고</td><td>{d.ai.reason}</td></tr>}
              </tbody></table>
              <p className="nt" style={{ marginTop: 6 }}>AI는 입력 문장에서 후보 값을 찾는 일만 합니다. 후보는 확인한 뒤에만 사건 정보에 반영되며, 단계 진행·문서 완료·법적 판단을 하지 않습니다. 클라우드 AI로 자동 전환하지 않습니다.</p>
            </div>
          )}
          {sec === '한글 열기' && (
            <div className="card">
              <p className="nt" style={{ fontSize: 14 }}>‘한글로 열기’는 현재 초안을 이 PC의 프로그램 데이터 폴더(hangul-open)에 새 이름의 사본으로 만들어, HWPX에 연결된 프로그램(설치된 한컴 한글)으로 엽니다. 연결된 프로그램이 없으면 안내가 나옵니다. ‘HWPX 저장’은 저장 위치와 파일 이름(기본: ‘YYMMDD 문서명(계급 성명).hwpx’)을 고르게 합니다. 한글에서 편집한 내용은 앱에 자동 반영되지 않으며, 내보낸 파일과 열기용 사본은 앱 암호화·자동 백업 범위 밖입니다.</p>
              <p className="nt">한컴 한글 연결은 실제 Windows PC에서 시험해야 합니다(미실시).</p>
            </div>
          )}
          {sec === '비밀번호' && (
            <form className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 520 }} onSubmit={(e) => { e.preventDefault(); changePw.mutate(); }}>
              <div className="f"><label htmlFor="cpw">현재 비밀번호</label>
                <input id="cpw" className="inp" type="password" autoComplete="current-password" value={pw.cur} onChange={(e) => setPw({ ...pw, cur: e.target.value })} /></div>
              <div className="f"><label htmlFor="npw">새 비밀번호 (12자 이상)</label>
                <input id="npw" className="inp" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></div>
              <p className="nt">비밀번호를 바꾼 뒤에도 이전 백업은 당시 비밀번호 또는 당시 복구키로 복원합니다.</p>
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
