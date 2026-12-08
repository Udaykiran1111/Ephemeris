import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Routes, Route } from "react-router-dom";
import Home from "./pages/Home";
import { OPEN_ACCESS } from "./lib/authMode";

// Step 12 performance budget: the landing page loads only its own code (plus three.js for the hero
// globe). Every other route is a separate chunk fetched on navigation.
const Login = lazy(() => import("./pages/Login"));
const About = lazy(() => import("./pages/About"));
const Developer = lazy(() => import("./pages/Developer"));
const Docs = lazy(() => import("./pages/Docs"));
const Status = lazy(() => import("./pages/Status"));
const Changelog = lazy(() => import("./pages/Changelog"));
const Scope = lazy(() => import("./pages/Scope"));
const Terms = lazy(() => import("./pages/Terms"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
// Development only: Plan V2 strip preview for screenshots (removed from production builds).
const SweepPreview = import.meta.env.DEV ? lazy(() => import("./dev/SweepPreview")) : null;
const PlanChartsPreview = import.meta.env.DEV ? lazy(() => import("./dev/PlanChartsPreview")) : null;

function AppShell() {
  if (OPEN_ACCESS) return <Dashboard isGuest={false} />;   // open access: no sign-in, every tab usable
  const token = localStorage.getItem("ephemeris_token");
  if (!token) {
    window.location.href = "/login";
    return null;
  }
  return <Dashboard isGuest={false} />;
}

function Loading() {
  return <div style={{ minHeight: "100vh", background: "#000000" }} aria-busy="true" />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/explore" element={<Dashboard isGuest={!OPEN_ACCESS} />} />
          <Route path="/login" element={OPEN_ACCESS ? <Navigate to="/app" replace /> : <Login />} />
          <Route path="/about" element={<About />} />
          <Route path="/developer" element={<Developer />} />
          <Route path="/docs" element={<Docs />} />
          <Route path="/status" element={<Status />} />
          <Route path="/changelog" element={<Changelog />} />
          <Route path="/scope" element={<Scope />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/app" element={<AppShell />} />
          {SweepPreview && <Route path="/dev/sweep-preview" element={<SweepPreview />} />}
          {PlanChartsPreview && <Route path="/dev/plan-charts" element={<PlanChartsPreview />} />}
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
