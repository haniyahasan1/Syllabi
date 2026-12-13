// Settings for the isolated end-to-end stack. Everything differs from dev (ports, database,
// Redis DB, bucket, queue), so the test can run while `make dev` is up without touching it.
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export const API_PORT = 8100;
export const WEB_PORT = 5174;
export const API_DIR = path.resolve(here, "../../api");
export const OUTBOX = path.resolve(here, ".generated/outbox.jsonl");
export const SYLLABUS_PDF = path.resolve(here, ".generated/syllabus.pdf");

export const API_ENV: Record<string, string> = {
  APP_ENV: "test",
  DATABASE_URL: "postgresql+psycopg://syllabi:syllabi@localhost:5432/syllabi_e2e",
  REDIS_URL: "redis://localhost:6379/14",
  S3_BUCKET: "syllabi-uploads-e2e",
  INGEST_QUEUE_NAME: "syllabi-ingest-e2e",
  EMAIL_BACKEND: "file", // sign-in codes go to OUTBOX, which the test reads
  EMAIL_OUTBOX_PATH: OUTBOX,
  AI_BACKEND: "fake", // offline stand-ins for Claude: free and deterministic
  EMBEDDING_BACKEND: "fake",
  RATE_LIMIT_BACKEND: "redis",
};
