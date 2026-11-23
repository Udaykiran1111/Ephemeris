import { BrowserRouter, Routes, Route } from "react-router-dom";
import Home from "./pages/Home";
import Explore from "./pages/Explore";
import Login from "./pages/Login";
import About from "./pages/About";
import Docs from "./pages/Docs";
import Status from "./pages/Status";
import Changelog from "./pages/Changelog";
import Dashboard from "./pages/Dashboard";

function AppShell() {
  const token = localStorage.getItem("ephemeris_token");
  if (!token) {
    window.location.href = "/login";
    return null;
  }
  return <Dashboard isGuest={false} />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/explore" element={<Dashboard isGuest={true} />} />
        <Route path="/login" element={<Login />} />
        <Route path="/about" element={<About />} />
        <Route path="/docs" element={<Docs />} />
        <Route path="/status" element={<Status />} />
        <Route path="/changelog" element={<Changelog />} />
        <Route path="/app" element={<AppShell />} />
      </Routes>
    </BrowserRouter>
  );
}
