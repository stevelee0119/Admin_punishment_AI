import { kindLabel } from './lawTextParse';
import type { Article } from '../../lib/types';

export type TermHint = { term: string; current: string; kind: string; note: string; source: string; review_state: string };
export type Doc = { doc_id: string; name: string; kind: string; in_force_as_of: string; promulgation: string; article_count: number;
  package_version: string; review_state: string; notice?: string; url: string; listed?: boolean; label?: string; reference?: boolean };
export type Attachment = { id: string; doc_id: string; document_name: string; kind: string; number: string; title: string; files: Record<string, string>;
  originals?: string[] };
export type FullArticle = Article & { text: string };
/** 오른쪽에 열린 자료 탭: 법령·규정 전문 또는 서식 원본 */
export type Open = { key: string; kind: 'doc' | 'form'; id: string; label: string; focus?: string };


export const cleanTitle = (t: string) => t.replace(/\s*\[!\[.*$/, '').trim();


export function kindTone(kind: string): 'brand' | 'w' {
  return /참고|통계/.test(kind) ? 'w' : 'brand';
}
// 대한민국 법령 체계 순서(법률 → 대통령령 → 국방부령 → 훈령)
export const KIND_ORDER = ['법률', '대통령령', '국방부령', '국방부훈령'];
export const kindRank = (k: string) => { const i = KIND_ORDER.indexOf(kindLabel(k)); return i < 0 ? KIND_ORDER.length : i; };
