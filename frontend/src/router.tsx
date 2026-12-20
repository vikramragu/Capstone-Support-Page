import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Link, useRouteError } from "react-router-dom";
import AskAgent from "./chat/AskAgent";
import { EmptyState, Skeleton } from "./components/ui";

// The staff area (with the chart library) loads only when staff open it, so the public chat stays small.
const StaffLayout = lazy(() => import("./staff/Layout"));
const Login = lazy(() => import("./staff/Login"));
const Pulse = lazy(() => import("./staff/Pulse"));
const Queue = lazy(() => import("./staff/Queue"));
const Approvals = lazy(() => import("./staff/Approvals"));
const Sources = lazy(() => import("./staff/Sources"));
const Flagged = lazy(() => import("./staff/Flagged"));
const Explainers = lazy(() => import("./staff/Lists").then((m) => ({ default: m.Explainers })));
const Faq = lazy(() => import("./staff/Lists").then((m) => ({ default: m.Faq })));
const Gaps = lazy(() => import("./staff/Lists").then((m) => ({ default: m.Gaps })));
const Evaluation = lazy(() => import("./staff/Evaluation"));
const Team = lazy(() => import("./staff/Team"));

const page = (el: ReactNode) => <Suspense fallback={<Skeleton rows={4} />}>{el}</Suspense>;

function NotFound() {
  return (
    <div className="max-w-md mx-auto py-section px-gutter-md">
      <EmptyState icon="explore_off" title="Page not found" action={<Link to="/" className="text-primary font-label text-label-lg hover:underline">Go to Ask the Agent</Link>} />
    </div>
  );
}

/** FE-06: a friendly page instead of a raw error; details go to the browser console only. */
function CrashPage() {
  const error = useRouteError();
  console.error(error);
  return (
    <div className="max-w-md mx-auto py-section px-gutter-md">
      <EmptyState
        icon="error"
        title="Something went wrong on this page"
        hint="Reload the page to try again. Your question was not lost if it was already answered."
        action={
          <button type="button" onClick={() => window.location.reload()} className="text-primary font-label text-label-lg hover:underline">
            Reload
          </button>
        }
      />
    </div>
  );
}

export const router = createBrowserRouter([
  { path: "/", element: <AskAgent />, errorElement: <CrashPage /> },
  { path: "/staff/login", element: page(<Login />), errorElement: <CrashPage /> },
  {
    path: "/staff",
    element: page(<StaffLayout />),
    errorElement: <CrashPage />,
    children: [
      { index: true, element: page(<Pulse />) },
      { path: "queue", element: page(<Queue />) },
      { path: "approvals", element: page(<Approvals />) },
      { path: "sources", element: page(<Sources />) },
      { path: "team", element: page(<Team />) },
      { path: "explainers", element: page(<Explainers />) },
      { path: "flagged", element: page(<Flagged />) },
      { path: "faq", element: page(<Faq />) },
      { path: "gaps", element: page(<Gaps />) },
      { path: "evaluation", element: page(<Evaluation />) },
    ],
  },
  { path: "*", element: <NotFound /> },
]);
