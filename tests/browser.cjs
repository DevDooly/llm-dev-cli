"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const [live, saved, graded] = process.argv.slice(2);

async function run() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.CHROMIUM_BINARY || undefined
  });
  const page = await browser.newPage({ locale: "ko-KR", viewport: {width: 1440, height: 940} });
  page.setDefaultTimeout(5500);
  const errors = [];
  const outside = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", msg => { if (msg.type() === "error") errors.push(msg.text().slice(0,150)); });
  page.on("request", req => {
    const url = req.url();
    if (![live, saved, graded, "data:", "blob:"].some(allowed => url.startsWith(allowed))) outside.push(url);
  });
  try {
    await page.goto(saved);
    await page.locator(".overview-grid").waitFor();
    assert.equal(await page.locator(".check-toggle").count(), 0, "report must be read-only");
    if (process.env.DASHBOARD_CAPTURE) {
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({path:process.env.DASHBOARD_CAPTURE,fullPage:true});
    }
    await page.locator(".focus-row").click();
    await page.locator("#rule-PII001[open] .evidence").waitFor();
    await page.locator('button[data-value="pass"]').click();
    assert.equal(await page.locator(".rule").count(), 10);
    await page.locator('nav a[href="#overview"]').click();
    await page.locator(".bars a").first().click();
    await page.locator("tr.highlight").waitFor();
    assert.equal(await page.locator(".case-table tbody tr").count(), 6);
    await page.keyboard.press("Control+k");
    await page.locator("#query").fill("첫 요청 전 준비");
    await page.keyboard.press("Enter");
    await page.locator("#doc-body h2").waitFor();
    assert.match(await page.locator("#doc-body h2").innerText(), /첫 요청 전 준비/);
    await page.locator('[data-action="raw"]').click();
    await page.locator("pre.raw").waitFor();
    await page.locator('[data-action="commands"]').click();
    await page.locator(".command-row").first().waitFor();
    await page.keyboard.press("Escape");
    await page.locator('[data-action="theme"]').click();
    assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
    await page.locator('[data-action="export"]').click();
    const downloadPromise = page.waitForEvent("download");
    await page.locator('[data-action="download"]').click();
    const download = await downloadPromise;
    const summary = JSON.parse(require("node:fs").readFileSync(await download.path(),"utf8"));
    assert.ok(!("documents" in summary) && !("edit_key" in summary));
    assert.equal(summary.checklist.total, 32);
    assert.deepEqual(outside, []);
    console.log("Offline navigation, search, chart, theme and JSON download passed");

    await page.goto(live);
    const before = await page.locator(".ring-text span").innerText();
    const checkbox = page.locator(".check-toggle").first();
    const id = await checkbox.getAttribute("data-task");
    await checkbox.click();
    await page.waitForFunction(prev=>document.querySelector(".ring-text span").innerText !== prev,before);
    const liveSnapshot = await page.evaluate(async ()=>(await fetch("/api/snapshot")).json());
    assert.equal(liveSnapshot.checklist.done, 19);
    await page.locator('nav a[href="#tasks"]').click();
    await page.locator('button[data-filter="task"][data-value="done"]').click();
    await page.locator("#task-find").fill(id);
    assert.equal(await page.locator(".task-row").count(),1);
    await page.locator(".task-row .task-title").click();
    await page.locator(".md-task.highlight button").click();
    await page.locator(".md-task.highlight:not(.done)").waitFor();
    await page.locator('nav a[href="#overview"]').click();
    assert.equal(await page.locator(".ring-text span").innerText(),before);
    await page.locator(".phase").first().click();
    await page.locator("#phase-filter").waitFor();
    assert.equal(await page.locator("#phase-filter").inputValue(), "0");
    await page.locator('#phase-filter').selectOption("1");
    assert.equal(await page.locator(".task-row").count(),4);
    console.log("Live checklist update, document edit and filters passed");
    for (const width of [320, 360, 390, 500, 560, 641, 750, 900, 940, 1200, 1440]) {
      await page.setViewportSize({width, height:850});
      for (const route of ["overview", "tasks", "checks", "docs", "evaluation"]) {
        await page.locator('nav a[href="#'+route+'"]').click();
        await page.locator('nav a[aria-current][href="#'+route+'"]').waitFor();
        const actual = await page.evaluate(() => document.documentElement.scrollWidth);
        assert.ok(actual <= width, route + " overflows by " + (actual-width) + "px at " +width);
      }
    }
    await page.goto(graded+"#checks");
    await page.locator(".model-review").waitFor();
    assert.equal(await page.locator(".model-review p b").count(), 0);
    assert.match(await page.locator(".model-review p").innerText(), /<b>untrusted/);
    await page.locator(".model-review a").first().click();
    await page.locator("#rule-PII001[open]").waitFor();
    await page.locator('nav a[href="#evaluation"]').click();
    await page.locator(".quality-grid").waitFor();
    assert.equal(await page.locator(".score").count(),6);
    assert.equal(await page.locator(".score.under").innerText(),"1");
    for (const width of [320,360,640,799,900,1440]) {
      await page.setViewportSize({width,height:840});
      const fits = await page.evaluate(() => {
        const table = document.querySelector(".case-table");
        return document.documentElement.scrollWidth <= innerWidth &&
          (innerWidth > 800 || table.scrollWidth <= table.parentElement.clientWidth);
      });
      assert.ok(fits,"AI scores overflow at "+width);
    }
    console.log("AI review, escaped model output, score gates and 6 responsive score layouts passed");
    assert.deepEqual(errors, []);
    assert.deepEqual(outside, []);
    console.log("All 55 responsive layouts passed without page errors or external requests");
  } catch (error) {
    console.error("Current URL", page.url(), "console", errors);
    throw error;
  } finally {
    await browser.close();
  }
}
run().catch(err=>{console.error(err);process.exitCode=1;});
