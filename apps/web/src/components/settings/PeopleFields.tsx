/** 문서에 자주 들어가는 사람 정보(대본 §1.1): 징계업무담당자(확인서 작성자란 등)와 징계권자(경고장·통보서 등). 사건마다 다시 묻지 않는다. */
export const PEOPLE_FIELDS = [
  { group: '징계업무담당자(확인서 작성자)', key: 'writer.unit', label: '소속' },
  { group: '징계업무담당자(확인서 작성자)', key: 'writer.position', label: '직책' },
  { group: '징계업무담당자(확인서 작성자)', key: 'writer.rank', label: '계급' },
  { group: '징계업무담당자(확인서 작성자)', key: 'writer.name', label: '성명' },
  { group: '징계권자', key: 'authority.title', label: '직위' },
  { group: '징계권자', key: 'authority.rank', label: '계급' },
  { group: '징계권자', key: 'authority.name', label: '성명' },
  // 별지 제24호 징계(원심)사건기록 '간사' 칸(2026-12-05 사용자 요청)
  { group: '징계간사', key: 'secretary.rank', label: '계급' },
  { group: '징계간사', key: 'secretary.name', label: '성명' },
  // 별지 제1호 상단 결재칸(2026-12-03 사용자 요청): 직책 수만큼 칸을 만들고 직책을 위에 적는다.
  { group: '징계업무 결재선', key: 'approval.line', label: '결재권자 직책(징계간사부터 징계권자까지 순서대로, 쉼표로 구분)', placeholder: '예: 징계간사, 인사과장, 대대장' },
] as const;

export type People = Record<string, string>;

export function PeopleFields({ values, onChange }: { values: People; onChange: (v: People) => void }) {
  const groups = Array.from(new Set(PEOPLE_FIELDS.map((f) => f.group)));
  return (
    <>
      {groups.map((g) => (
        <fieldset key={g} style={{ border: 0, padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <legend style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>{g} (선택)</legend>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 6 }}>
            {PEOPLE_FIELDS.filter((f) => f.group === g).map((f) => (
              <div className="f" key={f.key}><label htmlFor={'pf-' + f.key}>{f.label}</label>
                <input id={'pf-' + f.key} className="inp" maxLength={100} placeholder={'placeholder' in f ? f.placeholder : undefined}
                  value={values[f.key] ?? ''} onChange={(e) => onChange({ ...values, [f.key]: e.target.value })} /></div>
            ))}
          </div>
        </fieldset>
      ))}
      <p className="nt">결재선을 적으면 징계혐의 사실조사결과 보고(별지 제1호) 위쪽 결재칸이 그 수만큼 만들어지고 칸 위에 직책이 들어가요. 첫 칸의 ★ 표시는 서식 그대로 둬요. 비워 두면 서식의 결재칸을 그대로 써요.</p>
      <p className="nt">문서에 자주 들어가는 정보예요. 한 번 적어 두면 사건마다 다시 묻지 않아요. 바뀌면 설정이나 오른쪽 초안의 ‘작성자 고치기’에서 고칠 수 있어요.</p>
    </>
  );
}

/** 바뀐 값만(앞뒤 공백 제거). 최초 설정에서는 빈 값은 보내지 않는다. */
export function peopleChanges(values: People, before: People, keepEmpty: boolean): People {
  const out: People = {};
  for (const f of PEOPLE_FIELDS) {
    const v = (values[f.key] ?? '').trim();
    if (v === (before[f.key] ?? '').trim()) continue;
    if (!v && !keepEmpty) continue;
    out[f.key] = v;
  }
  return out;
}
