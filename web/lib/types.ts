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
};

export type ReviewResponse = {
  items: SearchResponse[];
};
