import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
const axis = { stroke: "var(--soft)", tick: { fontSize: 12, fill: "var(--soft)" }, tickLine: false, axisLine: false };
const tip = { contentStyle: { background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 8, color: "var(--ink)" }, itemStyle: { color: "var(--ink)" } };
const time = (v) => new Date(v).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
export const hourName = (h) => `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`;
const Box = ({ children, h = 250 }) => <ResponsiveContainer width="100%" height={h}>{children}</ResponsiveContainer>;
const grid = <CartesianGrid vertical={false} stroke="var(--line)" />;
export function LineLength({ data }) {
  const long = data.length > 1 && new Date(data.at(-1).timestamp) - new Date(data[0].timestamp) > 864e5;
  return <Box><AreaChart data={data} margin={{ left: -22, right: 8, top: 8 }}>{grid}<XAxis dataKey="timestamp" tickFormatter={long ? (v) => new Date(v).toLocaleString([], { day: "numeric", month: "short", hour: "numeric" }) : time} minTickGap={long ? 90 : 50} {...axis} /><YAxis allowDecimals={false} {...axis} /><Tooltip labelFormatter={(v) => new Date(v).toLocaleString()} {...tip} /><Area type="stepAfter" dataKey="queue_length" name="People waiting" stroke="var(--s1)" strokeWidth={2} fill="var(--s1)" fillOpacity={0.12} isAnimationActive={false} /></AreaChart></Box>;
}
export function BusyHours({ data }) {
  return <Box><BarChart data={data} margin={{ left: -22, right: 8, top: 8 }}>{grid}<XAxis dataKey="hour" tickFormatter={hourName} {...axis} /><YAxis {...axis} /><Tooltip cursor={{ fill: "var(--floor)", opacity: 0.4 }} labelFormatter={hourName} {...tip} /><Bar dataKey="average" name="Average people waiting" fill="var(--s1)" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} /></BarChart></Box>;
}
export function GuessVsReal({ data }) {
  return <Box h={290}><LineChart data={data.map((o, i) => ({ n: i + 1, said: +(o.predicted_seconds / 60).toFixed(1), real: +(o.actual_seconds / 60).toFixed(1) }))} margin={{ left: -14, right: 8, top: 8 }}>{grid}<XAxis dataKey="n" {...axis} tick={false} /><YAxis unit="m" {...axis} /><Tooltip labelFormatter={(v) => `Customer ${v}`} {...tip} /><Legend formatter={(v) => <span style={{ color: "var(--ink)" }}>{v}</span>} /><Line dataKey="said" name="Predicted wait (min)" stroke="var(--s1)" strokeWidth={2} dot={false} isAnimationActive={false} /><Line dataKey="real" name="Real wait (min)" stroke="var(--s2)" strokeWidth={2} dot={false} isAnimationActive={false} /></LineChart></Box>;
}
