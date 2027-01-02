import type { ReactElement, ReactNode } from 'react';
import type { Case, Message } from '../../lib/types';
import { SparkIcon } from '../illustrations';
import { Chip } from '../ui';
import { AsOfChip, AsOfNote } from './AsOfNote';
import { ExplainReview, markFlags } from './ExplainReview';
import { ExplainStopped, ExplainWait } from './ExplainWait';
import { highlightFor, sentenceList } from './messages';
import { pillValue } from './pills';

/** 강조 문장 안의 핵심어(2026-12-02 사용자 의견): 기한·수치 표현(예: '개최일 3일 전', '30일 이내')과 질문 낱말이 들어간 어절을
 *  진하게·밑줄로 한 번 더 표시한다. 원문 글자는 바꾸지 않는다. */
const NUM_TERM = /(?:[가-힣]{1,6}\s?)?\d+(?:\.\d+)?\s?(?:일|개월|년|시간|분|명|회|주|단계)\s?(?:전|후|이내|이상|이하|미만|초과|까지|부터|마다)?/g;

function keyTerms(text: string, question: string) {
  const qWords = (question.match(/[가-힣]{2,}/g) ?? []).map((w) => w.replace(/(은|는|이|가|을|를|에|의|도|만|요|나요|까지|에게|하나요|해야|하면)$/, '')).filter((w) => w.length >= 2);
  const spans: [number, number][] = [];
  for (const m of text.matchAll(NUM_TERM)) spans.push([m.index!, m.index! + m[0].length]);
  for (const w of new Set(qWords)) {
    let i = text.indexOf(w);
    while (i >= 0) { spans.push([i, i + w.length]); i = text.indexOf(w, i + w.length); }
  }
  if (!spans.length) return text;
  spans.sort((a, b) => a[0] - b[0]);
  const merged: [number, number][] = [];
  for (const sp of spans) { const last = merged[merged.length - 1]; if (last && sp[0] <= last[1]) last[1] = Math.max(last[1], sp[1]); else merged.push([...sp]); }
  const out: (string | ReactElement)[] = [];
  let at = 0;
  merged.forEach(([a, b], k) => { out.push(text.slice(at, a), <strong key={k} className="key-term">{text.slice(a, b)}</strong>); at = b; });
  out.push(text.slice(at));
  return out;
}

/** AI 설명의 [n] 근거 번호를 작은 표시로 바꾼다(글자는 그대로). */
function withCites(t: string) {
  return t.split(/(\[\d+\])/).map((x, i) => (/^\[\d+\]$/.test(x) ? <sup key={i} className="cite" title={`근거 ${x.slice(1, -1)}`}>{x.slice(1, -1)}</sup> : x));
}

