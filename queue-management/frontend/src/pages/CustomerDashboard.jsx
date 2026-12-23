import { useState } from "react";
import QueueRow from "../components/QueueRow";
import { useLive } from "../live";
export default function CustomerDashboard() {
  const { queues, loaded } = useLive();
  const [find, setFind] = useState(""), [sort, setSort] = useState("wait");
  const w = (q) => (q.is_open ? q.estimated_wait_minutes : 9999);
  const shown = queues.filter((q) => `${q.queue_name} ${q.location}`.toLowerCase().includes(find.toLowerCase())).sort((a, b) => sort === "wait" ? w(a) - w(b) : a.queue_name.localeCompare(b.queue_name));
  const best = queues.filter((q) => q.is_open).sort((a, b) => w(a) - w(b))[0];
  return (
    <div className="wrap stack" style={{ padding: "34px 24px 60px" }}>
      <div className="row between"><h1>Queues</h1><div className="row"><input className="pick" type="search" placeholder="Find a queue or place" aria-label="Find a queue or place" value={find} onChange={(e) => setFind(e.target.value)} /><select className="pick" aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}><option value="wait">Shortest wait first</option><option value="name">By name</option></select></div></div>
      <div className="board">{shown.map((q) => <QueueRow key={q.queue_id} q={q} best={queues.length > 1 && q === best} />)}</div>
      {!shown.length && <div className="panel empty">{!loaded ? "Loading queues" : find ? "No queue matches that. Try a shorter word." : "No queues yet. An admin can add one under Manage queues."}</div>}
    </div>
  );
}
