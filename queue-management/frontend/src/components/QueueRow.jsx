import { Bell, BellRing } from "lucide-react";
import { Link } from "react-router-dom";
import { useLive } from "../live";
import Lane from "./Lane";
import { rangeText, Status, waitText } from "./ui";
export default function QueueRow({ q, best }) {
  const { watching, watch } = useLive();
  const on = watching[q.queue_id] != null, target = Math.max(2, Math.floor(q.estimated_wait_minutes / 2));
  return (
    <article className={`qrow ${best ? "best" : ""}`}>
      <div className="stack" style={{ gap: 6, justifyItems: "start" }}><Link className="name" to={`/queues/${q.queue_id}`}>{q.queue_name}</Link>{q.location && <span className="soft small">{q.location}</span>}<Status status={q.status} /></div>
      <Lane line={q.line} serving={q.serving} counters={q.counters} label={`${q.queue_name}: ${q.queue_length} waiting`} />
      <div><div className="wait">{waitText(q)}</div><div className="soft small">{q.camera_offline ? "Camera offline, may be old" : rangeText(q) || (best ? "Shortest right now" : "")}</div></div>
      <div className="act"><button className="icon" disabled={!on && !(q.estimated_wait_minutes > 2)} style={{ opacity: on || q.estimated_wait_minutes > 2 ? 1 : 0.25 }} onClick={() => watch(q.queue_id, on ? null : target)} aria-label={on ? "Stop watching this queue" : `Tell me when the wait is under ${target} minutes`} title={on ? "Stop watching" : `Tell me when it is under ${target} min`}>{on ? <BellRing size={21} /> : <Bell size={21} />}</button></div>
    </article>
  );
}
