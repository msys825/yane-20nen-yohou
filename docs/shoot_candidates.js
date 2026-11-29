// デモの家の候補を、アプリの3D地図で「今」と「南に建ちうる建物」の2枚ずつ、同じ画角で撮って見比べる
// 使い方: playwright を入れたフォルダで `node shoot_candidates.js <候補JSON> <出力フォルダ>`（アプリを localhost:3000 で起動しておく）
//   候補JSON：[{gml, lon, lat, base（建物の底の高さ）}, …]。出力は <番号>_now.png と <番号>_future.png
const { chromium } = require("playwright");
const fs = require("fs");
const [, , IN, OUT] = process.argv;
fs.mkdirSync(OUT, { recursive: true });
const cands = JSON.parse(fs.readFileSync(IN, "utf8"));

(async () => {
  const browser = await chromium.launch({ headless: false, args: ["--use-angle=metal", "--enable-gpu"] });
  for (const [i, c] of cands.entries()) {
    const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.2 });
    await page.goto(`http://localhost:3000/?house=${c.gml}&at=${c.lon},${c.lat}`);
    await page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 90000 });
    await page.getByRole("button", { name: /レイヤー/ }).click();
    await page.getByLabel(/将来の影の予報/).uncheck();
    await page.getByRole("button", { name: /レイヤー/ }).click();
    const panel = await page.evaluate(() => document.querySelector("main").innerText.match(/20年後の発電（最悪）\s*([-−0-9%]+)[\s\S]*?20年の損得\s*([^\n]+)/)?.slice(1).join(" / "));
    await page.evaluate(() => {
      const canvas = document.querySelector("canvas");
      const main = document.querySelector("main");
      for (const ch of main.children) if (!ch.contains(canvas)) ch.style.display = "none";
      const box = [...main.children].find((ch) => ch.contains(canvas));
      for (const ch of box.children) if (!ch.contains(canvas)) ch.style.display = "none";
      window.__viewer.shadows = false;
      window.dispatchEvent(new Event("resize"));
    });
    const look = () => page.evaluate((c) => {
      const v = window.__viewer, C = window.Cesium;
      v.camera.cancelFlight();
      v.camera.lookAt(C.Cartesian3.fromDegrees(c.lon, c.lat - 0.00008, c.base + 4), new C.HeadingPitchRange(Math.PI, C.Math.toRadians(-36), 95));
      v.camera.lookAtTransform(C.Matrix4.IDENTITY);
      v.scene.light = new C.DirectionalLight({ direction: C.Cartesian3.clone(v.camera.directionWC) });
    }, c);
    const settle = async () => {
      await page.waitForTimeout(1500);
      await page.waitForFunction(() => window.__viewer.scene.globe.tilesLoaded, null, { timeout: 60000 }).catch(() => {});
      await page.waitForTimeout(4000);
    };
    const setFuture = (on) => page.evaluate((on) => {
      const box = [...document.querySelectorAll("label")].find((l) => l.textContent.includes("地図に表示"))?.querySelector("input");
      if (box && box.checked !== on) box.click();
    }, on);
    await setFuture(false);
    await look(); await settle(); await look(); await settle();
    await page.screenshot({ path: `${OUT}/${i}_now.png` });
    await setFuture(true);
    await page.waitForTimeout(7000);
    await page.evaluate(() => {
      const canvas = document.querySelector("canvas");
      const box = [...document.querySelector("main").children].find((ch) => ch.contains(canvas));
      for (const el of box.querySelectorAll("*")) {
        if (el.closest("[class*=cesium]") || el.querySelector("[class*=cesium]") || el.contains(canvas)) continue;
        if (getComputedStyle(el).position === "absolute") el.style.display = "none";
      }
    });
    await look(); await settle();
    await page.screenshot({ path: `${OUT}/${i}_future.png` });
    console.log(i, c.gml, c.lon, c.lat, panel);
    await page.close();
  }
  await browser.close();
})();
