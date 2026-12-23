import { LogOut, Minus, Pause, Play, Plus, Square, TriangleAlert, UserCheck, UserPlus } from "lucide-react";
import { useEffect, useState } from "react";
import Lane from "../components/Lane";
import { Status, waitText } from "../components/ui";
import { useLive } from "../live";
import api, { setToken } from "../services/api";
export default function AdminDashboard() {
  const { queues, alerts, simulation: sim, act } = useLive(), [busy, setBusy] = useState(false), [weak, setWeak] = useState(false);
  useEffect(() => { api.get("/auth/me").then((m) => setWeak(m.default_password)).catch(() => {}); }, []);
  const open = queues.filter((q) => q.is_open), waits = open.filter((q) => q.queue_length);
  const post = (url, done) => act(() => api.post(url), done);
  const startSim = async () => { setBusy(true); await post("/simulation/start?speed=10", "Simulation started."); setBusy(false); };
  return (
    <div className="stack">
      <div className="row between"><h1>Overview</h1><button className="btn sm" onClick={async () => { await api.post("/auth/logout").catch(() => {}); setToken(null); }}><LogOut size={16} />Sign out</button></div>
      {weak && <div className="note">You are using the example password. Set your own in the .env file before real use.</div>}
      <dl className="facts panel"><div><dt>People waiting</dt><dd>{queues.reduce((n, q) => n + q.queue_length, 0)}</dd></div><div><dt>Longest wait</dt><dd>{waits.length ? `${Math.round(Math.max(...waits.map((q) => q.estimated_wait_minutes)))} min` : "None"}</dd></div><div><dt>Counters open</dt><dd>{open.reduce((n, q) => n + q.active_counters, 0)}</dd></div><div><dt>Needs attention</dt><dd>{alerts.length}</dd></div></dl>
      <div className="split">
        <section className="stack">{queues.map((q) => (
          <article className="panel stack" style={{ gap: 14 }} key={q.queue_id}>
            <div className="row between"><div className="row"><h3>{q.queue_name}</h3><Status status={q.status} /></div><div className="wait" style={{ fontSize: "1.5rem" }}>{waitText(q)}</div></div>
            <Lane line={q.line} serving={q.serving} counters={q.counters} />
            <div className="row between"><div className="row">
              <button className="btn sm" onClick={() => post(`/queues/${q.queue_id}/join`)}><UserPlus size={16} />Add person</button>
              {!sim.running && <button className="btn sm main" disabled={!q.queue_length} onClick={() => post(`/queues/${q.queue_id}/call-next`)}><UserCheck size={16} />Call next</button>}</div>
              <div className="row small"><span className="soft">Correct the count</span><span className="stepper"><button className="icon" aria-label="One fewer" disabled={!q.queue_length} onClick={() => post(`/queues/${q.queue_id}/adjust?delta=-1`)}><Minus size={16} /></button><b>{q.queue_length}</b><button className="icon" aria-label="One more" onClick={() => post(`/queues/${q.queue_id}/adjust?delta=1`)}><Plus size={16} /></button></span></div></div>
            {q.counters.some((c) => c.id > 0) && <div className="row">{q.counters.map((c) => <button key={c.id} className={`toggle ${c.active ? "on" : ""}`} aria-pressed={c.active} onClick={() => act(() => api.patch(`/counters/${c.id}`, { active: !c.active }), `${c.name} ${c.active ? "closed" : "opened"}.`)}><i />{c.name} {c.active ? "open" : "closed"}</button>)}</div>}
          </article>))}
          {!queues.length && <div className="panel empty">Add your first queue under Manage queues.</div>}</section>
        <aside className="stack">
          <section className="panel stack" style={{ gap: 14 }}><h2>Simulation</h2><p className="soft">Fill the app with made-up customers to try it without a camera. Your real history is not changed.</p>
            {!sim.running ? <button className="btn main" disabled={busy || !queues.length} onClick={startSim}><Play size={18} />{busy ? "Starting" : "Start simulation"}</button> : <>
              <div>Simulated time <b>{new Date(sim.clock).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</b></div>
              <label className="field">Speed<select value={sim.speed} onChange={(e) => post(`/simulation/settings?speed=${e.target.value}`)}>{[1, 5, 10, 30, 60].map((s) => <option key={s} value={s}>{s === 1 ? "Real time" : `${s} times faster`}</option>)}</select></label>
              <div className="row"><button className="btn" onClick={() => post(`/simulation/settings?paused=${!sim.paused}`)}>{sim.paused ? <Play size={17} /> : <Pause size={17} />}{sim.paused ? "Resume" : "Pause"}</button><button className="btn danger" onClick={() => post("/simulation/stop", "Simulation stopped.")}><Square size={16} />Stop</button></div></>}</section>
          <section className="panel stack" style={{ gap: 14 }}><h2>Needs attention</h2>{alerts.map((a) => <div key={a.id} className={`note ${a.severity === "high" ? "bad" : ""}`}><div className="row" style={{ gap: 7 }}><TriangleAlert size={17} />{a.queue_name}</div><p style={{ fontWeight: 400 }}>{a.evidence}</p><button className="btn sm" style={{ marginTop: 8 }} onClick={() => post(`/alerts/${a.id}/dismiss`)}>Dismiss</button></div>)}{!alerts.length && <p className="soft">Every queue is running normally.</p>}</section>
        </aside>
      </div>
    </div>
  );
}
