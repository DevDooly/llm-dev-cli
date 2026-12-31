"use strict";

// This script is intentionally absent from standalone reports. Keep history out of snapshots.
const webHistory = (() => {
  const types = {diagnosis:"프로젝트 진단", evaluation:"답변 평가"};
  const sources = {manual:"직접 입력", endpoint:"로컬 API", file:"응답 파일"};
  const outcomes = {
    new:["error","새 문제"], resolved:["pass","해결"], worse:["error","악화"], better:["pass","개선"],
    regressed:["error","회귀"], recovered:["pass","회복"], same:["skip","동일"], changed:["info","변경"],
    scope:["info","범위 변경"], added:["info","추가"], removed:["skip","제외"],
    case:["warning","사례 변경"], criteria:["warning","기준 변경"], metrics:["info","측정 변경"]
  };
  const priorities = ["regressed","new","worse","recovered","resolved","better","changed","added","removed","case","criteria","scope","metrics","same"];
  const body = () => '<div id="run-history"><div class="panel initial" role="status">실행 이력을 불러오고 있습니다…</div></div>';
  const providers = {compatible:"호환 API",openai:"OpenAI",anthropic:"Anthropic",gemini:"Gemini",ollama:"Ollama"};
  const date = stamp => {
    const d = new Date(stamp), pad = n => String(n).padStart(2,"0");
    return `${d.getFullYear()}.${pad(d.getMonth()+1)}.${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  };
  const source = r => {
    if (r.origin === "legacy") return "이전 버전 요약";
    if (r.source) return sources[r.source] + (r.judge ? " · " + r.judge.model : " · 고정 조건");
    return r.model ? "AI 진단 · " + r.model : r.origin === "open" ? "프로젝트 열기" : "코드 진단";
  };
  const title = r => `${r.origin==="baseline"?"프로젝트 기준 파일 · ":""}${date(r.at)} · ${source(r)}${r.origin === "cli" ? " · CLI" : ""}`;
  const result = r => r.counts ? `오류 ${r.counts.error} · 경고 ${r.counts.warning}` :
    `${r.percent}% 통과 · ${r.passed}/${r.total}건`;
  const label = r => `${title(r)} · ${result(r)}`;
  const delta = n => (n>0 ? "+" : "") + String(Number(n.toFixed(2)));
  const errorText = e => e instanceof TypeError ? "서버 연결을 확인한 뒤 다시 시도하세요." : e.message;

  function spark(values) {
    if (values.length < 3 || values.some(n=>!Number.isFinite(n))) return "";
    const low = Math.min(...values), high = Math.max(...values);
    const y = n => high === low ? 13 : 23 - (n-low)*20/(high-low);
    const points = values.map((n,i)=>`${2+i*96/(values.length-1)},${y(n)}`).join(" ");
    return `<svg class="run-spark" viewBox="0 0 100 26" role="img" aria-label="같은 조건의 최근 ${values.length}회 추이">
      <title>${esc(values.join(" → "))}</title>
      <polygon points="2,26 ${points} 98,26" fill="currentColor" opacity=".10"/>
      <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="98" cy="${y(values.at(-1))}" r="2" fill="currentColor"/></svg>`;
  }
  function metrics(pair, recent) {
    const {current:a, previous:b} = pair;
    const diagnostic = Boolean(a.counts);
    const fields = diagnostic ? [
      ["오류",r=>r.counts.error,-1],["경고",r=>r.counts.warning,-1],
      ["통과 규칙",r=>r.counts.pass,1],["검사 파일",r=>r.files,0]
    ] : [
      ["통과율",r=>r.percent,1,"%"],
      ...(a.judge || b?.judge ? qualityKeys.map(([k,name])=>[name,r=>r.means?.[k],1,"점"]) :
       [["통과 사례",r=>r.passed,1],["실패 사례",r=>r.total-r.passed,-1],["p95 지연",r=>r.p95_ms,-1,"ms"]])
    ];
    return `<div class="run-metrics">${fields.map(([name,get,direction,unit=""])=>{
      const now = get(a), was = b && get(b);
      const diff = now == null || was == null ? null : now-was;
      const color = diff && !pair.notes.length ? diff*direction : 0;
      const tone = color > 0 ? "positive" : color < 0 ? "negative" : "";
      return `<div><span>${name}</span><div class="run-value"><strong>${esc(now ?? "—")}${now == null ? "" : `<small>${unit}</small>`}</strong>
        ${diff !== null ? `<b class="run-delta ${tone}">${diff===0?"동일":delta(diff)+(unit==="%"?"%p":unit)}</b>` : ""}
        </div><div class="run-baseline">${b?`기준 ${esc(was ?? "—")}${was==null?"":unit}`:"첫 기록"}${spark(recent.map(get))}</div></div>`;
    }).join("")}</div>`;
  }
  function description(r) {
    if (r.origin==="legacy") return "저장된 파일 수와 규칙 집계";
    const provider = r.provider || r.judge?.provider;
    return [
      providers[provider] || provider,
      r.counts ? `${r.fail_on==="warning"?"경고":"오류"}부터 실패 처리` : `기준 ${r.min_pass}% · ${r.passed}/${r.total}건 통과`,
      r.judge && `${r.graded}건 채점 · ${r.judge.min_score}점 이상`,
      r.blocked_regressions!=null && `회귀 금지 · 새 실패 ${r.blocked_regressions}건`,
      r.p95_ms != null && `p95 ${r.p95_ms} ms`,
      r.cost_usd != null && "$" + r.cost_usd,
      r.fallbacks && `대체 응답 ${r.fallbacks}건`
    ].filter(Boolean).join(" · ");
  }
  function reviewText(r, name) {
    if (!r?.review) return "";
    const a = r.review;
    return `<article><strong>${name} · ${esc(r.model)}</strong>
      <p>${esc(a.summary)}</p>${a.actions.map(x=>`<p><code>${esc(x.rule)}</code> ${esc(x.action)}</p>`).join("")}</article>`;
  }
  function summaries(pair, reference) {
    const a = pair.current, b = pair.previous;
    const notes = [...pair.notes];
    if (b?.origin==="baseline") notes.unshift("프로젝트의 .llm-dev/evaluation.json과 비교 중입니다. 이 파일에 저장되지 않은 최소 통과율은 현재 프로젝트 설정을 적용했습니다.");
    if (!b) notes.push(reference ? "기준 실행에서 프로젝트에 저장한 평가 파일을 선택해 비교할 수 있습니다." :
      a.origin==="legacy" ? "이전 버전에서 가져온 요약입니다. 새로 진단하면 규칙별 결과도 남습니다." :
      "이 실행보다 앞선 기록이 없습니다. 기록이 두 건 이상이면 기준 실행을 직접 선택할 수 있습니다.");
    const warning = notes.length ? `<div class="run-note${pair.notes.length?" caution":""}">${icon("info",16)}<div>${notes.map(s=>`<p>${esc(s)}</p>`).join("")}</div></div>` : "";
    const advice = (a.review || b?.review) ? `<details class="run-advice" open><summary>${icon("spark",16)}AI 진단 제안 ${icon("down",16)}</summary>
      <div>${reviewText(b,"기준")}${reviewText(a,"비교")}</div></details>` : "";
    return warning + advice;
  }
  function cell(item, key) {
    if (!item) return '<span class="muted">—</span>';
    if (item.state) return `${tag(item.state)}${item.count ? `<small>${esc(item.count)}건</small>` : ""}`;
    if (key) return `<span class="grade-digit">${esc(item.scores?.[key] ?? "—")}</span>`;
    return item.failures.length ? tag("error","실패") : tag("pass","통과");
  }
  function extra(item) {
    if (!item) return "—";
    if (item.state) return [item.message, item.hint].filter(Boolean).join(" ");
    return [
      ...item.failures.map(reason=>data.reasons[reason] || reason),
      item.mode, item.latency_ms == null ? "" : item.latency_ms + " ms",
      item.tokens == null ? "" : item.tokens + " 토큰", item.cost_usd == null ? "" : "$" + item.cost_usd
    ].filter(Boolean).join(" · ") || "추가 측정값 없음";
  }
  function detailRow({id,old,row,status}, pair) {
    const diagnostic = Boolean(pair.current.counts), scored = !diagnostic && (pair.previous?.judge || pair.current.judge);
    const single = !pair.previous;
    const change = status ? tag(...outcomes[status]) : "";
    const name = diagnostic ? (row || old).name : id==="manual" && (pair.current.source==="manual" || pair.previous?.source==="manual") ? "직접 입력" : id;
    const quality = scored ? `<div class="run-grades">${qualityKeys.map(([key,label])=>`<span>${label}
        ${single ? "" : `${cell(old,key)}${icon("right",11)}`}${cell(row,key)}</span>`).join("")}</div>` : "";
    return `<details class="run-detail">
      <summary><span class="run-id">${diagnostic ? `<code>${esc(id)}</code>` : ""}<b>${esc(name)}</b></span>
        <span class="run-outcome">${single ? "" : `${cell(old)}${icon("right",14)}`}${cell(row)}</span>
        <span class="run-change">${change}${icon("down",15)}</span>${quality}</summary>
      <div class="run-extra">${single ? "" : `<p><b>기준</b>${esc(extra(old))}</p>`}
        <p><b>${single?"결과":"비교"}</b>${esc(extra(row))}</p></div></details>`;
  }
  function rows(pair) {
    const key = pair.current.counts ? "checks" : "rows";
    const old = new Map((pair.previous?.[key] || []).map(x=>[x.id,x]));
    const latest = new Map(pair.current[key].map(x=>[x.id,x]));
    return Array.from(new Set([...latest.keys(),...old.keys()]), id=>({
      id, old:old.get(id), row:latest.get(id), status:Object.hasOwn(pair.changes,id) ? pair.changes[id] : ""
    })).sort((a,b)=>priorities.indexOf(a.status)-priorities.indexOf(b.status));
  }
  function detailPanel(pair, items) {
    const diagnostic = Boolean(pair.current.counts);
    const count = status=>items.filter(r=>r.status===status).length;
    const changes = items.filter(r=>r.status && r.status!=="same").length;
    const tags = diagnostic ? [["new","새 문제"],["resolved","해결"]] : [["regressed","회귀"],["recovered","회복"]];
    if (!items.length) return "";
    return `<section class="run-details">
      <div class="run-detail-title"><h2>${diagnostic?"규칙별 결과":"사례별 결과"}</h2>
        ${Object.keys(pair.changes).length ? tags.map(([key,name])=>tag(count(key)?outcomes[key][0]:"skip",`${name} ${count(key)}`)).join("") : ""}</div>
      <div class="run-filters">
        <div class="chips"><button data-status="all" aria-pressed="true">전체 ${items.length}</button>
        ${Object.keys(pair.changes).length ? `<button data-status="changes" aria-pressed="false">변경 ${changes}</button>` : ""}
        ${!diagnostic && count("regressed")+count("recovered") ? `<button data-status="flips" aria-pressed="false">회귀·회복 ${count("regressed")+count("recovered")}</button>` : ""}</div>
        <label>${icon("search",15)}<input type="search" id="run-search" autocomplete="off" maxlength="100"
          placeholder="${diagnostic?"규칙 검색":"사례 ID 검색"}" aria-label="${diagnostic?"규칙 검색":"사례 ID 검색"}"></label>
      </div>
      <div id="run-rows"></div>
    </section>`;
  }

  function mount(params) {
    const root = $("run-history"), workspace = data.workspace;
    const kind = params.get("kind")==="evaluation" ? "evaluation" : "diagnosis";
    const diagnostic = kind==="diagnosis";
    let index, runs, target, baseline, reference, seq = 0, pending = false;
    let filter = params.get("filter") || "all";
    const options = diagnostic ? {all:"모든 진단", ai:"AI 진단", static:"코드 진단"} :
      {all:"모든 평가", ai:"AI 채점", static:"고정 조건", ...sources};
    if (!Object.hasOwn(options,filter)) filter="all";
    const live = () => root.isConnected && workspace.session===data?.workspace?.session;
    const post = (action, payload={})=>request("/api/history/"+action,{
      method:"POST",headers:{"Content-Type":"application/json","X-LLM-Dev":workspace.session},
      body:JSON.stringify({project:workspace.current_id,...payload})
    });
    const fail = e => {
      if (!live()) return;
      root.innerHTML=`<section class="panel">${empty("이력을 불러올 수 없습니다",errorText(e))}
        <button class="secondary" id="history-retry">${icon("reload",16)}다시 시도</button></section>`;
      $("history-retry").onclick=()=>load();
    };
    function move(run, base) {
      const query=new URLSearchParams({kind,filter});
      if (run) query.set("run",run.id);
      if (base) query.set("base",base.id);
      history.replaceState(null,"",location.pathname+"#history?"+query);
    }
    function controls() {
      const rating = data.ai.cases && data.ai.predictions;
      return `<div class="history-bar">
        <div class="history-tabs">${Object.entries(types).map(([key,name])=>
          `<a href="#history?kind=${key}" ${key===kind?'aria-current="page"':""}>${icon(key==="diagnosis"?"pulse":"chart",17)}
            ${name}<span>${index[key].length}</span></a>`).join("")}</div>
        <div class="run-links">
          <a class="secondary" href="#compare?history">${icon("swap",15)}모델 비교 이력</a>
          ${diagnostic || rating ? `<button class="secondary" id="run-capture">${icon(diagnostic?"reload":"file",16)}
            ${diagnostic?"다시 진단":"응답 파일 평가"}</button>` : ""}
          <a class="primary" href="#ai?mode=${diagnostic?"review":"judge"}">${icon("spark",16)}${diagnostic?"AI 진단":"AI 답변 평가"}</a>
        </div>
      </div>`;
    }
    function sidebar() {
      return `<aside class="panel run-sidebar">
        <div class="run-list-head"><h2>실행 목록</h2>
          <select id="run-filter" aria-label="이력 필터">${Object.entries(options).map(([value,name])=>
            `<option value="${value}" ${filter===value?"selected":""}>${name}</option>`).join("")}</select>
        </div>
        <div class="run-list" role="group" aria-label="비교 실행 선택">${runs.map(r=>
          `<button data-target="${esc(r.id)}" aria-label="${esc(label(r))}">
            <span class="run-time"><time>${date(r.at)}</time><small></small></span>
            <span class="run-source">${esc(source(r))}${r.origin==="cli"?" · CLI":""}</span>
            <span class="run-status">${icon(r.ok===true?"pass":r.ok===false?"error":"history",14)}${esc(result(r))}</span>
          </button>`).join("") || '<p class="foot-note">해당하는 실행이 없습니다.</p>'}</div>
        <div class="run-list-foot"><span>종류별 최신 ${index.limit}회 보관</span>
          ${index[kind].length ? `<button id="clear-history">${icon("trash",14)}${diagnostic?"진단":"평가"} 이력 삭제</button>` : ""}
        </div></aside>`;
    }
    function dropdown(id, r, name) {
      const choices = (id==="run-base" ? runs.filter(x=>x.id!==target.id) : runs);
      if (id==="run-base" && reference) choices.unshift(reference);
      return `<div class="run-pick">
        <label for="${id}">${name}${r?.ok!=null ? tag(r.ok?"pass":"error",r.ok?"통과":"미달") : ""}</label>
        <select id="${id}" ${choices.length ? "" : "disabled"} title="${r?esc(label(r)):""}">
          ${!r ? '<option value="" selected>기준 실행 선택</option>' : ""}
          ${choices.map(item=>`<option value="${esc(item.id)}" ${item.id===r?.id?"selected":""}>${esc(label(item))}</option>`).join("")}
        </select>
        <span>${r ? esc(description(r)) : choices.length?"다른 기록을 기준으로 선택하세요.":"실행을 하나 더 기록하면 비교할 수 있습니다."}</span>
      </div>`;
    }
    function selector() {
      return `<div class="run-pair">
        ${dropdown("run-base",baseline,"기준 실행")}
        <button class="square bordered" id="run-swap" title="두 실행 바꾸기" aria-label="두 실행 바꾸기"
          ${baseline && baseline!==reference?"":"disabled"}>${icon("swap",17)}</button>
        ${dropdown("run-target",target,"비교 실행")}
      </div><div id="run-result" aria-live="polite" aria-busy="true"><p class="foot-note">결과를 불러오고 있습니다…</p></div>`;
    }
    function show(pair) {
      const items = rows(pair);
      const recent = runs.slice(runs.indexOf(target)).filter(r=>r.group===target.group).slice(0,10).reverse();
      const panel = $("run-result");
      panel.innerHTML=metrics(pair,recent)+summaries(pair,reference)+detailPanel(pair,items)+
        `<div class="run-bottom"><span>${esc(title(pair.current))} · v${esc(pair.current.version)}</span>
        <button id="delete-run">${icon("trash",14)}이 실행 삭제</button></div>`;
      panel.setAttribute("aria-busy","false");
      $("delete-run").onclick=()=>confirmDelete(false);
      if (!items.length) return;
      let status="all", limit=30;
      function display() {
        const query=$("run-search").value.toLocaleLowerCase().trim();
        const matches=item=>status==="all" || (status==="changes" ? item.status!=="same" :
          item.status==="regressed" || item.status==="recovered");
        const hits=items.filter(item=>matches(item) &&
          [item.id,item.old?.name,item.row?.name,item.status?outcomes[item.status][1]:""].some(v=>v?.toLocaleLowerCase().includes(query)));
        $("run-rows").innerHTML=(hits.slice(0,limit).map(item=>detailRow(item,pair)).join("") ||
          '<p class="foot-note">조건에 맞는 항목이 없습니다.</p>')+
          (hits.length>limit?`<button class="secondary" id="more-runs">더 보기 · ${hits.length-limit}건 남음</button>`:"");
        if ($("more-runs")) $("more-runs").onclick=()=>{limit+=30;display();};
      }
      root.querySelectorAll("[data-status]").forEach(btn=>btn.onclick=()=>{
        status=btn.dataset.status;
        root.querySelectorAll("[data-status]").forEach(b=>b.setAttribute("aria-pressed",String(b===btn)));
        limit=30;
        display();
      });
      $("run-search").oninput=()=>{limit=30;display();};
      display();
    }
    async function select(item, baseId) {
      const stamp=++seq;
      target=item;
      const older=runs.slice(runs.indexOf(item)+1);
      baseline=reference && baseId===reference.id ? reference : runs.find(x=>x.id===baseId && x.id!==item.id) ||
        older.find(x=>x.group===item.group) || older[0];
      move(target,baseline);
      root.querySelectorAll("[data-target]").forEach(btn=>{
        const selected=btn.dataset.target===target.id, base=btn.dataset.target===baseline?.id;
        btn.setAttribute("aria-pressed",String(selected));
        btn.classList.toggle("baseline",base);
        btn.querySelector("small").textContent=selected?"비교":base?"기준":"";
      });
      const selected=root.querySelector('[data-target][aria-pressed="true"]');
      const box=selected.parentElement, bounds=box.getBoundingClientRect(), pos=selected.getBoundingClientRect();
      if (pos.bottom>bounds.bottom) box.scrollTop+=pos.bottom-bounds.bottom;
      if (pos.top<bounds.top) box.scrollTop-=bounds.top-pos.top;
      $("run-comparison").innerHTML=selector();
      $("run-base").onchange=e=>select(target,e.target.value);
      $("run-target").onchange=e=>select(runs.find(r=>r.id===e.target.value),baseline?.id);
      $("run-swap").onclick=()=>select(baseline,target.id);
      try {
        const pair=await post("compare",{current:target.id,previous:baseline?.id || ""});
        if (live() && stamp===seq) show(pair);
      } catch (e) { if (stamp===seq) fail(e); }
    }
    function render(runId, baseId) {
      const chosen=r=>diagnostic?r.model:r.judge;
      const included=r=>filter==="all" || (filter==="ai" && chosen(r)) ||
        (filter==="static" && !chosen(r)) || filter===r.source;
      runs=index[kind].filter(included);
      reference=!diagnostic && index.baseline && included(index.baseline) ? index.baseline : null;
      root.innerHTML=controls()+`<div class="history-layout">${sidebar()}
        <section class="panel" id="run-comparison" aria-label="실행 결과 비교"></section></div>
        <p class="foot-note run-privacy">${icon("lock",14)}이 컴퓨터의 사용자 계정에만 보관합니다. 질문과 답변 원문, 채점 사유, API 키는 진단·평가 이력에 포함되지 않습니다.</p>`;
      $("run-filter").onchange=e=>{filter=e.target.value;render();};
      if ($("run-capture")) $("run-capture").onclick=()=>change(diagnostic?"diagnose":"evaluate");
      if ($("clear-history")) $("clear-history").onclick=()=>confirmDelete(true);
      if (runs.length) {
        root.querySelectorAll("[data-target]").forEach((btn,i)=>btn.onclick=()=>select(runs[i]));
        select(runs.find(r=>r.id===runId) || runs[0],baseId);
      } else {
        ++seq;
        move();
        $("run-comparison").innerHTML=empty(index[kind].length?"선택한 조건의 이력이 없습니다":`아직 ${types[kind]} 이력이 없습니다`,
          index[kind].length ? "실행 목록에서 다른 조건을 선택하세요." : diagnostic ?
          "다시 진단을 누르면 모델 호출 없이 현재 코드를 검사합니다." :
          "AI 답변 평가를 실행하거나 evals/cases.jsonl과 evals/predictions.jsonl을 준비해서 응답 파일을 평가하세요.");
      }
    }
    async function change(action, ids) {
      if (!live() || pending || switching || saving) return;
      if (loading) return notify("새로고침이 끝나면 다시 시도하세요.");
      if (webAI.busy()) return notify("AI 실행을 마친 뒤 다시 시도하세요.");
      pending=true;
      saving=true;
      root.setAttribute("aria-busy","true");
      try {
        const saved=await post(action, ids?{kind,ids}:{});
        if (!live()) return;
        filter="all";
        // The updated history revision reloads the list exactly once in refresh().
        move(ids ? null : {id:saved[kind]});
        notify(ids?`이력 ${ids.length}건을 삭제했습니다.`:"새 결과를 이력에 기록했습니다.");
      } catch (e) {
        if (live()) notify(errorText(e));
      } finally {
        root.removeAttribute("aria-busy");
        pending=false;
        saving=false;
        if (data?.workspace?.session===workspace.session) await refresh();
      }
    }
    function confirmDelete(all) {
      const ids=all ? index[kind].map(r=>r.id) : [target.id];
      showDialog(all?`${types[kind]} 이력을 모두 삭제할까요?`:"선택한 실행을 삭제할까요?",
        `<p class="explain">${all?`이 프로젝트의 ${types[kind]} 기록 ${ids.length}건을 모두 삭제합니다.`:
        `${esc(title(target))} 기록을 삭제합니다.`} 삭제한 이력은 복구할 수 없습니다. 프로젝트 파일과 저장한 연결은 유지됩니다.</p>
        <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
        <button class="primary danger" id="confirm-run-delete">삭제하기</button></div>`);
      $("confirm-run-delete").onclick=()=>{modal.close();change("delete",ids);};
    }
    async function load() {
      if (!workspace.current_id) return fail(new Error(workspace.storage_error || "프로젝트 폴더를 다시 선택하세요."));
      try {
        index=await post("list");
        if (live()) render(params.get("run"),params.get("base"));
      } catch (e) {fail(e);}
    }
    load();
  }
  return {body,mount};
})();
