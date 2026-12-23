import { Plus, UserPlus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Lane from "../components/Lane";
import QueueRow from "../components/QueueRow";
import { useLive } from "../live";

const SECONDS = 45;
function PlayableQueue() {
  const n = useRef(5);
  const [s, set] = useState({ line: ["d1", "d2", "d3", "d4", "d5"], serving: [], open: 1 });
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let tick = 0;
    const t = setInterval(() => { tick++; set((p) => {
      let line = [...p.line], serving = [...p.serving];
      for (let c = 1; c <= p.open; c++) {
        if ((tick + c * 2) % 4) continue;
        serving = serving.filter((x) => x.counter_id !== c);
        if (line.length) serving.push({ counter_id: c, person: line.shift() });
      }
      if (line.length < 4 || (line.length < 9 && Math.random() < 0.28)) line.push(`d${++n.current}`);
      return { ...p, line, serving: serving.filter((x) => x.counter_id <= p.open) };
    }); }, 800);
    return () => clearInterval(t);
  }, []);
  const wait = Math.max(1, Math.round((s.line.length * SECONDS) / s.open / 60));
  return (
    <section className="panel demo" aria-label="Demonstration queue">
      <Lane line={s.line} serving={s.serving} counters={[1, 2, 3].map((id) => ({ id, name: `Counter ${id}`, active: id <= s.open }))} />
      <div className="row between" style={{ marginTop: 18 }}>
        <div><div className="wait">{s.line.length ? `About ${wait} min` : "No wait"}</div><div className="soft">if you joined this example line now</div></div>
        <div className="row">
          <button className="btn" onClick={() => set((p) => ({ ...p, line: p.line.length < 24 ? [...p.line, `d${++n.current}`] : p.line }))}><UserPlus size={18} />Add a person</button>
          <button className="btn main" onClick={() => set((p) => ({ ...p, open: p.open === 3 ? 1 : p.open + 1 }))}><Plus size={18} />{s.open === 3 ? "Back to one counter" : "Open a counter"}</button>
        </div>
      </div>
    </section>
  );
}
export default function Home() {
  const { queues, loaded } = useLive();
  const best = queues.filter((q) => q.is_open).sort((a, b) => a.estimated_wait_minutes - b.estimated_wait_minutes).slice(0, 3);
  return (
    <div className="wrap">
      <div className="hero"><h1>See the line before you join it.</h1>
        <p className="lead">QueueVision counts the people waiting and works out how long you would stand there. Try the example below.</p><PlayableQueue /></div>
      <section className="stack"><div className="row between"><h2>Shortest lines right now</h2><Link className="btn" to="/queues">See all queues</Link></div>
        <div className="board">{best.map((q) => <QueueRow key={q.queue_id} q={q} />)}</div>
        {loaded && !best.length && <div className="panel empty">No queues are open at the moment.</div>}</section>
      <section className="stack" style={{ marginTop: 60 }}><h2>How it works</h2>
        <ol className="steps">
          <li><h3>Count</h3><p className="soft">A camera finds each person in line. Photos and screens showing people are ignored.</p></li>
          <li><h3>Steady</h3><p className="soft">If someone is hidden for a moment, the count holds instead of jumping.</p></li>
          <li><h3>Predict</h3><p className="soft">Four methods estimate the wait. The ones that have been right lately count for more.</p></li>
          <li><h3>Learn</h3><p className="soft">When a person is served, their real wait is compared with the guess.</p></li>
        </ol></section>
      <footer>Cameras count people only. No picture is ever saved and nobody is identified.</footer>
    </div>
  );
}
