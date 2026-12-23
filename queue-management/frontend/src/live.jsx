import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import api, { getToken, socketUrl } from "./services/api";

const Live = createContext(null);
export const useLive = () => useContext(Live);

export function useAuth() {
  const [on, set] = useState(!!getToken());
  useEffect(() => { const f = () => set(!!getToken()); addEventListener("admin-auth-changed", f); return () => removeEventListener("admin-auth-changed", f); }, []);
  return on;
}

export function LiveProvider({ children }) {
  const [data, setData] = useState({ queues: [], alerts: [], simulation: {}, camera: {} });
  const [loaded, setLoaded] = useState(false);
  const [connected, setConnected] = useState(true);
  const [toasts, setToasts] = useState([]);
  const [watching, setWatching] = useState({});
  const say = useCallback((text) => {
    const id = Math.random();
    setToasts((t) => [...t.slice(-2), { id, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 5000);
  }, []);
  const act = useCallback(async (fn, done) => {
    try { const r = await fn(); if (done) say(done); return r; } catch (e) { say(e.message); }
  }, [say]);

  useEffect(() => {
    let ws, timer, wait = 800, stop = false;
    const open = () => {
      ws = new WebSocket(socketUrl("/ws/live"));
      ws.onmessage = (e) => { setData(JSON.parse(e.data)); setLoaded(true); setConnected(true); wait = 800; };
      ws.onclose = () => { if (stop) return; setConnected(false); timer = setTimeout(open, wait); wait = Math.min(wait * 1.6, 8000);
        api.get("/live").then((d) => { setData(d); setLoaded(true); }).catch(() => setLoaded(true)); };
    };
    open();
    return () => { stop = true; clearTimeout(timer); ws.close(); };
  }, []);

  useEffect(() => {
    for (const q of data.queues) {
      const limit = watching[q.queue_id];
      if (limit != null && q.is_open && q.estimated_wait_minutes <= limit) {
        const text = `${q.queue_name} is now under ${limit} minutes.`;
        say(text);
        try { if (window.Notification?.permission === "granted") new Notification("Time to go", { body: text }); } catch { /* toast already shown */ }
        setWatching((w) => { const n = { ...w }; delete n[q.queue_id]; return n; });
      }
    }
  }, [data, watching, say]);

  const watch = (id, minutes) => {
    setWatching((w) => { const n = { ...w }; minutes == null ? delete n[id] : (n[id] = minutes); return n; });
    if (minutes != null) { try { window.Notification?.requestPermission?.(); } catch { /* not supported */ } say(`We will tell you when the wait is under ${minutes} minutes. Keep this page open.`); }
  };
  return (
    <Live.Provider value={{ ...data, loaded, connected, say, act, watching, watch }}>
      {children}
      <div className="toasts" role="status" aria-live="polite">{toasts.map((t) => <div className="toast" key={t.id}>{t.text}</div>)}</div>
    </Live.Provider>
  );
}
