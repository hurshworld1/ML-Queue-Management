import { Camera, PencilRuler, ShieldCheck, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLive } from "../live";
import BrowserCamera from "./BrowserCamera";
import api, { getToken, socketUrl } from "../services/api";
function ConnectCamera() {
  const { queues, say } = useLive(), [key, setKey] = useState(""), [qid, setQid] = useState(""), [show, setShow] = useState(false);
  useEffect(() => { api.get("/camera/connection").then((c) => setKey(c.key)).catch(() => {}); }, []);
  const q = qid || queues[0]?.queue_id || 1, cmd = (k) => `..\\venv\\Scripts\\python.exe run.py connect --url ${location.origin} --queue-id ${q} --key ${k}`;
  const watching = queues.filter((x) => x.source === "camera");
  return <><section className="panel stack"><h2>Use the Python program instead</h2><p className="soft">For a camera that must keep counting with no browser open. It counts people there and sends only the numbers. The picture never leaves that computer.</p>
    <label className="field" style={{ maxWidth: 320 }}>Queue to watch<select value={q} onChange={(e) => setQid(+e.target.value)}>{queues.map((x) => <option key={x.queue_id} value={x.queue_id}>{x.queue_name}</option>)}</select></label>
    <ol style={{ paddingLeft: 20 }}><li>Open the project in VS Code and choose Terminal, then New Terminal.</li><li>Enter <b>cd queue-management</b></li><li>Paste this command and press Enter.</li></ol>
    <pre className="cmd">{cmd(show ? key : "••••••••")}</pre>
    <div className="row"><button className="btn main" disabled={!key} onClick={() => navigator.clipboard.writeText(cmd(key)).then(() => say("Command copied."), () => { setShow(true); say("Copying is blocked here. Select the text and copy it."); })}>Copy command</button><button className="btn" onClick={() => setShow(!show)}>{show ? "Hide key" : "Show key"}</button></div>
    <p className="soft small">Anyone with this key can send counts, so keep it private.</p>{!key && <div className="note">No camera key is set. Add CAMERA_KEY to the website's settings.</div>}</section>
    <section className="panel stack"><h2>Connected cameras</h2>{watching.map((x) => <div className="row" key={x.queue_id}><b>{x.queue_name}</b><span className={`pill ${x.camera_offline ? "high" : "low"}`}>{x.camera_offline ? "Not sending" : "Sending"}</span></div>)}{!watching.length && <p className="soft">No camera has connected yet.</p>}</section></>;
}
export default function CameraPage() { const { hosted, simulation } = useLive(), [more, setMore] = useState(false);
  if (!hosted) return <LocalCamera />;
  return <div className="stack"><h1>Camera</h1>{simulation.running && <div className="note">Stop the simulation before starting the camera.</div>}<BrowserCamera /><div><button className="btn sm" onClick={() => setMore(!more)}>{more ? "Hide other ways to connect" : "Other ways to connect a camera"}</button></div>{more && <ConnectCamera />}</div>; }
function LocalCamera() {
  const { queues, act, simulation } = useLive(), [s, setS] = useState({ status: "stopped" }), [img, setImg] = useState(null), [qid, setQid] = useState(""), [cam, setCam] = useState(0);
  const [zones, setZones] = useState([]), [draw, setDraw] = useState(null), [points, setPoints] = useState([]);
  useEffect(() => { api.get("/camera/zones").then(setZones).catch(() => {}); let ws, t, stop = false;
    const open = () => { ws = new WebSocket(socketUrl("/ws/camera")); ws.onopen = () => ws.send(JSON.stringify({ token: getToken() })); ws.onmessage = (e) => { const { frame_b64, ...d } = JSON.parse(e.data); setS(d); if (frame_b64) setImg(`data:image/jpeg;base64,${frame_b64}`); else if (d.status !== "running") setImg(null); }; ws.onclose = () => { if (!stop) t = setTimeout(open, 1500); }; };
    open(); return () => { stop = true; clearTimeout(t); ws.close(); }; }, []);
  const on = s.status === "running" || s.status === "starting", queue = qid || queues[0]?.queue_id;
  const click = (e) => { if (!draw) return; const r = e.currentTarget.getBoundingClientRect(); setPoints((p) => [...p, [Math.round((e.clientX - r.left) / r.width * 640), Math.round((e.clientY - r.top) / r.height * 480)]].slice(0, 12)); };
  const save = (z, m) => act(async () => { setZones(await api.put("/camera/zones", z)); setDraw(null); setPoints([]); }, m);
  const finish = () => save([...zones, { name: `${draw}_${zones.length + 1}`, polygon: points, zone_type: draw, counter_id: draw === "service" ? 1 : null }], "Area saved.");
  return <div className="stack"><h1>Camera</h1>{simulation.running && <div className="note">Stop the simulation before starting the camera.</div>}
    <div className="split"><div className="feed" onClick={click} style={{ cursor: draw ? "crosshair" : "default" }}>{img ? <img src={img} alt="Live camera picture" /> : <p style={{ padding: 30 }}>{s.status === "starting" ? `${s.message || "Starting"}…` : s.status === "error" ? s.message : "The camera is off."}</p>}
      <svg viewBox="0 0 640 480" preserveAspectRatio="none">{zones.map((z, i) => <polygon key={i} points={z.polygon.join(" ")} fill={z.zone_type === "queue" ? "#2e9fca33" : "#7ce0a033"} stroke={z.zone_type === "queue" ? "#2e9fca" : "#7ce0a0"} strokeWidth="2" />)}{points.length > 0 && <polyline points={points.join(" ")} fill="none" stroke="#ffc94d" strokeWidth="3" />}{points.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="5" fill="#ffc94d" />)}</svg></div>
      <aside className="stack"><section className="panel stack" style={{ gap: 14 }}><label className="field">Queue to watch<select disabled={on} value={queue ?? ""} onChange={(e) => setQid(+e.target.value)}>{queues.map((q) => <option key={q.queue_id} value={q.queue_id}>{q.queue_name}</option>)}</select></label><label className="field">Camera<select disabled={on} value={cam} onChange={(e) => setCam(+e.target.value)}><option value={0}>Built-in webcam</option><option value={1}>External camera</option></select></label>
        {on ? <button className="btn danger" onClick={() => act(() => api.post("/camera/stop"), "Camera stopped.")}><Square size={16} />Stop camera</button> : <button className="btn main" disabled={!queue || simulation.running} onClick={() => act(() => api.post(`/camera/start?queue_id=${queue}&camera=${cam}`))}><Camera size={18} />Start camera</button>}
        {s.status === "running" && <dl className="facts"><div><dt>Waiting</dt><dd>{s.queue_count}</dd></div><div><dt>Being served</dt><dd>{s.being_served}</dd></div><div><dt>Not counted</dt><dd>{s.ignored}</dd></div></dl>}
        <p className="soft small row" style={{ flexWrap: "nowrap", alignItems: "start" }}><ShieldCheck size={20} style={{ flex: "none" }} />Grey boxes are not counted: photos, screens, or someone who has not moved yet. Pictures are never saved.</p></section>
        <section className="panel stack" style={{ gap: 12 }}><h2>Areas</h2><p className="soft">Mark where people wait and where they are served, for more exact waits. Without areas, the whole picture counts.</p>
          {draw ? <><p>Click at least 3 corners on the picture.</p><div className="row"><button className="btn main" disabled={points.length < 3} onClick={finish}>Save area</button><button className="btn" onClick={() => { setDraw(null); setPoints([]); }}>Cancel</button></div></> : <div className="row"><button className="btn sm" onClick={() => setDraw("queue")}><PencilRuler size={16} />Waiting area</button><button className="btn sm" onClick={() => setDraw("service")}><PencilRuler size={16} />Serving area</button>{zones.length > 0 && <button className="btn sm danger" onClick={() => save([], "Areas cleared.")}>Clear all</button>}</div>}</section></aside></div></div>;
}
