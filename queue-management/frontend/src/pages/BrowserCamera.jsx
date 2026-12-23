import { Camera, ShieldCheck, Square } from "lucide-react";
import { useEffect, useRef } from "react";
import { useCamera } from "../camera";
import { useLive } from "../live";

/** The picture and the controls. The camera itself lives in camera.jsx. */
export default function BrowserCamera() {
  const { queues, simulation } = useLive(), video = useRef(null);
  const { state, error, note, queue, setQid, cams, cam, setCam, strict, setStrict, shown, real, stream, start, stop } = useCamera();
  useEffect(() => { video.current.srcObject = stream; if (stream) video.current.play().catch(() => {}); }, [stream]);
  const on = state !== "off";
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
      <p className="soft small row" style={{ flexWrap: "nowrap", alignItems: "start" }}><ShieldCheck size={20} style={{ flex: "none" }} />You can move to other pages while it counts. Keep this browser tab open. The picture stays on this device. Only the numbers are sent.</p>
    </aside></div>;
}
