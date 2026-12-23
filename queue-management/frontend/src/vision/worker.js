// Finds people in camera pictures. Runs in the background so the page stays smooth.
// Pictures stay on this device: only results leave this file.
import * as ort from "onnxruntime-web/wasm";
import wasmUrl from "../../node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.wasm?url";
import mjsUrl from "../../node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.mjs?url";
import { Liveness } from "./liveness";
ort.env.wasm.numThreads = 1; ort.env.wasm.wasmPaths = { wasm: new URL(wasmUrl, self.location.origin).href, mjs: new URL(mjsUrl, self.location.origin).href };
const N = 320, W = 640; let session, liveness, tracks, next, canvas, small;

async function start() {
  session = await ort.InferenceSession.create("/models/people.onnx", { executionProviders: ["wasm"] });
  liveness = new Liveness(); tracks = []; next = 1;
  canvas = new OffscreenCanvas(N, N); small = new OffscreenCanvas(W, 480); postMessage({ type: "ready" });
}
const iou = (a, b) => { const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), h = Math.min(a[3], b[3]) - Math.max(a[1], b[1]); if (w <= 0 || h <= 0) return 0; const i = w * h; return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i); };

async function detect(bmp, H) {
  const c = canvas.getContext("2d", { willReadFrequently: true }), s = N / Math.max(W, H);
  c.fillStyle = "#727272"; c.fillRect(0, 0, N, N); c.drawImage(bmp, 0, 0, W * s, H * s);
  const px = c.getImageData(0, 0, N, N).data, x = new Float32Array(3 * N * N);
  for (let i = 0; i < N * N; i++) { x[i] = px[i * 4] / 255; x[i + N * N] = px[i * 4 + 1] / 255; x[i + 2 * N * N] = px[i * 4 + 2] / 255; }
  const out = (await session.run({ [session.inputNames[0]]: new ort.Tensor("float32", x, [1, 3, N, N]) }))[session.outputNames[0]], d = out.data, n = out.dims[2];
  const people = [], screens = [];
  for (let i = 0; i < n; i++) {
    const box = () => { const cx = d[i], cy = d[n + i], w = d[2 * n + i], h = d[3 * n + i]; return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2].map((v) => v / s); };
    const p = d[4 * n + i]; if (p > 0.15) people.push({ box: box(), p });
    for (const k of [62, 63, 67, 73]) if (d[(4 + k) * n + i] > 0.3) { screens.push(box()); break; }
  }
  people.sort((a, b) => b.p - a.p); const keep = [];
  for (const q of people) if (!keep.some((k) => iou(k.box, q.box) > 0.5)) keep.push(q);
  return { people: keep, screens };
}
// Keep the same number for the same person. Faint detections only continue a person, never start one.
function track(found, now) {
  for (const t of tracks) { const dt = Math.min(1, now - t.at); t.guess = t.box.map((v, i) => v + (i % 2 ? t.vy : t.vx) * dt); }
  const pairs = []; found.forEach((f, i) => tracks.forEach((t, j) => { const o = iou(f.box, t.guess); if (o > 0.2) pairs.push([o, i, j]); }));
  pairs.sort((a, b) => b[0] - a[0]); const usedF = new Set(), usedT = new Set();
  for (const [, i, j] of pairs) { if (usedF.has(i) || usedT.has(j)) continue; usedF.add(i); usedT.add(j);
    const t = tracks[j], b = found[i].box, dt = Math.max(.05, now - t.at), mx = (b[0] + b[2] - t.box[0] - t.box[2]) / 2 / dt, my = (b[1] + b[3] - t.box[1] - t.box[3]) / 2 / dt;
    t.vx = t.vx * .6 + mx * .4; t.vy = t.vy * .6 + my * .4; t.box = b; t.at = now; t.hits++; }
  found.forEach((f, i) => { if (!usedF.has(i) && f.p > 0.4) tracks.push({ id: next++, box: f.box, vx: 0, vy: 0, at: now, hits: 1 }); });
  tracks = tracks.filter((t) => now - t.at < 2);
  return tracks.filter((t) => t.hits >= 2);
}
async function look({ bmp, now, strict }) {
  const H = Math.round(W * bmp.height / bmp.width); if (small.height !== H) small.height = H;
  const { people, screens } = await detect(bmp, H), list = track(people, now).map((t) => ({ id: t.id, box: t.box, real: true }));
  if (strict) {
    const c = small.getContext("2d", { willReadFrequently: true }); c.drawImage(bmp, 0, 0, W, H);
    const px = c.getImageData(0, 0, W, H).data, d = new Float32Array(W * H); for (let i = 0; i < d.length; i++) d[i] = px[i * 4] * .299 + px[i * 4 + 1] * .587 + px[i * 4 + 2] * .114;
    liveness.check({ d, w: W, h: H }, list, screens, now);
  }
  bmp.close(); postMessage({ type: "people", now, people: list, width: W, height: H });
}
onmessage = async ({ data }) => { try { 
  if (data.type === "start") return await start();
  if (data.type === "look") await look(data);
  // Timers in here keep running when the tab is in the background
  setTimeout(() => postMessage({ type: "next" }), 90);
  } catch (e) { postMessage({ type: "error", message: String(e?.message || e) }); } };
