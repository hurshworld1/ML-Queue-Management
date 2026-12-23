import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../live";
import api, { setToken } from "../services/api";
export default function AdminLogin() {
  const authed = useAuth(), [f, set] = useState({ username: "", password: "" }), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  if (authed) return <Navigate to="/admin" replace />;
  const go = async (e) => { e.preventDefault(); setBusy(true); setError(""); try { setToken((await api.post("/auth/login", f)).token); } catch (x) { setError(x.message); } finally { setBusy(false); } };
  return <div className="wrap"><form className="panel login stack" onSubmit={go}><div><h1>Admin sign-in</h1><p className="soft">For staff who run the counters.</p></div>
    <label className="field">Username<input autoComplete="username" required autoFocus value={f.username} onChange={(e) => set({ ...f, username: e.target.value })} /></label>
    <label className="field">Password<input type="password" autoComplete="current-password" required value={f.password} onChange={(e) => set({ ...f, password: e.target.value })} /></label>
    {error && <div className="note bad" role="alert">{error}</div>}<button className="btn main" disabled={busy}>{busy ? "Signing in" : "Sign in"}</button></form></div>;
}
