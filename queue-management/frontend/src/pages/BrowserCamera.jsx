import { Camera, ShieldCheck, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLive } from "../live";
import api from "../services/api";

const MIN_VISIT = 4; // seconds. Shorter sightings are people passing by
const WHY = {
  NotAllowedError: "The browser blocked the camera. Click the camera or lock icon beside the web address, choose Allow, then start again.",
  NotFoundError: "No camera was found. Plug one in, then start again.",
  NotReadableError: "Another app is using the camera. Close Zoom, Teams or the Camera app, then start again.",
  OverconstrainedError: "That camera is not available any more. Choose another one.",
};

export default function BrowserCamera() {
  const { queues, simulation } = useLive();
  const [state, setState] = useState("off"), [error, setError] = useState(""), [note, setNote] = useState("");
  const [qid, setQid] = useState(""), [cams, setCams] = useState([]), [cam, setCam] = useState(""), [strict, setStrict] = useState(true), [shown, setShown] = useState({ people: [], width: 640, height: 480 });
  const video = useRef(null), run = useRef(null), latest = useRef({});
  const queue = +qid || queues[0]?.queue_id;
  latest.current = { strict, q: queues.find((x) => x.queue_id === queue) };

  const stop = (message = "") => {
    const r = run.current; run.current = null;
    if (r) { r.stream?.getTracks().forEach((t) => t.stop()); r.worker?.terminate(); clearInterval(r.timer); r.lock?.release?.().catch(() => {}); }
    if (video.current) video.current.srcObject = null;
    setState("off"); setNote(""); setShown((s) => ({ ...s, people: [] })); setError(message);
  };
  useEffect(() => () => stop(), []);

  // Turn who is visible into waits and service times
  const follow = (r, people, now) => {
    const q = latest.current.q || {}, ids = new Set(people.map((p) => p.id)), when = new Date();
    for (const p of people) if (!r.visits.has(p.id)) r.visits.set(p.id, { since: now, at: when, features: { queue_length: r.count, arrival_rate: q.arrival_rate || 0, departure_rate: q.departure_rate || 0, mean_service_time: q.avg_service_time || 45, active_counters: Math.max(1, q.active_counters || 1), time_of_day: when.getHours() + when.getMinutes() / 60, day_of_week: (when.getDay() + 6) % 7 } });
    for (const [id, v] of r.visits) {
      if (ids.has(id)) continue;
      r.visits.delete(id); const stay = now - v.since; if (stay < MIN_VISIT) continue;
      const serve = r.left && v.since < r.left ? Math.min(stay, (now - r.left) * v.features.active_counters) : stay;
      r.left = now; const base = { queue_id: r.queue, person_temp_id: `web${id}` };
      r.outbox.push(["/waiting-events", { ...base, queue_enter_time: v.at.toISOString(), actual_wait: +(stay - serve).toFixed(1), features: v.features }], ["/service-events", { ...base, start_time: new Date(+when - serve * 1000).toISOString(), end_time: when.toISOString(), service_time: +serve.toFixed(1) }]);
      r.outbox.splice(0, r.outbox.length - 200);
    }
    r.count = people.length;
  };
  const send = async (r) => {
    if (r.sending || run.current !== r || !r.looked) return; r.sending = true;
    try { await api.post("/events", { queue_id: r.queue, queue_length: r.count }); while (r.outbox.length) { await api.post(...r.outbox[0]); r.outbox.shift(); } setNote(""); }
    catch (e) { setNote(`Counting, but not sending: ${e.message}`); } finally { r.sending = false; }
  };

  const start = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) return setError("This browser cannot use a camera here. Open the site in Chrome or Edge, using its https address.");
    setState("starting"); setNote("Asking for the camera"); const r = { queue, visits: new Map(), outbox: [], count: 0 }; run.current = r;
    try {
      const size = { width: { ideal: 640 }, height: { ideal: 480 } };
      r.stream = await navigator.mediaDevices.getUserMedia({ audio: false, video: cam ? { ...size, deviceId: { exact: cam } } : { ...size, facingMode: { ideal: "environment" } } });
      if (run.current !== r) return r.stream.getTracks().forEach((t) => t.stop());
      r.stream.getVideoTracks()[0].onended = () => run.current === r && stop("The camera was disconnected.");
      const v = video.current; v.srcObject = r.stream; await v.play();
      setCams((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput" && d.deviceId));
      setNote("Loading the person detector. The first time takes up to a minute.");
      r.worker = new Worker(new URL("../vision/worker.js", import.meta.url), { type: "module" });
      const next = async () => { if (run.current !== r) return; try { const bmp = await createImageBitmap(v); r.worker.postMessage({ type: "look", bmp, now: performance.now() / 1000, strict: latest.current.strict }, [bmp]); } catch { setTimeout(next, 200); } };
      r.worker.onerror = () => run.current === r && stop("The person detector could not start. Refresh the page and try again.");
      r.worker.onmessage = ({ data }) => {
        if (run.current !== r) return;
        if (data.type === "error") return stop(`The person detector stopped: ${data.message}`);
        if (data.type === "ready") { setState("on"); setNote(""); r.timer = setInterval(() => send(r), 1000); navigator.wakeLock?.request("screen").then((l) => { r.lock = l; }).catch(() => {}); return next(); }
        r.looked = true; setShown(data); follow(r, data.people.filter((p) => p.real), data.now); setTimeout(next, 90);
      };
      r.worker.postMessage({ type: "start" });
    } catch (e) { stop(WHY[e.name] || `The camera could not start: ${e.message}`); }
  };

  const real = shown.people.filter((p) => p.real).length, on = state !== "off";
  return <div className="split"><div className="feed" style={{ aspectRatio: `${shown.width}/${shown.height}` }}>
    <video ref={video} playsInline muted style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} />
    {state === "off" && <p style={{ padding: 30, position: "relative" }}>The camera is off.</p>}
    <svg viewBox={`0 0 ${shown.width} ${shown.height}`} preserveAspectRatio="none" aria-hidden="true">{shown.people.map((p) => <rect key={p.id} x={p.box[0]} y={p.box[1]} width={Math.max(0, p.box[2] - p.box[0])} height={Math.max(0, p.box[3] - p.box[1])} rx="6" fill="none" stroke={p.real ? "#7ce0a0" : "#b9c4c7"} strokeWidth="3" strokeDasharray={p.real ? "" : "8 6"} />)}</svg></div>
    <aside className="panel stack" style={{ gap: 14 }}>
      <label className="field">Queue to watch<select disabled={on} value={queue ?? ""} onChange={(e) => setQid(e.target.value)}>{queues.map((q) => <option key={q.queue_id} value={q.queue_id}>{q.queue_name}</option>)}</select></label>
      {cams.length > 1 && <label className="field">Camera<select disabled={on} value={cam} onChange={(e) => setCam(e.target.value)}><option value="">Automatic</option>{cams.map((c, i) => <option key={c.deviceId} value={c.deviceId}>{c.label || `Camera ${i + 1}`}</option>)}</select></label>}
      {on ? <button className="btn danger" onClick={() => stop()}><Square size={16} />Stop camera</button> : <button className="btn main" disabled={!queue || simulation.running} onClick={start}><Camera size={18} />Start camera</button>}
      {error && <div className="note bad" role="alert">{error}</div>}{note && <div className="note" role="status">{note}</div>}
      {state === "on" && <dl className="facts"><div><dt>Counted</dt><dd>{real}</dd></div><div><dt>Not counted</dt><dd>{shown.people.length - real}</dd></div></dl>}
      <label className="row" style={{ flexWrap: "nowrap", cursor: "pointer" }}><input type="checkbox" checked={strict} onChange={(e) => setStrict(e.target.checked)} style={{ width: 20, height: 20, flex: "none" }} /><span><b>Ignore photos and screens</b><br /><span className="soft small">People are counted once they move, usually within a few seconds. Turn this off if someone real is being missed.</span></span></label>
      <p className="soft small row" style={{ flexWrap: "nowrap", alignItems: "start" }}><ShieldCheck size={20} style={{ flex: "none" }} />Keep this page open and in front while counting. The picture stays on this device. Only the numbers are sent.</p>
    </aside></div>;
}
