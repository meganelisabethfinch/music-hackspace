// Phase 4 checks against a running Flask server. Usage: node scripts/mode-verify.mjs [baseUrl]
import { chromium } from "playwright";
import path from "node:path";

const base = process.argv[2] ?? "http://127.0.0.1:5055";
const out = path.resolve("screenshots");
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const problems = [];
const watch = p => {
  p.on("console", m => { if (["error", "warning"].includes(m.type()) && !/Failed to load resource/.test(m.text())) problems.push(`console.${m.type()}: ${m.text()}`); });
  p.on("pageerror", e => problems.push(`pageerror: ${e.message}`));
};

async function fresh() {
  const p = await ctx.newPage();
  watch(p);
  const r = await p.goto(`${base}/start`);
  await p.waitForSelector("h1");
  await p.waitForLoadState("networkidle");
  return [p, r.status()];
}
const layout = p => p.evaluate(() => ({ moduleBottoms: [...document.querySelectorAll("main .grid.grid-cols-2 > div")].map(e => Math.round(e.getBoundingClientRect().bottom)), innerHeight, scrollHeight: document.documentElement.scrollHeight }));

// (a) play along default
let [page, status] = await fresh();
console.log("GET /start", status);
console.log("default mode pressed:", await page.getByRole("button", { name: "Play along" }).getAttribute("aria-pressed"), "| call extras present:", await page.getByLabel("Call played by").count());
console.log("play layout", JSON.stringify(await layout(page)));
await page.screenshot({ path: `${out}/a-mode-play-default.png` });

// play-along START (unchanged behaviour plus mode)
await page.getByRole("button", { name: "Guitar", exact: true }).click();
await page.getByRole("button", { name: "Oasis", exact: true }).click();
await Promise.all([page.waitForURL(/\/session\?/), page.getByRole("button", { name: "START" }).click()]);
console.log("PLAY params:", JSON.stringify(Object.fromEntries(new URL(page.url()).searchParams), null, 1));

// (b) call and response
[page] = await fresh();
await page.getByRole("button", { name: "Call and response" }).click();
await page.getByRole("button", { name: "Guitar", exact: true }).click();
await page.getByRole("button", { name: "Oasis", exact: true }).click();
await page.getByRole("button", { name: "Trading 1s" }).click();
await page.locator("#tempo").fill("120");
console.log("explainer:", await page.getByText(/each way/).textContent());
console.log("trading pressed:", await page.getByRole("button", { name: "Trading 1s" }).getAttribute("aria-pressed"), "| default check next page");
await page.getByLabel("Call played by").selectOption("Saxophone");
await page.waitForTimeout(500);
console.log("call layout", JSON.stringify(await layout(page)));
console.log("sheet rows:", JSON.stringify(await page.evaluate(() => [...document.querySelectorAll("aside dt")].map(dt => `${dt.textContent}: ${dt.nextElementSibling.textContent}`))));
await page.screenshot({ path: `${out}/b-mode-call.png` });
const resp = Promise.all([page.waitForURL(/\/session\?/), page.getByRole("button", { name: "START" }).click()]);
await resp;
const u = new URL(page.url());
console.log("CALL navigated to", u.pathname);
console.log("CALL params:", JSON.stringify(Object.fromEntries(u.searchParams), null, 1));
await page.waitForTimeout(800);
console.log("/session response title/body start:", JSON.stringify((await page.title())), JSON.stringify((await page.locator("body").innerText()).slice(0, 80)));
await page.screenshot({ path: `${out}/c-mode-call-session-url.png` });

// follow/override in the UI: call instrument follows the player until chosen
[page] = await fresh();
await page.getByRole("button", { name: "Call and response" }).click();
console.log("no instrument yet, call select shows:", await page.locator("#call-instrument option:checked").textContent());
await page.getByRole("button", { name: "Piano", exact: true }).click();
console.log("after Piano:", await page.locator("#call-instrument option:checked").textContent(), "| sheet Call:", await page.locator("aside dt:text-is('Call') + dd").textContent());
console.log("problems", JSON.stringify(problems));
await browser.close();
