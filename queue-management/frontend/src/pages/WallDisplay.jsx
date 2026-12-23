import { useParams } from "react-router-dom";
import Lane from "../components/Lane";
import { waitText } from "../components/ui";
import { useLive } from "../live";
export default function WallDisplay() {
  const { id } = useParams(), { queues, simulation } = useLive(), q = queues.find((x) => String(x.queue_id) === id);
  if (!q) return <div className="wall"><h1>Waiting for this queue</h1></div>;
  return <div className="wall"><h1>{q.queue_name}</h1><div><div className="wait">{waitText(q)}</div><p style={{ fontSize: "1.6rem" }} className="soft">{q.queue_length} waiting, {q.active_counters} {q.active_counters === 1 ? "counter" : "counters"} open{simulation.running ? " (simulation)" : ""}</p></div><Lane line={q.line} serving={q.serving} counters={q.counters} /></div>;
}