/** 근거 인용 답변(계획 5): 찾은 조문 원문을 보여 주고, AI가 고른 '답하는 문장'을 원문 그대로 강조한다(바꿔 쓰지 않음). */
export function CitedAnswer({ c, m, messages, failed, exFailed }: { c: Case; m: Message; messages: Message[]; failed: boolean; exFailed?: boolean }) {
  const p = m.payload;
  const hl = highlightFor(messages, m.id)?.payload;
  const picked = new Set<string>(hl?.state === 'ok' ? (hl.picks ?? []).map((x: any) => x.label) : []);
  const sents = sentenceList(p.sources ?? []);
  const pending = p.highlight === 'pending' && !hl && !failed;
  const ex = hl?.explanation;
  // 교재(참고자료) 대목으로 만든 설명(2026-12-09): 어느 근거가 법령이 아닌지는 서버가 번호로 알려 준다(모델 말에 기대지 않음).
  const refOnly = p.reference_only === true;
  // 답 없는 질문 거르기(2026-12-16): 교재 대목에 답하는 문장이 없다고 AI가 판단하면 대목을 접어 둔다.
  const hidden = refOnly && hl?.reference_hidden === true;
  const sourceList = <SourceList sources={p.sources ?? []} sents={sents} picked={picked} question={p.question ?? ''} collapsed={hidden} />;
  return (
    <div>
      <p style={{ margin: 0 }}>{p.text}</p>
      {p.on_date?.date && <p className="nt" style={{ margin: '2px 0 0' }}>징계사유·양정을 정한 조문은 {p.on_date.several ? '가장 이른 ' : ''}행위일({pillValue(p.on_date.date)})의 글로, 절차 조문은 지금 시행 중인 글로 찾았어요.</p>}
      {pending && !refOnly && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>답이 되는 문장을 고르는 중이에요… (잠시 걸릴 수 있어요)</p>}
      {pending && refOnly && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>교재 대목으로 설명을 준비하는 중이에요… (아래 교재 원문은 먼저 볼 수 있어요)</p>}
      <Explanation c={c} m={m} ex={ex} refOnly={refOnly} exFailed={exFailed} />
      {/* '답이 되는 문장을 표시했어요' 줄은 지움(2026-12-17 사용자 요청) — 강조(노란 표시)는 원문에 그대로 */}
      {hl?.state === 'not_found' && !hidden && <p className="nt" style={{ margin: '4px 0 0' }}>찾은 규정에서 질문에 딱 맞는 문장을 고르지 못했어요. 원문을 확인해 주세요.</p>}
      {hidden && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>찾은 교재 대목에는 이 질문에 답하는 내용이 없다고 AI가 판단했어요. 근거 법령도 찾지 못했으니 질문을 바꿔 다시 물어 주세요.</p>}
      {hidden ? (
        <details className="ref-hidden" style={{ marginTop: 6 }}>
          <summary className="nt" style={{ cursor: 'pointer' }}>찾은 교재 대목 보기(질문과 맞지 않을 수 있어요)</summary>
          {sourceList}
        </details>
      ) : sourceList}
      {/* 근거의 제공 기관·기준·공식 확인 경로(2026-12-25, 가이드라인 UJ 4-4-a). 인터넷 없이 쓰는 프로그램이라 주소는 글로 적는다. */}
      {(p.sources ?? []).some((s: any) => !s.reference && !s.note) && (
        <p className="src-origin">법령 원문은 국가법령정보센터(law.go.kr)에 공포된 글을 이 프로그램의 자료 패키지에 담은 것이에요. 조문을 누르면 시행일을 볼 수 있고, 자료 패키지의 기준은 ‘법령·서식’ 화면에 있어요. 그 뒤 개정되었는지는 국가법령정보센터에서 확인하세요.</p>
      )}
    </div>
  );
}

type ExplainProps = { c: Case; m: Message; ex: any };

/** AI 설명 자리: 만드는 중·멈춤·실패·보임·숨김(검증 필요)·답 없음. */
function Explanation({ c, m, ex, refOnly, exFailed }: ExplainProps & { refOnly: boolean; exFailed?: boolean }) {
  const refNos: number[] = ex?.reference_nos ?? [];
  const refNote = refNos.length > 0 && (
    <p className="ax-ref" data-ref-nos={refNos.join(',')}>
      {refOnly ? '이 설명은 법령 조문이 아니라 참고자료(교재) 대목만으로 정리했어요. 근거 법령이 아니니 관련 조문을 따로 확인하세요.'
        : `근거 ${refNos.join('·')}번은 참고자료(교재)예요. 법령 조문이 아니니 그 부분은 조문으로 다시 확인하세요.`}
    </p>
  );
  return (
    <>
      {ex?.state === 'pending' && !exFailed && <ExplainWait c={c} answer={m} refOnly={refOnly} />}
      {ex?.state === 'cancelled' && <ExplainStopped c={c} answer={m} refOnly={refOnly} />}
      {ex?.state === 'pending' && exFailed && <p className="nt" style={{ margin: '4px 0 0' }}>AI 설명을 만들지 못했어요. 아래 원문을 확인해 주세요.</p>}
      {ex?.state === 'failed' && <p className="nt" style={{ margin: '4px 0 0' }}>AI 설명을 만들지 못했어요. 아래 원문을 확인해 주세요.</p>}
      {ex?.state === 'ok' && <ShownExplanation c={c} m={m} ex={ex} refOnly={refOnly} refNote={refNote} />}
      {ex?.state === 'withheld' && <HeldExplanation c={c} m={m} ex={ex} refNote={refNote} />}
      {ex?.state === 'not_found' && <p className="nt" style={{ margin: '4px 0 0' }}>{refOnly ? 'AI가 찾은 교재 대목에서 질문에 대한 답을 찾지 못했어요. 아래 대목이 질문과 맞는지 확인해 주세요.' : 'AI가 찾은 원문에서 질문에 대한 답을 찾지 못했어요. 아래 원문을 확인해 주세요.'}</p>}
    </>
  );
}

