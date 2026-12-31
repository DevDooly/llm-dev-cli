"use strict";
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const [live, saved, graded, editable, modelURL, launcher, restarted, exportDir] = process.argv.slice(2);

async function exerciseLauncher(page) {
  const choose = page.locator('[data-action="choose"]');
  async function pick(changed) {
    const pending = page.waitForResponse(r => r.url().endsWith("/api/project/select"));
    await choose.click();
    const response = await pending;
    assert.equal(response.request().postData(), "{}");
    assert.equal(response.status(),200);
    // A successful switch immediately discards the previous document.
    if (!changed) assert.deepEqual(await response.json(), {changed:false});
  }
  const sizes = [320,360,390,510,511,535,536,640,641,650,651,740,741,800,899,900,901,940,1000,1040,
    1100,1101,1180,1181,1200,1250,1251,1440];
  async function layouts() {
    for (const width of sizes) {
      await page.setViewportSize({width,height:800});
      const overflow = await page.evaluate(() => {
        const nav = document.querySelector(".navrow");
        return {page:document.documentElement.scrollWidth-innerWidth,nav:nav.scrollWidth-nav.clientWidth};
      });
      assert.ok(overflow.page <= 0 && overflow.nav <= 1, "launcher overflow at "+width+"px "+JSON.stringify(overflow));
    }
  }
  await page.goto(launcher + "#ai");
  await page.locator(".launch").waitFor();
  assert.equal(await page.locator("nav a,#ai-form").count(),0);
  assert.equal(await choose.innerText(),"프로젝트 폴더 선택");
  await page.keyboard.press("Control+k");
  assert.equal(await page.locator("dialog[open]").count(),0);
  await layouts();
  await page.click('[data-action="theme"]');
  assert.equal(await page.getAttribute("html","data-theme"),"dark");
  await pick(false);
  await page.getByText("폴더 선택을 취소했습니다.").waitFor();
  await pick(true);
  await page.locator(".overview-grid").waitFor();
  assert.equal(await page.innerText("h1"),"첫 프로젝트");
  assert.equal(await choose.innerText(),"폴더 변경");
  assert.equal(await page.locator(".check-toggle").count(),0);
  assert.equal(await page.getAttribute("html","data-theme"),"dark");
  await layouts();
  await page.click('nav a[href="#docs"]');
  await page.locator('#doc-body h2').waitFor();
  assert.match(await page.innerText("#doc-body"),/First project/);
  await page.click('nav a[href="#checks"]');
  await page.locator("#rule-RUN001 .error").waitFor();
  await page.click('a[href="#ai?mode=review"]');
  await page.selectOption("#ai-provider","compatible");
  await page.fill("#ai-base",modelURL);
  await page.fill("#ai-key","fixture-only-access");
  await page.fill("#ai-model","internal");
  await page.check('[name="mode"][value="both"]');
  await page.check('[name="source"][value="file"]');
  await page.click("#ai-run");
  await page.locator("#ai-result .model-review").nth(1).waitFor();
  assert.equal(await page.locator("#ai-result .model-review").count(),2);
  assert.match(await page.innerText("#ai-result"),/검증용 피드백/);
  await page.fill("#ai-key","fixture-only-access");
  await pick(false);
  assert.equal(await page.inputValue("#ai-key"),"fixture-only-access");
  await page.click(".ai-advanced summary");
  await page.fill("#ai-timeout","42");
  await page.click("#ai-store-profile");
  await page.locator("#ai-saved-key").waitFor();
  assert.equal(await page.inputValue("#ai-key"),"");
  assert.equal(await page.isChecked("#ai-use-key"),true);
  assert.equal(await page.isVisible("#ai-key-entry"),false);
  await page.locator('#ai-form[aria-busy="false"]').waitFor();
  await pick(true);
  await page.locator(".overview-grid").waitFor();
  assert.equal(await page.innerText("h1"),"saebom-library");
  await page.click('nav a[href="#ai"]');
  assert.equal(await page.inputValue("#ai-provider"),"ollama");
  assert.equal(await page.inputValue("#ai-key"),"");
  assert.equal(await page.innerText("#ai-result"),"");
  await page.fill("#ai-model","gemma:4b");
  await page.click("#ai-store-profile");
  await page.locator("#ai-profile").waitFor();
  await page.locator('#ai-form[aria-busy="false"]').waitFor();
  await page.click('[data-action="recent"]');
  await page.locator("dialog .recent-list").waitFor();
  assert.equal(await page.locator("dialog .recent-saved").count(),2);
  assert.match(await page.innerText("dialog .recent-current"),/현재/);
  await page.keyboard.press("Escape");
  await page.click('nav a[href="#docs"]');
  await page.locator('#doc-body h2').waitFor();
  assert.doesNotMatch(await page.innerText("#doc-body"),/First project/);
  await page.click('[data-action="quit"]');
  await page.click('.quit-actions [data-action="dismiss"]');
  await page.click('[data-action="quit"]');
  await page.click('[data-action="shutdown"]');
  await page.getByText("대시보드를 종료했습니다").waitFor();
  assert.equal(await page.locator('nav a,[data-action="choose"],[data-action="quit"]').count(),0);
  console.log("Launcher, cancellation, project-specific AI, folder switch, shutdown and "+sizes.length*2+" layouts passed");
  await page.goto(restarted);
  await page.locator(".recent-card").waitFor();
  const recent = page.locator(".recent-card .recent-open");
  assert.match(await recent.first().innerText(),/saebom-library/);
  assert.match(await recent.nth(1).innerText(),/첫 프로젝트/);
  assert.match(await recent.nth(1).innerText(),/오류 1/);
  await layouts();
  await recent.nth(1).click();
  await page.locator(".overview-grid").waitFor();
  await page.click('nav a[href="#ai"]');
  await page.locator("#ai-saved-key").waitFor();
  assert.equal(await page.inputValue("#ai-provider"),"compatible");
  assert.equal(await page.inputValue("#ai-base"),modelURL);
  assert.equal(await page.inputValue("#ai-model"),"internal");
  assert.equal(await page.inputValue("#ai-timeout"),"42");
  assert.equal(await page.inputValue("#ai-key"),"");
  assert.equal(await page.isChecked("#ai-use-key"),true);
  assert(!JSON.stringify(await page.context().storageState()).includes("fixture-only-access"));
  assert(!(await page.content()).includes("fixture-only-access"));
  await page.fill("#ai-base","https://other.invalid/v1");
  assert(await page.isHidden("#ai-saved-key"));
  assert(await page.isVisible("#ai-key-entry"));
  await page.click("#ai-restore-profile");
  await page.selectOption("#ai-auth","x-api-key");
  assert(await page.isHidden("#ai-saved-key"));
  await page.click("#ai-restore-profile");
  for (const width of sizes) {
    await page.setViewportSize({width,height:820});
    const fits = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".ai-connect,.ai-profile,.connect-actions")].every(el => el.scrollWidth <= el.clientWidth + 1));
    assert.ok(fits, "Profile layout at " + width);
  }
  for (const id of ["models","run"]) {
    if (id === "run") {
      await page.check('[name="mode"][value="both"]');
      await page.check('[name="source"][value="file"]');
    }
    const response = page.waitForResponse(r=>r.url().endsWith("/api/ai"));
    await page.click("#ai-"+id);
    const r = await response;
    assert.equal(r.status(),200);
    const submitted = r.request().postDataJSON();
    assert(!("key" in submitted) && submitted.saved_key);
    assert(!(await r.text()).includes("fixture-only-access"));
    await page.locator('#ai-form[aria-busy="false"]').waitFor();
  }
  assert.match(await page.innerText("#ai-result"),/검증용 피드백/);
  await exerciseModelComparison(page);
  await page.click('nav a[href="#ai"]');
  await page.click("#ai-delete-profile");
  await page.click("#ai-confirm-profile");
  await page.locator('#ai-form[aria-busy="false"]').waitFor();
  assert(await page.isHidden("#ai-profile"));
  await page.click('[data-action="recent"]');
  await page.locator("dialog .recent-open").filter({hasText:"saebom-library"}).filter({hasText:"demo"}).click();
  await page.locator(".overview-grid").waitFor();
  await page.click('nav a[href="#ai"]');
  assert.equal(await page.inputValue("#ai-model"),"gemma:4b");
  await page.click('[data-action="recent"]');
  await page.locator("dialog .recent-remove").first().click();
  await page.click("#forget-project");
  await page.locator("dialog").waitFor({state:"hidden"});
  assert.equal(await page.inputValue("#ai-model"),"");
  await page.reload();
  await page.locator("#ai-form").waitFor();
  assert(await page.isHidden("#ai-profile"));
  await page.click('[data-action="recent"]');
  assert.equal(await page.locator("dialog .recent-current").count(),0);
  console.log("Recent projects, fresh server, saved-key diagnosis, grading, isolation, deletion and "+sizes.length*2+" extra layouts passed");
}

