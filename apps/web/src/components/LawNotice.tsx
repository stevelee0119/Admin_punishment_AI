import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { invoke } from '../lib/api';

/**
 * 법령 자료만 먼저 바뀐 동안의 알림(2027-01-02): 화면의 조문 원문은 새 글이지만 이 프로그램의 기준·안내는 바뀌기 전 글에 맞춘 것이다.
 * 그 조문에 기댄 판정은 서버가 내지 않고(‘확인 필요’), 프로그램이 업데이트되면 사라진다.
 */
export function LawNotice() {
  const q = useQuery({ queryKey: ['knowledge', 'law-status'], queryFn: async () => (await invoke<{ changed: { id: string; name: string }[] }>('knowledge.lawStatus', {})).data, staleTime: 60_000 });
  const names = (q.data?.changed ?? []).map((c) => c.name);
  if (!names.length) return null;
  return (
    <div className="banner w" role="status">
      <span style={{ flex: 1 }}>
        새 법령 자료가 들어왔지만 이 프로그램의 기준은 아직 바뀌기 전 조문에 맞춰져 있어요: {names.slice(0, 4).join(', ')}{names.length > 4 && ` 외 ${names.length - 4}곳`}.
        {' '}이 조문에 기댄 판정은 하지 않으니 원문을 보고 확인해 주세요. 프로그램이 업데이트되면 새 기준으로 다시 판정해요.
      </span>
      <Link className="btn sm" to="/knowledge">조문 보기</Link>
    </div>
  );
}

/** 질문·안내에 붙는 한 줄: 이 글의 근거 조문이 바뀌었다. */
export function LawChanged({ names }: { names?: string[] }) {
  if (!names?.length) return null;
  return <p className="w-t" style={{ margin: '4px 0 0', fontSize: 13 }}>이 글의 근거 조문이 바뀌었어요({names.join(', ')}). 글 속 기한·인원 등은 바뀌기 전 기준이니 조문 원문을 따라 주세요.</p>;
}
