// Is this a real person, or only a picture of one? Same rules as vision/liveness.py.
// A photo is one flat sheet: everything on it moves together, including the scenery
// printed around the person. Someone real changes shape, or moves while the room
// right behind them stays still.
const LOOK_BACK = [0.35, 1.5], NEEDED = 4, WINDOW = 12;

function crop(g, x0, y0, w, h, z) {
  const W = Math.max(1, Math.round(w * z)), H = Math.max(1, Math.round(h * z)), d = new Float32Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) d[y * W + x] = at(g, x0 + x / z, y0 + y / z);
  return { d, w: W, h: H };
}
function at(g, x, y) {
  x = Math.min(g.w - 1.001, Math.max(0, x)); y = Math.min(g.h - 1.001, Math.max(0, y));
  const i = x | 0, j = y | 0, a = x - i, b = y - j, k = j * g.w + i, d = g.d;
  return (d[k] * (1 - a) + d[k + 1] * a) * (1 - b) + (d[k + g.w] * (1 - a) + d[k + g.w + 1] * a) * b;
}
function half(g) {
  const w = g.w >> 1, h = g.h >> 1, d = new Float32Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const k = y * 2 * g.w + x * 2; d[y * w + x] = (g.d[k] + g.d[k + 1] + g.d[k + g.w] + g.d[k + g.w + 1]) / 4; }
  return { d, w, h };
}
const pyramid = (g) => { const p = [g]; while (p.length < 4 && Math.min(p.at(-1).w, p.at(-1).h) > 40) p.push(half(p.at(-1))); return p; };

// The most trackable spot in each small cell of the area
function corners(g, test, max) {
  let area = 0; for (let y = 4; y < g.h - 4; y += 4) for (let x = 4; x < g.w - 4; x += 4) if (test(x, y)) area += 16;
  const cell = Math.max(6, Math.sqrt(area / max)), found = [];
  for (let cy = 4; cy < g.h - 5; cy += cell) for (let cx = 4; cx < g.w - 5; cx += cell) {
    let best = 0, bx = 0, by = 0;
    for (let y = cy | 0; y < Math.min(cy + cell, g.h - 5); y += 2) for (let x = cx | 0; x < Math.min(cx + cell, g.w - 5); x += 2) {
      if (!test(x, y)) continue;
      let xx = 0, yy = 0, xy = 0;
      for (let j = -2; j <= 2; j++) for (let i = -2; i <= 2; i++) { const k = (y + j) * g.w + x + i, u = g.d[k + 1] - g.d[k - 1], v = g.d[k + g.w] - g.d[k - g.w]; xx += u * u; yy += v * v; xy += u * v; }
      const e = (xx + yy - Math.sqrt((xx - yy) ** 2 + 4 * xy * xy)) / 2;
      if (e > best) { best = e; bx = x; by = y; }
    }
    if (best > 400) found.push([bx, by, best]);
  }
  return found.sort((a, b) => b[2] - a[2]).slice(0, max);
}
// Follow one point from one picture to the next (pyramidal Lucas-Kanade)
function follow(P, Q, x, y) {
  let u = 0, v = 0;
  for (let L = P.length - 1; L >= 0; L--) {
    const p = P[L], q = Q[L], s = 1 / (1 << L), px = x * s, py = y * s, R = 6, I = [], X = [], Y = [];
    let xx = 0, yy = 0, xy = 0;
    for (let j = -R; j <= R; j++) for (let i = -R; i <= R; i++) { const gx = (at(p, px + i + 1, py + j) - at(p, px + i - 1, py + j)) / 2, gy = (at(p, px + i, py + j + 1) - at(p, px + i, py + j - 1)) / 2; I.push(at(p, px + i, py + j)); X.push(gx); Y.push(gy); xx += gx * gx; yy += gy * gy; xy += gx * gy; }
    const det = xx * yy - xy * xy; if (det < 1) return null;
    for (let n = 0; n < 8; n++) {
      let bx = 0, by = 0, k = 0;
      for (let j = -R; j <= R; j++) for (let i = -R; i <= R; i++, k++) { const e = I[k] - at(q, px + u + i, py + v + j); bx += e * X[k]; by += e * Y[k]; }
      const du = (yy * bx - xy * by) / det, dv = (xx * by - xy * bx) / det; u += du; v += dv;
      if (du * du + dv * dv < 1e-3) break;
    }
    if (L) { u *= 2; v *= 2; }
  }
  return [x + u, y + v];
}
function track(P, Q, test, max) {
  const out = [];
  for (const [x, y] of corners(P[0], test, max)) {
    const q = follow(P, Q, x, y); if (!q || q[0] < 0 || q[1] < 0 || q[0] >= P[0].w || q[1] >= P[0].h) continue;
    const r = follow(Q, P, q[0], q[1]); if (r && Math.max(Math.abs(r[0] - x), Math.abs(r[1] - y)) < 0.7) out.push([x, y, q[0], q[1]]);
  }
  return out;
}
function solve(A, b) {
  const n = b.length;
  for (let c = 0; c < n; c++) {
    let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    if (Math.abs(A[p][c]) < 1e-9) return null;
    [A[c], A[p]] = [A[p], A[c]]; [b[c], b[p]] = [b[p], b[c]];
    for (let r = c + 1; r < n; r++) { const f = A[r][c] / A[c][c]; for (let k = c; k < n; k++) A[r][k] -= f * A[c][k]; b[r] -= f * b[c]; }
  }
  for (let r = n - 1; r >= 0; r--) { for (let k = r + 1; k < n; k++) b[r] -= A[r][k] * b[k]; b[r] /= A[r][r]; }
  return b;
}
// Least-squares flat-sheet (homography) fit, with coordinates scaled for accuracy
function fit(m, S) {
  const A = Array.from({ length: 8 }, () => Array(8).fill(0)), b = Array(8).fill(0);
  for (const [x0, y0, u0, v0] of m) { const x = x0 / S, y = y0 / S, u = u0 / S, v = v0 / S;
    for (const [r, t] of [[[x, y, 1, 0, 0, 0, -u * x, -u * y], u], [[0, 0, 0, x, y, 1, -v * x, -v * y], v]]) for (let i = 0; i < 8; i++) { b[i] += r[i] * t; for (let j = 0; j < 8; j++) A[i][j] += r[i] * r[j]; } }
  return solve(A, b);
}
const off = (h, [x0, y0, u, v], S) => { const x = x0 / S, y = y0 / S, w = h[6] * x + h[7] * y + 1; return Math.hypot((h[0] * x + h[1] * y + h[2]) / w * S - u, (h[3] * x + h[4] * y + h[5]) / w * S - v); };
function flatSheet(m, limit, S) {
  let best = null, count = 0;
  for (let n = 0; n < 160; n++) {
    const pick = new Set(); while (pick.size < 4) pick.add((Math.random() * m.length) | 0);
    const h = fit([...pick].map((i) => m[i]), S); if (!h) continue;
    const c = m.filter((p) => off(h, p, S) <= limit).length; if (c > count) { count = c; best = h; }
  }
  for (let n = 0; n < 2 && best; n++) { const inl = m.filter((p) => off(best, p, S) <= limit); if (inl.length >= 5) best = fit(inl, S) || best; }
  return best;
}
const median = (a) => a.slice().sort((x, y) => x - y)[a.length >> 1];

