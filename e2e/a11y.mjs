// Accessibility audit: runs axe-core (WCAG 2.0/2.1 A and AA rules) on every page, in light and dark. Run through stack.py: `python e2e/stack.py a11y.mjs`
import { chromium } from "playwright-core";
import fs from "fs";
const { KEY, BASE } = process.env;
const axeSrc = fs.readFileSync(new URL("./node_modules/axe-core/axe.min.js", import.meta.url), "utf8");
const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome-stable", args: ["--no-sandbox"] });
const found = new Map();
for (const scheme of ["light", "dark"]) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: scheme }); const page = await ctx.newPage();
  const scan = async (name) => {
    await page.waitForLoadState("networkidle"); await page.evaluate(axeSrc);
    const r = await page.evaluate(() => axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] } }));
    for (const v of r.violations) for (const n of v.nodes) { const k = `${v.id}|${v.impact}|${v.help}`; (found.get(k) ?? found.set(k, []).get(k)).push(`${scheme} ${name}: ${n.target.join(" ")}`); }
    console.log(`${scheme.padEnd(5)} ${name.padEnd(22)} ${r.violations.length} violation type(s), ${r.passes.length} rules passed`);
  };
  await page.goto(BASE + "/login"); await scan("login");
  await page.fill("input[name=key]", KEY); await Promise.all([page.waitForURL(BASE + "/"), page.click("button.primary")]); await page.waitForSelector("table"); await scan("home");
  await page.click("text=orders-daily"); await page.waitForSelector(".plot"); await scan("detail (issues, charts)");
  await page.locator(".stat").first().locator(".hit").first().hover(); await scan("detail (chart hovered)");
  await page.goto(BASE + "/"); await page.click("text=big-orders"); await page.waitForSelector(".note"); await page.click(".note summary"); await scan("detail (sampled note)");
  await page.click("a:has-text('Edit settings')"); await page.waitForSelector("button:has-text('Estimate cost')"); await page.click("button:has-text('Estimate cost')"); await page.waitForSelector(".estimate li"); await scan("edit (cost estimate)");
  await page.goto(BASE + "/new"); await page.waitForLoadState("networkidle"); await page.fill("input[name=name]", "a11y-probe"); await page.fill("textarea[name=rules]", "[{bad"); await page.click("button:has-text('Create dataset')"); await page.waitForSelector("p[role=alert]"); await scan("new (with error)");
  await page.goto(BASE + "/"); await page.click("text=customers-pg"); await page.waitForSelector("text=Could not read"); await scan("detail (source error)");
  await page.goto(BASE + "/alerts/confirm?t=x"); await scan("opt-in confirm");
  await page.goto(BASE + "/d/99999"); await page.waitForSelector(".empty"); await scan("not found");
  await ctx.close();
}
console.log("\n=== distinct violations ===");
if (!found.size) console.log("none");
for (const [k, where] of found) { const [id, impact, help] = k.split("|"); console.log(`\n[${impact}] ${id}: ${help}\n   ${[...new Set(where)].slice(0, 4).join("\n   ")}${where.length > 4 ? `\n   ... ${where.length} places` : ""}`); }
await browser.close(); process.exit(found.size ? 1 : 0);
