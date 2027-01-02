// Mirrors src/preflight/api/models.py. tests/unit/test_web_types.py fails if a field is missing.

export type Scores = {
  keyword: number;
  keyword_rank: number;
  reader: number | null;
  reader_rank: number | null;
  combined: number;
};

export type PassageHit = {
  passage_id: string;
  text: string;
  section: string | null;
  locator: string | null;
  url: string;
  scores: Scores;
};

export type SourceInfo = {
  doc_id: string;
  source: "ntrs" | "standard" | "llis";
  title: string;
  url: string;
  date: string | null;
  label: string;
  authors: string[];
  note: string | null;
};

export type SourceResult = {
  source: SourceInfo;
  passages: PassageHit[];
};

export type SearchResponse = {
  query: string;
  results: SourceResult[];
  timings_ms: Record<string, number>;
  config_id: string;
  trace_id: string | null;
};

export type ReviewResponse = {
  items: SearchResponse[];
};

export type PassageView = {
  source: SourceInfo;
  passage_id: string;
  text: string;
  section: string | null;
  locator: string | null;
  url: string;
};

export type SentenceView = {
  text: string;
  sources: number[];
  support: "supported" | "unsupported" | "unverified";
};

export type AnswerResponse = {
  outcome: "answered" | "no_match" | "not_covered" | "declined" | "over_budget" | "failed";
  done: boolean;
  sentences: SentenceView[];
  sources: PassageView[];
  trace_id: string;
};

export type Saved = {
  saved: boolean;
};

export type Stats = {
  searches: number;
  p50_ms: number | null;
  p95_ms: number | null;
  feedback: number;
  helpful: number;
  spent_today_usd: number;
  unreadable_files: number;
};

export type Health = {
  status: "ok";
  answers: boolean;
  config_id: string;
  documents: number;
  passages: number;
  corpus_revision: string;
};