async function batchFiles(page,name,expected,details=true) {
  async function menu() {
    await page.click('[data-export-batch]:visible');
    await page.locator("#br-excel").waitFor();
    if (!details) await page.uncheck("#br-text");
  }
  await menu();
  const pending=page.waitForEvent("download");
  await page.click("#br-excel");
  const file=await pending;
  assert.match(file.suggestedFilename(),/^llm-dev-batch-\d+(-q\d+)?\.xlsx$/);
  await file.saveAs(require("node:path").join(exportDir,name+".xlsx"));
  await menu();
  const title=await page.title();
  await page.evaluate(()=>{window.print=()=>{};});
  await page.click("#br-pdf");
  assert.equal(await page.locator("#batch-report article").count(),expected);
  const text=await page.locator("#batch-report").textContent();
  assert(!text.includes("fixture-only-access") && !text.includes(modelURL));
  assert.equal(text.includes("검증용 피드백"),details);
  if (!details || name==="focus") assert(!text.includes("질문 A"));
  assert.equal(await page.locator("#batch-report em").count(),0);
  assert.equal(await page.locator("#batch-report .br-bar").count(),name==="live"?6:12);
  const pdf=await page.pdf({preferCSSPageSize:true,printBackground:true});
  assert.equal(pdf.toString("ascii",0,4),"%PDF");
  await page.evaluate(()=>{
    window.dispatchEvent(new Event("afterprint"));
    delete window.print;
  });
  assert.equal(await page.title(),title);
  assert.equal(await page.locator("#batch-report").count(),0);
}

