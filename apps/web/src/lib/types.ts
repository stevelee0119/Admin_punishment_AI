// 백엔드 DTO 형태(app/services, app/api). OpenAPI 생성 도구 연결 전까지 수기 정의이며 계약 시험으로 맞춘다.
export type KnowledgeState = 'known' | 'explicitly_none' | 'not_applicable' | 'unknown';
export type Cell = { value: any; knowledge_state: KnowledgeState; revision: number };
export type Entity = { id: string; position: number; fields: Record<string, Cell> };
export type Act = Entity;
export type StepState = { step: number; state: string; needs_review: boolean; open_items?: string[] };

export type Case = {
  id: string;
  internal_number: string;
  title: string;
  official_number: string | null;
  current_step: number;
  lifecycle: string;
  revision: number;
  updated_at: string;
  subject: Record<string, Cell>;
  case_fields: Record<string, Cell>;
  acts: Act[];
  parties: Entity[];
  materials: Entity[];
  awards: Entity[];
  members: Entity[];
  votes: Entity[];
  lifecycle_reason: string | null;
  lifecycle_since: string | null;
  steps: StepState[];
  closed_at: string | null;
  close_reason: string | null;
  allegation_snapshot: { id: string; version: number; act_ids: string[]; confirmed_at: string; is_current: boolean } | null;
};

export type CaseRow = Pick<Case, 'id' | 'internal_number' | 'title' | 'official_number' | 'current_step' | 'lifecycle' | 'updated_at' | 'revision'> & {
  possible_duplicate: boolean;
};

export type Article = {
  id: string;
  doc_id: string;
  document_name: string;
  document_kind: string;
  article_locator: string;
  title: string;
  chapter: string | null;
  effective_from: string | null;
  effective_to: string | null;
  source_url: string;
  retrieved_at: string;
  review_state: string;
  text?: string;
  snippet?: string;
};

export type RuleResult = {
  id: string;
  rule_id: string;
  category: 'legal' | 'product' | 'development';
  review_state: string;
  status: 'pass' | 'fail' | 'needs_confirmation' | 'not_applicable';
  severity: string;
  title: string;
  message: string;
  remediation: { action: string; target: string }[];
  exception_allowed: boolean;
  sources: Article[];
};

export type Evaluation = {
  evaluation_id: string;
  case_revision: number;
  step: number;
  results: RuleResult[];
  blockers: string[];
  unexceptionable_blockers: string[];
  can_proceed: boolean;
  needs_confirmation: number;
};

export type DocVersion = {
  id: string;
  version_no: number;
  status: 'draft' | 'completed';
  case_revision: number;
  missing: { path: string; label: string }[];
  review_required: boolean;
  created_at: string;
};

export type DocEntry = {
  type_id: string;
  title: string;
  form_kind: 'official' | 'assistant';
  review_state: string;
  origin: string;
  missing_now: { path: string; label: string }[];
  latest_version: DocVersion | null;
  available: boolean;
  unavailable_reason: string | null;
  optional: boolean;
  public_form: string | null;
  /** 서식 묶음 선언에서 온 이름표(예: '국방부 군인·군무원 징계업무처리훈령 별지 제1호서식', 붙임은 붙임 설명) */
  form_label?: string;
  role?: string;
  /** 이 단계에서 서식 일부만 보여 줄 때(7단계 의결기록 쪽, 조치 기재 위치 음영, 관련 조문 원문) */
  view?: { from: string | null; mark: string[]; caption: string; articles_title: string; articles: Article[]; edit: boolean; guide_only?: boolean } | null;
};

export type GuideItem = {
  id: string;
  no: number;
  text: string;
  hint: string | null;
  widget: string;
  optional: boolean;
  chat?: boolean;
  status: 'done' | 'skipped' | 'current' | 'pending' | 'not_applicable';
  summary: string | null;
  multi?: boolean;
  ready?: boolean;
  fields?: FieldMeta[];
  collection?: string | null;
};

export type FieldMeta = { path: string; key: string; label: string; type: 'text' | 'date' | 'datetime' | 'int' | 'enum'; choices: string[]; choice_labels: Record<string, string>; max_length: number };

export type AdviceItem = { id: string; title: string; text: string; source_ids: string[]; guide_item: string | null; level: 'info' | 'caution'; sources: Article[] };

/** 참고 판례(사용자 제공 정리, 판결 원문 아님). 이 사건 판단·자동 점검에 쓰지 않는다. */
export type Precedent = {
  id: string; stage: string; steps: number[]; court: string; kind: '대법원' | '하급심' | '참고'; date: string; case_no: string; related: string;
  facts: string; holding: string; quotes: string[]; meaning: string; law_note: string; article_ids: string[]; verification: string; review_state: string; checked_against: string; finality: string; url?: string;
};

export type StepInfo = {
  advice: AdviceItem[];
  precedents?: { label: string; notice: string; items: Precedent[] };
  guide: { code: string; intro: string; items: GuideItem[]; complete: boolean } | null;
  step: number;
  code: string;
  title: string;
  questions: string[];
  implemented: boolean;
  milestone: string | null;
  documents: DocEntry[];
  briefing?: { purpose: string; tasks: { id: string; text: string; status: 'done' | 'todo' | 'info'; docs: string[]; sources: Article[] }[] };
  drafts: Record<string, { content: any; saved_at: string }>;
  can_enter: boolean;
};

export type Message = {
  id: string;
  step: number;
  role: 'user' | 'assistant' | 'system';
  type: string;
  payload: any;
  created_at: string;
};

export const STEP_TITLES = [
  '사건 등록·기초검토', '조사할 사실 정리', '조사와 자료 수집', '조사결과보고·의결요구 검토', '의결요구·통지',
  '위원회 심의', '징계권자 조치', '처분서 교부', '집행 안내', '결과 정리',
];

/** 사건 이름: 공식 징계번호를 받았으면 앞에 붙인다(2026-12-05 사용자 요청: 사건 목록 명칭에 반영). */
export function caseName(c: { title: string; official_number: string | null }): string {
  return c.official_number ? `[징계번호 ${c.official_number}] ${c.title}` : c.title;
}
