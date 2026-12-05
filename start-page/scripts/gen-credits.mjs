// Generates CREDITS.md and public/static/start/credits.html from the photo manifests in photos/manifests/.
// Run: node scripts/gen-credits.mjs   (re-run whenever a manifest changes)
import { readFileSync, writeFileSync, readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const dir = resolve(root, "photos/manifests");
const clean = s => String(s ?? "").replace(/[\u2013\u2014]/g, "-").trim();      // house rule: no em or en dashes
const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const load = f => JSON.parse(readFileSync(resolve(dir, f), "utf8"));
const files = readdirSync(dir).filter(f => f.endsWith(".json"));
const artists = files.filter(f => f.startsWith("manifest-artists")).flatMap(load).sort((a, b) => a.name.localeCompare(b.name));
const genres = files.filter(f => f.startsWith("manifest-genres")).flatMap(load).sort((a, b) => a.name.localeCompare(b.name));
const row = e => ({ subject: clean(e.name), author: clean(e.author) || "Unknown", license: clean(e.license), source: clean(e.source_page) });

const groups = [["Artists", artists.map(row)], ["Genres", genres.map(row)]];

const md = ["# Photo credits", "",
  "Photos on the start page pads. Each photo is cropped and resized to a 360 by 360 webp. Subject, author, license and source below.", "",
  ...groups.flatMap(([title, rows]) => [`## ${title}`, "", "| Subject | Author | License | Source |", "|---|---|---|---|",
    ...rows.map(r => `| ${r.subject} | ${r.author.replace(/\|/g, "/")} | ${r.license} | <${r.source}> |`), ""])].join("\n");
writeFileSync(resolve(root, "CREDITS.md"), md, "utf8");

const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>Photo credits</title>
<style>
  body { margin: 0; background: #0e1013; color: #e6e8eb; font: 16px/1.5 system-ui, "Segoe UI", sans-serif; }
  main { max-width: 960px; margin: 0 auto; padding: 32px 24px 64px; }
  h1 { font-size: 28px; margin: 0 0 8px; }
  h2 { font-size: 18px; margin: 32px 0 8px; }
  p { color: #99a2ad; margin: 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 14px; }
  th, td { text-align: left; padding: 8px 12px 8px 0; border-bottom: 1px solid #2a3038; vertical-align: top; }
  th { color: #99a2ad; font-weight: 500; }
  a { color: #e6e8eb; text-underline-offset: 2px; }
  a:focus-visible { outline: 2px solid #ff6a1a; outline-offset: 2px; }
</style>
</head>
<body>
<main>
<h1>Photo credits</h1>
<p>Photos on the start page pads, each cropped and resized to 360 by 360.</p>
${groups.map(([title, rows]) => `<h2>${title}</h2>
<table>
<thead><tr><th scope="col">Subject</th><th scope="col">Author</th><th scope="col">License</th><th scope="col">Source</th></tr></thead>
<tbody>
${rows.map(r => `<tr><td>${esc(r.subject)}</td><td>${esc(r.author)}</td><td>${esc(r.license)}</td><td><a href="${esc(r.source)}" target="_blank" rel="noopener">Source page</a></td></tr>`).join("\n")}
</tbody>
</table>`).join("\n")}
</main>
</body>
</html>
`;
writeFileSync(resolve(root, "public/static/start/credits.html"), html, "utf8");
console.log(`credits: ${artists.length} artist photos, ${genres.length} genre photos`);
