import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import type { components } from "./schema";

// Types come from the API's OpenAPI schema (pnpm gen:api); never hand-written.
type S = components["schemas"];
export type RunSummary = S["RunSummary"];
export type RunDetail = S["RunDetail"];
export type RunStatus = RunSummary["status"];
export type Step = S["Step"];
export type FindingOut = S["FindingOut"];
export type ChangedFile = S["ChangedFile"];
export type Hunk = S["Hunk"];
export type FixturePullRequest = S["FixturePullRequest"];
export type ProviderInfo = S["ProviderInfo"];
export type ProviderId = ProviderInfo["id"];

export const TERMINAL: ReadonlySet<RunStatus> = new Set(["succeeded", "failed", "cancelled"]);

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export const keys = {
  runs: ["runs"] as const,
  run: (id: string) => ["runs", id] as const,
  fixtures: ["sources", "fixtures"] as const,
  providers: ["providers"] as const,
};

export function useFixtures() {
  return useQuery({
    queryKey: keys.fixtures,
    queryFn: () => request<FixturePullRequest[]>("/api/sources/fixtures"),
    staleTime: Infinity,
  });
}

export function useProviders() {
  return useQuery({
    queryKey: keys.providers,
    queryFn: () => request<ProviderInfo[]>("/api/providers"),
    // Readiness changes outside the app (Ollama started or stopped), so keep it fresh.
    refetchInterval: 15_000,
  });
}

export function useRuns() {
  return useQuery({
    queryKey: keys.runs,
    queryFn: () => request<RunSummary[]>("/api/runs"),
    // Keep the list current while anything is still in flight.
    refetchInterval: (q) => (q.state.data?.some((r) => !TERMINAL.has(r.status)) ? 1500 : false),
  });
}

export function useRun(id: string) {
  return useQuery({
    queryKey: keys.run(id),
    queryFn: () => request<RunDetail>(`/api/runs/${encodeURIComponent(id)}`),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  });
}

export function useCreateRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ prId, provider }: { prId: string; provider: ProviderId }) =>
      request<RunSummary>("/api/runs", {
        method: "POST",
        body: JSON.stringify({ pr_id: prId, provider }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.runs }),
  });
}

export function useCancelRun(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<RunSummary>(`/api/runs/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
    onSettled: () => qc.invalidateQueries({ queryKey: keys.run(id) }),
  });
}

/**
 * Follows a run live over Server-Sent Events. Each event triggers a (coalesced) refetch of the
 * run detail; the browser resumes with Last-Event-ID after a dropped connection.
 * Returns the set of step ids that arrived live, so the UI can mark them.
 */
export function useRunEvents(id: string, enabled: boolean) {
  const qc = useQueryClient();
  const [liveSteps, setLiveSteps] = useState<ReadonlySet<string>>(new Set());
  const pending = useRef<number | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const source = new EventSource(`/api/runs/${encodeURIComponent(id)}/events`);
    const refresh = () => {
      if (pending.current !== null) return;
      pending.current = window.setTimeout(() => {
        pending.current = null;
        void qc.invalidateQueries({ queryKey: keys.run(id) });
      }, 120);
    };
    source.addEventListener("run_event", (e) => {
      const event = JSON.parse((e as MessageEvent<string>).data) as {
        type: string;
        payload: { step?: string };
      };
      if (event.type === "step_started" && event.payload.step) {
        const step = event.payload.step;
        setLiveSteps((prev) => new Set(prev).add(step));
      }
      refresh();
    });
    source.addEventListener("end", () => {
      source.close();
      refresh();
      void qc.invalidateQueries({ queryKey: keys.runs });
    });
    return () => {
      source.close();
      if (pending.current !== null) window.clearTimeout(pending.current);
      pending.current = null;
    };
  }, [id, enabled, qc]);

  return liveSteps;
}
