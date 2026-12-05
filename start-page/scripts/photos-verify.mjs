// Phase 3 checks against a running Flask server. Usage: node scripts/photos-verify.mjs [baseUrl]
import { chromium } from "playwright";
import path from "node:path";

const base = process.argv[2] ?? "http://127.0.0.1:5055";
const out = path.resolve("screenshots");
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await ctx.newPage();
const problems = [], requests = [];
page.on("console", m => { if (["error", "warning"].includes(m.type())) problems.push(`console.${m.type()}: ${m.text()}`); });
page.on("pageerror", e => problems.push(`pageerror: ${e.message}`));
page.on("requestfailed", r => problems.push(`requestfailed: ${r.url()}`));
page.on("response", r => { if (r.status() >= 400) problems.push(`http ${r.status()}: ${r.url()}`); });
page.on("request", r => requests.push(r.url().replace(base, "")));
const shot = name => page.screenshot({ path: `${out}/${name}.png` });

await page.goto(`${base}/start`);
await page.waitForSelector("h1");
await page.waitForLoadState("networkidle");
await page.evaluate(() => document.fonts.ready);
console.log("fonts", JSON.stringify(await page.evaluate(() => [...document.fonts].map(f => `${f.family} ${f.status}`))));
console.log("artists.json requested before opening More artists:", requests.some(r => r.includes("artists.json")));
const imgs = () => page.evaluate(() => [...document.querySelectorAll("main img")].map(i => ({ src: i.getAttribute("src").split("/").pop(), ok: i.complete && i.naturalWidth > 0, w: i.getAttribute("width"), h: i.getAttribute("height"), loading: i.loading })));
const i0 = await imgs();
console.log("pad images at load:", i0.length, "all loaded:", i0.every(i => i.ok), "eager:", i0.filter(i => i.loading === "eager").length);
await shot("i-initial");

// (ii) Guitar + Oasis + Frank Sinatra
await page.getByRole("button", { name: "Guitar", exact: true }).click();
await page.getByRole("button", { name: "Oasis", exact: true }).click();
await page.getByRole("button", { name: "Frank Sinatra", exact: true }).click();
await page.waitForTimeout(500);
await shot("ii-armed");

// (iii) More artists: lazy fetch, then search
await page.getByRole("button", { name: "+ More artists" }).click();
await page.getByRole("searchbox", { name: "Search artists" }).waitFor();
await page.waitForLoadState("networkidle");
console.log("artists.json requested after opening:", requests.some(r => r.includes("artists.json")));
const q = page.getByRole("searchbox", { name: "Search artists" });
await q.fill("billy");
await page.waitForTimeout(300);
console.log("'billy' first 6:", (await page.locator("main ul li").allTextContents()).slice(0, 6), "Billy Joel visible:", await page.getByRole("button", { name: "Billy Joel", exact: true }).count());
await shot("iii-search-billy");
await q.fill("the b");
await page.waitForTimeout(300);
console.log("'the b' first 6:", (await page.locator("main ul li").allTextContents()).slice(0, 6));
await shot("iii-search-the-b");
await q.fill("billy joel");
await page.waitForTimeout(300);
console.log("'billy joel' results:", await page.locator("main ul li").allTextContents());
await shot("iii-search-billy-joel");
await q.fill("beyonce");
await page.waitForTimeout(200);
console.log("'beyonce' results:", await page.locator("main ul li").allTextContents());

// (iv) pick Billy Joel
await q.fill("billy joel");
await page.getByRole("button", { name: "Billy Joel", exact: true }).click();
await page.waitForTimeout(500);
console.log("Billy Joel pad pressed:", await page.getByRole("button", { name: "Billy Joel", exact: true }).getAttribute("aria-pressed"));
console.log("genre line:", await page.locator("#genre-h ~ p").textContent());
await shot("iv-billy-joel-picked");

// light photos: pick Adele, Norah Jones, Taylor Swift (curated, non-featured) and look at their labels
for (const n of ["Adele", "Norah Jones", "Taylor Swift"]) {
  await q.fill(n.toLowerCase());
  await page.getByRole("button", { name: n, exact: true }).click();
}
await page.waitForTimeout(500);
await shot("vii-light-photos");

// (vi) Kendrick Lamar
await q.fill("kendrick lamar");
await page.getByRole("button", { name: "Kendrick Lamar", exact: true }).click();
await page.waitForTimeout(500);
console.log("genre line after Kendrick:", await page.locator("#genre-h ~ p").textContent());
await shot("vi-kendrick");
await page.getByRole("button", { name: "+ More artists" }).click();   // close search

// (v) + More genres
await page.getByRole("button", { name: "+ More", exact: true }).click();
await page.waitForTimeout(600);
await page.evaluate(() => document.querySelector("#genre-h").scrollIntoView({ block: "start" }));
await page.waitForTimeout(300);
const gi = await imgs();
console.log("genre pads shown:", await page.locator("#genre-h ~ div button").count(), "(Fewer is now a separate button); images all loaded:", gi.every(i => i.ok), `(${gi.length})`);
await shot("v-genres-all");
console.log("problems", JSON.stringify(problems));

// failure path: artists.json blocked
const p2 = await ctx.newPage();
await p2.route("**/artists.json", r => r.abort());
await p2.goto(`${base}/start`);
await p2.getByRole("button", { name: "+ More artists" }).click();
await p2.waitForTimeout(500);
console.log("fetch failure message:", await p2.locator("[role=status]").textContent());
console.log("curated still listed:", await p2.locator("main ul li").count());
await p2.getByRole("searchbox", { name: "Search artists" }).fill("miles");
console.log("curated search 'miles':", await p2.locator("main ul li").allTextContents());
// clean-state picks: one artist alone, to show its own auto-picked genre
for (const [artist, shotName] of [["Billy Joel", "iv-billy-joel-clean"], ["Kendrick Lamar", "vi-kendrick-clean"]]) {
  const p3 = await ctx.newPage();
  await p3.goto(`${base}/start`);
  await p3.getByRole("button", { name: "Guitar", exact: true }).click();
  await p3.getByRole("button", { name: "+ More artists" }).click();
  await p3.getByRole("searchbox", { name: "Search artists" }).fill(artist.toLowerCase());
  await p3.getByRole("button", { name: artist, exact: true }).click();
  await p3.waitForTimeout(600);
  console.log(`${artist} alone ->`, await p3.locator("#genre-h ~ p").textContent());
  await p3.screenshot({ path: `${out}/${shotName}.png` });
}
await browser.close();
