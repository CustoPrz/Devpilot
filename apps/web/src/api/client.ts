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
export type SessionInfo = S["SessionInfo"];
export type Repo = S["Repo"];
export type ReposResponse = S["ReposResponse"];
export type PullRequestRef = S["PullRequestRef"];
export type CreateRunBody = S["CreateRunRequest"];
export type ActionSummary = S["ActionSummary"];
export type ActionDetail = S["ActionDetail"];
export type ActionStatus = ActionSummary["status"];
export type Suite = S["SuiteOut"];
export type EvalSummary = S["EvalSummary"];
export type EvalDetail = S["EvalDetail"];
export type EvalCaseResult = S["EvalCaseResult"];

export const TERMINAL: ReadonlySet<RunStatus> = new Set(["succeeded", "failed", "cancelled"]);
/** Actions still waiting for a person or for the executor. */
export const ACTION_OPEN: ReadonlySet<ActionStatus> = new Set(["proposed", "approved", "executing"]);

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
  if (response.status === 204) return null as T;
  return (await response.json()) as T;
}

export const keys = {
  runs: ["runs"] as const,
  run: (id: string) => ["runs", id] as const,
  fixtures: ["sources", "fixtures"] as const,
  providers: ["providers"] as const,
  session: ["session"] as const,
  repos: ["github", "repos"] as const,
  pulls: (installationId: number, repo: string) => ["github", "pulls", installationId, repo] as const,
  actions: ["actions"] as const,
  actionList: (filter: "pending" | "all") => ["actions", "list", filter] as const,
  runActions: (runId: string) => ["actions", "run", runId] as const,
  action: (id: string) => ["actions", "one", id] as const,
  evals: ["evals"] as const,
  evalSuite: ["evals", "suite"] as const,
  evalList: ["evals", "list"] as const,
  evalOne: (id: string) => ["evals", "one", id] as const,
};

export function useActions(filter: "pending" | "all", enabled = true) {
  return useQuery({
    queryKey: keys.actionList(filter),
    queryFn: () => request<ActionSummary[]>(`/api/actions?filter=${filter}`),
    enabled,
    // Executions finish in the background; keep the queue current while it is open.
    refetchInterval: 5_000,
  });
}

export function useRunActions(runId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.runActions(runId),
    queryFn: () =>
      request<ActionSummary[]>(`/api/actions?filter=all&run_id=${encodeURIComponent(runId)}`),
    enabled,
  });
}

export function useAction(id: string) {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: keys.action(id),
    queryFn: () => request<ActionDetail>(`/api/actions/${encodeURIComponent(id)}`),
    // Poll only while the executor is working on it.
    refetchInterval: (q) =>
      q.state.data?.status === "approved" || q.state.data?.status === "executing" ? 1_000 : false,
  });
  // When the status moves (e.g. the executor finished), refresh the queue and the nav count.
  const status = query.data?.status;
  useEffect(() => {
    if (!status) return;
    // Patch the queues at once so the list never contradicts the open request, then refetch.
    qc.setQueriesData<ActionSummary[]>({ queryKey: ["actions", "list"] }, (list) =>
      list?.map((a) => (a.id === id && a.status !== status ? { ...a, status } : a)),
    );
    void qc.invalidateQueries({ queryKey: ["actions", "list"] });
  }, [status, id, qc]);
  return query;
}

export function useProposeReview(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (findingIds: string[]) =>
      request<ActionDetail>(`/api/runs/${encodeURIComponent(runId)}/actions`, {
        method: "POST",
        body: JSON.stringify({ finding_ids: findingIds }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.actions }),
  });
}

export function useDecideAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (decision: { approve: true; sha: string } | { approve: false }) =>
      request<ActionDetail>(
        `/api/actions/${encodeURIComponent(id)}/${decision.approve ? "approve" : "reject"}`,
        {
          method: "POST",
          body: decision.approve ? JSON.stringify({ payload_sha256: decision.sha }) : "{}",
        },
      ),
    onSettled: () => qc.invalidateQueries({ queryKey: keys.actions }),
  });
}

export function useSession() {
  return useQuery({
    queryKey: keys.session,
    queryFn: () => request<SessionInfo>("/api/session"),
    staleTime: 60_000,
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => request<null>("/api/auth/logout", { method: "POST" }),
    // Drop everything cached for the signed-out user, then re-check the session.
    onSettled: () => {
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      void qc.invalidateQueries({ queryKey: keys.session });
    },
  });
}

export function useRepos(enabled: boolean) {
  return useQuery({
    queryKey: keys.repos,
    queryFn: () => request<ReposResponse>("/api/github/repos"),
    enabled,
    staleTime: 60_000,
  });
}

export function usePulls(installationId: number | null, repo: string | null, enabled = true) {
  return useQuery({
    queryKey: keys.pulls(installationId ?? 0, repo ?? ""),
    queryFn: () =>
      request<PullRequestRef[]>(
        `/api/github/pulls?${new URLSearchParams({
          installation_id: String(installationId),
          repo: repo ?? "",
        }).toString()}`,
      ),
    enabled: enabled && installationId !== null && !!repo,
    staleTime: 30_000,
  });
}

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
    mutationFn: (body: CreateRunBody) =>
      request<RunSummary>("/api/runs", { method: "POST", body: JSON.stringify(body) }),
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

export function useEvalSuite() {
  return useQuery({ queryKey: keys.evalSuite, queryFn: () => request<Suite>("/api/evals/suite") });
}

export function useEvals() {
  return useQuery({
    queryKey: keys.evalList,
    queryFn: () => request<EvalSummary[]>("/api/evals"),
    // Poll only while an evaluation is still running.
    refetchInterval: (q) => (q.state.data?.some((e) => e.status === "running") ? 2_000 : false),
  });
}

export function useEval(id: string) {
  return useQuery({
    queryKey: keys.evalOne(id),
    queryFn: () => request<EvalDetail>(`/api/evals/${encodeURIComponent(id)}`),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 2_000 : false),
  });
}

export function useStartEval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (provider: ProviderId) =>
      request<EvalSummary>("/api/evals", { method: "POST", body: JSON.stringify({ provider }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.evals }),
  });
}