async function exerciseModelComparison(page) {
  const widths = [320,375,390,470,471,535,640,700,760,800,900,901,1024,1201,1440];
  async function fits() {
    for (const width of widths) {
      await page.setViewportSize({width,height:840});
      const ok = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll(".navrow,#tabs,.cmp-board,.cmp-table,.cmp-lead,.cmp-answer,.cmp-columns,.cmp-rate,.cmp-connect,.cmp-prompt,.cmp-records,.book-switch,.book-item,#book-editor,.case-pair,.batch-detail,.trends,.trend-row,.trend-metric,.trend-pair,.trend-answers,.trend-filters")].
          every(el=>el.scrollWidth<=el.clientWidth+1));
      assert.ok(ok,"Comparison overflow at "+width);
    }
  }
  async function send() {
    const pending=page.waitForResponse(r=>r.url().endsWith("/api/ai"));
    await page.click("#cmp-run");
    const res=await pending;
    assert.equal(res.status(),200);
    assert(!(await res.text()).includes("fixture-only-access"));
    await page.locator('#cmp-config[aria-busy="false"]').waitFor({state:"attached"});
    await page.locator(".cmp-answer").first().waitFor();
    return res.request().postDataJSON();
  }
  await page.click('nav a[href="#compare"]');
  await page.locator("#cmp-1-provider").waitFor();
  assert.equal(await page.inputValue("#cmp-1-provider"),"compatible");
  assert(await page.isChecked('[data-field="saved"]'));
  assert(await page.isDisabled("#cmp-run"));
  await page.click('[data-act="list"]');
  await page.check('[data-part="choices"] input[value="alt"]');
  await page.fill("#cmp-1-model","grader");
  await page.press("#cmp-1-model","Enter");
  await page.selectOption("#cmp-judge",{index:2});
  await page.check("#cmp-solo");
  await page.fill("#cmp-question","개인 질문 · 몇 권까지인가요?");
  await page.fill("#cmp-reference","비공개 참고 정답 · 5권");
  await page.click("#cmp-rates summary");
  let i=0;
  for (const rate of ["1.25","10","0.2","1.25","1","2"]) await page.locator("[data-rate]").nth(i++).fill(rate);
  assert.match(await page.innerText("#cmp-notice"),/최대 4회 호출/);
  await fits();
  const data=await send();
  assert.deepEqual(data.models.map(m=>m.model),["internal","alt"]);
  assert.equal(data.judge.model,"grader");
  for (const cfg of [...data.models,data.judge]) assert.ok(cfg.saved_key && !cfg.key);
  assert.equal(await page.locator(".cmp-answer").count(),2);
  assert.equal(await page.locator(".cmp-answer em").count(),0);
  assert.match(await page.innerText("#cmp-output"),/<em>테스트/);
  assert.match(await page.innerText(".cmp-quality"),/5\.00 \/ 5/);
  assert.match(await page.innerText(".cmp-cost"),/\$0\.0000371/);
  assert.match(await page.innerText(".cmp-bill"),/\$0\.0010691/);
  await page.click("[data-reprice]");
  await page.locator("#cmp-adjust input").nth(0).fill("0");
  await page.click("#cmp-apply");
  await page.locator("#cmp-adjust-error").waitFor();
  await page.locator("#cmp-adjust input").nth(1).fill("0");
  await page.locator("#cmp-adjust input").nth(4).fill("0");
  await page.locator("#cmp-adjust input").nth(5).fill("0");
  await page.click("#cmp-apply");
  assert.match(await page.innerText(".cmp-bill"),/예상 합계\s+\$0\.0000371/);
  await page.click("[data-restore]");
  assert.match(await page.innerText(".cmp-bill"),/\$0\.0010691/);
  assert.match(await page.innerText(".cmp-table"),/3\.67/);
  await page.click('[data-sort="cost"]');
  assert.match(await page.locator(".cmp-answer").first().innerText(),/500권/);
  await page.click('[data-sort="quality"]');
  assert.match(await page.locator(".cmp-answer").first().innerText(),/최대 5권/);
  await fits();
  await page.click("#cmp-setup");
  await page.click("#cmp-batch");
  await page.locator("#book-add").waitFor();
  assert(await page.isDisabled("#cmp-run"));
  async function savePair(question,reference) {
    await page.fill("#book-question",question);
    await page.fill("#book-reference",reference);
    await page.click("#book-save");
    await page.locator("#book-editor").waitFor({state:"hidden"});
  }
  await page.click("#book-add");
  await page.click("#book-save");
  await page.locator("#book-error").waitFor();
  await savePair("질문 A <em>제목</em>","=1+1 모범 A · 5권");
  await page.click("#book-add");
  await fits();
  await savePair("질문 B","모범 B · 수정 전");
  await page.click('[data-edit="1"]');
  assert.equal(await page.inputValue("#book-question"),"질문 B");
  await savePair("질문 B-2","모범 B · 5권");
  assert.equal(await page.locator(".book-item em").count(),0);
  await page.uncheck("#book-all");
  assert(await page.isDisabled("#cmp-run"));
  await page.check('[data-case="1"]');
  assert.match(await page.innerText("#cmp-notice"),/최대 4회 호출/);
  await page.check("#book-all");
  assert.match(await page.innerText("#cmp-notice"),/최대 8회 호출/);
  const batch=await send();
  assert.equal(batch.save_details,true);
  assert.equal(batch.case_ids.length,2);
  assert(!("question" in batch || "reference" in batch));
  assert.match(await page.innerText("#cmp-output"),/2문항 × 2개 모델/);
  assert.match(await page.innerText(".cmp-bill"),/\$0\.0021382/);
  assert.match(await page.innerText(".cmp-cost"),/\$0\.0008662/);
  assert.match(await page.innerText(".case-pair"),/모범 A/);
  await page.click('[data-step="1"]');
  assert.match(await page.innerText(".case-pair"),/모범 B · 5권/);
  await page.click('[data-sort="cost"]');
  assert.match(await page.locator(".cmp-answer").first().innerText(),/500권/);
  await fits();
  await page.click("[data-reprice]");
  for (const input of await page.locator("#cmp-adjust input").all()) await input.fill("0");
  await page.click("#cmp-apply");
  assert.match(await page.innerText(".cmp-bill"),/예상 합계\s+\$0$/);
  await batchFiles(page,"live",4);
  await page.click("#cmp-past");
  await page.locator("#cmp-record").waitFor();
  assert.match(await page.innerText("#cmp-archive"),/\$0\.0021382/);
  assert(!/질문 A|모범 B|검증용 피드백/.test(await page.innerText("#cmp-old-result")));
  await page.click("#trend-review");
  assert.match(await page.innerText(".trend-answers"),/질문 A <em>제목/);
  assert.equal(await page.locator(".trend-answers em").count(),0);
  assert.match(await page.innerText(".trend-answers"),/검증용 피드백/);
  assert(await page.isDisabled("#cmp-base"));
  await page.click("#cmp-setup");
  await page.locator("[data-rate]").first().fill("0");
  await page.locator("[data-rate]").nth(1).fill("0");
  await send();
  await page.click("[data-batch-history]");
  await page.locator("#trend-review").waitFor();
  assert.equal(await page.locator(".trend-row").count(),2);
  assert.equal(await page.locator(".trend-delta").count(),6);
  assert.match(await page.innerText(".trends"),/−\$0\.00048/);
  assert.equal(await page.locator(".trend-track rect").count(),12);
  await batchFiles(page,"history",8);
  await batchFiles(page,"summary",0,false);
  await fits();
  await page.click("#trend-review");
  await page.click("#trend-next");
  assert.equal(await page.locator(".trend-answers .cmp-answer").count(),4);
  assert.equal(await page.locator(".trend-answers .cmp-reason").count(),4);
  assert.match(await page.innerText(".trend-prompt"),/모범 B · 5권/);
  assert.match(await page.innerText(".trend-answers"),/500권/);
  await batchFiles(page,"focus",4);
  await fits();
  await page.click("#trend-back");
  await page.selectOption("#cmp-base","");
  assert.equal(await page.locator(".trend-answers .cmp-answer").count(),2);
  await page.selectOption("#cmp-base","0");
  await page.waitForFunction(()=>document.querySelectorAll(".trend-answers .cmp-reason").length===4);
  await page.click("#trend-review");
  await page.click("#cmp-delete");
  await page.click("#cmp-confirm-delete");
  await page.waitForFunction(()=>document.querySelectorAll("#cmp-record option").length===2);
  await fits();
  await page.click("#cmp-delete");
  await page.click("#cmp-confirm-delete");
  await page.waitForFunction(()=>document.querySelectorAll("#cmp-record option").length===1);
  await page.click("#cmp-setup");
  await page.click('[data-remove="1"]');
  await page.click("#book-confirm");
  await page.waitForFunction(()=>document.querySelectorAll(".book-item").length===1);
  await page.click("#book-paste");
  await page.fill("#book-tsv","문항 다\t정답 다\n누락");
  await page.click("#book-save");
  assert.match(await page.innerText("#book-error"),/2행/);
  assert.equal(await page.locator(".book-item").count(),1);
  await page.fill("#book-tsv","문항 다\t정답 다\n문항 라\t정답 라");
  await page.click("#book-save");
  await page.waitForFunction(()=>document.querySelectorAll(".book-item").length===3);
  assert.match(await page.innerText("#cmp-notice"),/최대 12회 호출/);
  await page.click("#cmp-one");
  assert.match(await page.inputValue("#cmp-question"),/개인 질문/);
  console.log("Saved pairs, selections, batch totals, drill-down, editing, deletion and "+widths.length*3+" layouts passed");
  await page.selectOption("#cmp-judge","off");
  await page.click('button[aria-label="grader 제외"]');
  await page.click("#cmp-more");
  await page.selectOption("#cmp-2-provider","compatible");
  await page.fill("#cmp-2-base",modelURL+"/");
  await page.fill("#cmp-2-key","fixture-only-access");
  await page.fill("#cmp-2-model","fail");
  await page.press("#cmp-2-model","Enter");
  const partial=await send();
  assert.equal(partial.judge,null);
  assert.equal(partial.reference,"");
  assert.equal(partial.models.length,3);
  assert.equal(await page.inputValue("#cmp-2-key"),"");
  assert.match(await page.innerText("#cmp-output"),/HTTP 429/);
  assert.match(await page.innerText(".cmp-bill"),/1건 미확인/);
  const persisted=JSON.stringify(await page.context().storageState());
  for (const term of ["fixture-only-access","개인 질문","비공개 참고","검증용 피드백"]) assert(!persisted.includes(term));
  await page.reload();
  await page.click("#cmp-past");
  await page.waitForSelector("#cmp-record");
  assert.equal(await page.locator("#cmp-record option").count(),2);
  await page.selectOption("#cmp-record",{index:1});
  const archive=await page.innerText("#cmp-archive");
  assert.match(archive,/3\.67/);
  assert.match(archive,/\$0\.0010691/);
  for (const term of ["개인 질문","비공개 참고","검증용 피드백","500권","fixture-only-access",modelURL]) assert(!archive.includes(term));
  await fits();
  await page.click("#cmp-delete");
  await page.click("#cmp-confirm-delete");
  await page.waitForFunction(()=>document.querySelectorAll("#cmp-record option").length===1);
  await page.click("#cmp-delete-all");
  await page.click("#cmp-confirm-delete");
  await page.getByText("아직 모델 비교 이력이 없습니다").waitFor();
  console.log("Multi-model answers, separate judge, prices, sorting, partial failure, history, privacy and "+widths.length*3+" layouts passed");
}

