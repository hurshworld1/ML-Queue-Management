import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useLive } from "../live";
import api from "../services/api";
function Edit({ q }) {
  const { act, simulation } = useLive(), [name, setName] = useState(q.queue_name), [place, setPlace] = useState(q.location), [sure, setSure] = useState(false);
  const changed = name !== q.queue_name || place !== q.location, real = q.counters.filter((c) => c.id > 0);
  const path = `/queues/${q.queue_id}`;
  return <article className="panel stack" style={{ gap: 16 }}>
    <form className="row" style={{ alignItems: "end" }} onSubmit={(e) => { e.preventDefault(); act(() => api.patch(path, { name, location: place }), "Saved."); }}><label className="field">Name<input required value={name} onChange={(e) => setName(e.target.value)} /></label><label className="field">Place<input value={place} onChange={(e) => setPlace(e.target.value)} /></label><button className="btn main" disabled={!changed || !name.trim()}>Save changes</button></form>
    <div className="row"><b>Counters</b>{real.map((c) => <span className="toggle on" key={c.id} style={{ paddingRight: 4, cursor: "default" }}>{c.name}<button className="icon" style={{ width: 28, height: 28 }} aria-label={`Remove ${c.name}`} onClick={() => act(() => api.delete(`/counters/${c.id}`), `${c.name} removed.`)}><Trash2 size={15} /></button></span>)}<button className="btn sm" onClick={() => act(() => api.post("/config/counter", { queue_id: q.queue_id, name: `Counter ${real.length + 1}` }), "Counter added.")}><Plus size={16} />Add counter</button></div>
    <div className="row"><button className="btn sm" onClick={() => act(() => api.patch(path, { status: q.is_open ? "closed" : "active" }), q.is_open ? "Queue closed." : "Queue opened.")}>{q.is_open ? "Close queue" : "Open queue"}</button>{!sure ? <button className="btn sm danger" onClick={() => setSure(true)}><Trash2 size={15} />Delete</button> : <><span>Delete {q.queue_name} and all its history? This cannot be undone.</span><button className="btn sm danger" onClick={() => act(() => api.delete(path), "Queue deleted.")}>Delete queue</button><button className="btn sm" onClick={() => setSure(false)}>Keep it</button></>}</div>
  </article>;
}
export default function ManagePage() {
  const { queues, act } = useLive(), [f, set] = useState({ name: "", location: "", counters: 1 });
  return <div className="stack"><h1>Manage queues</h1><form className="panel row" style={{ alignItems: "end" }} onSubmit={async (e) => { e.preventDefault(); if (await act(() => api.post("/queues", f), "Queue added.")) set({ name: "", location: "", counters: 1 }); }}><label className="field">New queue<input required placeholder="Library desk" value={f.name} onChange={(e) => set({ ...f, name: e.target.value })} /></label><label className="field">Place<input placeholder="Library block" value={f.location} onChange={(e) => set({ ...f, location: e.target.value })} /></label><label className="field">Counters<input type="number" min="1" max="20" style={{ width: 90 }} value={f.counters} onChange={(e) => set({ ...f, counters: +e.target.value })} /></label><button className="btn main"><Plus size={18} />Add queue</button></form>{queues.map((q) => <Edit key={q.queue_id} q={q} />)}</div>;
}
