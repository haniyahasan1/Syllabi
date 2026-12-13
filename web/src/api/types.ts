// Shapes returned by the Syllabi API (mirrors the FastAPI response models).

export type DocumentStatus = "processing" | "ready" | "failed";
export type ExtractionStatus = "pending" | "queued" | "running" | "done" | "failed";

export interface Doc {
  id: string;
  course_name: string;
  filename: string;
  status: DocumentStatus;
  failure_reason: string | null;
  page_count: number | null;
  extraction_status: ExtractionStatus;
  extraction_error: string | null;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface PresignedUpload {
  url: string;
  fields: Record<string, string>;
  expires_in: number;
}

export interface CreateDocumentOut {
  document: Doc;
  upload: PresignedUpload;
}

export interface Citation {
  number: number;
  chunk_id: number;
  document_id: string;
  course_name: string;
  filename: string;
  page: number;
  quote: string;
}

export interface Answer {
  answer: string;
  found: boolean;
  citations: Citation[];
  cached: boolean;
}

export interface Deadline {
  id: string;
  document_id: string;
  course_name: string;
  title: string;
  due_date: string; // YYYY-MM-DD, a calendar date with no time zone
  weight_percent: number | null;
  page: number;
  confidence: number;
  status: "unconfirmed" | "confirmed";
  needs_review: boolean;
}

export interface Me {
  id: string;
  email: string;
}

export interface TokenOut {
  access_token: string;
  expires_in: number;
}
