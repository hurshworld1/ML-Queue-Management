import { useEffect, useState } from "react";
import { GuessVsReal } from "../components/charts";
import { rangeText, waitText } from "../components/ui";
import { useLive } from "../live";
import api from "../services/api";
const NAMES = { formula: ["Queue formula", "People ahead × time per person ÷ counters"], linear: ["Linear model", "Corrects the formula's habits"], forest: ["Random forest", "Finds patterns that are not straight lines"], wma: ["Recent pace", "How fast the line has moved lately"] };
const OFF = { queue_formula: "Queue formula (no learning)", linear_baseline: "Linear regression", random_forest: "Random forest", gradient_boosting: "Gradient boosting", xgboost: "XGBoost" };
export default function ModelPage() {
  const { hosted, queues } = useLive(), [m, setM] = useState(null), [o, setO] = useState([]);
  useEffect(() => { const load = () => { api.get("/model/metrics").then(setM).catch(() => {}); api.get("/model/outcomes?limit=60").then(setO).catch(() => {}); }; load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, []);
  if (!m) return <div className="empty">Loading</div>;
  const b = m.batch_model;
  return (
    <div className="stack"><div><h1>Predictions</h1><p className="soft">How close the guesses are to what really happened.</p></div>
      <section className="panel stack"><div><h2>Predictions right now</h2><p className="soft">For someone joining each line this second, in minutes. These change as people join and leave.</p></div>
        <div className="scroll"><table className="tbl"><thead><tr><th>Queue</th><th>Waiting</th><th>Prediction</th>{Object.values(NAMES).map(([n]) => <th key={n}>{n}</th>)}</tr></thead><tbody>{queues.map((q) => <tr key={q.queue_id}><td><b>{q.queue_name}</b></td><td>{q.queue_length}</td><td><b>{waitText(q)}</b><div className="soft small">{rangeText(q)}</div></td>{Object.keys(NAMES).map((k) => <td key={k}>{!q.is_open ? "Closed" : q.queue_length ? q.methods?.[k] : 0}</td>)}</tr>)}</tbody></table></div></section>
      <dl className="facts panel"><div><dt>Average miss, last {m.scored} people</dt><dd>{m.scored ? `${Math.round(m.overall_mae)} s` : "Not measured yet"}</dd></div><div><dt>Real waits inside the likely range</dt><dd>{m.range_coverage == null ? "Not measured yet" : `${Math.round(m.range_coverage * 100)}%`}</dd></div><div><dt>People learned from</dt><dd>{m.total_updates}</dd></div></dl>
      <section className="panel stack"><h2>Predicted wait against real wait</h2>{o.length > 2 ? <GuessVsReal data={o} /> : <p className="empty">This fills in after a few people have waited behind someone else and then been served, because only then is their real wait known. Start a simulation from Overview to see it now.</p>}</section>
      <section className="panel stack"><div><h2>Which method is trusted</h2><p className="soft">Methods that have been closer recently get a bigger share.</p></div><div className="scroll"><table className="tbl"><thead><tr><th>Method</th><th style={{ width: "34%" }}>Share</th><th>Average miss</th></tr></thead><tbody>{Object.entries(NAMES).map(([k, [n, d]]) => <tr key={k}><td><b>{n}</b><div className="soft small">{d}</div></td><td><div className="row" style={{ flexWrap: "nowrap" }}><div className="bar" style={{ width: `${m[`${k}_weight`] * 100}%` }} />{Math.round(m[`${k}_weight`] * 100)}%</div></td><td>{m.scored ? `${Math.round(m[`${k}_mae`])} s` : "None yet"}</td></tr>)}</tbody></table></div></section>
      {(!hosted || b) && <section className="panel stack"><div><h2>Models trained in advance</h2><p className="soft">{b?.training_rows ? `Tested on simulated customers the models had never seen, from ${b.training_rows.toLocaleString()} in total.` : "Run “python run.py train” to compare all the models on fresh data."}</p></div>{b?.training_rows && <div className="scroll"><table className="tbl"><thead><tr><th>Model</th><th>Average miss</th><th>R²</th></tr></thead><tbody>{Object.entries(b.comparison).sort((x, y) => x[1].MAE - y[1].MAE).map(([k, v]) => <tr key={k}><td>{OFF[k] || k}</td><td>{v.MAE.toFixed(1)} s</td><td>{v.R2.toFixed(2)}</td></tr>)}</tbody></table></div>}</section>}
    </div>
  );
}
