// 発表用のアプリの動画を、1コマずつ撮る（1920×1080）
// 3Dの動き（カメラの移動・建物が伸びる・街が伸びる）は、アプリの時計（performance.now）を1コマずつ進めて撮る。
// 画面の操作は、見せるためのマウスの矢印を画面に重ねて動かし、押した瞬間を撮る。
// 使い方: playwright を入れたフォルダで `node record_demo.js <出力フォルダ> [場面,…]`（アプリを localhost:3000 で起動しておく）
//   出力：<出力フォルダ>/<場面>/0000.png … と <場面>/list.json（[ファイル名, 秒数] の並び、印 marks つき）
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { addRing } = require(path.join(__dirname, "ring.js")); // 枠の置き方（まわりの文字にかからない余白を自動で決める）
const OUT = process.argv[2];
const ONLY = process.argv[3] ? process.argv[3].split(",") : ["d0", "d1", "d2a", "d2b", "d3", "d4", "d5", "d6", "d6b", "d7", "d8", "d9"];
const BASE = "http://localhost:3000";
const HOUSE = { gml: "bldg_f578ba7a-1a94-46c8-b057-954211880fad", lon: 139.65376380686, lat: 35.76560945519567, top: 72.7 }; // 北町五丁目（簡易診断）
const ADDRESS = "北町5-16";
const SAFE = { gml: "bldg_5a7ad8db-bbde-4234-9554-b526d9e37fce", lon: 139.59513033109616, lat: 35.72327273556288 };
const FPS = 30;

