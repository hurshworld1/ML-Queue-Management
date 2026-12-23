import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { BusyHours, hourName, LineLength } from "../components/charts";
import { useLive } from "../live";
import api from "../services/api";
export default function Analytics() {
  const { queues, simulation, act } = useLive(), [id, setId] = useState(null), [range, setRange] = useState("all"), [a, setA] = useState(null), [table, setTable] = useState(false);
  const qid = id ?? queues[0]?.queue_id;
  useEffect(() => { if (!qid) return; let live = true; const load = () => api.get(`/queues/${qid}/analytics`, { params: { range } }).then((d) => live && setA(d)).catch(() => {}); load(); const t = setInterval(load, 10000); return () => { live = false; clearInterval(t); }; }, [qid, range, simulation.running]);
  const save = () => act(async () => { const b = await api.get(`/queues/${qid}/export.csv`, { params: { range }, responseType: "blob" }); const l = document.createElement("a"); l.href = URL.createObjectURL(b); l.download = `queue-${qid}.csv`; l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 1000); }, "Saved to your downloads.");
  return (
    <div className="stack"><div className="row between"><h1>Analytics</h1><div className="row">
      <select className="pick" aria-label="Queue" value={qid ?? ""} onChange={(e) => setId(+e.target.value)}>{queues.map((q) => <option key={q.queue_id} value={q.queue_id}>{q.queue_name}</option>)}</select>
      {!simulation.running && <select className="pick" aria-label="Time range" value={range} onChange={(e) => setRange(e.target.value)}><option value="1h">Last hour</option><option value="24h">Last 24 hours</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option><option value="all">All time</option></select>}
      <button className="btn" onClick={save} disabled={!a?.total_observations}><Download size={17} />Save as CSV</button></div></div>
      {!a ? <div className="panel empty">Loading</div> : !a.total_observations ? <div className="panel empty">Nothing recorded for this time range. Choose a longer range, or start a simulation from Overview.</div> : <>
        <dl className="facts panel"><div><dt>Average line</dt><dd>{a.average_queue_length} people</dd></div><div><dt>Longest line</dt><dd>{a.longest_line} people</dd></div><div><dt>Average real wait</dt><dd>{a.average_wait_seconds == null ? "Not measured yet" : `${(a.average_wait_seconds / 60).toFixed(1)} min`}</dd></div><div><dt>Busiest hour</dt><dd>{hourName(a.busiest_hour)}</dd></div></dl>
        <section className="panel stack"><h2>People waiting over time</h2><LineLength data={a.history} /></section>
        <section className="panel stack"><div className="row between"><h2>Average line by hour</h2><button className="btn sm" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button></div>{table ? <table className="tbl"><thead><tr><th>Hour</th><th>Average waiting</th><th>Readings</th></tr></thead><tbody>{a.by_hour.map((h) => <tr key={h.hour}><td>{hourName(h.hour)}</td><td>{h.average}</td><td>{h.samples}</td></tr>)}</tbody></table> : <BusyHours data={a.by_hour} />}</section></>}
    </div>
  );
}
