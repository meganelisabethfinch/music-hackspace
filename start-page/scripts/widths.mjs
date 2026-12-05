import { chromium } from "playwright";
import { pathToFileURL } from "node:url";
import path from "node:path";
const url = pathToFileURL(path.resolve("dist/index.html")).href;
const b = await chromium.launch();
for (const [w, h] of [[1280, 720], [1920, 1080]]) {
  const p = await (await b.newContext({ viewport: { width: w, height: h } })).newPage();
  const errs = []; p.on("console", m => m.type() === "error" && errs.push(m.text())); p.on("pageerror", e => errs.push(e.message));
  await p.goto(url);
  await p.getByRole("button", { name: "Piano", exact: true }).click();
  await p.getByRole("button", { name: "Oasis", exact: true }).click();
  await p.getByText("See the prompt").click();
  await p.waitForTimeout(400);
  const overflowX = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  const sheet = await p.evaluate(() => { const r = document.querySelector("aside").getBoundingClientRect(); return { top: Math.round(r.top), bottom: Math.round(r.bottom), vh: innerHeight }; });
  console.log(w, "horizontalOverflow", overflowX, "sheet", JSON.stringify(sheet), "errors", JSON.stringify(errs));
  await p.screenshot({ path: `screenshots/e-${w}x${h}.png` });
}
await b.close();
