import { ArrowLeft, MonitorUp } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { BusyHours, hourName } from "../components/charts";
import Lane from "../components/Lane";
import { rangeText, Status, Trend, waitText } from "../components/ui";
import { useLive } from "../live";
import api from "../services/api";
export default function QueuePage() {
  const { id } = useParams(), { queues, loaded, simulation } = useLive(), [a, setA] = useState(null);
  useEffect(() => { api.get(`/queues/${id}/analytics`).then(setA).catch(() => {}); }, [id, simulation.running]);
  const q = queues.find((x) => String(x.queue_id) === id);
  if (!q) return <div className="wrap empty">{loaded ? <>This queue does not exist any more. <Link to="/queues">See all queues</Link></> : "Loading"}</div>;
  return (
    <div className="wrap stack" style={{ padding: "26px 24px 60px" }}>
      <Link to="/queues" className="row" style={{ gap: 6 }}><ArrowLeft size={17} />All queues</Link>
      <div className="row between"><div><h1>{q.queue_name}</h1><p className="soft">{q.location}</p></div><Link className="btn" to={`/display/${id}`}><MonitorUp size={18} />Show on a big screen</Link></div>
      <section className="panel stack">
        <div className="row between"><div><div className="wait big">{waitText(q)}</div><div className="soft">{q.camera_offline ? "The camera is offline, so this may be old." : rangeText(q)}</div></div><div className="stack" style={{ gap: 8, justifyItems: "end" }}><Status status={q.status} /><Trend trend={q.trend} /></div></div>
        <Lane line={q.line} serving={q.serving} counters={q.counters} />
        <dl className="facts"><div><dt>People waiting</dt><dd>{q.queue_length}</dd></div><div><dt>Counters open</dt><dd>{q.active_counters}</dd></div><div><dt>Time per person</dt><dd>{q.service_time_known ? `${Math.round(q.avg_service_time)} s` : "Not known yet"}</dd></div></dl>
      </section>
      <section className="panel stack"><div><h2>Busy hours</h2>{a?.by_hour.length > 1 && <p className="soft">Usually busiest around {hourName(a.busiest_hour)}.</p>}</div>{a?.by_hour.length ? <BusyHours data={a.by_hour} /> : <p className="empty">This fills in once the queue has been running for a while.</p>}</section>
    </div>
  );
}
