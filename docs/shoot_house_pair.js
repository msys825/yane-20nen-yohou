// 発表スライド用：1軒の家を、アプリの3D地図で「今」と「南に建ちうる建物」の2枚、同じ画角で撮る（ボタンや説明の欄は消す、1920×1080）
// 使い方: playwright を入れたフォルダで `node shoot_house_pair.js <家のJSON> <出力の頭> [向き] [見下ろす角度] [距離m]`（アプリを localhost:3000 で起動しておく）
//   家のJSON は app/public/data/houses/<gmlId>.json。出力は <頭>_now.png と <頭>_future.png
//   向きは、カメラが向く方位（180＝北から南を見る）。画面の中心は、家と南側の建ちうる建物のまん中
const { chromium } = require("playwright");
const fs = require("fs");
const [, , HOUSE, OUT, HEADING = "180", PITCH = "-24", RANGE = "120"] = process.argv;
const h = JSON.parse(fs.readFileSync(HOUSE, "utf8"));

(async () => {
  const browser = await chromium.launch({ headless: false, args: ["--use-angle=metal", "--enable-gpu"] });
  const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.2 });
  await page.goto(`http://localhost:3000/?house=${h.gmlId}&at=${h.lon},${h.lat}`);
  await page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 90000 });
  // 予報の点（ほかの家の目印）を消す
  await page.getByRole("button", { name: /レイヤー/ }).click();
  await page.getByLabel(/将来の影の予報/).uncheck();
  await page.getByRole("button", { name: /レイヤー/ }).click();
  // 地図の上のボタン類と、右の説明の欄を消す（地図が画面いっぱいに広がる）。影は消す
  await page.evaluate(() => {
    const canvas = document.querySelector("canvas");
    const main = document.querySelector("main");
    for (const c of main.children) if (!c.contains(canvas)) c.style.display = "none";
    const mapBox = [...main.children].find((c) => c.contains(canvas));
    for (const c of mapBox.children) if (!c.contains(canvas)) c.style.display = "none";
    const v = window.__viewer, C = window.Cesium;
    v.shadows = false;
    v.clock.currentTime = C.JulianDate.fromIso8601("2026-06-21T03:00:00Z");
    window.dispatchEvent(new Event("resize"));
  });
  const setFuture = (on) => page.evaluate((on) => {
    const box = [...document.querySelectorAll("label")].find((l) => l.textContent.includes("地図に表示"))?.querySelector("input");
    if (box && box.checked !== on) box.click();
  }, on);
  // 画面の中心：家と、建ちうる建物の中心のまん中
  const pts = [[h.lon, h.lat], ...h.volumes.map((v) => [v.footprint.reduce((s, p) => s + p[0], 0) / v.footprint.length, v.footprint.reduce((s, p) => s + p[1], 0) / v.footprint.length])];
  const vc = pts.slice(1);
  const cx = vc.length ? (h.lon + vc.reduce((s, p) => s + p[0], 0) / vc.length) / 2 : h.lon;
  const cy = vc.length ? (h.lat + vc.reduce((s, p) => s + p[1], 0) / vc.length) / 2 : h.lat;
  const look = () => page.evaluate(([cx, cy, z, hd, pt, r]) => {
    const v = window.__viewer, C = window.Cesium;
    v.camera.cancelFlight();
    v.camera.lookAt(C.Cartesian3.fromDegrees(cx, cy, z), new C.HeadingPitchRange(C.Math.toRadians(hd), C.Math.toRadians(pt), r));
    v.camera.lookAtTransform(C.Matrix4.IDENTITY);
    // 光をカメラの向きから当てる（見えている面が暗くならず、建物の形が読みやすい）
    v.scene.light = new C.DirectionalLight({ direction: C.Cartesian3.clone(v.camera.directionWC) });
  }, [cx, cy, h.baseHeight + 4, Number(HEADING), Number(PITCH), Number(RANGE)]);
  const settle = async () => {
    await page.waitForTimeout(1500);
    await page.waitForFunction(() => window.__viewer.scene.globe.tilesLoaded, null, { timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(4000);
  };
  await setFuture(false);
  await page.waitForTimeout(3000);
  await look(); await settle(); await look(); await settle();
  await page.screenshot({ path: `${OUT}_now.png` });
  await setFuture(true);
  await page.waitForTimeout(7000); // 建ちうる建物が伸びきるまで
  // 建ちうる建物を出すと現れる凡例も消す（地図の描画とクレジット表示は残す）
  await page.evaluate(() => {
    const canvas = document.querySelector("canvas");
    const mapBox = [...document.querySelector("main").children].find((c) => c.contains(canvas));
    for (const el of mapBox.querySelectorAll("*")) {
      if (el.closest("[class*=cesium]") || el.querySelector("[class*=cesium]") || el.contains(canvas)) continue;
      if (getComputedStyle(el).position === "absolute") el.style.display = "none";
    }
  });
  await look(); await settle();
  await page.screenshot({ path: `${OUT}_future.png` });
  console.log("center", cx, cy);
  await browser.close();
})();
