import { parseLawLines } from './lawTextParse';

/** 조문 본문(국가법령정보센터 모양): 항은 새 줄, 호·목은 들여쓰기, 개정 표시는 작은 회색 글씨. */
export function LawText({ text }: { text: string }) {
  return (
    <div className="kn-law">
      {parseLawLines(text).map((l, i) => (
        <p key={i} className={'kn-l ' + l.kind}>
          {l.segs.map((s, j) => (s.amend ? <span key={j} className="kn-amend">{s.t}</span> : <span key={j}>{s.t}</span>))}
        </p>
      ))}
    </div>
  );
}
