// Opens dist/index.html via file:// in headless Chromium, checks console/fonts, takes screenshots.
// Usage: node scripts/verify.mjs [reduced]
import { chromium } from "playwright";
import { pathToFileURL } from "node:url";
import path from "node:path";

const reduced = process.argv[2] === "reduced";
const out = path.resolve("screenshots");
const url = pathToFileURL(path.resolve("dist/index.html")).href;
const suffix = reduced ? "-reduced" : "";

const browser = await chromium.launch();
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  reducedMotion: reduced ? "reduce" : "no-preference",
});
const page = await ctx.newPage();
const problems = [];
page.on("console", m => { if (["error", "warning"].includes(m.type())) problems.push(`console.${m.type()}: ${m.text()}`); });
page.on("pageerror", e => problems.push(`pageerror: ${e.message}`));
page.on("requestfailed", r => problems.push(`requestfailed: ${r.url().slice(0, 80)}`));
const requests = [];
page.on("request", r => requests.push(r.url().slice(0, 60)));

await page.goto(url);
await page.waitForSelector("h1");
await page.evaluate(() => document.fonts.ready);

const fonts = await page.evaluate(() => ({
  body: getComputedStyle(document.body).fontFamily,
  h1: getComputedStyle(document.querySelector("h1")).fontFamily,
  mono: getComputedStyle(document.querySelector("aside .font-mono")).fontFamily,
  loaded: [...document.fonts].map(f => `${f.family} ${f.status}`),
  checkGeist: document.fonts.check("16px Geist"),
  checkMono: document.fonts.check("16px 'Geist Mono'"),
}));
console.log("fonts", JSON.stringify(fonts));
console.log("requests", JSON.stringify(requests));

await page.screenshot({ path: `${out}/a-initial${suffix}.png` });

// (d) More artists search open
await page.getByRole("button", { name: "+ More artists" }).click();
await page.waitForTimeout(400);
await page.screenshot({ path: `${out}/d-more-artists${suffix}.png` });
await page.getByRole("button", { name: "+ More artists" }).click();
await page.waitForTimeout(300);

// (b) Guitar + Oasis + Frank Sinatra, prompt expanded
await page.getByRole("button", { name: "Guitar", exact: true }).click();
await page.getByRole("button", { name: "Oasis", exact: true }).click();
await page.getByRole("button", { name: "Frank Sinatra", exact: true }).click();
await page.getByText("See the prompt").click();
await page.waitForTimeout(500);
await page.screenshot({ path: `${out}/b-selected${suffix}.png` });

// (c) START
await page.getByRole("button", { name: "START" }).click();
await page.waitForTimeout(1500);
console.log("scrollY after START", await page.evaluate(() => Math.round(scrollY)));
await page.screenshot({ path: `${out}/c-result${suffix}.png` });
await page.screenshot({ path: `${out}/c-result-full${suffix}.png`, fullPage: true });

// disabled state hint check
console.log("problems", JSON.stringify(problems));
await browser.close();