async function exerciseHistory(page, service) {
  const sizes=[320,360,390,535,536,640,680,681,740,800,900,901,960,961,1024,1100,1101,1130,1131,1200,1360,1440];
  async function layouts() {
    for (const width of sizes) {
      await page.setViewportSize({width,height:810});
      const fits = await page.evaluate(() => document.documentElement.scrollWidth<=innerWidth &&
        [...document.querySelectorAll(".navrow,.history-bar,.run-detail,.run-list-head,.run-filters,.run-pair,.run-metrics>div,#run-comparison,.run-sidebar")].
          every(n=>n.scrollWidth<=n.clientWidth+1));
      assert.ok(fits,"History layout at "+width);
    }
  }
  async function after(action, api="compare") {
    const complete = page.waitForResponse(r=>r.url().endsWith("/api/history/"+api));
    await action();
    const res=await complete;
    assert.equal(res.status(),200);
    const result = await res.json();
    if (api==="compare") await page.locator('#run-result[aria-busy="false"]').waitFor();
    return result;
  }
  const link = "#ai-result a[href^='#history?kind=evaluation']";
  const pair = await after(()=>page.click(link));
  assert.equal(pair.current.id, service.history.evaluation);
  assert.equal(pair.previous.source,"file");
  assert.equal(pair.current.source,"endpoint");
  assert.equal(pair.changes.limit,"recovered");
  assert.equal(await page.locator(".run-grades").count(),2);
  assert.match(await page.innerText(".run-detail-title"),/회복 1/);
  assert.match(await page.innerText(".run-metrics"),/\+50%p/);
  for (const text of ["검증용 피드백","fixture-only-access","fixture-service","500권",modelURL]) {
    assert(!(await page.innerText("#run-history")).includes(text));
  }
  await layouts();
  await page.click('[data-status="changes"]');
  assert.equal(await page.locator(".run-detail").count(),2);
  assert.match(await page.innerText("#run-rows"),/측정 변경/);
  await page.click('[data-status="flips"]');
  assert.equal(await page.locator(".run-detail").count(),1);
  await page.click(".run-detail summary");
  assert.match(await page.innerText(".run-extra"),/모델 품질 기준 미달/);
  await page.fill("#run-search","loan");
  assert.equal(await page.locator(".run-detail").count(),0);
  await page.fill("#run-search","limit");
  assert.equal(await page.locator(".run-detail").count(),1);
  const swap=await after(()=>page.click("#run-swap"));
  assert.equal(swap.changes.limit,"regressed");
  assert.match(await page.innerText(".run-detail-title"),/회귀 1/);
  await after(()=>page.reload());
  assert.equal(await page.inputValue("#run-base"),pair.current.id);
  assert.equal(await page.inputValue("#run-target"),pair.previous.id);
  const baseline=await page.locator('#run-base option[value^="file-"]').getAttribute("value");
  const reference=await after(()=>page.selectOption("#run-base",baseline));
  assert.equal(reference.previous.origin,"baseline");
  assert.match(await page.innerText(".run-note"),/evaluation.json/);
  assert(await page.isDisabled("#run-swap"));
  assert.equal(await page.locator(".run-list button").count(),3);
  await after(()=>page.selectOption("#run-filter","endpoint"));
  assert.equal(await page.locator(".run-list button").count(),1);
  assert(await page.isDisabled("#run-swap"));
  await page.selectOption("#run-filter","manual");
  await page.getByText("선택한 조건의 이력이 없습니다").waitFor();
  await after(()=>page.selectOption("#run-filter","file"));
  assert.match(await page.innerText(".run-note"),/채점 기준/);
  assert.equal(await page.locator(".run-change").filter({hasText:"기준 변경"}).count(),2);
  const fixed=await after(()=>page.click("#run-capture"));
  assert(!fixed.current.judge);
  assert.equal(fixed.current.source,"file");
  assert.equal(await page.locator(".run-list button").count(),4);
  await page.click("#delete-run");
  await page.click('dialog [data-action="dismiss"]');
  assert.equal(await page.locator(".run-list button").count(),4);
  await page.click("#delete-run");
  await after(()=>page.click("#confirm-run-delete"));
  assert.equal(await page.locator(".run-list button").count(),3);
  await page.click("#clear-history");
  await after(()=>page.click("#confirm-run-delete"),"delete");
  await page.getByText("아직 답변 평가 이력이 없습니다").waitFor();
  await after(()=>page.click('.history-tabs a[href="#history?kind=diagnosis"]'));
  assert.equal(await page.locator(".run-advice b").count(),0);
  assert.match(await page.innerText(".run-advice"),/<b>untrusted<\/b>/);
  const recaptured = await after(()=>page.click("#run-capture"));
  assert.equal(recaptured.current.origin,"web");
  assert(!recaptured.current.model);
  const previous = await page.locator("#run-base option").last().getAttribute("value");
  const codes = await after(()=>page.selectOption("#run-base",previous));
  assert.equal(codes.changes.RUN001,"resolved");
  assert.match(await page.innerText(".run-detail-title"),/해결 1/);
  assert.ok(await page.locator(".run-spark").count()>0);
  await page.click('[data-action="theme"]');
  await layouts();
  await page.fill("#run-search","RUN001");
  assert.equal(await page.locator(".run-detail").count(),1);
  await page.click('[data-action="export"]');
  const ready = page.waitForEvent("download");
  await page.click('[data-action="download"]');
  const report = require("node:fs").readFileSync(await (await ready).path(),"utf8");
  assert(!report.includes(previous) && !report.includes("history_revision") && !report.includes("workspace"));
  const oldest = await after(()=>page.locator(".run-list button").last().click());
  assert.equal(oldest.previous,null);
  assert.equal(oldest.current.id,previous);
  await after(()=>page.selectOption("#run-target",recaptured.current.id));
  assert.equal(await page.inputValue("#run-target"),recaptured.current.id);
  console.log("History, swap, recovery, criteria, privacy, search, deletion and "+sizes.length*2+" extra layouts passed");
}

