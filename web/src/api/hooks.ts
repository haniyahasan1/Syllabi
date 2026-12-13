// TanStack Query hooks: every screen reads server data through these, so caching,
// refetching and invalidation after a change are handled in one place.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api, apiFetch, jsonBody } from "./client";
import type { Answer, CreateDocumentOut, CreatedPersonalToken, Deadline, Doc, Me, Page, PersonalToken } from "./types";

export const keys = {
  me: ["me"] as const,
  documents: ["documents"] as const,
  deadlines: ["deadlines"] as const,
  tokens: ["tokens"] as const,
};

/** Follow next_cursor until the last page. O(pages); the API caps a user at 20 documents. */
async function fetchAll<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const sep = path.includes("?") ? "&" : "?";
    const query: string = cursor ? `${sep}cursor=${encodeURIComponent(cursor)}` : "";
    const page: Page<T> = await api<Page<T>>(path + query);
    items.push(...page.items);
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

const RECENT_MS = 2 * 60 * 1000;

/** True while the worker still has something to do for this document. */
export function isBusy(doc: Doc, now = Date.now()): boolean {
  if (doc.status === "processing") return true;
  if (doc.status !== "ready") return false;
  if (doc.extraction_status === "queued" || doc.extraction_status === "running") return true;
  // Just became Ready: the automatic extraction is about to start. (Without an AI key in
  // dev it never does, so polling stops after a couple of minutes.)
  return doc.extraction_status === "pending" && now - Date.parse(doc.created_at) < RECENT_MS;
}

export function useDocuments() {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: keys.documents,
    queryFn: () => fetchAll<Doc>("/documents?limit=100"),
    // Poll every 2 s only while a card shows progress; otherwise no background traffic.
    refetchInterval: (q) => (q.state.data?.some((d) => isBusy(d)) ? 2000 : false),
  });

  // When any document's extraction status changes (e.g. running -> done), the calendar is
  // out of date: refetch deadlines. One string compare per poll, O(documents).
  const signature = query.data?.map((d) => `${d.id}:${d.extraction_status}`).join(",");
  const previous = useRef(signature);
  useEffect(() => {
    if (previous.current !== undefined && signature !== previous.current) {
      void client.invalidateQueries({ queryKey: keys.deadlines });
    }
    previous.current = signature;
  }, [signature, client]);
  return query;
}

export function useDeadlines() {
  return useQuery({
    queryKey: keys.deadlines,
    queryFn: () => fetchAll<Deadline>("/deadlines?limit=100"),
  });
}

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: () => api<Me>("/auth/me") });
}

export function useUpload() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, courseName }: { file: File; courseName: string }) => {
      const created = await api<CreateDocumentOut>(
        "/documents",
        jsonBody("POST", {
          course_name: courseName,
          filename: file.name,
          size_bytes: file.size,
          content_type: "application/pdf",
        }),
      );
      // Straight to S3 with the presigned POST: the file never passes through the API.
      const form = new FormData();
      for (const [name, value] of Object.entries(created.upload.fields)) form.append(name, value);
      form.append("file", file); // S3 requires the file to be the last field
      const res = await fetch(created.upload.url, { method: "POST", body: form });
      if (!res.ok) throw new Error("The upload didn't finish. Check the file and try again.");
      return created.document;
    },
    onSettled: () => client.invalidateQueries({ queryKey: keys.documents }),
  });
}

export function useDeleteDocument() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.documents });
      void client.invalidateQueries({ queryKey: keys.deadlines });
    },
  });
}

export function useRerunExtraction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<unknown>(`/documents/${id}/extract`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: keys.documents }),
  });
}

export function useAsk() {
  return useMutation({
    mutationFn: (body: { question: string; course: string | null }) =>
      api<Answer>("/ask", jsonBody("POST", body)),
  });
}

export type DeadlineChanges = Partial<Pick<Deadline, "title" | "due_date" | "weight_percent" | "status">>;

export function useUpdateDeadline() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, changes }: { id: string; changes: DeadlineChanges }) =>
      api<Deadline>(`/deadlines/${id}`, jsonBody("PATCH", changes)),
    // Swap the one changed row into the cache: no refetch of the whole calendar.
    onSuccess: (updated) =>
      client.setQueryData<Deadline[]>(keys.deadlines, (old) =>
        old?.map((d) => (d.id === updated.id ? updated : d)),
      ),
  });
}

export function useDeleteDeadline() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/deadlines/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) =>
      client.setQueryData<Deadline[]>(keys.deadlines, (old) => old?.filter((d) => d.id !== id)),
  });
}

// --- personal access tokens (Settings -> Connect Claude Desktop) ---

export function useAccessTokens() {
  // At most 10 active tokens per user, so this is one page in practice.
  return useQuery({ queryKey: keys.tokens, queryFn: () => fetchAll<PersonalToken>("/tokens?limit=50") });
}

export function useCreateAccessToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => api<CreatedPersonalToken>("/tokens", jsonBody("POST", { name })),
    // Add the new token to the list without a refetch. The full token stays only in the
    // mutation result (shown once), never in the cached list.
    onSuccess: ({ token: _secret, ...listed }) =>
      client.setQueryData<PersonalToken[]>(keys.tokens, (old) => [listed, ...(old ?? [])]),
  });
}

export function useRevokeAccessToken() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/tokens/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) =>
      client.setQueryData<PersonalToken[]>(keys.tokens, (old) => old?.filter((t) => t.id !== id)),
  });
}

export async function fetchPdfUrl(documentId: string): Promise<string> {
  const res = await apiFetch(`/documents/${documentId}/file`);
  return ((await res.json()) as { url: string }).url;
}
