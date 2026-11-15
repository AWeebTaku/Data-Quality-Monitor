// The dashboard must stay usable when the API stalls or is down: bounded waits, honest messages, never a hung page.
import { chromium } from "playwright-core";
const { BASE } = process.env;
const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome-stable", args: ["--no-sandbox"] });
const results = []; const ok = (n, c, x = "") => { results.push(c); console.log(`${c ? "PASS" : "FAIL"}  ${n} ${c ? "" : x}`); };
const ctx = await browser.newContext(); const page = await ctx.newPage();
await page.goto(BASE + "/login"); await page.waitForLoadState("networkidle");
await page.fill("input[name=key]", "dqm_whatever"); const t0 = Date.now(); await page.click("button.primary");
await page.waitForSelector("p[role=alert]", { timeout: 20000 }); const waited = (Date.now() - t0) / 1000;
const msg = await page.textContent("p[role=alert]");
ok("sign-in with a stalled API gives up within the timeout", waited < 8, `${waited}s`);
ok("and says the service did not answer, not that the key is wrong", /did not answer/.test(msg) && !/not accepted/.test(msg), msg);
await ctx.addCookies([{ name: "dqm_key", value: "dqm_whatever", url: BASE }]);
const t1 = Date.now(); const r = await page.goto(BASE + "/", { timeout: 25000 }); const loaded = (Date.now() - t1) / 1000;
await page.waitForSelector(".empty", { timeout: 5000 });
ok("a page load with a stalled API ends in the error page within the timeout", loaded < 8 && /Could not load this page/.test(await page.textContent("main")), `${loaded}s`);
console.log(`\n${results.filter(Boolean).length}/${results.length} checks passed`);
await browser.close(); process.exit(results.every(Boolean) ? 0 : 1);
