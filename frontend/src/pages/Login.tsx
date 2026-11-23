import { useState } from "react";
import { useNavigate, Link } from "react-router-dom";

const API_BASE = import.meta.env.VITE_API_URL || "/api";


export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const res = await fetch(API_BASE + "/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!res.ok) throw new Error("Invalid credentials");
      const data = await res.json();
      localStorage.setItem("ephemeris_token", data.access_token);
      localStorage.setItem("ephemeris_role", data.role);
      navigate("/app");
    } catch {
      setError("Login failed. Check your username and password.");
    }
  }

  return <main className="login-page">
    <div className="login-page__veil" />
    <Link to="/" aria-label="Return to Ephemeris home" className="login-brand"><img src="/logo2-mark.png" alt="" className="brand-mark" /><img src="/name1.png" alt="Ephemeris" className="brand-name" /></Link>
    <section className="login-card">
      <p className="home-eyebrow">Secure workspace</p>
      <h1>REQUEST ACCESS</h1>
      <p>Enter your analyst credentials to open the operational orbital workspace.</p>
      <form onSubmit={handleSubmit}>
        <label>Username<input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" /></label>
        <label>Password<span className="password-field"><input type={showPassword ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" /><button type="button" onClick={() => setShowPassword((visible) => !visible)} aria-label={showPassword ? "Hide password" : "Show password"}>{showPassword ? "Hide" : "Show"}</button></span></label>
        {error && <div className="login-error">{error}</div>}
        <button type="submit" className="login-submit">Log in <span>&rarr;</span></button>
      </form>
      <Link to="/" className="login-back">&larr; Back home</Link>
    </section>
  </main>;
}