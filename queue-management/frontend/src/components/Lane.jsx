import { useEffect, useRef, useState } from "react";
const SHIRTS = ["#2f7de1", "#f2703a", "#13a58a", "#e0559b", "#7a5be0", "#eaa81b", "#d9434e", "#3a9c3f"];
const HEADS = ["#8a5a3c", "#c98f66", "#6b4229", "#e2b18c"];
const hash = (s) => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

function Person({ id }) {
  const h = hash(id);
  return (
    <svg viewBox="0 0 34 60" width="34" height="60" aria-hidden="true">
      <rect x="10" y="38" width="6" height="21" rx="3" fill="#33454b" /><rect x="18" y="38" width="6" height="21" rx="3" fill="#33454b" />
      <rect x="6" y="18" width="22" height="28" rx="10" fill={SHIRTS[h % 8]} /><circle cx="17" cy="9" r="8" fill={HEADS[(h >> 3) % 4]} />
    </svg>
  );
}

/** The live line: counters on the left, people waiting to the right. */
export default function Lane({ line, serving = [], counters = [], label }) {
  const box = useRef(null);
  const [width, setWidth] = useState(600);
  useEffect(() => { const r = new ResizeObserver(([e]) => setWidth(e.contentRect.width)); r.observe(box.current); return () => r.disconnect(); }, []);
  const maxDesks = Math.max(1, Math.floor(width * 0.45 / 80));
  const desks = [...counters].sort((a, b) => b.active - a.active).slice(0, maxDesks);
  const start = desks.length * 80 + 26;
  const room = Math.max(1, width - start - 46);
  const gap = Math.max(15, Math.min(38, room / Math.max(1, line.length - 1)));
  const fit = Math.floor(room / gap) + 1;
  const people = [
    ...desks.flatMap((d, i) => { const s = serving.find((x) => x.counter_id === d.id); return s ? [{ id: s.person, x: 10 + i * 80 + 18, y: 26 }] : []; }),
    ...line.slice(0, fit).map((id, i) => ({ id, x: start + i * gap, y: 52 })),
  ];
  return (
    <div className="lane" ref={box} role="img" aria-label={label || `${line.length} people waiting`}>
      {people.slice().sort((a, b) => (a.id < b.id ? -1 : 1)).map((p) => (
        <div className="who new" key={p.id} style={{ transform: `translate(${p.x}px,${p.y}px)`, zIndex: p.y === 26 ? 1 : 3 }}><Person id={p.id} /></div>
      ))}
      {desks.map((d, i) => <div key={d.id} className={`desk ${d.active ? "" : "shut"}`} style={{ left: 10 + i * 80, zIndex: 2 }} title={d.name}>{d.active ? d.name.replace("Counter ", "No. ") : "Closed"}</div>)}
      {desks.length > 0 && <div className="post" style={{ left: start - 12 }} />}
      {!line.length && <div className="none" style={{ left: start + 8 }}>Nobody is waiting</div>}
      {line.length > fit && <div className="more">+{line.length - fit}</div>}
    </div>
  );
}