function ShownExplanation({ c, m, ex, refOnly, refNote }: ExplainProps & { refOnly: boolean; refNote: ReactNode }) {
  return (
    <div className="ai-explain" aria-label="AI 설명">
      <div className="ax-head"><SparkIcon /><b>AI 설명</b><Chip tone="w">원문 확인 필요</Chip>{refOnly && <Chip tone="w">참고자료 기반 · 근거 법령 아님</Chip>}</div>
      <p className="ax-text">{withCites(ex.text)}</p>
      {refNote}
      <p className="ax-foot">{refOnly ? 'AI가 아래 교재 대목을 바탕으로 정리한 글이에요. 틀릴 수 있으니 반드시 아래 원문을 확인하세요.'
        : 'AI가 아래 원문을 바탕으로 정리한 글이에요. 틀릴 수 있으니 반드시 아래 원문과 강조된 문장을 확인하세요.'}</p>
      <ExplainReview c={c} answer={m} feedback={ex.feedback} />
    </div>
  );
}

/** 검사에 걸려 기본으로 숨긴 설명: 걸린 부분을 표시해 펼쳐 볼 수 있다. */
function HeldExplanation({ c, m, ex, refNote }: ExplainProps & { refNote: ReactNode }) {
  return (
    <div className="ai-explain held">
      <p className="nt" style={{ margin: 0 }}>AI 설명에 원문으로 확인되지 않는 내용(숫자·조문 번호·금지 단정·법적 판단)이 있어 기본으로 숨겼어요. 아래 원문을 확인해 주세요.</p>
      {ex.text && (
        <details className="ax-held">
          <summary>검증이 필요한 AI 설명 보기(걸린 부분 표시)</summary>
          <p className="ax-text">{markFlags(ex.text, [...(ex.unsupported ?? []), ...(ex.outside_numbers ?? [])].map((f: string) => (f.includes('): ') ? f.split('): ').slice(1).join('): ') : f)))}</p>
          {(ex.unsupported ?? []).some((f: string) => f.startsWith('검토된 해석과 다름')) && (
            <p className="nt" style={{ margin: '4px 0 0' }}>검토된 해석(사용자 확인)과 다르게 읽은 부분이 있어요. 아래 ‘사용자 확인 해석’을 함께 확인하세요.</p>
          )}
          {refNote}
          <p className="ax-foot">노란 부분이 원문으로 확인되지 않은 내용이에요. 원문과 대조해 맞는지 판단해 주세요.</p>
          <ExplainReview c={c} answer={m} feedback={ex.feedback} />
        </details>
      )}
    </div>
  );
}

function SourceList({ sources, sents, picked, question, collapsed }: { sources: any[]; sents: ReturnType<typeof sentenceList>; picked: Set<string>; question: string; collapsed: boolean }) {
  return (
    <>
      {sources.map((s: any, i: number) => {
        const mine = sents.filter((x) => x.source === i + 1);
        // 강조된 문장이 있는 근거만 펼친다(강조가 없으면 첫 근거). 나머지는 제목만 보이고 눌러서 연다.
        const open = collapsed ? false : picked.size ? mine.some((x) => picked.has(x.label)) : i === 0;
        return (
          <details key={s.id} open={open} style={{ marginTop: 6 }} data-source={`${s.doc_id}:${s.article_locator}`}>
            <summary className="nt" style={{ cursor: 'pointer' }}><span className="src-no">{i + 1}</span><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}{s.reference && s.page ? ` · ${s.page_estimated ? '약 ' : ''}${s.page}쪽` : ''}</b> {s.note ? <Chip tone="ok">사용자 확인 해석 · 조문 원문 아님</Chip> : s.reference ? <Chip tone="w">{s.reference_label || '참고자료 · 근거 법령 아님'}</Chip> : <Chip>{String(s.document_kind || '법령 원문').replace(/\s*\(.*\)\s*$/, '')}</Chip>} <AsOfChip a={s.as_of} /></summary>
            <AsOfNote a={s.as_of} source={s} />
            {/* 함께 보는 제1항(2026-12-06): 고른 항이 '제1항에 따라 …'로 가리키는 제1항 본문. 발췌와 따로 두어 강조 번호·AI 입력에 들지 않는다. */}
            {s.lead && <div className="quote quote-lead"><span className="lead-tag">함께 보는 제1항</span>{s.lead}</div>}
            <div className="quote" style={{ fontSize: 13 }}>
              {mine.map((x) => (
                <span key={x.label}>{picked.has(x.label) ? <mark data-picked={x.label}>{keyTerms(x.text, question)}</mark> : x.text} </span>
              ))}
            </div>
          </details>
        );
      })}
    </>
  );
}
