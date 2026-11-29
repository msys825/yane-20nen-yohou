// 動画で数字やボタンを囲む枠（record_demo.js と ring_preview.js で使う）
// 見せたい中身（文字そのもの、またはボタン・カードの外形）の周りに、上下左右それぞれ入るだけ余白をとって枠の線を引く。
//   ・隣の文字とのすき間のまん中に線を置く（両方から同じだけ離れる）。隣のカードとのすき間が広ければ、そのまん中に置く（狭いボタンの並びでは縁をまたいでよい）
//   ・中身を含む箱（カードや色の付いた欄）の縁は越えない
//   ・余白は最大 MAX px。いちばん狭い辺との差は SPREAD px まで（片寄って見えないように）
// page.evaluate に渡して使う：addRing(要素の配列)
function addRing(els) {
  const B = 3, MAX = 12, MIN = 2, SPREAD = 5, WALL_GAP = 3, FRAME_GAP = 12;
  // 画面に本当に見えている文字か（閉じた「くわしく」の中や、はみ出して隠れた文字は除く）
  const seen = (host, r) => {
    const x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
    const at = document.elementFromPoint(x, y);
    return !!at && (at === host || host.contains(at));
  };
  const textRects = (root) => {
    const out = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const t = walker.currentNode;
      if (!t.textContent.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(t);
      const host = t.parentElement;
      for (const r of range.getClientRects()) if (r.width > 0 && r.height > 0 && seen(host, r)) out.push({ left: r.left, right: r.right, top: r.top, bottom: r.bottom, text: t.textContent.trim().slice(0, 12) });
    }
    return out;
  };
  const hasFrame = (n) => {
    const cs = getComputedStyle(n);
    const bg = cs.backgroundColor !== "rgba(0, 0, 0, 0)" && cs.backgroundColor !== "transparent";
    return n.tagName === "BUTTON" || n.tagName === "INPUT" && n.type !== "hidden" && n.type !== "file" || n.tagName === "LABEL" && bg || parseFloat(cs.borderTopWidth) > 0 && parseFloat(cs.borderTopLeftRadius) > 0 || bg && parseFloat(cs.borderTopLeftRadius) > 0;
  };
  // 中身の外形：外形のある要素（ボタン・カード）はその形、ほかは文字の範囲
  const parts = [];
  for (const e of els) {
    if (hasFrame(e)) parts.push(e.getBoundingClientRect());
    else parts.push(...textRects(e));
  }
  const box = { l: Math.min(...parts.map((q) => q.left)), t: Math.min(...parts.map((q) => q.top)), r: Math.max(...parts.map((q) => q.right)), b: Math.max(...parts.map((q) => q.bottom)) };
  // じゃまになるもの：外の文字、外のボタン・カード、中身を含む箱の縁（壁）
  const obst = [];
  for (const r of textRects(document.body)) {
    if (parts.some((p) => Math.abs(p.left - r.left) < 0.5 && Math.abs(p.top - r.top) < 0.5)) continue;
    const cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2;
    if (els.some((e) => { const q = e.getBoundingClientRect(); return cx >= q.left && cx <= q.right && cy >= q.top && cy <= q.bottom && e.contains(document.elementFromPoint(cx, cy) || e); })) continue;
    obst.push({ q: r, wall: false });
  }
  const walls = [];
  for (const n of document.querySelectorAll("body *")) {
    if (n.closest(".fakering, #fakecur")) continue;
    if (els.some((e) => e === n || e.contains(n))) continue;
    if (!hasFrame(n)) continue;
    const q = n.getBoundingClientRect();
    if (!(q.width > 0 && q.height > 0)) continue;
    if (els.every((e) => n.contains(e))) { walls.push(q); continue; }
    // となりのボタンやカード：すき間が FRAME_GAP px 以上あれば、線をすき間のまん中に置く。
    // それより狭いとき（並んだボタンなど）は、線が縁をまたいでもよい（中の文字は上で避けている）
    const gx = q.right <= box.l ? box.l - q.right : q.left >= box.r ? q.left - box.r : -1;
    const gy = q.bottom <= box.t ? box.t - q.bottom : q.top >= box.b ? q.top - box.b : -1;
    if (Math.max(gx, gy) >= FRAME_GAP) obst.push({ q: { left: q.left, right: q.right, top: q.top, bottom: q.bottom, text: "frame" }, wall: false });
  }
  const pill = els.length === 1 && els[0].tagName !== "TR" && parseFloat(getComputedStyle(els[0]).borderTopLeftRadius) >= (box.b - box.t) / 2 - 1;
  walls.push({ left: 0, top: 0, right: innerWidth, bottom: innerHeight }); // 画面の端も越えない
  const pad = { l: MAX, t: MAX, r: MAX, b: MAX };
  const why = {};
  const diag = [];
  const R = MAX + B;
  for (const { q } of obst) {
    const vIn = q.bottom > box.t && q.top < box.b; // 横どなり
    const hIn = q.right > box.l && q.left < box.r; // 上下どなり
    const gx = q.right <= box.l ? box.l - q.right : q.left >= box.r ? q.left - box.r : -1;
    const gy = q.bottom <= box.t ? box.t - q.bottom : q.top >= box.b ? q.top - box.b : -1;
    if (gx > 2 * R || gy > 2 * R) continue;
    let side;
    if (vIn && gx >= 0) side = "x";
    else if (hIn && gy >= 0) side = "y";
    else if (gx >= 0 && gy >= 0) { diag.push(q); continue; } // ななめ：あとで枠の角の丸みと比べる
    else continue;
    const k = side === "x" ? (q.right <= box.l ? "l" : "r") : (q.bottom <= box.t ? "t" : "b");
    const v = ((side === "x" ? gx : gy) - B) / 2;
    if (v < pad[k]) { pad[k] = v; why[k] = q.text || "frame"; }
  }
  for (const q of walls) {
    const lim = { l: box.l - q.left, r: q.right - box.r, t: box.t - q.top, b: q.bottom - box.b };
    for (const k in lim) { const v = lim[k] - B - WALL_GAP; if (v < pad[k]) { pad[k] = v; why[k] = "wall"; } }
  }
  // ななめの文字：枠の丸い角から CLEAR px 以上離れるまで、その角の2辺を少しずつ詰める
  const CLEAR = 4;
  const dist = (q) => {
    const L = box.l - pad.l - B, T = box.t - pad.t - B, Rr = box.r + pad.r + B, Bb = box.b + pad.b + B;
    const px = q.right <= box.l ? q.right : q.left, py = q.bottom <= box.t ? q.bottom : q.top;
    const RAD = pill ? Math.min(Rr - L, Bb - T) / 2 : 12;
    const cx = (L + Rr) / 2, cy = (T + Bb) / 2, hx = (Rr - L) / 2 - RAD, hy = (Bb - T) / 2 - RAD;
    const dx = Math.max(Math.abs(px - cx) - hx, 0), dy = Math.max(Math.abs(py - cy) - hy, 0);
    return Math.hypot(dx, dy) - RAD;
  };
  for (const q of diag) {
    const kx = q.right <= box.l ? "l" : "r", ky = q.bottom <= box.t ? "t" : "b";
    for (let i = 0; i < 40 && dist(q) < CLEAR && (pad[kx] > MIN || pad[ky] > MIN); i++) {
      if (pad[kx] > MIN) pad[kx] -= 0.5;
      if (pad[ky] > MIN) pad[ky] -= 0.5;
      why[kx] = why[ky] = "diag:" + q.text;
    }
  }
  for (const k in pad) pad[k] = Math.max(MIN, pad[k]);
  const lo = Math.min(...Object.values(pad));
  for (const k in pad) pad[k] = Math.min(pad[k], lo + SPREAD);
  const d = document.createElement("div");
  d.className = "fakering";
  Object.assign(d.style, {
    position: "fixed", left: box.l - pad.l - B + "px", top: box.t - pad.t - B + "px",
    width: box.r - box.l + pad.l + pad.r + 2 * B + "px", height: box.b - box.t + pad.t + pad.b + 2 * B + "px",
    border: B + "px solid #E8590C", borderRadius: pill ? "999px" : "12px", boxSizing: "border-box",
    zIndex: 2147483646, pointerEvents: "none", opacity: "0",
  });
  document.body.appendChild(d);
  const r1 = (v) => Math.round(v * 10) / 10;
  return { l: r1(pad.l), t: r1(pad.t), r: r1(pad.r), b: r1(pad.b), why };
}
module.exports = { addRing };
