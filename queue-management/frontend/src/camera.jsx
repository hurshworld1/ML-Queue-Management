import { Square, Video } from "lucide-react";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAuth, useLive } from "./live";
import api from "./services/api";

const MIN_VISIT = 4; // seconds. Shorter sightings are people passing by
const MIN_SERVICE = 8; // nobody is really served faster than this, so it was someone walking off
const WHY = {
  NotAllowedError: "The browser blocked the camera. Click the camera or lock icon beside the web address, choose Allow, then start again.",
  NotFoundError: "No camera was found. Plug one in, then start again.",
  NotReadableError: "Another app is using the camera. Close Zoom, Teams or the Camera app, then start again.",
  OverconstrainedError: "That camera is not available any more. Choose another one.",
};

const Camera = createContext(null);
export const useCamera = () => useContext(Camera);

/** Runs above every page, so the camera keeps counting while you move around the site. */
export function CameraProvider({ children }) {
  const { queues, simulation } = useLive(), authed = useAuth();
  const [state, setState] = useState("off"), [error, setError] = useState(""), [note, setNote] = useState("");
  const [qid, setQid] = useState(""), [cams, setCams] = useState([]), [cam, setCam] = useState(""), [strict, setStrict] = useState(true), [shown, setShown] = useState({ people: [], width: 640, height: 480 });
  const video = useRef(null), run = useRef(null), latest = useRef({});
  const queue = +qid || queues[0]?.queue_id;
  latest.current = { strict, q: queues.find((x) => x.queue_id === queue) };

  const [stream, setStream] = useState(null);
  const stop = (message = "") => {
    const r = run.current; run.current = null;
    if (r) { r.stream?.getTracks().forEach((t) => t.stop()); r.worker?.terminate(); r.lock?.release?.().catch(() => {}); }
    if (video.current) video.current.srcObject = null;
    setStream(null); setState("off"); setNote(""); setShown((s) => ({ ...s, people: [] })); setError(message);
  };
  useEffect(() => () => stop(), []);
  useEffect(() => { if (!authed && run.current) stop("You were signed out, so the camera stopped. Sign in and start it again."); }, [authed]);
  useEffect(() => { if (simulation.running && run.current) stop("The camera stopped because a simulation started."); }, [simulation.running]);

  // Turn who is visible into waits and service times
  const follow = (r, people, now) => {
    const q = latest.current.q || {}, ids = new Set(people.map((p) => p.id)), when = new Date();
    for (const p of people) if (!r.visits.has(p.id)) r.visits.set(p.id, { since: now, at: when, features: { queue_length: r.count, arrival_rate: q.arrival_rate || 0, departure_rate: q.departure_rate || 0, mean_service_time: q.avg_service_time || 45, active_counters: Math.max(1, q.active_counters || 1), time_of_day: when.getHours() + when.getMinutes() / 60, day_of_week: (when.getDay() + 6) % 7 } });
    for (const [id, v] of r.visits) {
      if (ids.has(id)) continue;
      r.visits.delete(id); const stay = now - v.since; if (stay < MIN_VISIT) continue;
      const serve = r.left && v.since < r.left ? Math.min(stay, (now - r.left) * v.features.active_counters) : stay;
      r.left = now; if (serve < MIN_SERVICE) continue;
      const base = { queue_id: r.queue, person_temp_id: `web${id}` };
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
      const v = video.current; v.srcObject = r.stream; await v.play(); setStream(r.stream);
      setCams((await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput" && d.deviceId));
      setNote("Loading the person detector. The first time takes up to a minute.");
      r.worker = new Worker(new URL("./vision/worker.js", import.meta.url), { type: "module" });
      const next = async () => { if (run.current !== r) return; try { const bmp = await createImageBitmap(v); r.worker.postMessage({ type: "look", bmp, now: performance.now() / 1000, strict: latest.current.strict }, [bmp]); } catch { r.worker.postMessage({ type: "wait" }); } };
      r.worker.onerror = () => run.current === r && stop("The person detector could not start. Refresh the page and try again.");
      r.worker.onmessage = ({ data }) => {
        if (run.current !== r) return;
        if (data.type === "error") return stop(`The person detector stopped: ${data.message}`);
        if (data.type === "ready") { setState("on"); setNote(""); navigator.wakeLock?.request("screen").then((l) => { r.lock = l; }).catch(() => {}); return next(); }
        if (data.type === "next") return next();
        r.looked = true; setShown(data); follow(r, data.people.filter((p) => p.real), data.now); if (data.now - (r.sentAt || 0) >= 1) { r.sentAt = data.now; send(r); }
      };
      r.worker.postMessage({ type: "start" });
    } catch (e) { stop(WHY[e.name] || `The camera could not start: ${e.message}`); }
  };

  const real = shown.people.filter((p) => p.real).length;
  return <Camera.Provider value={{ state, error, note, queue, setQid, cams, cam, setCam, strict, setStrict, shown, real, stream, start, stop }}>
    <video ref={video} playsInline muted aria-hidden="true" tabIndex={-1} style={{ position: "fixed", width: 2, height: 2, opacity: 0.01, pointerEvents: "none", bottom: 0, left: 0 }} />
    {children}
    <CameraBadge />
  </Camera.Provider>;
}

function CameraBadge() {
  const c = useCamera(), { queues } = useLive(), { pathname } = useLocation();
  if (c.state === "off" || pathname === "/admin/camera") return null;
  return <div className="cambadge"><Link to="/admin/camera"><Video size={18} />{c.state === "on" ? `Camera on: ${c.real} counted at ${queues.find((q) => q.queue_id === c.queue)?.queue_name || "your queue"}` : "Camera starting"}</Link><button className="icon" onClick={() => c.stop()} aria-label="Stop camera" title="Stop camera"><Square size={16} /></button></div>;
}
