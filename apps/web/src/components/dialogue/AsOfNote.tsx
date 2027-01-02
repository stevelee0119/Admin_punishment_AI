import { ArticleRefs } from '../knowledge/ArticleRefs';
import { Chip } from '../ui';
import { pillValue } from './pills';

/** 이 근거 조문이 행위 당시의 글인지(서버 retrieval/asof.py의 note). 절차 조문에는 없다. */
export type AsOf = {
  state: 'same' | 'old' | 'new' | 'unknown';
  act_day: string;
  from?: string | null;
  to?: string | null;
  since?: string;
  now?: string | null;
  rules: { law: string; effective: string; title: string; text: string }[];
  others?: { act_day: string; id: string }[];
};

const CHIP = { same: null, old: '행위 당시 글', new: '부칙에 따라 바뀐 글', unknown: '행위 당시 글 확인 필요' } as const;

export function AsOfChip({ a }: { a?: AsOf }) {
  const label = a && CHIP[a.state];
  return label ? <Chip tone="w">{label}</Chip> : null;
}

function said(a: AsOf): string {
  const day = pillValue(a.act_day);
  if (a.state === 'old') return `행위일(${day})에 시행되던 글이에요(시행 ${a.from ? pillValue(a.from) : ''} ~ ${a.to ? pillValue(a.to) : ''}). 그 뒤에 바뀌었어요. 바뀐 기준이 더 가볍고 법령에 다른 규정이 없으면 바뀐 법령을 적용하니(행정기본법 제14조제3항 단서) 지금 글과 견주어 확인하세요.`;
  if (a.state === 'new') return `행위일(${day}) 뒤에 바뀌었지만, 부칙이 그 전의 행위에도 바뀐 글을 적용하도록 정했어요.`;
  if (a.state === 'unknown') return `행위일(${day})에 시행되던 글은 이 자료에 없어요. 아래는 ${pillValue(a.since)}부터의 글이에요. 행위 당시 글은 국가법령정보센터에서 확인하세요.`;
  return `행위일(${day}) 뒤에 일부가 개정되었어요. 아래 부칙이 정한 적용 시점을 확인하세요.`;
}

/** 어느 때의 글인지, 행위 뒤에 생긴 부칙(적용례·경과조치) 원문, 견주어 볼 다른 판. 알릴 것이 없으면 아무것도 그리지 않는다. */
export function AsOfNote({ a, source }: { a?: AsOf; source: { document_name: string; article_locator: string } }) {
  if (!a || (a.state === 'same' && !a.rules.length && !a.others?.length)) return null;
  const refs = [
    ...(a.now ? [{ id: a.now, title: '지금 시행 중인 글' }] : []),
    ...(a.others ?? []).map((o) => ({ id: o.id, title: `행위일 ${pillValue(o.act_day)}의 글` })),
  ].filter((r, i, all) => all.findIndex((x) => x.id === r.id) === i).map((r) => ({ ...r, ...source, id: r.id }));
  return (
    <div className="as-of" role="note" aria-label="적용 시점">
      {(a.state !== 'same' || a.rules.length > 0) && <p className="nt">{said(a)}</p>}
      {a.rules.map((r) => <p key={r.law + r.title + r.text} className="nt"><b>{r.law} {r.title}</b> {r.text}</p>)}
      <ArticleRefs refs={refs} />
    </div>
  );
}
