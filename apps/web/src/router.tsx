import { createRootRoute, createRoute, createRouter, redirect } from "@tanstack/react-router";

import { AppShell } from "./app/AppShell";
import { ErrorState } from "./components/States";
import { RunInspector } from "./features/runs/RunInspector";
import { RunsPage } from "./features/runs/RunsPage";
import { useT } from "./i18n";

// Last-resort screen for render errors, so a bug never leaves a blank page.
function RouteError({ reset }: { reset: () => void }) {
  const t = useT();
  return (
    <div style={{ padding: "var(--space-6)" }}>
      <ErrorState message={t("app.renderError")} onRetry={reset} />
    </div>
  );
}

const rootRoute = createRootRoute({ component: AppShell });

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  beforeLoad: () => {
    throw redirect({ to: "/runs" });
  },
});

const runsRoute = createRoute({ getParentRoute: () => rootRoute, path: "/runs", component: RunsPage });

type InspectorSearch = { file?: string; finding?: string };

export const runRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/runs/$runId",
  component: RunInspector,
  // Selected file and finding live in the URL: deep links reproduce exactly what you saw.
  validateSearch: (search: Record<string, unknown>): InspectorSearch => ({
    ...(typeof search.file === "string" ? { file: search.file } : {}),
    ...(typeof search.finding === "string" ? { finding: search.finding } : {}),
  }),
});

const routeTree = rootRoute.addChildren([indexRoute, runsRoute, runRoute]);

export const router = createRouter({ routeTree, defaultPreload: "intent", defaultErrorComponent: RouteError });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
