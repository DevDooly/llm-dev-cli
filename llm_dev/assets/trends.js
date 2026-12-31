"use strict";

// Only the two visible batches need their snapshots. Historical review never calls a model.
function mountBatchTrends(root,ctx) {
  const {items,run,summary,requestHistory,model,answer,value,points,time,date,usd,spending,message}=ctx;
  const batches=items.filter(r=>r.case_count);
  const previous=batches.slice(batches.indexOf(run)+1);
  const initial=previous.find(r=>run.suite_id && r.suite_id===run.suite_id) || previous[0];
  const options=batches.filter(r=>r!==run);
  const format=r=>`${date(r.at)} · ${r.case_count}문항 · ${r.rows.map(m=>esc(m.model)).join(" / ")}`;
  root.innerHTML=`<section class="panel trends" aria-label="실행 간 변화">
    <div class="panel-title"><h2>${icon("swap",18)}모델별 변화</h2>
      <div class="trend-legend"><span class="before">기준 실행</span><span>선택 실행</span></div>
    </div>
    <div class="trend-filters">
      <div class="ai-field"><label for="cmp-base">기준 실행</label>
        <select id="cmp-base" ${!options.length?"disabled":""}>
          <option value="">${options.length?"기준 실행을 선택하세요":"다른 일괄 비교 기록이 없습니다"}</option>
          ${options.map((r,i)=>`<option value="${i}" ${r===initial?"selected":""}>${format(r)}</option>`).join("")}
        </select></div>
      <div class="ai-field"><label for="trend-scope">비교 범위</label>
        <select id="trend-scope" disabled><option value="">전체 문항 · ${run.case_count}개</option></select></div>
    </div>
    <div class="trend-chart" aria-live="polite"></div>
    <div class="trend-controls">
      <div class="trend-actions">
        ${batchReport.button}
        <button type="button" class="secondary" id="trend-back" hidden>이전</button>
        <button type="button" class="primary" id="trend-review" hidden></button>
        <button type="button" class="secondary" id="trend-next" hidden>다음</button>
      </div>
      <span class="trend-status" role="status"></span>
    </div>
    </section><section class="trend-answers" aria-label="질문별 답변과 채점 근거" hidden></section>`;
  const get=selector=>root.querySelector(selector);
  const base=get("#cmp-base"), scope=get("#trend-scope"), answers=get(".trend-answers");
  const review=get("#trend-review"), back=get("#trend-back"), next=get("#trend-next");
  let baseline=initial, currentCases=[], baseCases=[], revision=0, loading=false, error="";
  const identity=row=>row && JSON.stringify([row.provider,row.provider==="ollama"?row.model.replace(/:latest$/,""):row.model]);

  // Match server + provider + model, even when the order changed. Old records lack server IDs.
  function align() {
    const unique=(r,key)=>r.rows.filter(x=>identity(x)===key).length===1;
    const remaining=new Set(baseline?.rows.map((_,j)=>j));
    const pairs=run.rows.map((row,i)=>{
      const key=identity(row);
      const j=[...remaining].find(k=>identity(baseline.rows[k])===key &&
        (run.servers && baseline.servers ? run.servers[i]===baseline.servers[k] :
          unique(run,key) && unique(baseline,key)));
      remaining.delete(j);
      return {i,j};
    });
    return pairs.concat([...remaining].map(j=>({j})));
  }

  function match(q) {
    if (!q || !baseCases.length) return null;
    const same=list=>list.filter(c=>c.question===q.question);
    const candidates=same(baseCases), selected=same(currentCases);
    if (candidates.length===1 && selected.length===1) return candidates[0];
    const exact=list=>list.filter(c=>c.reference===q.reference);
    return exact(candidates).length===1 && exact(selected).length===1 ? exact(candidates)[0] : null;
  }

  function measurements(r,index,q,individual) {
    if (index==null || (individual && !q)) return null;
    const row=q ? q.rows[index] : r.rows[index];
    const count=q?1:row.count, graded=q?Number(Boolean(row.scores)):row.graded;
    const answered=q?Number(row.ok):row.answered;
    const cost=row.total || spending([row.usage,row.grading].filter(Boolean));
    return {values:[value(row),row.latency_ms,cost.cost_usd],
      complete:[graded===count,answered===count,answered===count && (!r.judge || graded===count)],
      notes:[r.judge?`채점 ${graded}/${count}`:"채점 안 함",`응답 ${answered}/${count}`,cost.missing?"미확인":"일부 완료"]};
  }
  const formats=[points,time,usd];
  function metric(pair,k,title,max) {
    const {now,old}=pair;
    const n=now?.values[k], o=old?.values[k];
    const change=n!=null && o!=null && now.complete[k] && old.complete[k] ? n-o : null;
    const display=formats[k];
    const delta=change==null?"":Math.abs(change)<1e-14?'<span class="trend-delta">동일</span>':
      `<span class="trend-delta ${(change>0)===(k===0)?"better":"worse"}">${change>0?"+":"−"}${esc(display(Math.abs(change)))}</span>`;
    function bar(row,previous) {
      const amount=row?.values[k];
      const size=amount==null || !max ? 0 : Math.max(0,Math.min(100,100*amount/max));
      const text=amount==null?(row?row.notes[k]:"—"):display(amount);
      return `<div class="trend-bar${previous?" before":""}">
        <span class="trend-track" aria-hidden="true"><svg width="100%" height="7"><rect width="${size}%" height="7" rx="3.5"/></svg></span>
        <span><span class="trend-sr">${previous?"기준":"선택"} </span>${esc(text)}</span></div>`;
    }
    return `<div class="trend-metric"><div class="trend-label">${title}${delta}</div>
      ${baseline?bar(old,true):""}${bar(now,false)}</div>`;
  }
  function graph(pairs,q,b) {
    const maxima=[5,...[1,2].map(k=>Math.max(...pairs.flatMap(p=>[p.old?.values[k]??0,p.now?.values[k]??0])))];
    const titles=[q?"품질 / 5":"평균 품질 / 5",q?"응답 시간":"평균 응답 시간","총비용 · USD"];
    const lines=pairs.map(pair=>{
      const {i,j}=pair, r=i==null?baseline:run, idx=i??j;
      const repeated=pairs.filter(p=>identity(p.i==null?baseline.rows[p.j]:run.rows[p.i])===identity(r.rows[idx])).length>1;
      const server=repeated && r.servers ? `<small>서버 ${esc(r.servers[idx].slice(0,8))}</small>` : "";
      const side=i==null?"기준에만 있음":j==null && baseline?"선택에만 있음":"";
      const incomplete=[pair.old,pair.now].map((m,k)=>{
        if (!m || m.complete[1] && (m.complete[0] || !(k?run:baseline).judge)) return "";
        return `<small>${k?"선택":"기준"} · ${m.notes[m.complete[1]?0:1]}</small>`;
      }).join("");
      return `<div class="trend-row">
        <div>${model(r.rows[idx],idx)}${server}${side?`<small>${side}</small>`:""}${incomplete}</div>
        ${titles.map((title,k)=>metric(pair,k,title,maxima[k])).join("")}</div>`;
    }).join("");
    const warnings=[];
    if (baseline) {
      if (!run.servers || !baseline.servers) warnings.push("구버전 이력은 서버와 문항 구성을 확인할 수 없어 제공자와 모델명이 유일하게 일치할 때만 연결합니다.");
      if (!q && (run.case_count!==baseline.case_count || (run.suite_id && baseline.suite_id && run.suite_id!==baseline.suite_id))) warnings.push("질문 또는 모범 답변 구성이 다릅니다.");
      if (q && !b && !loading) warnings.push(!baseline.has_details?"기준 실행에는 집계만 있습니다.":"기준 실행에서 같은 질문을 하나로 특정할 수 없습니다.");
      if (q && b && b.reference!==q.reference) warnings.push("모범 답변이 달라졌습니다.");
      if (identity(run.judge)!==identity(baseline.judge) || (run.judge_server && baseline.judge_server && run.judge_server!==baseline.judge_server) || run.rubric!==baseline.rubric)
        warnings.push("채점 모델 또는 평가 기준이 다릅니다.");
      if (run.limit!==baseline.limit) warnings.push("출력 한도가 다릅니다.");
    }
    get(".trend-legend .before").hidden=!baseline;
    get(".trend-chart").innerHTML=`${warnings.length?`<p class="trend-warning">${warnings.join(" ")}</p>`:""}
      ${lines}<p class="ai-note">${baseline?"선택 − 기준 · 품질은 높을수록, 시간과 비용은 낮을수록 좋습니다. ":""}총비용은 생성과 채점 비용의 합계입니다. 일부 완료되거나 값이 없는 지표는 차이를 표시하지 않습니다.</p>`;
    return warnings;
  }

  function detail(pairs,q,b) {
    const card=(r,c,index,caption)=>{
      const row=c?.rows[index];
      const content=row?answer({...row,provider:r.rows[index].provider,model:r.rows[index].model,
        error:"응답 실패",grade_error:r.judge && row.ok && !row.scores?"채점 결과 없음":""},index,true):
        '<div class="panel trend-empty">비교할 답변 없음</div>';
      return `<div><h3>${caption} <small>${date(r.at)}</small></h3>${content}</div>`;
    };
    const ref=(text,title)=>`<div><b>${title}</b><p dir="auto">${esc(text||"없음")}</p></div>`;
    answers.innerHTML=`<div class="panel trend-prompt">${ref(q.question,`질문 ${Number(scope.value)+1}`)}
        ${ref(q.reference,"모범 답변")}${b && b.reference!==q.reference?ref(b.reference,"기준 실행의 모범 답변"):""}</div>
      ${pairs.filter(p=>p.now||p.old).map(({i,j})=>`<div class="trend-pair${b?"":" solo"}">
        ${b?card(baseline,b,j,"기준 실행"):""}${card(run,q,i,"선택 실행")}</div>`).join("")}`;
  }
  function draw() {
    const q=currentCases[scope.value], b=match(q);
    const pairs=align().map(p=>({...p,now:measurements(run,p.i,q,!!q),old:measurements(baseline,p.j,b,!!q)}));
    const warnings=graph(pairs,q,b);
    const button=get("[data-export-batch]");
    button.disabled=loading;
    button.onclick=()=>batchReport.open(button,{
      ...ctx,baseline,currentCases,baseCases,pairs,q,b,warnings,error
    });
    summary.hidden=!!q;
    answers.hidden=!q;
    if (q) detail(pairs,q,b);
    else answers.replaceChildren();
    review.hidden=!currentCases.length;
    review.textContent=q?"전체 문항 보기":"질문별 답변 보기";
    back.hidden=next.hidden=!q;
    back.disabled=Number(scope.value)===0;
    next.disabled=Number(scope.value)===currentCases.length-1;
    get(".trend-status").textContent=error || (loading?"저장된 답변을 불러오는 중입니다.":!run.has_details?
      "이 실행에는 집계만 저장되어 있습니다.":q?`${Number(scope.value)+1} / ${currentCases.length}문항`:
      "실행 당시의 답변과 채점 근거를 확인할 수 있습니다.");
  }

  const loadCases=async r=>r?.has_details?(await requestHistory("comparison-detail",{id:r.id})).cases:[];
  async function refresh() {
    const id=++revision;
    baseline=options[base.value];
    baseCases=[];
    error="";
    loading=!!(baseline?.has_details || run.has_details && !currentCases.length);
    draw();
    const [a,b]=await Promise.allSettled([currentCases.length?currentCases:loadCases(run),loadCases(baseline)]);
    if (!root.isConnected || id!==revision) return;
    loading=false;
    if (a.status==="fulfilled" && a.value.length && !currentCases.length) {
      currentCases=a.value;
      currentCases.forEach((c,i)=>scope.add(new Option(`${i+1}. ${c.question.slice(0,100)}`,String(i))));
      scope.disabled=false;
    }
    if (b.status==="fulfilled") baseCases=b.value;
    const failed=[a,b].find(result=>result.status==="rejected");
    if (failed) error=message(failed.reason);
    draw();
  }
  function choose(n) { scope.value=String(n); draw(); }
  base.onchange=refresh;
  scope.onchange=draw;
  review.onclick=()=>choose(scope.value===""?0:"");
  back.onclick=()=>choose(Number(scope.value)-1);
  next.onclick=()=>choose(Number(scope.value)+1);
  refresh();
}
