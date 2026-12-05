// Drives the Flask-served /start page at 1440x900 and checks the START navigation.
// Usage: node scripts/flask-verify.mjs [baseUrl]
import { chromium } from "playwright";
import path from "node:path";

const base = process.argv[2] ?? "http://localhost:5000";
const out = path.resolve("screenshots");
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
const problems = [];
page.on("console", m => { if (["error", "warning"].includes(m.type())) problems.push(`console.${m.type()}: ${m.text()}`); });
page.on("pageerror", e => problems.push(`pageerror: ${e.message}`));
page.on("requestfailed", r => problems.push(`requestfailed: ${r.url()}`));
page.on("response", r => { if (r.status() >= 400) problems.push(`http ${r.status()}: ${r.url()}`); });

const resp = await page.goto(`${base}/start`);
console.log("GET /start status", resp.status());
await page.waitForSelector("h1");
await page.evaluate(() => document.fonts.ready);
console.log("fonts", JSON.stringify(await page.evaluate(() => ({
  body: getComputedStyle(document.body).fontFamily,
  mono: getComputedStyle(document.querySelector("aside .font-mono")).fontFamily,
  loaded: [...document.fonts].map(f => `${f.family} ${f.status}`),
}))));

// Layout: are all four setting modules and the START hint on one line, inside the first screen?
await page.waitForTimeout(300);
console.log("layout", JSON.stringify(await page.evaluate(() => {
  const mods = [...document.querySelectorAll("main .grid.grid-cols-2 > div")].map(e => Math.round(e.getBoundingClientRect().bottom));
  const hint = document.querySelector("aside p.text-center");
  const lh = parseFloat(getComputedStyle(hint).lineHeight);
  return { moduleBottoms: mods, innerHeight, hintHeight: hint.getBoundingClientRect().height, hintLineHeight: lh, hintScrollW: hint.scrollWidth, hintClientW: hint.clientWidth, hint: hint.textContent, scrollHeight: document.documentElement.scrollHeight };
})));
await page.screenshot({ path: `${out}/f-flask-initial.png` });

await page.getByRole("button", { name: "Guitar", exact: true }).click();
await page.getByRole("button", { name: "Oasis", exact: true }).click();
await page.getByRole("button", { name: "Frank Sinatra", exact: true }).click();
await page.locator("#tempo").fill("120");
await page.locator("#transitions").selectOption("8");
await page.getByText("See the prompt").click();
await page.waitForTimeout(500);
const sheetPrompt = (await page.locator("aside pre").textContent()).trim();
await page.screenshot({ path: `${out}/g-flask-selected.png` });

await Promise.all([page.waitForURL(/\/session\?/), page.getByRole("button", { name: "START" }).click()]);
const url = new URL(page.url());
console.log("navigated to", url.pathname);
const params = Object.fromEntries(url.searchParams);
console.log("decoded params", JSON.stringify(params, null, 2));
console.log("prompt equals sheet prompt:", params.prompt === sheetPrompt);
await page.screenshot({ path: `${out}/h-flask-session.png` });
console.log("problems", JSON.stringify(problems));
await browser.close();
