// 動画の枠の付け方を、撮影の前に静止画で確かめる（枠ごとに、まわりを切り出した画像を出す）
// 使い方: playwright を入れたフォルダで `node ring_preview.js <出力フォルダ>`（アプリを localhost:3000 で起動しておく）
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const { addRing } = require(path.join(__dirname, "ring.js"));
const OUT = process.argv[2];
fs.mkdirSync(OUT, { recursive: true });
const HOUSE = "/?house=bldg_f578ba7a-1a94-46c8-b057-954211880fad&at=139.65376380686,35.76560945519567";
const SAFE = "/?house=bldg_5a7ad8db-bbde-4234-9554-b526d9e37fce&at=139.59513033109616,35.72327273556288";

(async () => {
  const browser = await chromium.launch({ headless: false, args: ["--use-angle=metal", "--enable-gpu"] });
  const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.2 });
  await page.addInitScript(`window.__addRing = ${addRing.toString()};`);

  async function shoot(name, locs) {
    locs = Array.isArray(locs) ? locs : [locs];
    await locs[0].first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    const handles = [];
    for (const l of locs) handles.push(...(await l.elementHandles()));
    const pad = await page.evaluate((els) => window.__addRing(els), handles);
    await page.evaluate(() => document.querySelectorAll(".fakering").forEach((r) => (r.style.opacity = "1")));
    const b = await page.locator(".fakering").last().boundingBox();
    const clip = { x: Math.max(0, b.x - 90), y: Math.max(0, b.y - 70), width: Math.min(1600, b.width + 180), height: Math.min(900, b.height + 140) };
    clip.width = Math.min(clip.width, 1600 - clip.x); clip.height = Math.min(clip.height, 900 - clip.y);
    await page.screenshot({ path: `${OUT}/${name}.png`, clip });
    await page.evaluate(() => document.querySelectorAll(".fakering").forEach((r) => r.remove()));
    console.log(name, JSON.stringify(pad));
  }

  await page.goto("http://localhost:3000" + HOUSE);
  await page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 90000 });
  await page.waitForTimeout(3000);
  await shoot("1_drop", page.getByText(/^-27%$/).first().locator(".."));
  await page.getByRole("button", { name: "お金", exact: true }).click();
  await page.waitForTimeout(1200);
  const vals = () => [page.locator("tr", { hasText: "南が今のまま" }).first(), page.locator("tr", { hasText: "南に建ったら" }).first()];
  await shoot("2_sometimes_btn", page.getByRole("button", { name: "時々いる" }));
  await shoot("3_money", vals());
  await page.getByRole("button", { name: "ほとんどいる" }).click();
  await page.waitForTimeout(500);
  await shoot("4_mostly_btn", page.getByRole("button", { name: "ほとんどいる" }));
  await shoot("5_money_mostly", vals());
  await shoot("5b_quote", page.locator("label", { hasText: "見積書を選ぶ" }));

  await page.goto("http://localhost:3000/?view=ward");
  await page.waitForFunction(() => document.body.innerText.includes("気をつけたい家"), null, { timeout: 90000 });
  await page.waitForTimeout(3000);
  await shoot("6_612", page.getByText(/^612軒$/).first().locator("../.."));
  await page.getByRole("button", { name: "20年後に建ちうる街を見る" }).click();
  await page.waitForTimeout(4000);
  await shoot("7_20905", page.getByText(/^20,905棟$/).first().locator("../.."));

  await page.goto("http://localhost:3000" + SAFE);
  await page.waitForFunction(() => document.body.innerText.includes("南側に建ちうる建物"), null, { timeout: 90000 });
  await page.waitForTimeout(3000);
  await shoot("8_safe", page.getByText(/^20年の損得$/).first().locator(".."));
  await browser.close();
})();
