import type React from 'react';
import type { ReactElement } from 'react';
import { useState } from 'react';
import { ArticleRefs, FoldedRefs } from '../knowledge/ArticleRefs';
import type { Case, Message } from '../../lib/types';
import { Check, Warn } from '../icons';
import { Chip, ErrorBanner } from '../ui';
import { AnswerCard } from '../case/Chat';
import { PrecedentList } from '../case/Precedents';
import { AdviceSay, BotSay, BotTyping, UserSay } from './Bubbles';
import { ClipboardGavel, LegalOfficer, SparkIcon, TaskIcons } from '../illustrations';
import { canUndo, highlightFor, kindOf, questionLead, sentenceList } from './messages';
import { ExplainReview, markFlags } from './ExplainReview';
import { RecommendWait } from './RecommendWait';
import { ExplainStopped, ExplainWait } from './ExplainWait';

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

/** 1~4단계 대화 말풍선(대본 §1): 시작 안내 → 질문 → 답 → 반영했어요[되돌리기] → 유의사항 → … → 단계 마무리[다음 단계로]. */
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
  const refNos: number[] = ex?.reference_nos ?? [];
  const refNote = refNos.length > 0 && (
    <p className="ax-ref" data-ref-nos={refNos.join(',')}>
      {refOnly ? '이 설명은 법령 조문이 아니라 참고자료(교재) 대목만으로 정리했어요. 근거 법령이 아니니 관련 조문을 따로 확인하세요.'
        : `근거 ${refNos.join('·')}번은 참고자료(교재)예요. 법령 조문이 아니니 그 부분은 조문으로 다시 확인하세요.`}
    </p>
  );
  return (
    <div>
      <p style={{ margin: 0 }}>{p.text}</p>
      {p.on_date?.date && <p className="nt" style={{ margin: '2px 0 0' }}>{pillValue(p.on_date.date)} {p.on_date.basis ?? ''}에 시행 중인 조문으로 찾았어요.</p>}
      {pending && !refOnly && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>답이 되는 문장을 고르는 중이에요… (잠시 걸릴 수 있어요)</p>}
      {pending && refOnly && <p className="nt" role="status" style={{ margin: '4px 0 0' }}>교재 대목으로 설명을 준비하는 중이에요… (아래 교재 원문은 먼저 볼 수 있어요)</p>}
      {ex?.state === 'pending' && !exFailed && <ExplainWait c={c} answer={m} refOnly={refOnly} />}
      {ex?.state === 'cancelled' && <ExplainStopped c={c} answer={m} refOnly={refOnly} />}
      {ex?.state === 'pending' && exFailed && <p className="nt" style={{ margin: '4px 0 0' }}>AI 설명을 만들지 못했어요. 아래 원문을 확인해 주세요.</p>}
      {ex?.state === 'failed' && <p className="nt" style={{ margin: '4px 0 0' }}>AI 설명을 만들지 못했어요. 아래 원문을 확인해 주세요.</p>}
      {ex?.state === 'ok' && (
        <div className="ai-explain" aria-label="AI 설명">
          <div className="ax-head"><SparkIcon /><b>AI 설명</b><Chip tone="w">원문 확인 필요</Chip>{refOnly && <Chip tone="w">참고자료 기반 · 근거 법령 아님</Chip>}</div>
          <p className="ax-text">{withCites(ex.text)}</p>
          {refNote}
          <p className="ax-foot">{refOnly ? 'AI가 아래 교재 대목을 바탕으로 정리한 글이에요. 틀릴 수 있으니 반드시 아래 원문을 확인하세요.'
            : 'AI가 아래 원문을 바탕으로 정리한 글이에요. 틀릴 수 있으니 반드시 아래 원문과 강조된 문장을 확인하세요.'}</p>
          <ExplainReview c={c} answer={m} feedback={ex.feedback} />
        </div>
      )}
      {ex?.state === 'withheld' && (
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
      )}
      {ex?.state === 'not_found' && <p className="nt" style={{ margin: '4px 0 0' }}>{refOnly ? 'AI가 찾은 교재 대목에서 질문에 대한 답을 찾지 못했어요. 아래 대목이 질문과 맞는지 확인해 주세요.' : 'AI가 찾은 원문에서 질문에 대한 답을 찾지 못했어요. 아래 원문을 확인해 주세요.'}</p>}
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

function SourceList({ sources, sents, picked, question, collapsed }: { sources: any[]; sents: ReturnType<typeof sentenceList>; picked: Set<string>; question: string; collapsed: boolean }) {
  return (
    <>
      {sources.map((s: any, i: number) => {
        const mine = sents.filter((x) => x.source === i + 1);
        // 강조된 문장이 있는 근거만 펼친다(강조가 없으면 첫 근거). 나머지는 제목만 보이고 눌러서 연다.
        const open = collapsed ? false : picked.size ? mine.some((x) => picked.has(x.label)) : i === 0;
        return (
          <details key={s.id} open={open} style={{ marginTop: 6 }} data-source={`${s.doc_id}:${s.article_locator}`}>
            <summary className="nt" style={{ cursor: 'pointer' }}><span className="src-no">{i + 1}</span><b>{s.document_name} {s.article_locator}{s.title ? `(${s.title})` : ''}{s.reference && s.page ? ` · ${s.page_estimated ? '약 ' : ''}${s.page}쪽` : ''}</b> {s.note ? <Chip tone="ok">사용자 확인 해석 · 조문 원문 아님</Chip> : s.reference ? <Chip tone="w">{s.reference_label || '참고자료 · 근거 법령 아님'}</Chip> : <Chip>{String(s.document_kind || '법령 원문').replace(/\s*\(.*\)\s*$/, '')}</Chip>}</summary>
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

const HIDE = /\/(title|linked_act_ids|date_mode)$/;
const ISO = /^(\d{4})-(\d{2})-(\d{2})( \d{2}:\d{2})?$/;
function pillValue(v: unknown): string {
  if (Array.isArray(v)) return v.join(', ');
  const s = String(v ?? '');
  const m = ISO.exec(s);
  if (m) return `${+m[1]}. ${+m[2]}. ${+m[3]}.${m[4] ?? ''}`;
  return s.length > 26 ? s.slice(0, 25) + '…' : s;
}
/** 질문에 바로 누를 수 있는 답(질문 문구가 안내한 것만): '모르면 모름', '없으면 없어요'. */
function quickReplies(text: string): string[] {
  const out: string[] = [];
  if (/모르면|모름/.test(text)) out.push('모름');
  if (/없으면|없어요|해당 없/.test(text)) out.push('없어요');
  if (/나중에/.test(text)) out.push('나중에 알려 드릴게요');
  return out;
}

export function DialogueView({ c, messages, onUndo, undoError, undoing, onAdvance, hlFailed, onRetry, pendingText, onQuick, sending }: {
  c: Case; messages: Message[]; onUndo: (messageId: string) => void; undoError: Record<string, unknown>; undoing: boolean; onAdvance?: () => void;
  hlFailed?: Set<string>; onRetry?: (key: string) => void; pendingText?: string | null; onQuick?: (text: string) => void; sending?: boolean;
}) {
  const closed = c.lifecycle !== 'active';
  const shown = messages.filter((m) => kindOf(m) !== 'highlight');
  const lastQ = [...shown].reverse().find((m) => kindOf(m) === 'question')?.id;
  const lastIsQ = shown.length > 0 && shown[shown.length - 1].id === lastQ;
  let qn = 0;
  return (
    <>
      {shown.map((m, i) => {
        const p = m.payload ?? {};
        const prev = shown[i - 1];
        const cont = !!prev && prev.role !== 'user' && kindOf(prev) !== 'notice' && kindOf(prev) !== 'user';
        switch (kindOf(m)) {
          case 'user':
            return <UserSay key={m.id}><span style={{ whiteSpace: 'pre-wrap' }}>{p.text}</span></UserSay>;
          case 'intro':
            return (
              <BotSay key={m.id} wide tone="intro" cont>
                <div className="intro-hero">
                  <LegalOfficer size={56} />
                  <p className="intro-text">{p.text}</p>
                  <span className="intro-art"><ClipboardGavel width={96} /></span>
                </div>
                {p.tasks?.length > 0 && (
                  <div className="task-cards" aria-label="이 단계에서 할 일">
                    <b className="task-head">{p.tasks_head}</b>
                    <ul>{p.tasks.map((t: string, k: number) => { const I = TaskIcons[k % TaskIcons.length]; return <li key={t}><span className="task-ic"><I /></span><span>{t}</span></li>; })}</ul>
                  </div>
                )}
                {p.note && <p className="intro-note"><SparkIcon />{p.note}</p>}
              </BotSay>
            );
          case 'question': {
            qn += 1;
            const qr = m.id === lastQ && lastIsQ && !closed && onQuick ? quickReplies(p.text ?? '') : [];
            return (
              <BotSay key={m.id} cont={cont} tone="ask" num={qn}>
                <p style={{ margin: 0, whiteSpace: 'pre-wrap' }} data-slot={p.slot}>{questionLead(p)}</p>
                {/* AI가 고른 후보가 들어 있으면 질문에 한 번만 밝힌다(2026-12-25, 가이드라인 UJ 4-3-a: AI 생성 결과 표시).
                    후보마다 붙이던 표시는 12-12·12-14에 지웠고, 그 대신 목록 전체에 하나만 둔다. */}
                {[...(p.duty_options ?? []), ...(p.recommendations ?? [])].some((r: any) => r.ai) && (
                  <p className="nt ai-rec-note" style={{ margin: '4px 0 0' }}><Chip tone="w">AI 추천 포함</Chip> AI가 고른 후보가 들어 있어요. 맞는지 확인하고 골라 주세요.</p>
                )}
                {p.recommendations?.length > 0 && (
                  <ol style={{ margin: '4px 0 0', paddingLeft: 20, fontSize: 14 }}>
                    {p.recommendations.map((r: any) => <li key={r.category}><b>{r.category}</b>{!r.ai && <> — {r.reason}</>} <span className="nt">({r.basis})</span>{r.ref && <span className="nt"> {r.ref}</span>}</li>)}
                  </ol>
                )}
                {p.warning && <p className="w-t" style={{ margin: '4px 0 0', fontSize: 13 }}><Warn /> {p.warning}</p>}
                {p.refs?.length > 0 && (p.slot === 'duty'
                  ? <FoldedRefs label="의무 조항 목록" refs={p.refs} />  /* 2026-12-12 사용자 요청: 접어 두고 눌러서 펼침 */
                  : <ArticleRefs refs={p.refs} />)}
                {p.why && <details style={{ marginTop: 4 }}><summary className="nt">왜 묻나요?</summary><p className="nt" style={{ margin: '2px 0 0' }}>{p.why}</p></details>}
                {qr.length > 0 && (
                  <div className="quick" role="group" aria-label="빠른 답">
                    {qr.map((t) => <button key={t} type="button" className="quick-btn" disabled={sending} onClick={() => onQuick!(t)}>{t}</button>)}
                  </div>
                )}
              </BotSay>
            );
          }
          case 'applied': {
            const pills = ((p.changes ?? []) as any[]).filter((x) => !HIDE.test(x.path) && x.new !== null && x.new !== '');
            return (
              <BotSay key={m.id} cont={cont} tone="ok">
                <div className="ok-head"><span className="ok-badge"><Check />반영</span>
                  {canUndo(m) && !closed && <button className="btn plain sm link-btn" disabled={undoing} onClick={() => onUndo(p.undo_message_id)}>되돌리기</button>}</div>
                {pills.length > 0 && <AppliedPills pills={pills} />}
                <p className="ok-text">{p.text}</p>
                {p.refs?.length > 0 && <ArticleRefs refs={p.refs} />}
                {p.preview && <p className="nt draft-note">{p.preview_head}</p>}
                {undoError[p.undo_message_id] ? <ErrorBanner error={undoError[p.undo_message_id]} /> : null}
              </BotSay>
            );
          }
          case 'advice':
            return <AdviceSay key={m.id} cont={cont} a={{ id: m.id, title: p.title, text: p.text, level: p.level, sources: [...(p.sources ?? []), ...(p.refs ?? [])], source_ids: [], guide_item: null }} />;
          case 'answer':
            return (
              <BotSay key={m.id} wide cont={cont}>
                {p.follow_up_of && <p className="nt follow-of" style={{ margin: '0 0 4px' }}>앞 질문 ‘{p.follow_up_of}’에 이어서 찾았어요.</p>}
                {p.search_keywords && p.search_question && <p className="nt follow-of" style={{ margin: '0 0 4px' }}>핵심어 ‘{p.search_question}’(으)로 찾았어요.</p>}
                {p.status === 'guided' ? (
                  <>
                    <p style={{ margin: 0 }}>{p.text}</p>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{(p.tasks ?? []).map((t: any) => <li key={t.id}>{t.text}</li>)}</ul>
                  </>
                ) : p.status === 'cited' ? <CitedAnswer c={c} m={m} messages={messages} failed={!!hlFailed?.has(m.id)} exFailed={!!hlFailed?.has(`ex:${m.id}`)} /> : <AnswerCard m={m} />}
                {p.status === 'cited' && p.precedents && <PrecedentList label={p.precedents.label}
                  notice="질문과 쟁점이 겹치는 판례예요. 요지는 사용자 정리이며 판결 원문 전체가 아니고, AI 설명에는 쓰지 않아요." items={p.precedents.items} />}
                {(p.term_hints ?? []).map((h: any) => (
                  <p key={h.term} className="nt" style={{ margin: '4px 0 0' }}>‘{h.term}’은 지금은 쓰지 않는 용어예요. 현행 용어는 ‘{h.current}’이에요. {h.note}
                    {' '}<Chip tone="w">구법</Chip>{/* 구법 용어 안내 표시(2026-12-15 사용자 요청: '법무 검토 전' 대신 '구법') */}</p>
                ))}
              </BotSay>
            );
          case 'highlight':
            return null;  // 근거 인용 답변 카드 안에서 강조로 보여 준다
          case 'facts':
            return (
              <BotSay key={m.id} wide>
                <p style={{ margin: 0 }}>{p.text}</p>
                {(p.sections ?? []).map((sec: any) => (
                  <div key={sec.title} className="check-box" style={{ marginTop: 6 }}>
                    <b style={{ fontSize: 14 }}>{sec.title}</b>
                    <table className="tbl" style={{ marginTop: 4 }}><tbody>
                      {sec.items.map((it: any) => <tr key={it.label}><td style={{ width: 130 }}>{it.label}</td><td style={{ whiteSpace: 'pre-wrap' }}>{it.value}</td></tr>)}
                    </tbody></table>
                  </div>
                ))}
              </BotSay>
            );
          case 'notice':
            if (p.recommend === 'pending') {
              // 2단계 추천 기다림(시안 5판): 추천 질문이 오면 이 자리는 사라지고 질문 말풍선이 대신한다
              if (shown.some((x) => x.payload?.recommend_for === m.id)) return null;
              return <RecommendWait key={m.id} title={String(p.text)} actLabel={p.act_label} slot={p.slot === 'charge' ? 'charge' : 'duty'}
                expect={Number(p.expect_seconds) || 0} failed={hlFailed?.has(`recommend:${m.id}`)} onRetry={onRetry ? () => onRetry(`recommend:${m.id}`) : undefined} />;
            }
            return (
              <div key={m.id}>
                {p.level === 'warning' && p.procedural ? (
                  // 절차상 문제가 있을 수 있다는 안내(2026-12-05 사용자 요청): 일반 안내와 구분되는 주황·빨강 경고 상자 + 핵심 형광 표시
                  <div className="proc-warn" role="alert">
                    <div className="proc-warn-h"><Warn /> 절차 확인 필요</div>
                    <p>{markParts(String(p.text), p.highlight)}</p>
                  </div>
                ) : (
                  <p className={'nt ' + (p.level === 'warning' ? 'w-t' : '')} style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: 13, margin: 0 }}><Warn />{p.text}</p>
                )}
                {(() => {
                  const job = p.polish === 'pending' ? `polish:${m.id}` : p.group === 'pending' ? `group:${m.id}` : null;
                  if (!job || !hlFailed?.has(job)) return null;
                  return (
                    <p className="nt e-t" role="alert" style={{ margin: '4px 0 0 20px' }}>
                      AI 정리를 마치지 못했어요.{' '}
                      {onRetry && <button type="button" className="btn sm" onClick={() => onRetry(job)}>다시 시도</button>}
                    </p>
                  );
                })()}
                {(p.sources?.length > 0 || p.refs?.length > 0) && <div style={{ marginLeft: 20 }}><ArticleRefs refs={[...(p.sources ?? []), ...(p.refs ?? [])]} /></div>}
              </div>
            );
          case 'done':
            return (
              <BotSay key={m.id} wide>
                <p style={{ margin: 0 }}><b>{p.text}</b> {p.summary}</p>
                {p.sources?.length > 0 && <div style={{ marginTop: 4 }}><ArticleRefs refs={p.sources} /></div>}
                {p.todo?.length > 0 && (
                  <div className="check-box"><b style={{ fontSize: 14 }}>직접 하실 일</b>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.todo.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
                )}
                {p.missing?.length > 0 && (
                  <div className="check-box"><b style={{ fontSize: 14 }}>아직 빈 내용</b>
                    <ul style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 14 }}>{p.missing.map((t: string) => <li key={t}>{t}</li>)}</ul></div>
                )}
                {onAdvance && !closed && c.current_step === m.step && <div style={{ marginTop: 6 }}><button className="btn pri sm" onClick={onAdvance}>다음 단계로</button></div>}
              </BotSay>
            );
          default:
            return null;
        }
      })}
      {pendingText ? <><UserSay><span style={{ whiteSpace: 'pre-wrap' }}>{pendingText}</span></UserSay><BotTyping /></> : null}
    </>
  );
}


/** 글 안의 핵심 문장들을 형광 표시로 감싼다(찾지 못한 문장은 무시, 겹치면 앞의 것). */
function markParts(text: string, marks: unknown): React.ReactNode[] {
  const list = (Array.isArray(marks) ? marks : marks ? [marks] : []).filter((m): m is string => typeof m === 'string' && m.length > 0 && text.includes(m));
  const out: React.ReactNode[] = [];
  let rest = text;
  let k = 0;
  while (rest) {
    let best = -1;
    let hit = '';
    for (const m of list) {
      const i = rest.indexOf(m);
      if (i >= 0 && (best < 0 || i < best)) { best = i; hit = m; }
    }
    if (best < 0) { out.push(rest); break; }
    if (best > 0) out.push(rest.slice(0, best));
    out.push(<mark key={k++} className="warn-mark">{hit}</mark>);
    rest = rest.slice(best + hit.length);
  }
  return out;
}

const PILL_MAX = 8;

/** 반영한 값 표시: 8개가 넘으면 앞 8개만 보이고 '+N개 더 보기'로 펼친다(예전에는 9개 이상이면 모두 숨겼다, 2026-12-15 외부 감사). */
function AppliedPills({ pills }: { pills: any[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? pills : pills.slice(0, PILL_MAX);
  return (
    <div className="pills">
      {shown.map((x) => <span key={x.path} className="pill"><span className="pl">{x.label}</span>{pillValue(x.new)}</span>)}
      {pills.length > PILL_MAX && (
        <button type="button" className="btn plain sm" style={{ padding: 0, minHeight: 0 }} onClick={() => setAll(!all)}>
          {all ? '접기' : `+${pills.length - PILL_MAX}개 더 보기`}
        </button>
      )}
    </div>
  );
}
