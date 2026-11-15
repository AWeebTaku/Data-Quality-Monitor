import { chromium } from "playwright-core";
import fs from "fs";
import os from "os";
import path from "path";
const tmp = (name) => path.join(os.tmpdir(), name);
const { KEY, BASE, SHOTS } = process.env, tag = process.env.TAG || "base";
const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome-stable", args: ["--no-sandbox"] });
const results = [], errors = [];
const ok = (name, cond, extra = "") => { results.push(cond); console.log(`${cond ? "PASS" : "FAIL"}  ${name} ${cond ? "" : extra}`); };
const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const page = await ctx.newPage();
page.on("pageerror", e => errors.push("pageerror: " + e.message)); page.on("console", m => m.type() === "error" && errors.push("console: " + m.text()));
const shot = async (n, p = page) => p.screenshot({ path: `${SHOTS}/${tag}-${n}.png`, fullPage: true });

// 1. gate + sign in
await page.goto(BASE + "/"); await page.waitForLoadState("networkidle"); ok("unauthenticated visit redirects to /login", page.url().endsWith("/login"));
await shot("login");
await page.fill("input[name=key]", "dqm_wrong"); await page.click("button");
await page.waitForSelector("p[role=alert]"); ok("wrong key shows an error", /not accepted/.test(await page.textContent("p[role=alert]")));
await page.fill("input[name=key]", KEY); await Promise.all([page.waitForURL(BASE + "/"), page.click("button")]);
await page.waitForSelector("table"); ok("right key signs in", await page.locator("table").count() === 1);
await shot("home");
// 2. dataset detail
await page.click("text=orders-daily"); await page.waitForSelector(".plot"); await shot("detail-issues");
// charts: real axis labels, and hovering a run switches the headline to that run's value and time
const rowsChart = page.locator(".stat").nth(0), firstHit = rowsChart.locator(".hit").first();
const latest = (await rowsChart.locator(".value").textContent()).trim();
ok("chart has y-axis min and max labels", (await rowsChart.locator(".ytick").count()) === 2 && (await rowsChart.locator(".xaxis span").count()) === 2);
await firstHit.hover();
const wantRows = (await firstHit.getAttribute("aria-label")).match(/: ([\d,]+) rows/)[1];
ok("hover shows that run's exact value in the headline", (await rowsChart.locator(".value").textContent()).trim() === wantRows && wantRows !== latest, `${wantRows} vs ${latest}`);
ok("hover shows the run's time", /UTC/.test(await rowsChart.locator(".when").textContent()));
await shot("detail-hover");
await page.mouse.move(5, 5); ok("leaving the chart restores the latest value", (await rowsChart.locator(".value").textContent()).trim() === latest);
await rowsChart.locator(".hit").nth(2).focus(); ok("keyboard focus also shows a run", (await rowsChart.locator(".when").textContent()).includes("UTC"));
await page.mouse.move(5, 5); await rowsChart.locator(".hit").nth(2).blur();
ok("detail shows issue list", await page.locator("text=/missing|drift|volume/").count() > 0);
await page.goto(BASE + "/"); await page.click("text=customers-pg"); await page.waitForSelector("text=/Could not read the source/"); await shot("detail-source-error");
ok("failed source run is shown", true);
await page.goto(BASE + "/"); await page.click("text=nightly-export"); await page.waitForSelector("p.notice"); ok("overdue banner shown", await page.locator("p.notice:has-text('expected every 10 minutes')").count() === 1); await shot("detail-overdue");
await page.goto(BASE + "/"); await page.click("text=big-orders"); await page.waitForSelector(".plot");
ok("sampled dataset says it ran on a sample", /Sampled dataset\. Checks ran on [\d,]+ rows read from a table of about 3\d,\d{3}/.test(await page.textContent(".note") ?? ""));
await page.click(".note summary"); const limits = await page.textContent(".note"); await shot("detail-sampled");
ok("sampling limits are spelled out (duplicates, row count, page clustering, stale estimate)", /undercounted/.test(limits) && /Row-count checks are off/.test(limits) && /whole database pages/.test(limits) && /out of date/.test(limits));
ok("sampled run is labelled in the history table and chart", (await page.locator(".tbl td .sample-tag").count()) >= 1 && (await page.locator(".stat .label").first().textContent()) === "Rows read (sample)");
await page.goto(BASE + "/"); ok("home list marks the sampled row count", await page.locator("tr:has-text('big-orders') .sample-tag").count() === 1);
// cost estimate on the edit page of a PostgreSQL dataset
await page.click("text=big-orders"); await page.click("a:has-text('Edit settings')"); await page.waitForSelector("button:has-text('Estimate cost')");
await page.waitForLoadState("networkidle"); await page.click("button:has-text('Estimate cost')"); await page.waitForSelector(".estimate li");
let est = await page.textContent(".estimate");
ok("estimate shows table size, a sample at the limit, and a full-check line", /Table:.*about 3\d,\d{3} rows/.test(est) && /At 2,000 rows:.*a block sample/.test(est) && /Full check:.*Within the 1,000,000 row limit/.test(est), est.slice(0, 200));
ok("estimate scales time from the last run", /scaled from the last run/.test(est) && /about \d+ s|under 1 s/.test(est));
await page.fill("input[name=row_limit]", "100000"); await page.click("button:has-text('Estimate cost')"); await page.waitForFunction(() => /the whole table/.test(document.querySelector(".estimate")?.textContent ?? ""));
ok("estimate uses the unsaved row limit from the form", /At 100,000 rows:.*the whole table/.test(await page.textContent(".estimate"))); await shot("edit-estimate");
await page.goto(BASE + "/new"); ok("form exposes the row limit", await page.locator("input[name=row_limit]").count() === 1);
ok("new-dataset form has no estimate button (nothing saved to estimate yet)", await page.locator("button:has-text('Estimate cost')").count() === 0);
// 3. new dataset form
await page.goto(BASE + "/new"); await page.waitForLoadState("networkidle"); await shot("new");
await page.fill("input[name=name]", "browser-made"); await page.fill("textarea[name=rules]", "[{bad");
await page.click("button:has-text('Create dataset')"); await page.waitForSelector("p[role=alert]");
ok("bad rules JSON shows inline error", /not valid JSON/.test(await page.textContent("p[role=alert]"))); await shot("new-error");
ok("form keeps what was typed after an error", (await page.inputValue("input[name=name]")) === "browser-made");
await page.fill("textarea[name=rules]", '[{"col":"amount","min":0}]');
await Promise.all([page.waitForURL(/\/d\/\d+$/), page.click("button:has-text('Create dataset')")]);
await page.waitForSelector("h1:has-text('browser-made')"); ok("valid form creates dataset and opens it", true);
// 4. uploads through the dashboard
const big = tmp("dqm_3mb.csv"); fs.writeFileSync(big, "order_id,amount\n" + Array.from({ length: 250000 }, (_, i) => `${i},${(i % 97) + 0.5}`).join("\n"));
await page.setInputFiles("input[type=file]", big); await page.click("button:has-text('Upload and check')");
await page.waitForSelector("td:has-text('250,000')", { timeout: 20000 }).catch(() => {});
ok("3 MB upload through the dashboard works", await page.locator("td:has-text('250,000')").count() > 0); await shot("after-upload");
const huge = tmp("dqm_60mb.csv"); fs.writeFileSync(huge, "a\n" + "1\n".repeat(30_000_000));
await page.setInputFiles("input[type=file]", huge); await page.click("button:has-text('Upload and check')");
await page.waitForTimeout(1500);
const msg = await page.$eval("input[type=file]", i => i.validationMessage); const body = await page.textContent("body");
ok("60 MB file is refused in the browser with a clear message", /limit is 50 MB/.test(msg) && !/Could not load/.test(body), msg || body.slice(0, 120));
await shot("upload-too-large");
// 5. edit / reset / delete
await page.goto(BASE + "/"); await page.click("text=browser-made"); await page.click("a:has-text('Edit')");
await page.fill("input[name=name]", "browser-renamed"); await Promise.all([page.waitForURL(/\/d\/\d+$/), page.click("button:has-text('Save changes')")]);
ok("edit saves and returns to the dataset", await page.locator("h1:has-text('browser-renamed')").count() === 1);
page.on("dialog", d => d.accept());
await page.click("button:has-text('Reset history')"); await page.waitForTimeout(1500);
ok("reset history empties the run table", await page.locator("text=No runs yet").count() === 1);
await Promise.all([page.waitForURL(BASE + "/"), page.click("button:has-text('Delete')")]);
ok("delete returns home without the dataset", await page.locator("text=browser-renamed").count() === 0);
// 6. sign out
await page.click("button:has-text('Sign out')"); await page.waitForURL(/login/); ok("sign out returns to /login", true);
// 7. responsive + dark
await page.fill("input[name=key]", KEY); await Promise.all([page.waitForURL(BASE + "/"), page.click("button")]);
const m = await browser.newContext({ viewport: { width: 390, height: 800 }, colorScheme: "dark" }); await m.addCookies(await ctx.cookies());
const mp = await m.newPage(); await mp.goto(BASE + "/"); await shot("home-mobile-dark", mp);
ok("no horizontal scroll on mobile", await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
await mp.click("text=orders-daily"); await mp.waitForSelector(".plot"); await shot("detail-mobile-dark", mp);
ok("detail: no horizontal scroll on mobile", await mp.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
const d = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: "dark" }); await d.addCookies(await ctx.cookies());
const dp = await d.newPage(); await dp.goto(BASE + "/"); await shot("home-dark", dp); await dp.click("text=orders-daily"); await dp.waitForSelector(".plot"); await dp.locator(".stat").nth(1).locator(".hit").nth(4).hover(); await shot("detail-dark", dp);
// security headers on the dashboard (and no CSP violations: browser errors are asserted empty at the end)
const hdr = (await page.request.get(BASE + "/login")).headers();
ok("dashboard sends framing, sniffing, referrer and CSP headers", hdr["x-frame-options"] === "DENY" && hdr["x-content-type-options"] === "nosniff" && hdr["referrer-policy"] === "no-referrer" && /frame-ancestors 'none'/.test(hdr["content-security-policy"] ?? ""));
// 8. alert opt-in, end to end through real emails (the SMTP sink in stack.py records them)
const mailbox = () => fs.existsSync(process.env.MAILBOX) ? fs.readFileSync(process.env.MAILBOX, "utf8").trim().split("\n").filter(Boolean).map(JSON.parse) : [];
await page.goto(BASE + "/new"); await page.waitForLoadState("networkidle");
await page.fill("input[name=name]", "opt-in-ui"); await page.fill("input[name=alert_email]", "owner@example.test"); await page.fill("textarea[name=rules]", '[{"col":"a","min":0}]');
await Promise.all([page.waitForURL(/\/d\/\d+$/), page.click("button:has-text('Create dataset')")]);
await page.waitForSelector(".note"); ok("a new alert address is on hold until confirmed", /on hold: its owner has not confirmed/.test(await page.textContent(".note")));
const confirmMail = mailbox().find(m => m.to === "owner@example.test" && /Confirm/.test(m.subject));
ok("a confirmation email was sent to that address", !!confirmMail);
fs.writeFileSync(tmp("dqm_neg.csv"), "a\n-1\n5\n");
await page.setInputFiles("input[type=file]", tmp("dqm_neg.csv")); await page.click("button:has-text('Upload and check')"); await page.waitForSelector("text=below min");
ok("no alert goes out while unconfirmed", !mailbox().some(m => m.to === "owner@example.test" && /issue/.test(m.subject)));
const link = confirmMail.body.match(/http:\/\/\S+\/alerts\/confirm\?t=\S+/)[0];
const owner = await browser.newContext(); const op = await owner.newPage(); await op.goto(link); await op.waitForLoadState("networkidle");
ok("the confirm link works without signing in and asks before acting", await op.locator("button:has-text('Confirm alerts')").count() === 1 && !/login/.test(op.url()));
await op.click("button:has-text('Confirm alerts')"); await op.waitForSelector("text=Alerts confirmed"); ok("the owner can confirm", /owner@example\.test/.test(await op.textContent("main"))); await shot("opt-in-confirmed", op);
await page.reload(); await page.waitForSelector("h1"); ok("the dataset page no longer says on hold", await page.locator(".note:has-text('on hold')").count() === 0);
fs.writeFileSync(tmp("dqm_neg2.csv"), "a\n-1\n-2\n5\n");
await page.setInputFiles("input[type=file]", tmp("dqm_neg2.csv")); await page.click("button:has-text('Upload and check')"); await page.waitForFunction(() => document.querySelectorAll("tbody tr").length >= 2);
const alertMail = mailbox().find(m => m.to === "owner@example.test" && /issue/.test(m.subject));
ok("after confirming, the alert is delivered with an unsubscribe link", !!alertMail && /alerts\/unsubscribe\?t=/.test(alertMail.body) && !/\n/.test(alertMail.subject));
await op.goto(alertMail.body.match(/http:\/\/\S+\/alerts\/unsubscribe\?t=\S+/)[0]); await op.waitForLoadState("networkidle");
await op.click("button:has-text('Stop all alerts')"); await op.waitForSelector("text=Alerts stopped"); ok("the owner can opt out of everything", true); await shot("opt-out", op);
await page.reload(); await page.waitForSelector("h1"); ok("the dataset page shows the address opted out", /opted out of all alerts/.test(await page.textContent(".note")));
await op.goto(BASE + "/alerts/confirm?t=garbage"); await op.waitForLoadState("networkidle"); await op.click("button:has-text('Confirm alerts')"); await op.waitForSelector("p[role=alert]");
ok("a bad link shows a plain error", /invalid or has expired/.test(await op.textContent("p[role=alert]")));
await page.goto(BASE + "/"); await page.click("text=orders-daily"); await page.click("a:has-text('Edit settings')"); await page.waitForLoadState("networkidle");
ok("the edit page shows an unconfirmed address", await page.locator("text=Not confirmed yet").count() === 1); await shot("edit-unconfirmed");
await page.click("button:has-text('Send it again')"); await page.waitForSelector("[role=status]:has-text('already sent')"); ok("resending is limited to once a day", true);
// empty state, not found, keyboard focus
const e = await browser.newContext({ viewport: { width: 1280, height: 800 } }); const ep = await e.newPage();
await ep.goto(BASE + "/login"); await ep.waitForLoadState("networkidle"); await ep.keyboard.press("Tab"); await shot("login-focus", ep);
await ep.fill("input[name=key]", process.env.KEY2); await Promise.all([ep.waitForURL(BASE + "/"), ep.click("button.primary")]); await ep.waitForSelector(".empty"); await shot("home-empty", ep);
await ep.goto(BASE + "/d/99999"); await ep.waitForSelector(".empty"); ok("unknown dataset shows a not-found page", /Not found/.test(await ep.textContent("h1"))); await shot("not-found", ep);
ok("empty team sees none of the other team's datasets", await ep.locator("text=orders-daily").count() === 0);
console.log(`\n${results.filter(Boolean).length}/${results.length} checks passed`); console.log("browser errors:", errors.length ? errors : "none");
await browser.close();
process.exit(results.every(Boolean) && !errors.length ? 0 : 1);
