import { Check, Clock, Minus, Moon, Sun, TrendingDown, TrendingUp, TriangleAlert, DoorClosed } from "lucide-react";
import { useState } from "react";
export const waitText = (q) => !q.is_open ? "Closed" : q.queue_length === 0 ? "No wait" : q.estimated_wait_minutes < 1 ? "Under 1 min" : `${Math.round(q.estimated_wait_minutes)} min`;
export const rangeText = (q) => { if (!q.is_open || !q.queue_length) return ""; const a = Math.floor(q.lower_bound_minutes), b = Math.ceil(q.upper_bound_minutes); return `Likely ${a} to ${Math.max(b, a + 1)} min`; };
const KINDS = { low: [Check, "Short line"], moderate: [Clock, "Busy"], high: [TriangleAlert, "Very busy"], closed: [DoorClosed, "Closed"] };
export function Status({ status }) { const [I, t] = KINDS[status] || KINDS.low; return <span className={`pill ${status}`}><I size={15} aria-hidden />{t}</span>; }
export function Trend({ trend }) { const [I, t] = { growing: [TrendingUp, "Getting longer"], shrinking: [TrendingDown, "Getting shorter"] }[trend] || [Minus, "Steady"]; return <span className="soft small row" style={{ gap: 6 }}><I size={16} aria-hidden />{t}</span>; }
export function ThemeButton() {
  const [dark, set] = useState(document.documentElement.dataset.theme === "dark");
  const flip = () => { const t = dark ? "light" : "dark"; document.documentElement.dataset.theme = t; try { localStorage.setItem("theme", t); } catch { /* private mode */ } set(!dark); };
  return <button className="icon" onClick={flip} aria-label={dark ? "Use light colours" : "Use dark colours"}>{dark ? <Sun size={20} /> : <Moon size={20} />}</button>;
}
