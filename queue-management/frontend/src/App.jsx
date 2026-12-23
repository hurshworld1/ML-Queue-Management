import { lazy, Suspense } from "react";
import { Link, Navigate, NavLink, Outlet, Route, Routes } from "react-router-dom";
import { ThemeButton } from "./components/ui";
import { useAuth, useLive } from "./live";
import Home from "./pages/Home";
import CustomerDashboard from "./pages/CustomerDashboard";
const QueuePage = lazy(() => import("./pages/QueuePage"));
const WallDisplay = lazy(() => import("./pages/WallDisplay"));
const AdminLogin = lazy(() => import("./pages/AdminLogin"));
const AdminDashboard = lazy(() => import("./pages/AdminDashboard"));
const Analytics = lazy(() => import("./pages/Analytics"));
const CameraPage = lazy(() => import("./pages/CameraPage"));
const ModelPage = lazy(() => import("./pages/ModelPage"));
const ManagePage = lazy(() => import("./pages/ManagePage"));

function Shell() {
  const { simulation, connected, loaded } = useLive();
  return (<>
    <header className="top"><div className="wrap">
      <Link to="/" className="logo"><img src="/favicon.svg" alt="" /><span>QueueVision</span></Link>
      <NavLink className="nav" to="/queues">Queues</NavLink><NavLink className="nav" to="/admin">Admin</NavLink><ThemeButton />
    </div></header>
    {simulation.running && <div className="simbar">Simulation running. These customers are not real.</div>}
    {loaded && !connected && <div className="note bad" style={{ borderRadius: 0, textAlign: "center" }}>Connection lost. Trying to reconnect. The numbers below may be old.</div>}
    <main><Suspense fallback={<div className="empty">Loading</div>}><Outlet /></Suspense></main>
  </>);
}
const TABS = [["/admin", "Overview"], ["/admin/analytics", "Analytics"], ["/admin/camera", "Camera"], ["/admin/model", "Predictions"], ["/admin/manage", "Manage queues"]];
function AdminShell() {
  if (!useAuth()) return <Navigate to="/admin/login" replace />;
  return <div className="wrap" style={{ paddingBottom: 60 }}><nav className="tabs" aria-label="Admin">{TABS.map(([to, t]) => <NavLink key={to} to={to} end>{t}</NavLink>)}</nav><Outlet /></div>;
}
export default function App() {
  return (<Suspense fallback={null}><Routes>
    <Route path="/display/:id" element={<WallDisplay />} />
    <Route element={<Shell />}>
      <Route path="/" element={<Home />} /><Route path="/queues" element={<CustomerDashboard />} /><Route path="/queues/:id" element={<QueuePage />} />
      <Route path="/admin/login" element={<AdminLogin />} />
      <Route path="/admin" element={<AdminShell />}><Route index element={<AdminDashboard />} /><Route path="analytics" element={<Analytics />} /><Route path="camera" element={<CameraPage />} /><Route path="model" element={<ModelPage />} /><Route path="manage" element={<ManagePage />} /></Route>
      <Route path="/customer" element={<Navigate to="/queues" replace />} /><Route path="/camera" element={<Navigate to="/admin/camera" replace />} /><Route path="*" element={<Navigate to="/" replace />} />
    </Route>
  </Routes></Suspense>);
}