export function movesLikeABody(before, after, [x1, y1, x2, y2]) {
  const w = x2 - x1, h = y2 - y1; if (w < 12 || h < 24) return false;
  const rx = Math.max(0, x1 - w * .45), ry = Math.max(0, y1 - h * .15), rw = Math.min(before.w, x2 + w * .45) - rx, rh = Math.min(before.h, y2 + h * .15) - ry;
  const z = Math.min(3, Math.max(0.5, 200 / h)), P = pyramid(crop(before, rx, ry, rw, rh, z)), Q = pyramid(crop(after, rx, ry, rw, rh, z));
  const a = (x1 - rx) * z, b = (y1 - ry) * z, c = (x2 - rx) * z, d = (y2 - ry) * z, bw = c - a, bh = d - b, S = Math.max(bw, bh);
  const inside = track(P, Q, (x, y) => x > a + bw * .15 && x < c - bw * .15 && y > b + bh * .06 && y < d - bh * .06, 70);
  if (inside.length < 8) return false;
  const limit = 1.5 * Math.min(Math.max(z, 1), 1.5), sheet = flatSheet(inside, limit, S); if (!sheet) return false;
  if (inside.length >= 15 && inside.filter((p) => off(sheet, p, S) > limit).length / inside.length > 0.12) return true;
  if (median(inside.map((p) => Math.hypot(p[2] - p[0], p[3] - p[1]))) < 2 * z) return false;
  const around = track(P, Q, (x, y) => x < a - 4 || x > c + 4 || y < b - 4 || y > d + 4, 50);
  if (around.length < 8) return false;
  return around.filter((p) => Math.hypot(p[2] - p[0], p[3] - p[1]) < .8 * z && off(sheet, p, S) > limit).length / around.length > 0.6;
}

const covered = ([x1, y1, x2, y2], s) => { const w = Math.min(x2, s[2]) - Math.max(x1, s[0]), h = Math.min(y2, s[3]) - Math.max(y1, s[1]); return w > 0 && h > 0 && w * h / Math.max(1, (x2 - x1) * (y2 - y1)) >= 0.6; };

export class Liveness {
  constructor() { this.seen = new Map(); this.real = new Set(); this.past = []; }
  check(gray, people, screens, now) {
    const ids = new Set(people.map((p) => p.id));
    for (const k of this.seen.keys()) if (!ids.has(k)) this.seen.delete(k);
    for (const k of this.real) if (!ids.has(k)) this.real.delete(k);
    if (!this.past.length || now - this.past.at(-1).t >= 0.33) {
      for (const ago of LOOK_BACK) {
        const old = this.past.findLast((p) => now - p.t >= ago * .95); if (!old || now - old.t > ago + 1.5) continue;
        for (const p of people) { const box = old.boxes.get(p.id); if (!box || this.real.has(p.id)) continue;
          const s = this.seen.get(p.id) || []; s.push(movesLikeABody(old.gray, gray, box)); if (s.length > WINDOW) s.shift(); this.seen.set(p.id, s);
          if (s.filter(Boolean).length >= NEEDED) this.real.add(p.id); }
      }
      this.past.push({ t: now, gray, boxes: new Map(people.map((p) => [p.id, p.box])) });
      while (now - this.past[0].t > 3) this.past.shift();
    }
    for (const p of people) { const onScreen = screens.some((s) => covered(p.box, s)); if (onScreen) { this.real.delete(p.id); this.seen.delete(p.id); } p.real = this.real.has(p.id) && !onScreen; }
  }
}