(async () => {
  const browser = await chromium.launch({ headless: false, args: ["--use-angle=metal", "--enable-gpu"] });

  async function scene(name, url) {
    const dir = `${OUT}/${name}`;
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    const context = await browser.newContext({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.2 });
    await context.addInitScript(() => {
      const real = performance.now.bind(performance);
      let frozen = null;
      performance.now = () => (frozen === null ? real() : frozen);
      window.__freeze = (t) => { frozen = t; };
      window.__realNow = real;
    });
    await context.addInitScript(`window.__addRing = ${addRing.toString()};`);
    const page = await context.newPage();
    await page.goto(BASE + url);
    await page.waitForFunction(() => window.__viewer && window.__viewer.scene.globe.tilesLoaded, null, { timeout: 90000 });
    await page.waitForTimeout(4000);
    // 見せるためのマウスの矢印
    await page.addStyleTag({ content: "#fakecur{position:fixed;left:0;top:0;width:28px;height:28px;z-index:2147483647;pointer-events:none;transform:translate(-3px,-2px)}" });
    await page.evaluate(() => {
      const d = document.createElement("div");
      d.id = "fakecur";
      d.innerHTML = '<svg viewBox="0 0 24 24" width="28" height="28"><path d="M3 2 L3 20 L8 15 L11.5 22 L14.5 20.6 L11 14 L18 14 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
      d.style.left = "800px"; d.style.top = "520px";
      document.body.appendChild(d);
    });
    const list = [];
    const marks = {};
    let n = 0;
    let cur = { x: 800, y: 520 };
    const drawn = () => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    const loaded = (timeout) => page.waitForFunction(() => {
      const v = window.__viewer, ps = v.scene.primitives;
      for (let i = 0; i < ps.length; i++) { const p = ps.get(i); if (p.tilesLoaded === false) return false; }
      return v.scene.globe.tilesLoaded;
    }, null, { timeout }).catch(() => {});
    const shot = async (sec) => {
      const f = `${String(n++).padStart(4, "0")}.png`;
      await page.screenshot({ path: `${dir}/${f}` });
      list.push([f, sec]);
    };
    const mark = (label) => { marks[label] = list.reduce((s, x) => s + x[1], 0); };
    const setCur = (x, y) => page.evaluate(([x, y]) => { const d = document.getElementById("fakecur"); d.style.left = x + "px"; d.style.top = y + "px"; }, [x, y]);
    // 矢印をなめらかに動かす（0.5秒）
    const moveTo = async (x, y, sec = 0.5) => {
      const k = Math.round(sec * 15);
      for (let i = 1; i <= k; i++) {
        const t = i / k, e = t * t * (3 - 2 * t);
        await setCur(cur.x + (x - cur.x) * e, cur.y + (y - cur.y) * e);
        await shot(1 / 15);
      }
      cur = { x, y };
    };
    const center = async (loc) => {
      const b = await loc.boundingBox();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    };
    const clickEl = async (loc) => {
      await loc.scrollIntoViewIfNeeded();
      const p = await center(loc);
      await moveTo(p.x, p.y);
      await loc.click();
    };
    // アプリの時計を止めて、1コマずつ進めながら撮る（カメラの移動や建物が伸びる動き）
    let t0 = null;
    const freeze = async () => { t0 = await page.evaluate(() => { const t = window.__realNow(); window.__freeze(t); return t; }); };
    const unfreeze = () => page.evaluate(() => window.__freeze(null));
    const animate = async (sec, waitTiles = 2500) => {
      const k = Math.round(sec * FPS);
      for (let i = 1; i <= k; i++) {
        t0 += 1000 / FPS;
        await page.evaluate((t) => window.__freeze(t), t0);
        await loaded(waitTiles); await drawn();
        await shot(1 / FPS);
      }
    };
    // 家を北側から見る画角（南の建ちうる建物が家の向こうに立つ）。sec を渡すと、その秒数で回り込む（時計を止めて1コマずつ）
    const northView = async (sec = 0) => {
      await page.evaluate(([lon, lat, top, sec]) => {
        const v = window.__viewer, C = window.Cesium;
        v.camera.cancelFlight();
        const sphere = new C.BoundingSphere(C.Cartesian3.fromDegrees(lon, lat - 0.00005, top - 3), 1);
        const off = new C.HeadingPitchRange(Math.PI, C.Math.toRadians(-48), 85);
        if (sec > 0) v.camera.flyToBoundingSphere(sphere, { offset: off, duration: sec });
        else { v.camera.viewBoundingSphere(sphere, off); v.camera.lookAtTransform(C.Matrix4.IDENTITY); }
      }, [HOUSE.lon, HOUSE.lat, HOUSE.top, sec]);
    };
    // 大事な数字やボタンを、オレンジの枠で囲んで知らせる（0.3秒で現れる）。locs は1つでも配列でもよく、全部を1つの枠で囲む
    const ring = async (locs) => {
      locs = Array.isArray(locs) ? locs : [locs];
      await locs[0].first().scrollIntoViewIfNeeded();
      const handles = [];
      for (const l of locs) handles.push(...(await l.elementHandles()));
      await page.evaluate((els) => window.__addRing(els), handles);
      for (let i = 1; i <= 9; i++) {
        await page.evaluate((t) => { const r = [...document.querySelectorAll(".fakering")].pop(); r.style.opacity = String(t); }, i / 9);
        await shot(1 / 30);
      }
    };
    const unring = () => page.evaluate(() => document.querySelectorAll(".fakering").forEach((r) => r.remove()));
    const done = async () => {
      fs.writeFileSync(`${dir}/list.json`, JSON.stringify({ frames: list, marks }, null, 0));
      await context.close();
      console.log(name, list.length, "frames", list.reduce((s, x) => s + x[1], 0).toFixed(1), "s", JSON.stringify(marks));
    };
    return { page, shot, mark, moveTo, clickEl, freeze, unfreeze, animate, loaded, drawn, done, setCur, ring, unring, northView, get cur() { return cur; } };
  }

  // 0 最初の画面のまま、画面の見方を伝える（矢印は出さない）：地図の凡例 → 右の住所の欄
  if (ONLY.includes("d0")) {
    const s = await scene("d0", "/");
    await s.page.waitForTimeout(3000); await s.loaded(30000);
    await s.setCur(1800, 1100);
    await s.shot(0.6);
    s.mark("legend");
    await s.ring(s.page.locator("p", { hasText: "気をつけたい家" }).first().locator(".."));
    await s.shot(0.8);
    s.mark("panel");
    await s.ring(s.page.getByPlaceholder(/練馬区の住所/).locator("..")); // 住所の欄と「探す」を囲む外枠
    await s.shot(1.0);
    await s.done();
  }

  // 1 住所を入れて、家を選ぶ → 2 予報（カメラが寄り、南の建物が伸びる）
  if (ONLY.includes("d1")) {
    const s = await scene("d1", "/");
    const box = s.page.getByPlaceholder(/練馬区の住所/);
    await s.shot(0.6);
    await s.clickEl(box);
    for (const ch of ADDRESS) { await box.type(ch); await s.shot(0.11); }
    await s.shot(0.3);
    await s.freeze();
    await s.clickEl(s.page.getByRole("button", { name: "探す" }));
    await s.animate(3.0, 4000); // 目印へ寄る
    await s.loaded(20000); await s.drawn(); await s.shot(0.4);
    // 家の屋根の位置へ矢印を動かして押す
    const p = await s.page.evaluate(([lon, lat, top]) => {
      const v = window.__viewer, C = window.Cesium;
      const w = C.SceneTransforms.worldToWindowCoordinates(v.scene, C.Cartesian3.fromDegrees(lon, lat, top));
      const r = v.canvas.getBoundingClientRect();
      return { x: w.x + r.left, y: w.y + r.top };
    }, [HOUSE.lon, HOUSE.lat, HOUSE.top]);
    await s.moveTo(p.x, p.y, 0.7);
    await s.page.mouse.click(p.x, p.y);
    s.mark("d2");
    await s.animate(5.5, 3000); // 家へ寄り、南の建物が伸びる
    await s.setCur(1800, 1100);
    await s.northView(1.8);
    await s.animate(2.0, 3000); // 北側へ回り込む
    const ok = await s.page.evaluate(() => document.body.innerText.includes("北町五丁目") && document.body.innerText.includes("-27%"));
    console.log("house selected:", ok);
    await s.loaded(20000); await s.drawn(); await s.shot(0.6);
    // 「20年後の発電（最悪）」の数字を囲む
    const drop = s.page.getByText(/^-27%$/).first().locator("..");
    const db = await drop.boundingBox();
    s.mark("ring");
    await s.moveTo(db.x + db.width + 30, db.y + db.height + 18, 0.5);
    await s.ring(drop);
    await s.shot(1.5);
    await s.done();
  }

  // 2a 今と20年後を見比べる（「地図に表示」を外す → 入れる）
  if (ONLY.includes("d2a")) {
    const s = await scene("d2a", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(8000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    const box = s.page.getByLabel("地図に表示");
    await s.shot(0.4);
    await s.clickEl(box);
    await s.page.waitForTimeout(300); await s.drawn();
    s.mark("off");
    await s.shot(1.6);
    await s.freeze();
    await s.clickEl(box);
    s.mark("on");
    await s.animate(3.0, 2500);
    await s.shot(0.6);
    await s.done();
  }

  // 2b 南の5棟の一覧（今の高さ → 建ちうる高さ）を指す
  if (ONLY.includes("d2b")) {
    const s = await scene("d2b", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(8000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    await s.shot(0.4);
    const rows = s.page.locator("tr", { hasText: "→" });
    const n = await rows.count();
    const first = await rows.first().boundingBox();
    const last = await rows.nth(n - 1).boundingBox();
    await s.moveTo(first.x + first.width - 30, first.y + first.height / 2, 0.6);
    await s.moveTo(last.x + last.width - 30, last.y + last.height / 2, 1.2);
    // 南西の行（8.2m → 15m）を指す
    const south = await s.page.locator("tr", { hasText: /南西/ }).first().boundingBox();
    await s.moveTo(south.x + south.width - 30, south.y + south.height / 2, 0.6);
    s.mark("south");
    await s.shot(1.0);
    await s.done();
  }

  // 3 冬至の影（家の画面で、つまみを朝から夕方へ）
  if (ONLY.includes("d3")) {
    const s = await scene("d3", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(8000); await s.loaded(30000);
    // 影が落ちる北側から、家と南の建ちうる建物を見る（影の描き方はアプリのまま）
    await s.page.evaluate(([lon, lat, top, pitch, range]) => {
      const v = window.__viewer, C = window.Cesium;
      v.camera.cancelFlight();
      v.camera.lookAt(C.Cartesian3.fromDegrees(lon, lat - 0.00006, top - 4), new C.HeadingPitchRange(C.Math.toRadians(180), C.Math.toRadians(pitch), range));
      v.camera.lookAtTransform(C.Matrix4.IDENTITY);
    }, [HOUSE.lon, HOUSE.lat, HOUSE.top, Number(process.env.D3_PITCH || -60), Number(process.env.D3_RANGE || 90)]);
    await s.page.waitForTimeout(3000); await s.loaded(30000);
    const range = s.page.locator('input[type="range"][min="8"]');
    await range.scrollIntoViewIfNeeded();
    const b = await range.boundingBox();
    await s.shot(0.4);
    // つまみは、建ちうる建物の影が屋根にかかる時間帯（H0 → H1）だけ動かす
    const H0 = 9, H1 = 15;
    const xOf = (h) => b.x + 6 + ((h - 8) / 8) * (b.width - 12);
    await s.page.evaluate((h) => {
      const el = document.querySelector('input[type="range"][min="8"]');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, String(h));
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }, H0);
    await s.drawn(); await s.drawn();
    await s.moveTo(xOf(H0), b.y + b.height / 2);
    await s.shot(0.4);
    for (let h = H0; h <= H1 + 0.001; h += 0.25) {
      await s.page.evaluate((h) => {
        const el = document.querySelector('input[type="range"][min="8"]');
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, String(h));
        el.dispatchEvent(new Event("input", { bubbles: true }));
      }, h);
      await s.setCur(xOf(h), b.y + b.height / 2);
      await s.drawn(); await s.drawn();
      await s.shot(0.3);
    }
    await s.shot(0.6);
    await s.done();
  }

  // 4 お金（時々いる → ほとんどいる）
  if (ONLY.includes("d4")) {
    const s = await scene("d4", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(6000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    await s.shot(0.3);
    await s.clickEl(s.page.getByRole("button", { name: "お金", exact: true }));
    await s.page.waitForTimeout(1500);
    await s.shot(0.5);
    s.mark("money");
    // 損得の2行（南が今のまま・南に建ったら）
    const vals = () => [s.page.locator("tr", { hasText: "南が今のまま" }).first(), s.page.locator("tr", { hasText: "南に建ったら" }).first()];
    // 枠は画面に固定して描くので、先に損得の行まで送っておく（枠を描いたあとに欄が動くと、ボタンの枠がずれる）
    await vals()[1].scrollIntoViewIfNeeded();
    await s.page.waitForTimeout(400);
    await s.shot(0.2);
    await s.ring(s.page.getByRole("button", { name: "時々いる" }));
    await s.ring(vals());
    await s.shot(1.0);
    await s.clickEl(s.page.getByRole("button", { name: "ほとんどいる" }));
    s.mark("mostly");
    await s.page.waitForTimeout(400);
    await s.unring();
    await s.ring(s.page.getByRole("button", { name: "ほとんどいる" }));
    await s.ring(vals());
    await s.shot(1.0);
    await s.done();
  }

  // 5 AIの説明
  if (ONLY.includes("d5")) {
    const s = await scene("d5", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(6000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    const btn = s.page.getByRole("button", { name: "AIに説明してもらう" });
    await btn.scrollIntoViewIfNeeded();
    await s.page.evaluate(() => { const b = [...document.querySelectorAll("button")].find((x) => x.textContent.includes("AIに説明してもらう")); b.scrollIntoView({ block: "start" }); });
    await s.page.waitForTimeout(800);
    await s.shot(0.4);
    await s.clickEl(btn);
    s.mark("asked");
    // 返事が流れてくる様子を、実時間で撮る（あとで早回し）
    // 返事が出始めて（文字数が増えて）から、4秒ほど増えなくなるまで撮る
    const base5 = await s.page.evaluate(() => document.body.innerText.length);
    const start = Date.now();
    let last = base5, still = 0;
    while (Date.now() - start < 120000) {
      await s.shot(0.25);
      const txt = await s.page.evaluate(() => document.body.innerText.length);
      if (txt !== last) { still = 0; last = txt; } else if (last > base5 + 80) { still++; if (still >= 16) break; }
      await s.page.waitForTimeout(250);
    }
    s.mark("answered");
    // 返事の文を囲む
    await s.ring(s.page.locator("div.mr-2.rounded-lg").last());
    await s.shot(1.0);
    await s.done();
  }

  // 6 見積書：「見積書を選ぶ」のボタンを囲む（押さない。働きはナレーションで伝える）
  if (ONLY.includes("d6")) {
    const s = await scene("d6", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(6000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    const btn = s.page.locator("label", { hasText: "見積書を選ぶ" });
    await s.page.evaluate(() => { const b = [...document.querySelectorAll("label")].find((x) => x.textContent.includes("見積書を選ぶ")); b.scrollIntoView({ block: "center" }); });
    await s.page.waitForTimeout(800);
    await s.shot(0.4);
    const bb = await btn.boundingBox();
    await s.moveTo(bb.x + bb.width + 40, bb.y + bb.height + 24, 0.6);
    s.mark("ring");
    await s.ring(btn);
    await s.shot(1.0);
    await s.done();
  }

  // 6b 家ごとのリンクをコピー（家族に送る）
  if (ONLY.includes("d6b")) {
    const s = await scene("d6b", `/?house=${HOUSE.gml}&at=${HOUSE.lon},${HOUSE.lat}`);
    await s.page.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin: BASE });
    await s.page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 60000 });
    await s.page.waitForTimeout(8000); await s.loaded(30000);
    await s.northView(); await s.page.waitForTimeout(2500); await s.loaded(30000);
    await s.shot(0.4);
    await s.clickEl(s.page.getByRole("button", { name: "リンクをコピー" }));
    await s.page.waitForTimeout(300);
    s.mark("copied");
    await s.shot(1.2);
    await s.done();
  }

  // 7 区全体（612軒）→ 20年後に建ちうる街
  if (ONLY.includes("d7")) {
    const s = await scene("d7", "/?view=ward");
    await s.page.waitForFunction(() => document.body.innerText.includes("気をつけたい家"), null, { timeout: 60000 });
    // 下準備：一度伸ばして読み込み、元に戻す
    // 街が伸びる様子は、区の中央部を真南から見下ろす近めの画角で見せる（アプリの既定の画角は高すぎて、建物が見えない）
    const cityView = () => s.page.evaluate(() => {
      const v = window.__viewer, C = window.Cesium;
      v.camera.cancelFlight();
      v.camera.lookAt(C.Cartesian3.fromDegrees(139.630, 35.7465, 40), new C.HeadingPitchRange(0, C.Math.toRadians(-40), 2600));
      v.camera.lookAtTransform(C.Matrix4.IDENTITY);
    });
    s.cityView = cityView;
    await s.page.getByRole("button", { name: "20年後に建ちうる街を見る" }).click();
    await s.page.waitForTimeout(500); await cityView();
    await s.page.waitForTimeout(12000); await s.loaded(90000); await s.page.waitForTimeout(5000);
    await s.page.getByRole("button", { name: "家の予報に戻す" }).click({ timeout: 120000 });
    await s.page.waitForTimeout(6000); await s.loaded(60000); await s.page.waitForTimeout(3000);
    await s.shot(0.5);
    s.mark("ward");
    await s.shot(0.5);
    s.mark("r612");
    await s.ring(s.page.getByText(/^612軒$/).first().locator("../.."));
    await s.shot(1.0);
    await s.freeze();
    await s.clickEl(s.page.getByRole("button", { name: "20年後に建ちうる街を見る" }));
    await s.unring();
    s.mark("grow");
    await s.page.waitForTimeout(200); await s.cityView(); await s.page.waitForTimeout(150); await s.cityView();
    // 押した直後に「今より高くなりうる建物」の数字を囲み、そのあと街が伸びる
    await s.ring(s.page.getByText(/^20,905棟$/).first().locator("../.."));
    await s.animate(6.0, 4000);
    await s.loaded(30000); await s.drawn(); await s.shot(1.0);
    await s.done();
  }

  // 8 安心な家（上石神井南町）
  if (ONLY.includes("d8")) {
    const s = await scene("d8", "/?view=ward");
    await s.page.waitForTimeout(2000);
    await s.freeze();
    await s.page.evaluate(([g, lon, lat]) => { window.history.pushState(null, "", `/?house=${g}&at=${lon},${lat}`); window.dispatchEvent(new PopStateEvent("popstate")); }, [SAFE.gml, SAFE.lon, SAFE.lat]);
    await s.animate(4.0, 3000);
    await s.loaded(20000); await s.drawn(); await s.shot(0.6);
    s.mark("ring");
    await s.ring(s.page.getByText(/^20年の損得$/).first().locator(".."));
    await s.shot(1.0);
    await s.done();
  }
  // 9 結び：アプリの最初の画面（作品名）
  if (ONLY.includes("d9")) {
    const s = await scene("d9", "/");
    await s.page.waitForTimeout(3000); await s.loaded(30000);
    await s.setCur(1800, 1100);
    await s.shot(1.0);
    await s.done();
  }
  await browser.close();
})();
