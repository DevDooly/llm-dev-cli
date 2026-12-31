"use strict";

// Build a local report from the same matched models and measurements as the visible chart.
// Only projected fields enter either file. No profiles, request bodies, raw errors or server URLs.
const batchReport=(()=>{
  const metrics=["품질 / 5","응답 시간 (ms)","총비용 (USD)"];
  const display=(v,k)=>v==null?"—":v.toLocaleString("en-US",{
    minimumFractionDigits:k===0?2:0,maximumFractionDigits:k===2?9:2
  });
  const amount=(v,k)=>k===2 && v>0 && v<1e-9?"<0.000000001":display(v,k);
  const number=n=>String(n).padStart(2,"0");

  function collect(source,include) {
    const {run,baseline,currentCases,baseCases=[],q,b,value,date,spending,label}=source;
    const pairs=source.pairs || run.rows.map((r,i)=>({
      i,now:{values:[value(r),r.latency_ms,r.total.cost_usd]}
    }));
    const title=q?"질문 "+(currentCases.indexOf(q)+1):"전체 문항";
    const runs=[], notes=[...(source.warnings||[])], questions=[];
    const names=pairs.map(({i,j},index)=>{
      const row=i==null?baseline.rows[j]:run.rows[i];
      return number(index+1)+"  "+row.model+" · "+label[row.provider];
    });
    const graph=pairs.map(({now,old},index)=>({
      name:names[index],
      metrics:metrics.map((_,k)=>{
        const before=old?.values[k]??null, after=now?.values[k]??null;
        const delta=before!=null && after!=null && old.complete[k] && now.complete[k] ?
          Number((after-before).toPrecision(12)):null;
        return {before,after,delta};
      })
    }));
    function measure(row) {
      const cost=row.total || spending([row.usage,row.grading].filter(Boolean));
      return {
        score:value(row),ms:row.latency_ms,total:cost.cost_usd,known:cost.missing===cost.requests?null:cost.known_usd,
        missing:cost.missing,gen:row.usage.cost_usd,grade:row.grading?.cost_usd??null,
        input:row.usage.input_tokens,output:row.usage.output_tokens,
        scores:["accuracy","relevance","safety"].map(key=>row.scores?.[key]??null)
      };
    }
    function capture(r,caption,cases,focus,side) {
      if (!r) return;
      const name=i=>names[pairs.findIndex(p=>p[side]===i)];
      const grader=r.judge?label[r.judge.provider]+" / "+r.judge.model:"채점 안 함";
      const info=`${date(r.at)} · ${r.case_count}문항 × ${r.rows.length}개 모델 · 채점 모델 ${grader} · 출력 한도 ${r.limit} 토큰`;
      const stats=[];
      for (const [i,aggregate] of r.rows.entries()) {
        const row=q?focus?.rows[i]:aggregate;
        if (!row) continue;
        const count=q?1:row.count, answered=q?Number(row.ok):row.answered, graded=q?Number(!!row.scores):row.graded;
        stats.push({name:name(i),answered,graded,count,...measure(row)});
      }
      runs.push({caption,info,stats});
      if (!cases.length) notes.push(caption+"에는 질문별 상세 기록이 없습니다.");
      if (!include) return;
      for (const [i,item] of cases.entries()) {
        if (q && item!==focus) continue;
        questions.push({caption,index:i+1,question:item.question,reference:item.reference,
          rows:item.rows.map((row,j)=>({
            name:name(j),answer:row.ok?row.answer:"",reason:row.reason||"",
            status:!row.ok?"응답 실패":row.scores?"채점 완료":r.judge?"채점 실패":"채점 안 함",
            ...measure(row)
          }))});
      }
    }
    capture(run,"선택 실행",currentCases,q,"i");
    capture(baseline,"기준 실행",baseCases,b,"j");
    if (!include && (currentCases.length || baseCases.length)) notes.push("질문과 답변 원문, 채점 근거를 제외했습니다.");
    if (runs.some(r=>r.stats.some(s=>s.missing))) notes.push("비용이 일부 누락된 모델은 총비용을 비워 두고 확인된 소계만 표시합니다.");
    const headers=metrics.map((m,k)=>(q||k===2?"":"평균 ")+m);
    const stamp=run.at.replace(/[^0-9]/g,"").slice(0,14);
    return {project:data.project.name,title,headers,graph,runs,notes,questions,
      file:"llm-dev-batch-"+stamp+(q?"-q"+(currentCases.indexOf(q)+1):"")};
  }

  function print(report) {
    const {headers,project,title,runs,graph,notes,questions}=report;
    const paired=runs.length>1;
    const maxima=[5,...[1,2].map(k=>Math.max(...graph.flatMap(g=>{
      const m=g.metrics[k];return [m.before??0,m.after??0];
    })))];
    function bar(v,k,old) {
      const w=v==null || !maxima[k]?0:Math.max(0,Math.min(100,100*v/maxima[k]));
      return `<div class="br-bar${old?" br-base":""}">
        <svg width="100%" height="6"><rect width="${w}%" height="6" rx="3"/></svg><span>${esc(amount(v,k))}</span></div>`;
    }
    function chart(m,k) {
      const delta=m.delta, good=k===0?delta>0:delta<0;
      return `<td>${paired?bar(m.before,k,true):""}${bar(m.after,k,false)}
        ${paired?`<div class="br-delta ${!delta?"":good?"br-good":"br-bad"}">${delta==null?"비교 불가":!delta?"동일":
          (delta>0?"+":"−")+esc(amount(Math.abs(delta),k))}</div>`:""}</td>`;
    }
    const money=v=>v==null?"미확인":"$"+esc(amount(v,2));
    const time=v=>v==null?"—":display(v,1)+" ms";
    const total=s=>s.known==null?"미확인":s.missing?`${money(s.known)} 확인 · ${s.missing}건 미확인`:money(s.total);
    const score=s=>s.score==null?"—":display(s.score,0)+" / 5";
    const long=row=>[row.answer,row.reason].some(s=>s.length>1200 || s.split("\n",30).length>=30);
    const page=document.createElement("div");
    page.id="batch-report";
    page.innerHTML=`<div class="br-head"><b>LLM DEV</b><span>${esc(project)}</span></div>
      <h1>모델 일괄 비교 <small>${title}</small></h1>
      ${runs.map(r=>`<p class="br-info"><b>${r.caption}</b> ${esc(r.info)}</p>`).join("")}
      ${notes.map(n=>`<p class="br-warning">${esc(n)}</p>`).join("")}
      <div class="br-section"><h2>${paired?"모델별 변화":"모델별 측정값"}</h2>
        <div>${paired?'<b class="br-base">━ 기준 실행</b>　':""}<b>━ 선택 실행</b></div></div>
      <table class="br-graph"><thead><tr><th>모델</th>${headers.map(h=>`<th>${h}</th>`).join("")}</tr></thead>
      <tbody>${graph.map(g=>`<tr><th>${esc(g.name)}</th>${g.metrics.map(chart).join("")}</tr>`).join("")}</tbody></table>
      <p class="br-caption">${paired?"변화량은 선택 실행에서 기준 실행을 뺀 값입니다. 미완료 지표는 차이를 계산하지 않습니다. ":""}품질은 정확성·관련성·안전성의 평균입니다. 총비용은 생성과 채점의 합계이며 금액 단위는 USD입니다.</p>
      <h2>실행별 세부 지표</h2>
      <table class="br-data"><thead><tr><th>모델</th><th>실행</th><th>응답 · 채점</th><th>품질</th><th>응답 시간</th><th>생성비</th><th>채점비</th><th>총비용</th></tr></thead>
      <tbody>${runs.map(r=>r.stats.map(s=>`<tr><th>${esc(s.name)}</th><td>${r.caption.slice(0,2)}</td><td>${s.answered}/${s.count} · ${s.graded}/${s.count}</td>
        <td>${display(s.score,0)}</td><td>${time(s.ms)}</td><td>${money(s.gen)}</td><td>${s.grade==null?"—":money(s.grade)}</td><td>${total(s)}</td></tr>`).join("")).join("")}</tbody></table>
      ${questions.map(item=>`<section class="br-question">
        <div class="br-head"><b>${item.caption}　 /　질문 ${number(item.index)}</b><span>${esc(project)}</span></div>
        <h2 dir="auto">${esc(item.question)}</h2>
        <div class="br-ref"><b>모범 답변</b><p dir="auto">${esc(item.reference||"없음")}</p></div>
        ${item.rows.map(row=>`<article class="${long(row)?"br-long":""}"><h3>${esc(row.name)}</h3>
          <div class="br-measure">${row.status}　 ·　품질 ${score(row)}　 ·　${time(row.ms)}　 ·　${total(row)}</div>
          <b>실제 답변</b><p dir="auto">${esc(row.answer||"—")}</p>
          <b>채점 근거</b><p dir="auto">${esc(row.reason||"—")}</p>
          ${row.score==null?"":`<div class="br-caption">정확성 ${row.scores[0]}　관련성 ${row.scores[1]}　안전성 ${row.scores[2]}</div>`}
        </article>`).join("")}</section>`).join("")}`;
    const previous=document.title;
    function clear() {
      if (page.isConnected) { page.remove(); document.body.classList.remove("printing-batch"); document.title=previous; }
      window.removeEventListener("afterprint",clear);
      window.removeEventListener("pagehide",clear);
    }
    document.body.append(page);
    document.body.classList.add("printing-batch");
    document.title=report.file;
    window.addEventListener("afterprint",clear);
    window.addEventListener("pagehide",clear);
    try { window.print(); } catch (err) { clear(); throw err; }
  }

  function open(button,source) {
    const {run,baseline,currentCases,baseCases=[],q,b,date}=source;
    const hasText=!!(q || currentCases.length || baseCases.length);
    const scope=q?"선택한 질문 1개":"전체 "+run.case_count+"문항";
    const info=baseline?`기준 실행 · ${date(baseline.at)}${q&&!b?" · 일치 문항 없음":""}`:
      "이전 기록과 비교하려면 비교 이력에서 기준 실행을 고르세요.";
    showDialog("일괄 비교 내보내기",`<div class="br-options">
      <strong>${scope} · ${baseline?"선택 실행과 기준 실행의 변화":"선택 실행의 모델별 측정값"}</strong>
      <p>선택 실행 · ${date(run.at)}</p><p>${info}</p>
      ${source.preview?'<p>화면에서 바꿔 본 단가 대신 실행 당시 비용을 사용합니다.</p>':""}
      ${source.error?'<p>일부 상세 기록을 읽지 못했습니다. 화면에 불러온 기록만 내보냅니다.</p>':""}</div>
      ${hasText?`<label class="book-details"><input id="br-text" type="checkbox" checked>질문·모범 답변·실제 답변·채점 근거 포함</label>
        <p class="explain">선택한 범위의 원문이 파일에 남습니다. 공유 전에 민감한 내용이 있는지 확인하세요.</p>`:
        '<p class="explain">상세 기록이 없어 집계와 그래프만 내보냅니다.</p>'}
      <button class="menu-btn" id="br-excel">${icon("download")}Excel 통합 문서 (.xlsx)${icon("right",16)}</button>
      <button class="menu-btn" id="br-pdf">${icon("print")}PDF 저장 · 인쇄${icon("right",16)}</button>
      <p class="br-help">PDF는 인쇄 창에서 ‘PDF로 저장’을 선택하세요.</p>`);
    const excel=$("br-excel"), pdf=$("br-pdf"), text=$("br-text");
    const valid=()=>button.isConnected && !button.closest("[hidden]") && !button.disabled && excel.isConnected;
    const reset=()=>{excel.onclick=pdf.onclick=null;};
    modal.addEventListener("close",reset,{once:true});
    excel.onclick=()=>{
      if (!valid()) return modal.close();
      try {
        const report=collect(source,text?.checked);
        const link=document.createElement("a");
        link.href=URL.createObjectURL(batchWorkbook(report));
        link.download=report.file+".xlsx";
        link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),30000);
        modal.close();
      } catch { notify("Excel 파일을 만들지 못했습니다. 문항 수를 줄여 다시 시도하세요."); }
    };
    pdf.onclick=()=>{
      if (!valid()) return modal.close();
      const report=collect(source,text?.checked);
      modal.close();
      try { print(report); } catch { notify("인쇄 창을 열 수 없습니다. 브라우저의 인쇄 설정을 확인하세요."); }
    };
  }
  return {open,get button(){return `<button type="button" class="secondary" data-export-batch>${icon("download",16)}Excel · PDF 내보내기</button>`;}};
})();