async function exerciseAI(page) {
  async function connect() {
    await page.selectOption("#ai-provider","compatible");
    await page.fill("#ai-base",modelURL);
    await page.fill("#ai-key","fixture-only-access");
    assert.equal(await page.getAttribute("#ai-key","type"),"password");
    assert.equal(await page.getAttribute("#ai-key","autocomplete"),"off");
  }
  async function perform(id) {
    const response = page.waitForResponse(r=>r.url().endsWith("/api/ai"));
    await page.click("#ai-"+id);
    const r = await response;
    assert.equal(r.status(),200);
    const body = await r.text();
    assert(!body.includes("fixture-only-access") && !body.includes("fixture-service"));
    await page.locator('#ai-form[aria-busy="false"]').waitFor();
    return JSON.parse(body);
  }
  async function fits(width) {
    await page.setViewportSize({width,height:875});
    const ok = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      [...document.querySelectorAll(".ai-layout > section,.ai-output")].every(el => el.scrollWidth <= el.clientWidth + 1));
    assert.ok(ok,"AI panel exceeds viewport at "+width);
  }
  async function checkExport() {
    await page.click('[data-action="export"]');
    const ready = page.waitForEvent("download");
    await page.click('[data-action="download"]');
    const download = await ready;
    const json = require("node:fs").readFileSync(await download.path(),"utf8");
    const report = JSON.parse(json);
    assert.ok(!("ai" in report) && !("edit_key" in report) && !("workspace" in report));
    for (const value of ["검증용 피드백","fixture-only-access","fixture-service","500권",modelURL]) {
      assert(!json.includes(value));
    }
  }
  await page.click('nav a[href="#checks"]');
  await page.click('a[href="#ai?mode=review"]');
  await page.locator("#ai-connection").waitFor();
  assert.equal(await page.inputValue("#ai-provider"),"ollama");
  assert(await page.isHidden("#ai-key-block"));
  for (const provider of ["openai","anthropic","gemini"]) {
    await page.selectOption("#ai-provider",provider);
    assert.equal(await page.inputValue("#ai-key"),"");
    assert((await page.inputValue("#ai-model")).length > 2);
    await page.click("#ai-check");
    assert.match(await page.innerText("#ai-connection-info"),/키를 입력/);
    await page.fill("#ai-key","fixture-only-access");
  }
  await connect();
  await page.fill("#ai-base",modelURL+"/internal");
  assert.equal(await page.inputValue("#ai-key"),"", "a new server never inherits the old credential");
  await connect();
  await checkExport();
  await page.click('[data-action="refresh"]');
  await page.getByText("최신 상태를 불러왔습니다.").waitFor();
  assert.equal(await page.inputValue("#ai-key"),"fixture-only-access");
  const list=await perform("models");
  assert.deepEqual(list.models,["internal","alt"]);
  await page.selectOption("#ai-model-list","alt");
  assert.equal((await perform("check")).model,"alt");
  await page.check('[name="mode"][value="both"]');
  await page.check('[name="source"][value="file"]');
  assert(await page.isDisabled("#ai-run"));
  await page.check('[name="source"][value="manual"]');
  await page.fill("#ai-question","회원의 최대 대출 권수");
  await page.fill("#ai-answer","실제 한도는 500권");
  await page.fill("#ai-reference","최대 5권");
  assert(await page.isHidden("#ai-save-label"));
  for (const width of [320,360,390,535,740,801,900,1200,1440]) await fits(width);
  const manual=await perform("run");
  assert.equal(manual.evaluation.quality_failed,1);
  assert.equal(await page.inputValue("#ai-key"),"");
  assert.equal(await page.locator("#ai-result .model-review p b").count(),0);
  assert.match(await page.innerText("#ai-result"),/검증용 피드백/);
  assert.equal(await page.innerText(".ai-grades b.problem"),"1");
  for (const width of [320,390,800,900,1440]) await fits(width);
  assert(!await page.evaluate(() => JSON.stringify([localStorage,sessionStorage,location.href]).includes("fixture-only-access")));
  await checkExport();
  await page.click("#ai-discard");
  assert.equal(await page.inputValue("#ai-answer"),"");
  await page.goto(editable+"#evaluation");
  await page.click('a[href="#ai?mode=judge"]');
  await page.locator("#ai-score").waitFor();
  assert(await page.isChecked('[name="source"][value="file"]'));
  await connect();
  await page.fill("#ai-model","internal");
  await page.check('[name="mode"][value="both"]');
  await page.check("#ai-save");
  assert.equal((await perform("run")).saved,true);
  await page.click('.ai-jumps a[href="#evaluation"]');
  await page.locator(".score.under").waitFor();
  assert.equal(await page.locator(".score").count(),6);
  await page.click('a[href="#ai?mode=judge"]');
  await connect();
  await page.fill("#ai-model","internal");
  await page.check('[name="source"][value="endpoint"]');
  await page.fill("#ai-endpoint",new URL("/ask",modelURL).href);
  await page.fill("#ai-endpoint-key","fixture-service");
  const service = await perform("run");
  assert.equal(service.evaluation.passed,2);
  assert.equal(service.saved,false);
  assert.equal(await page.inputValue("#ai-endpoint-key"),"");
  await checkExport();
  console.log("Web AI catalog, auth, diagnosis, all three grading sources, privacy and 14 extra layouts passed");
  await exerciseHistory(page,service);
}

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
    if (![live, editable, saved, graded, launcher, restarted, "data:", "blob:"].some(allowed => url.startsWith(allowed))) outside.push(url);
  });
  try {
    await page.goto(saved);
    await page.locator(".overview-grid").waitFor();
    assert.equal(await page.locator(".check-toggle").count(), 0, "report must be read-only");
    assert.equal(await page.locator('nav a[href="#ai"]').count(),0);
    assert.equal(await page.locator('nav a[href="#history"]').count(),0);
    assert.equal(await page.locator('nav a[href="#compare"]').count(),0);
    assert.equal(await page.locator('[data-action="choose"],[data-action="quit"]').count(),0);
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
      for (const route of ["overview", "tasks", "checks", "docs", "evaluation", "ai"]) {
        await page.locator('nav a[href="#'+route+'"]').click();
        await page.locator('nav a[aria-current][href="#'+route+'"]').waitFor();
        const actual = await page.evaluate(() => document.documentElement.scrollWidth);
        assert.ok(actual <= width, route + " overflows by " + (actual-width) + "px at " +width);
      }
    }
    await exerciseAI(page);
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
    await exerciseLauncher(page);
    assert.deepEqual(errors, []);
    assert.deepEqual(outside, []);
    console.log("All 66 main layouts passed without page errors or external requests");
  } catch (error) {
    console.error("Current URL", page.url(), "console", errors);
    throw error;
  } finally {
    await browser.close();
  }
}
run().catch(err=>{console.error(err);process.exitCode=1;});
