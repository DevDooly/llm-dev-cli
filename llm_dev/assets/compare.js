"use strict";

// Comparison summaries and optional batch snapshots are independent of the editable library.
// Only the last live result survives a tab change.
const webCompare = (() => {
  let live = null, active = null, archiveVersion = 0;
  const label = {ollama:"Ollama",openai:"OpenAI",anthropic:"Claude",gemini:"Gemini",compatible:"호환 API"};
  const source = {custom:"직접 단가",standard:"표준 단가",reported:"서버 보고",local:"로컬 API",unknown:"미확인"};
  const time = ms => !Number.isFinite(ms) ? "—" : ms < 1000 ? Number(ms.toFixed(2))+" ms" : (ms/1000).toLocaleString("ko-KR",{maximumFractionDigits:3,minimumFractionDigits:2})+"초";
  const date = at => new Date(at).toLocaleString("ko-KR",{hour12:false});
  const usd = n => n == null ? "미확인" : n === 0 ? "$0" : n < 1e-9 ? "<$0.000000001" :
    "$"+n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:9});
  const value = row => row.scores ? Number((qualityKeys.reduce((n,[key])=>n+row.scores[key],0)/3).toPrecision(14)) : null;
  const points = n => n == null ? "—" : n.toFixed(2);
  const tokens = n => !Number.isFinite(n) ? "—" : n.toLocaleString("ko-KR");
  const badge = i => `<span class="cmp-id tone-${i}">${String.fromCharCode(65+i)}</span>`;
  const model = (r,i) => `<div class="cmp-identity">${badge(i)}<div><b>${esc(r.model)}</b><small>${esc(label[r.provider])}</small></div></div>`;
  const message = err => err instanceof TypeError ? "서버 연결을 확인하세요." : err.message;
  const number = (row,key)=>{
    if (!row.ok || (row.count && (key==="quality"?row.graded:row.answered)!==row.count)) return null;
    return key==="quality" ? value(row) : key==="speed" ? row.latency_ms : (row.total||row.usage).cost_usd;
  };
  const pillars = [
    ["quality","품질","spark",n=>points(n)+" / 5"],
    ["speed","응답 시간","time",time],
    ["cost","생성 비용","layers",usd]
  ];
  const batchPillars=pillars.map(([key,_,glyph,display],i)=>[key,["평균 품질","평균 응답 시간","총비용"][i],glyph,display]);
  function leader(rows, [key, name, glyph, display]) {
    const batch=Boolean(rows[0]?.count);
    const eligible = rows.filter(r=>batch || r.ok);
    const known = eligible.filter(r=>number(r,key)!=null);
    const all = known.length===eligible.length;
    const best = (key==="quality" ? Math.max : Math.min)(...known.map(r=>number(r,key)));
    const winners = known.filter(r=>number(r,key)===best);
    const draw = winners.length>1;
    const word = batch?{quality:"최고 평균 품질",speed:"가장 빠른 평균 응답",cost:"최저 총비용"}[key]:{quality:"최고 품질",speed:"가장 빠른 응답",cost:"최저 생성 비용"}[key];
    const title = known.length<2 ? name : (draw?"공동 ":"")+word;
    const info = batch && !all ? `전체 문항 기준 · ${known.length}/${eligible.length}개 모델 산정` : !known.length ? (key==="quality" ? "채점 결과 없음" : "측정값 없음") :
      !all ? known.length+"개 확인 · "+(eligible.length-known.length)+"개 미확인" :
      draw ? winners.length+"개 모델 동률" : "";
    return `<div class="cmp-lead cmp-${key}"><h3>${icon(glyph,16)}${title}</h3>
      <strong>${known.length ? esc(display(best)) : "—"}</strong>
      <div>${winners.map(r=>badge(rows.indexOf(r))).join("")}${winners.length===1?`<b>${esc(winners[0].model)}</b>`:""}</div>
      ${info?`<small>${info}</small>`:""}</div>`;
  }
  function metricRow(row,index,run) {
    const score = value(row), use = row.usage;
    const longest = Math.max(1,...run.rows.map(r=>r.latency_ms||0));
    const throughput = row.latency_ms && use.output_tokens ? (use.output_tokens*1000/row.latency_ms).toLocaleString("ko-KR",{maximumFractionDigits:1}) : null;
    return `<tr data-model-index="${index}">
      <th scope="row">${model(row,index)}${row.ok?"":tag("error","생성 실패")}</th>
      <td data-label="품질"><strong>${points(score)}</strong>${score!=null ?
        `<small class="cmp-grades">${qualityKeys.map(([k,title])=>`<span>${title} <b>${esc(row.scores[k])}</b></span>`).join("")}</small>` :
        `<small>${!row.ok?"생성 실패":run.judge?"채점 실패":"채점 안 함"}</small>`}</td>
      <td data-label="응답 시간"><strong>${time(row.latency_ms)}</strong>${row.ok?
        `<progress aria-label="응답 시간 (ms)" max="${longest}" value="${esc(row.latency_ms)}"></progress>${throughput?`<small>${throughput} 토큰/초</small>`:""}`:""}</td>
      <td data-label="입력 / 출력">${tokens(use.input_tokens)} / ${tokens(use.output_tokens)}
        <small>${use.cached_tokens?`캐시 ${tokens(use.cached_tokens)} 포함`:"토큰"}</small></td>
      <td data-label="생성 비용"><strong>${esc(usd(use.cost_usd))}</strong>
        <small>${use.cost_source==="unknown"?(use.input_tokens==null?"사용량 없음":"단가 없음"):source[use.cost_source]}</small></td>
    </tr>`;
  }
  function batchRow(row,i,run) {
    const {answered,graded,count,latency_ms:ms,scores}=row;
    const speeds=run.rows.map(r=>r.latency_ms||0);
    const breakdown=scores?qualityKeys.map(([k,title])=>`<span>${title} ${points(scores[k])}</span>`).join(""):"";
    return `<tr data-model-index="${i}">
      <th scope="row">${model(row,i)}${answered<count?tag("error",(count-answered)+"건 응답 실패"):""}</th>
      <td data-label="평균 품질"><strong>${points(value(row))}${scores?" / 5":""}</strong>
        <small class="cmp-grades">${breakdown}</small></td>
      <td data-label="평균 응답 시간"><strong>${time(ms)}</strong>
        ${answered?`<progress aria-label="평균 응답 시간 (ms)" max="${Math.max(...speeds)}" value="${ms}"></progress>`:""}</td>
      <td data-label="완료 건수"><strong>응답 ${answered}/${count}</strong>
        <small>${run.judge?`채점 ${graded}/${count}`:"채점 안 함"}</small></td>
      <td data-label="총비용"><strong>${esc(subtotal([row.total]))}</strong>
        <small>생성 ${esc(subtotal([row.usage]))}</small>
        ${run.judge?`<small>채점 ${row.grading?esc(subtotal([row.grading])):"호출 없음"}</small>`:""}</td></tr>`;
  }

  function caseBrowser(run) {
    return `<section class="panel batch-detail">
      <div class="panel-title"><h2>질문별 답변</h2><div class="book-buttons">
        <button type="button" data-step="-1" class="secondary">이전</button>
        <button type="button" data-step="1" class="secondary">다음</button></div></div>
      <div class="ai-field"><label for="cmp-detail-question">테스트 질문</label>
        <select id="cmp-detail-question">${run.cases.map((c,i)=>`<option value="${i}">${i+1} / ${run.case_count} · ${esc(c.question.slice(0,130))}</option>`).join("")}</select></div>
      <div class="case-pair"></div><div class="cmp-answers"></div>
    </section>`;
  }

  function showCase(root,run,order) {
    const select=root.querySelector("#cmp-detail-question");
    const index=Number(select.value), item=run.cases[index];
    root.querySelector(".case-pair").innerHTML=`<div><small>질문 ${index+1}</small><p>${esc(item.question)}</p></div>
      ${item.reference?`<div><small>모범 답변</small><p>${esc(item.reference)}</p></div>`:""}`;
    root.querySelector(".cmp-answers").innerHTML=order.map(r=>{
      const i=run.rows.indexOf(r);
      return answer(item.rows[i],i,true);
    }).join("");
    select.onchange=()=>showCase(root,run,order);
    for(const button of root.querySelectorAll("[data-step]")){
      const next=index+Number(button.dataset.step);
      button.disabled=next<0||next>=run.case_count;
      button.onclick=()=>{select.value=String(next);select.onchange();};
    }
  }

  function spending(items) {
    let amount=0, missing=0, requests=0;
    for (const use of items) {
      requests+=use.requests??1;
      missing+=use.missing??Number(use.cost_usd==null);
      amount+=use.known_usd??use.cost_usd??0;
    }
    amount=Number(amount.toPrecision(14));
    return {requests,missing,known_usd:amount,cost_usd:missing?null:amount};
  }

  function subtotal(items) {
    const {known_usd,requests,missing}=spending(items);
    if (!requests) return "해당 없음";
    if (requests===missing) return missing===1?"미확인":missing+"건 미확인";
    return usd(known_usd)+(missing?` + ${missing}건 미확인`:"");
  }
  function tally(run) {
    const made = run.rows.map(r=>r.usage);
    const judged = run.rows.map(r=>r.grading).filter(Boolean);
    return `<div class="cmp-bill"><span>생성 <b>${esc(subtotal(made))}</b></span>
      ${run.judge ? `<span>채점 <b>${esc(subtotal(judged))}</b></span>` : ""}
      <span>예상 합계 <b>${esc(subtotal([...made,...judged]))}</b></span></div>`;
  }
  function answer(r,i,batch=false) {
    return `<article class="panel cmp-answer">${model(r,i)}
      ${batch?`<small class="case-metrics">응답 ${time(r.latency_ms)} · 생성 ${esc(usd(r.usage.cost_usd))} · 입력 ${tokens(r.usage.input_tokens)} / 출력 ${tokens(r.usage.output_tokens)} 토큰</small>`:""}
      ${r.ok?`<div class="cmp-text" dir="auto">${esc(r.answer)}</div>`:`<p class="cmp-error">${esc(r.error)}</p>`}
      ${r.scores?`<div class="cmp-reason"><b>${icon("spark",15)}채점 근거 · ${points(value(r))}점</b><p>${esc(r.reason)}</p></div>`:
        r.grade_error?`<p class="cmp-error">채점 실패 · ${esc(r.grade_error)}</p>`:""}
      ${r.grading?`<small>채점 입력 ${tokens(r.grading.input_tokens)} · 출력 ${tokens(r.grading.output_tokens)} 토큰 · ${esc(usd(r.grading.cost_usd))}</small>`:""}
      </article>`;
  }
  // What-if pricing never leaves this page. Always start from the original measurements.
  const adjustable = u=>u && !["reported","mixed"].includes(u.cost_source) && Number.isFinite(u.input_tokens) && Number.isFinite(u.output_tokens);
  function pricingRows(run) {
    const rows=run.rows.map((r,i)=>({model:r.model,id:i,uses:[r.usage]}));
    if (run.judge) {
      if (run.judge_index==null) rows.push({model:run.judge.model,id:"judge",uses:[]});
      rows[run.judge_index??run.rows.length].uses.push(...run.rows.map(r=>r.grading));
    }
    return rows.filter(r=>r.uses.some(adjustable));
  }
  function recalculate(root, original, archived, rates) {
    const choices=pricingRows(original);
    showDialog("단가로 비용 다시 계산",`<p class="explain">입력과 출력 단가를 USD / 100만 토큰 단위로 적으세요. 캐시는 입력 단가로 계산합니다. 서버 보고액과 빈 행은 유지합니다. 추가 모델 호출이나 이력 변경은 없습니다.</p>
      <div id="cmp-adjust">${choices.map(({id,model})=>`<div class="cmp-rate">
        <div><b>${id==="judge"?"채점":badge(id)} ${esc(model)}</b></div>
        ${["입력","출력"].map((label,i)=>`<label>${label}<input aria-label="${esc(model)} ${label} 단가" type="number" min="0" max="1000000" step="any"
          value="${esc(rates?.[id]?.[i]??"")}" placeholder="기존 값"></label>`).join("")}</div>`).join("")}</div>
      <p id="cmp-adjust-error" role="alert" hidden></p>
      <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
        <button class="primary" id="cmp-apply">이 화면에 적용</button></div>`);
    $("cmp-apply").onclick=()=>{
      const prices={};
      for (const [i,el] of [...$("cmp-adjust").children].entries()) {
        const inputs=[...el.querySelectorAll("input")];
        if (inputs.every(n=>!n.value && n.validity.valid)) continue;
        if (!inputs.every(n=>n.value && n.validity.valid && Number.isFinite(n.valueAsNumber)))
          return errorAt($("cmp-adjust-error"),"바꿀 모델의 입력·출력 단가를 모두 0~1,000,000 사이로 입력하세요.");
        prices[choices[i].id]=inputs.map(n=>n.valueAsNumber);
      }
      modal.close();
      if (root.isConnected) show(root,original,archived,Object.keys(prices).length?prices:null);
    };
  }
  function show(root, original, archived=false, rates=null) {
    const run=rates?JSON.parse(JSON.stringify(original)):original;
    if (rates) for (const {id,uses} of pricingRows(run)) {
      if (!rates[id]) continue;
      const [input,output]=rates[id];
      for (const usage of uses.filter(adjustable)) {
        usage.cost_usd=Number(((usage.input_tokens*input+usage.output_tokens*output)/1e6).toPrecision(14));
        usage.cost_source="custom";
        if (usage.requests) { usage.known_usd=usage.cost_usd; usage.missing=0; }
      }
    }
    const batch=Boolean(run.case_count), columns=batch?batchPillars:pillars;
    if (batch && rates) {
      for (const r of run.rows) r.total=spending([r.usage,r.grading].filter(Boolean));
      for (const c of run.cases||[]) for (const [i,r] of c.rows.entries()) {
        for(const [use,id] of [[r.usage,i],[r.grading,run.judge_index??"judge"]]){
          if(!rates[id] || !adjustable(use)) continue;
          use.cost_usd=(use.input_tokens*rates[id][0]+use.output_tokens*rates[id][1])/1e6;
        }
      }
    }
    const ok = run.rows.filter(r=>r.ok).length;
    const graded = batch?run.rows.reduce((n,r)=>n+r.graded,0):run.rows.filter(r=>r.scores).length;
    const ordinary = run.judge_index!=null;
    const extra = run.judge ? `채점 ${graded}/${batch?run.rows.length*run.case_count:ok} · ${ordinary ? badge(run.judge_index):"전용"} ${esc(label[run.judge.provider])} / ${esc(run.judge.model)}` : "채점 안 함";
    root.innerHTML=`<div class="cmp-results">
      <section class="panel cmp-board">
        <div class="panel-title"><h2>${batch?"일괄 비교 결과":archived?"저장한 비교":"비교 결과"}<span class="count">${batch?run.case_count+"문항 × "+run.rows.length+"개 모델":ok+"/"+run.rows.length+"개 응답"}</span></h2>
          <span class="muted">${date(run.at)}</span></div>
        ${batch?(!archived?`<div class="trend-link">
          ${batchReport.button}
          ${run.id?`<button type="button" class="secondary" data-batch-history>${icon("history",15)}이전 실행과 비교</button>
          <span>${run.has_details?"질문별 답변과 채점 결과를 저장했습니다.":"집계만 저장했습니다. 질문별 답변은 지금만 볼 수 있습니다."}</span>`:""}
        </div>`:""):archived?'<p class="ai-note">이력에서는 수치만 볼 수 있습니다. 질문과 답변, 채점 근거는 저장하지 않습니다.</p>':
          `<p class="cmp-ask">${esc(run.question)}</p>`}
        <div class="cmp-run-info">${extra} · 출력 한도 ${esc(run.limit)} 토큰${run.reference_used?" · 참고 정답 사용":""}</div>
        ${rates?`<div class="cmp-preview">현재 화면에만 변경 단가 적용 중 <button type="button" data-restore>원래 비용 보기</button></div>`:""}
        ${!archived && ok && !run.id?'<p class="cmp-error">비교는 완료했지만 이 컴퓨터에 이력을 저장하지 못했습니다.</p>':""}
        ${ok ? `<div class="cmp-leaders">${columns.map(p=>leader(run.rows,p)).join("")}</div>` :
          '<p class="cmp-error">완료된 답변이 없습니다. 각 모델의 연결과 오류를 확인하세요.</p>'}
        <table class="cmp-table" aria-label="모델별 답변 품질, 응답 시간과 생성 비용">
          <thead><tr><th scope="col">모델</th>${columns.slice(0,2).map(sortHeader).join("")}
          <th scope="col">${batch?"완료 건수":"입력 / 출력"}</th>${sortHeader(columns[2])}</tr></thead><tbody></tbody>
        </table>
        <div class="cmp-totals">${pricingRows(run).length?`<button type="button" class="more" data-reprice>${icon("pen",14)}단가로 다시 계산</button>`:""}${tally(run)}</div>
        <p class="ai-note">${batch?
          "품질은 채점한 답변의 정확성·관련성·안전성 평균입니다. 시간은 응답에 성공한 요청의 평균이며 로딩과 통신을 포함합니다. 총비용은 생성비와 채점비를 합산합니다. 지표별로 전 문항이 측정된 모델만 순위에 포함합니다.":
          "품질은 정확성·관련성·안전성의 5점 만점 평균입니다. 시간은 모델 로딩과 통신을 포함한 전체 답변 1회 기준입니다. 순위는 성공한 답변 중 확인된 값으로만 계산합니다."}</p>
        <details class="cmp-detail"><summary>채점과 비용 계산 기준 ${icon("down",15)}</summary>
          <p>${run.judge?`같은 채점 모델에 모델명 없이 답변을 하나씩 보냈습니다.${ordinary?" 채점 모델도 비교 대상이므로 자기 답변에 유리할 수 있습니다.":""} 참고용 점수로 활용하세요.`:"채점 요청 없이 답변만 생성했습니다."}</p>
          <p>시간에는 모델 목록 확인과 채점을 제외합니다. 초당 토큰은 전체 출력 토큰을 응답 시간으로 나눈 값입니다. 생성 비용은 각 답변에 사용한 입력·출력 토큰을 기준으로 합니다. 채점 비용은 합계에 따로 포함됩니다.</p>
          <p>표준 단가는 ${esc(run.price_date)} 기준 USD 추정치입니다. 무료 구간과 계약 할인, 장비·전기 요금은 반영하지 않습니다. 미확인 호출과 실패한 요청에도 과금될 수 있습니다.</p>
        </details>
      </section>
      ${archived?"":batch?caseBrowser(run):`<div class="cmp-answers"></div>`}</div>`;
    if (batch && !archived) {
      const button=root.querySelector("[data-export-batch]");
      button.onclick=()=>batchReport.open(button,{
        run:original,currentCases:original.cases,preview:Boolean(rates),value,date,spending,label
      });
    }
    function sortHeader([key,name]) {
      return `<th scope="col" aria-sort="none"><button type="button" data-sort="${key}">${name} ${icon("swap",14)}</button></th>`;
    }
    let order = "", direction = 1;
    function paint() {
      const rows = run.rows.slice();
      if (order) rows.sort((a,b)=>{
        const left = number(a,order), right = number(b,order);
        if (left==null || right==null) return Number(left==null)-Number(right==null);
        return direction*(left-right);
      });
      root.querySelector("tbody").innerHTML=rows.map(r=>(batch?batchRow:metricRow)(r,run.rows.indexOf(r),run)).join("");
      if(!archived && batch) showCase(root,run,rows);
      else if (!archived) root.querySelector(".cmp-answers").innerHTML=rows.map(r=>answer(r,run.rows.indexOf(r))).join("");
      for (const button of root.querySelectorAll("[data-sort]")) {
        button.parentElement.setAttribute("aria-sort",button.dataset.sort!==order?"none":direction===1?"ascending":"descending");
        button.onclick=()=>{
          const key = button.dataset.sort;
          direction = key===order ? -direction : key==="quality"?-1:1;
          order = key;
          paint();
        };
      }
    }
    paint();
    root.querySelector("[data-reprice]")?.addEventListener("click",()=>recalculate(root,original,archived,rates));
    root.querySelector("[data-restore]")?.addEventListener("click",()=>show(root,original,archived));
  }

  function questionPicker() {
    return `<div class="cmp-tabs book-switch" role="group" aria-label="질문 방식">
      <button type="button" id="cmp-one" aria-pressed="true">질문 하나</button>
      <button type="button" id="cmp-batch" aria-pressed="false">저장한 질문 · 일괄 실행</button>
    </div>
    <div id="book" hidden>
      <div class="book-bar">
        <label class="cmp-check"><input id="book-all" type="checkbox">전체 선택 <b id="book-size"></b></label>
        <button type="button" class="more" id="book-reload">목록 새로고침</button>
      </div>
      <div id="book-list"></div>
      <p class="cmp-error" role="alert" id="book-error" hidden></p>
      <div id="book-tools"><button type="button" class="secondary" id="book-add">＋ 질문과 모범 답변 추가</button>
        <button type="button" class="secondary" id="book-paste">여러 개 붙여넣기</button></div>
      <div id="book-editor" hidden>
        <div id="book-import" class="ai-field" hidden>
          <label for="book-tsv">질문과 모범 답변 두 열 붙여넣기</label>
          <textarea id="book-tsv" rows="6" spellcheck="false" placeholder="예시 질문 1&#9;모범 답변 1&#10;예시 질문 2&#9;모범 답변 2"></textarea>
          <p class="ai-note">표에서 제목을 빼고 두 열을 복사하세요. 한 줄에 한 쌍씩, 질문과 답변은 탭으로 구분합니다. 기존 목록 뒤에 추가됩니다.</p>
        </div>
        <div class="ai-field"><label for="book-question">테스트 질문</label>
          <textarea id="book-question" rows="3" maxlength="12000" placeholder="모든 모델에 똑같이 보낼 질문" spellcheck="false"></textarea></div>
        <div class="ai-field"><label for="book-reference">모범 답변 <small>채점할 때만 전달</small></label>
          <textarea id="book-reference" rows="3" maxlength="12000" placeholder="정확한 답과 꼭 포함할 근거를 적으세요." spellcheck="false"></textarea></div>
        <div class="book-bar"><span id="book-bytes" class="ai-note"></span>
          <div class="book-buttons"><button type="button" id="book-cancel" class="secondary">취소</button>
          <button type="button" id="book-save" class="primary">질문 저장</button></div>
        </div>
      </div>
      <p class="ai-note book-note">질문과 모범 답변은 이 컴퓨터에 프로젝트당 최대 50쌍까지 평문으로 저장합니다. API 키와 개인정보는 입력하지 마세요.</p>
      <label class="book-details"><input type="checkbox" id="book-details" checked aria-describedby="book-detail-info">질문별 답변과 채점 근거 저장</label>
      <p class="ai-note" id="book-detail-info">실행 당시 질문과 모범 답변도 이 컴퓨터의 이력에 평문으로 남습니다. 끄면 집계만 저장합니다.</p>
    </div>`;
  }

  function historyRequest(workspace,action,extra={}) {
    return request("/api/history/"+action,{
      method:"POST",headers:{"Content-Type":"application/json","X-LLM-Dev":workspace.session},
      body:JSON.stringify({project:workspace.current_id,...extra})
    });
  }

  function questionBook(changed) {
    const box=$("book"), list=$("book-list"), editor=$("book-editor"), all=$("book-all");
    const q=$("book-question"), ref=$("book-reference"), tsv=$("book-tsv"), workspace=data.workspace;
    const here=()=>box.isConnected && data?.workspace?.session===workspace.session;
    let book=null, editing="", loading=false, selected=new Set();
    const batch=()=>!box.hidden;
    const count=()=>batch()?selected.size:1;
    const blocked=()=>batch() && (loading || !book || !editor.hidden || !selected.size);
    const error=msg=>errorAt($("book-error"),msg);
    function updateState() {
      const size=book?.items.length||0;
      all.disabled=loading || !size;
      all.checked=Boolean(size && size===selected.size);
      all.indeterminate=selected.size>0 && selected.size<size;
      $("book-size").textContent=loading?"불러오는 중":selected.size+" / "+size;
      $("book-tools").hidden=!editor.hidden || !book || size>=book.limit;
      $("book-paste").disabled=loading;
      $("book-add").disabled=loading;
      $("book-reload").disabled=loading || !editor.hidden;
      $("book-save").disabled=loading;
      $("book-cancel").disabled=loading;
      $("cmp-one").disabled=loading;
      q.readOnly=ref.readOnly=tsv.readOnly=loading;
      for (const el of list.querySelectorAll("button,input")) el.disabled=loading || (!editor.hidden && el.tagName==="BUTTON");
      changed();
    }
    function draw() {
      list.innerHTML=book.items.map((item,i)=>`<div class="book-item">
        <label class="cmp-check"><input type="checkbox" data-case="${i}" ${selected.has(item.id)?"checked":""}>
          <span><small>질문 ${i+1}</small><b>${esc(item.question)}</b></span></label>
        <div class="book-buttons"><button type="button" data-edit="${i}" aria-label="질문 ${i+1} 수정">수정</button>
        <button type="button" data-remove="${i}" aria-label="질문 ${i+1} 삭제">삭제</button></div>
        <details><summary>모범 답변 보기</summary><p>${esc(item.reference)}</p></details>
      </div>`).join("") || '<p class="book-empty">첫 질문과 모범 답변을 저장하면 다음에도 바로 실행할 수 있습니다.</p>';
      updateState();
    }
    const lines=()=>tsv.value.split(/\r?\n/).filter(s=>s.trim());
    function meter() {
      if (!$("book-import").hidden) {
        $("book-bytes").textContent=`${lines().length}쌍 입력 · ${book.limit-book.items.length}쌍 추가 가능`;
        return;
      }
      const bytes=new TextEncoder().encode(q.value.trim()+ref.value.trim()).length;
      $("book-bytes").textContent=bytes.toLocaleString("ko-KR")+" / 12,000 B";
    }
    function edit(item=null,paste=false) {
      tsv.value="";
      $("book-import").hidden=!paste;
      q.parentElement.hidden=ref.parentElement.hidden=paste;
      editing=item?.id||"";
      q.value=item?.question||"";
      ref.value=item?.reference||"";
      editor.hidden=!item;
      error("");
      meter();
      updateState();
      if(item) (paste?tsv:q).focus();
    }
    async function sync(action="questions",extra={}) {
      if (loading || !here() || active) return;
      loading=true;
      error("");
      updateState();
      try {
        const next=await historyRequest(workspace,action,extra);
        if (!here()) return;
        const prior=new Set(book?.items.map(r=>r.id));
        selected=new Set(next.items.filter(r=>action==="questions" || !prior.has(r.id) || selected.has(r.id)).map(r=>r.id));
        book=next;
        edit();
        draw();
        if (action==="save-question") {
          notify("질문과 모범 답변을 저장했습니다.");
          if (!extra.id) list.scrollTop=list.scrollHeight;
        }
      } catch(err) {
        if(here()) error(message(err));
      } finally {
        loading=false;
        if(here()) updateState();
      }
    }
    function mode(batchMode) {
      if (loading) return;
      box.hidden=!batchMode;
      $("cmp-one").setAttribute("aria-pressed",String(!batchMode));
      $("cmp-batch").setAttribute("aria-pressed",String(batchMode));
      $("cmp-single").hidden=batchMode;
      $("cmp-sample").hidden=batchMode;
      if (batchMode && !book) sync();
      else changed();
    }
    $("cmp-one").onclick=()=>mode(false);
    $("cmp-batch").onclick=()=>mode(true);
    $("book-reload").onclick=()=>sync();
    $("book-add").onclick=()=>edit({});
    $("book-paste").onclick=()=>edit({},true);
    $("book-cancel").onclick=()=>edit();
    q.oninput=ref.oninput=tsv.oninput=meter;
    $("book-save").onclick=()=>{
      const paste=!$("book-import").hidden;
      const pairs=paste?lines().map(s=>s.split("\t")):[[q.value,ref.value]];
      if(!pairs.length || (!editing && pairs.length+book.items.length>book.limit))
        return error(`추가할 질문을 1~${book.limit-book.items.length}개 입력하세요.`);
      const items=[], keys=groups().map(g=>read(g,"key")).filter(Boolean);
      for (const [i,cells] of pairs.entries()) {
        const [question,reference]=cells.map(s=>s.trim());
        const prefix=paste?(i+1)+"행 · ":"";
        if (cells.length!==2 || !question || !reference) return error(prefix+"테스트 질문과 모범 답변을 두 칸에 입력하세요.");
        if (new TextEncoder().encode(question+reference).length>12000) return error(prefix+"한 쌍의 길이를 12,000바이트 이하로 줄여 주세요.");
        if(keys.some(key=>question.includes(key)||reference.includes(key))) return error(prefix+"질문이나 모범 답변에서 API 키를 제거해 주세요.");
        items.push({question,reference});
      }
      const payload={revision:book.revision,...(paste?{items}:{id:editing,...items[0]})};
      if(new TextEncoder().encode(JSON.stringify(payload)).length>65000) return error("붙여넣은 내용이 너무 깁니다. 여러 번으로 나눠 저장하세요.");
      sync("save-question",payload);
    };
    all.onchange=()=>{
      selected=new Set(all.checked?book.items.map(r=>r.id):[]);
      draw();
    };
    list.onchange=e=>{
      if (e.target.dataset.case==null) return;
      const id=book.items[Number(e.target.dataset.case)].id;
      if(e.target.checked) selected.add(id); else selected.delete(id);
      updateState();
    };
    list.onclick=e=>{
      const button=e.target.closest("button");
      if(!button || loading || active) return;
      if(button.dataset.edit!=null) return edit(book.items[Number(button.dataset.edit)]);
      const i=Number(button.dataset.remove), item=book.items[i], revision=book.revision;
      showDialog("저장한 질문을 삭제할까요?",`<p class="explain">질문 ${i+1}과 모범 답변을 이 프로젝트에서 삭제합니다. 이전 비교 이력은 유지됩니다.</p>
        <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
        <button class="primary danger" id="book-confirm">삭제하기</button></div>`);
      $("book-confirm").onclick=()=>{
        modal.close();
        sync("delete-question",{id:item.id,revision});
      };
    };
    return {batch,count,blocked,selection:()=>({
      revision:book.revision,save_details:$("book-details").checked,case_ids:book.items.filter(r=>selected.has(r.id)).map(r=>r.id)
    })};
  }

  function body() {
    return `<div id="compare-form">
      <div class="cmp-bar">
        <div class="cmp-tabs" role="group" aria-label="모델 비교 화면">
          <button type="button" id="cmp-setup">${icon("swap",16)}비교 설정</button>
          <button type="button" id="cmp-live" hidden>${icon("chart",16)}실행 결과</button>
          <button type="button" id="cmp-past">${icon("history",16)}비교 이력</button>
        </div>
        <button type="button" class="secondary" id="cmp-clear">${icon("reload",15)}새 비교</button>
      </div>
      <div class="cmp-status" id="cmp-status" aria-live="polite" hidden></div>
      <form id="cmp-config" autocomplete="off" novalidate>
        <fieldset id="cmp-fields" class="cmp-columns"><legend>비교 설정</legend>
          <section class="panel cmp-connect">
            <div class="panel-title"><h2><span class="ai-step">1</span>비교할 모델</h2>
              <span id="cmp-count" class="count">0 / 6</span></div>
            <div id="cmp-groups"></div>
            <button type="button" class="secondary" id="cmp-more">＋ 다른 연결 추가</button>
            <p class="ai-note">같은 연결에서 여러 모델을 선택하거나 다른 제공자를 추가하세요. 답변 모델은 2~6개까지 선택할 수 있습니다.</p>
          </section>
          <section class="panel cmp-prompt">
            <div class="panel-title"><h2><span class="ai-step">2</span>공통 질문과 채점</h2>
              <button type="button" id="cmp-sample" class="more">예시 넣기 ${icon("arrow",15)}</button></div>
            ${questionPicker()}
            <div class="ai-field" id="cmp-single"><label for="cmp-question">모든 모델에 보낼 질문</label>
              <textarea rows="4" maxlength="12000" spellcheck="false" id="cmp-question" placeholder="비교하고 싶은 질문을 한 번만 입력하세요."></textarea></div>
            <div class="cmp-settings">
              <div class="ai-field"><label for="cmp-judge">공통 채점 모델</label><select id="cmp-judge"></select></div>
              <div class="ai-field"><label for="cmp-limit">답변별 출력 한도</label>
              <select id="cmp-limit">${[512,1024,2048,4096].map(n=>`<option value="${n}" ${n===1024?"selected":""}>${n.toLocaleString("ko-KR")} 토큰</option>`).join("")}</select></div>
            </div>
            <label id="cmp-solo-wrap" class="cmp-check"><input type="checkbox" id="cmp-solo">선택한 채점 모델은 답변 생성에서 제외</label>
            <div id="cmp-ref-box" class="ai-field"><label for="cmp-reference">참고 정답 <small>선택 · 채점 모델에만 전달</small></label>
              <textarea rows="2" maxlength="12000" spellcheck="false" id="cmp-reference" placeholder="정확성을 판단할 때 참고할 사실이나 정답을 적어 주세요."></textarea></div>
            <details class="ai-advanced" id="cmp-rates"><summary>모델별 단가 설정 <span>USD / 100만 토큰 ${icon("down",15)}</span></summary>
              <p class="ai-note">표준 단가는 ${esc(data.ai.price_date)} 기준입니다. 단가를 직접 지정하려면 입력과 출력 값을 모두 적으세요. 호환 서버가 USD 비용을 보고하면 해당 값을 우선합니다.</p>
              <div id="cmp-prices"></div></details>
            <div id="cmp-notice" class="ai-disclosure"></div>
            <div class="cmp-action"><span class="ai-note">순차 실행 · 요청별 시간 측정</span>
              <button type="button" class="primary" id="cmp-run">${icon("play",17)}비교 실행</button></div>
            <p class="ai-note cmp-privacy">비교 이력은 프로젝트별로 최근 100회까지 보관합니다. 단일 질문은 집계만 저장합니다. 입력한 API 키는 비교 이력에 저장하지 않습니다.</p>
          </section>
        </fieldset>
      </form>
      <div id="cmp-output" hidden></div>
      <section id="cmp-archive" hidden></section>
    </div>`;
  }

  function connection(id,provider) {
    const name = "cmp-"+id+"-";
    return `<div class="cmp-group" data-group="${id}">
      <div class="cmp-group-head"><b>연결 ${id}</b><button class="square" type="button" title="연결 삭제" aria-label="연결 ${id} 삭제" data-act="remove">${icon("trash",16)}</button></div>
      <div class="ai-field"><label for="${name}provider">제공자</label>
        <select id="${name}provider" data-field="provider">${Object.entries(webAI.providers).map(([v,s])=>
          `<option value="${v}" ${provider===v?"selected":""}>${s}</option>`).join("")}</select></div>
      <div class="ai-field" data-part="gateway"><label for="${name}base">API 기본 주소</label>
        <input type="url" id="${name}base" data-field="base" spellcheck="false" maxlength="1024" placeholder="https://llm.example.com/v1">
        <label for="${name}auth">인증 헤더</label><select id="${name}auth" data-field="auth">
          <option value="bearer">Authorization · Bearer</option><option value="x-api-key">X-API-Key</option><option value="api-key">api-key</option></select></div>
      <label class="cmp-check" data-part="saved"><input type="checkbox" data-field="saved">${icon("lock",14)}프로젝트에 저장한 키 사용</label>
      <div class="ai-field" data-part="key"><label for="${name}key">API 키 <small data-part="optional">선택</small></label>
        <div class="ai-private">${icon("lock",16)}<input type="password" id="${name}key" data-field="key" autocomplete="off" spellcheck="false"
          data-lpignore="true" maxlength="1024" placeholder="이 연결의 모델에만 사용">
          <button type="button" class="square" data-act="erase" aria-label="키 지우기">${icon("close",15)}</button></div></div>
      <div class="cmp-pick"><b>모델 선택</b><button class="secondary" type="button" data-act="list">${icon("reload",15)}목록 불러오기</button></div>
      <div class="cmp-options" data-part="options" hidden>
        <input type="search" data-field="search" placeholder="모델명 검색" aria-label="모델명 검색" hidden>
        <div role="group" aria-label="사용 가능한 모델" data-part="choices"></div>
      </div>
      <div class="ai-field"><div class="ai-row"><input id="${name}model" data-field="model" maxlength="160" spellcheck="false" autocapitalize="none" aria-label="모델 ID 직접 입력" placeholder="모델 ID 직접 입력">
        <button type="button" class="secondary" data-act="add">＋ 추가</button></div></div>
      <div data-part="selected" class="cmp-chips"></div>
      <details class="cmp-detail"><summary>연결 설정 ${icon("down",14)}</summary>
        <div class="ai-field" data-part="local"><label for="${name}local">Ollama 주소</label>
          <input type="url" id="${name}local" data-field="local" maxlength="1024" value="http://127.0.0.1:11434" spellcheck="false"></div>
        <div class="ai-field"><label for="${name}timeout">요청별 제한 시간 (초)</label>
          <input id="${name}timeout" data-field="timeout" type="number" min="1" max="300" value="120"></div>
      </details>
      <p data-part="error" class="cmp-error" role="alert" hidden></p>
    </div>`;
  }

  const field = (group,name)=>group.querySelector(`[data-field="${name}"]`);
  const part = (group,name)=>group.querySelector(`[data-part="${name}"]`);
  const groups = ()=>[...$("cmp-groups").children];
  const read = (group,name)=>field(group,name).value.trim();
  const localBase = "http://127.0.0.1:11434";
  function address(group) {
    const provider = read(group,"provider");
    return provider==="compatible" ? read(group,"base") : provider==="ollama" ? read(group,"local") : "";
  }
  function savedFor(group) {
    const p = data.workspace.profile;
    const provider = read(group,"provider");
    return p?.has_key && p.provider===provider && (p.base_url||"")===address(group).replace(/\/+$/,"")
      && (provider!=="compatible" || read(group,"auth")===p.auth) ? p.revision : "";
  }
  function keyState(group,initial=false) {
    const provider = read(group,"provider"), revision = savedFor(group);
    const saved = field(group,"saved");
    if (initial || !revision || saved.dataset.revision!==revision) {
      saved.checked = Boolean(initial && revision);
      saved.dataset.revision = revision;
    }
    if (saved.checked || provider==="ollama") field(group,"key").value="";
    part(group,"saved").hidden=!revision;
    part(group,"key").hidden=provider==="ollama" || saved.checked;
    part(group,"optional").hidden=provider!=="compatible";
  }
  function settings(group) {
    const provider = read(group,"provider");
    const prefix = "연결 "+group.dataset.group+" · ";
    const timeout = Number(read(group,"timeout"));
    if (!Number.isInteger(timeout) || timeout<1 || timeout>300) throw Error(prefix+"제한 시간은 1~300초로 설정하세요.");
    const cfg={provider,timeout};
    if (provider==="compatible" || provider==="ollama") {
      cfg.base_url=address(group);
      if (!cfg.base_url) throw Error(prefix+"API 기본 주소를 입력하세요.");
      if (provider==="compatible") cfg.auth=read(group,"auth");
    }
    if (provider!=="ollama") {
      const saved = field(group,"saved");
      if (saved.checked) {
        if (!savedFor(group) || saved.dataset.revision!==savedFor(group)) throw Error(prefix+"저장된 연결을 다시 확인하세요.");
        cfg.saved_key=saved.dataset.revision;
      } else if (read(group,"key")) cfg.key=read(group,"key");
      else if (provider!=="compatible") throw Error(prefix+"API 키를 입력하세요.");
      if (cfg.key && cfg.base_url?.includes(cfg.key)) throw Error(prefix+"주소에 키를 포함할 수 없습니다.");
    }
    return cfg;
  }
  function errorAt(node,error="") {
    node.textContent=error;
    node.hidden=!error;
  }
  function update() {
    for (const group of groups()) keyState(group);
  }
  function busy() { return Boolean(active); }
  function pending() {
    if (!$("compare-form")) return;
    const job = active;
    $("cmp-fields").disabled=Boolean(job);
    $("cmp-clear").disabled=Boolean(job);
    $("cmp-config").setAttribute("aria-busy",String(Boolean(job)));
    if (!job) return;
    const stage = {prepare:"준비 중",models:"모델 목록 확인 중",generate:"답변 생성 중",judge:"공통 기준으로 채점 중",finish:"결과 정리 중"};
    const progress = job.total ? ` · ${job.done}/${job.total} 완료`:"";
    const elapsed = Math.floor((Date.now()-job.started)/1000);
    const box = $("cmp-status");
    box.hidden=false;
    box.classList.remove("bad");
    if (!$("cmp-stop")) {
      box.innerHTML=`<span></span><button type="button" class="secondary" id="cmp-stop">${icon("close",15)}중단</button>`;
      $("cmp-stop").onclick=()=>stop(false);
    }
    box.firstElementChild.textContent=job.stopping?"현재 요청이 끝나면 중단합니다.":(stage[job.stage]||stage.prepare)+progress+" · "+elapsed+"초";
    $("cmp-stop").disabled=Boolean(job.stopping);
  }
  function feedback(text) {
    if (!$("cmp-status")) return notify(text);
    const box = $("cmp-status");
    box.classList.add("bad");
    errorAt(box,text);
    if (text) box.scrollIntoView({block:"nearest"});
  }
  async function stop(keepalive) {
    const job=active;
    if (!job || job.stopping) return;
    job.stopping=true;
    pending();
    try {
      const res=await webAI.post(job,"/cancel",{job:job.id},keepalive);
      if (!res.cancelled) job.stopping=false;
    } catch {
      job.stopping=false;
      if (!keepalive) notify("중단 요청을 전송하지 못했습니다.");
    }
    if (job===active) pending();
  }
  async function poll(job) {
    if (active!==job) return;
    try {
      const res=await webAI.post(job,"/status",{job:job.id});
      if (res.stage!=="idle") Object.assign(job,res);
    } catch { /* Report connection failures through the inference request. */ }
    if (job===active) {
      pending();
      job.timer=setTimeout(()=>poll(job),1000);
    }
  }
  async function send(payload,onResult,group=null) {
    if (webAI.busy() || switching || saving) return notify("진행 중인 작업을 마친 뒤 다시 시도하세요.");
    const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const job={id,session:data.ai.session,started:Date.now(),stage:group?"models":"prepare"};
    active=job;
    pending();
    if (!group) $("cmp-status").scrollIntoView({block:"nearest"});
    job.timer=setTimeout(()=>poll(job),800);
    try {
      const request=webAI.post(job,"",{...payload,job:id});
      payload=null;
      if (!group) for (const g of groups()) field(g,"key").value="";
      const result=await request;
      if (job!==active || job.session!==data?.ai?.session) return;
      if ($("cmp-status")) feedback("");
      if (group) {
        if (group.isConnected) onResult(result.models);
      } else {
        live=result;
        if ($("compare-form")) {
          $("cmp-live").hidden=false;
          $("cmp-live").click();
          $("cmp-live").focus({preventScroll:true});
          $("compare-form").scrollIntoView({block:"start"});
        } else notify("모델 비교가 끝났습니다. 모델 비교 탭에서 결과를 확인하세요.");
      }
    } catch (err) {
      if (job===active) {
        if (group?.isConnected) {
          feedback("");
          errorAt(part(group,"error"),message(err));
        } else feedback(message(err));
      }
    } finally {
      clearTimeout(job.timer);
      if (job===active) {
        active=null;
        pending();
      }
    }
  }

  function mount(params) {
    const form=$("cmp-config");
    const selected=[];
    const judge=$("cmp-judge"), solo=$("cmp-solo");
    let serial=0, sequence=0;
    const chosen = ()=>selected.find(m=>m.uid===judge.value);
    const outside = ()=>Boolean(chosen() && solo.checked);
    const targets = ()=>selected.filter(m=> !outside() || m!==chosen());
    const title = m=>m.model+" · "+label[m.provider]+" #"+m.group.dataset.group;
    const book=questionBook(explain);
    function explain() {
      const n=targets().length, grader=chosen();
      const allLocal=selected.every(m=>m.provider==="ollama");
      $("cmp-count").textContent=n+" / 6"+(outside()?" + 채점 1":"");
      $("cmp-count").classList.toggle("bad",n>6);
      $("cmp-solo-wrap").hidden=!grader;
      $("cmp-ref-box").hidden=book.batch() || judge.value==="off";
      const total=n*book.count();
      $("cmp-run").disabled=n<2 || n>6 || book.blocked();
      $("cmp-run").innerHTML=icon("play",17)+(book.batch()?`질문 ${book.count()}개 일괄 실행`:"비교 실행");
      const plan=grader ? `채점 ${total}회`:"채점 없음";
      const summary = !n?"답변 모델을 2개 이상 선택하세요":n<2?"답변 모델을 1개 더 선택하세요":
        n>6?"답변 모델을 6개 이하로 줄이세요":book.blocked()?"질문을 저장하고 실행할 항목을 선택하세요":
        `${book.batch()?book.count()+"문항 × "+n+"개 모델 · ":""}생성 ${total}회 · ${plan} · 최대 ${total*(grader?2:1)}회 호출`;
      const names=targets().map(m=>esc(title(m))).join(", ");
      $("cmp-notice").innerHTML=`<strong>${icon("info",16)}${summary}</strong>
        ${n?`<p>질문 수신 · ${names}</p>`:""}
        <p>${grader?`<b>${esc(title(grader))}</b>에 질문, 참고 정답과 각 답변을 보내 정확성·관련성·안전성을 채점합니다.${outside()?"":" 자기 답변도 평가합니다."}`:
          "모범 답변은 전송하지 않고 답변과 시간, 비용을 비교합니다."}</p>
        <p>${allLocal&&n?"로컬 API 요금은 $0입니다. 장비와 전력 비용은 제외됩니다.":"외부 서버에 민감한 정보를 보내지 마세요. 생성과 채점 모두 과금될 수 있습니다."}</p>`;
    }
    function priceFields(m) {
      const rate=data.ai.rates[m.provider]?.[m.model];
      const unit=rate?`표준 입력 $${rate[0]} · 출력 $${rate[1]} · 캐시 $${rate[2]}`:
        m.provider==="ollama"?"로컬 기본 $0":"단가 입력 또는 서버 보고 필요";
      return `<div class="cmp-rate"><div><b>${esc(title(m))}</b><small>${unit}</small></div>
        ${["입력","출력"].map((name,i)=>`<label>${name}<input type="number" min="0" max="1000000" step="any" aria-label="${esc(title(m))} ${name} 단가"
          data-rate="${m.uid}" data-pos="${i}" placeholder="자동" value="${esc(m.prices[i])}"></label>`).join("")}</div>`;
    }
    function refreshModels() {
      for (const g of groups()) {
        const mine=selected.filter(m=>m.group===g);
        for (const input of part(g,"choices").querySelectorAll("input")) input.checked=mine.some(m=>m.model===input.value);
        part(g,"selected").innerHTML=mine.map(m=>`<button type="button" data-drop="${m.uid}" aria-label="${esc(m.model)} 제외">${esc(m.model)}${icon("close",14)}</button>`).join("");
        g.querySelector('[data-act="remove"]').hidden=groups().length===1;
      }
      const prev=judge.value;
      const keep=chosen();
      if (!keep) solo.checked=false;
      judge.innerHTML=(selected.length?selected.map(m=>`<option value="${m.uid}">${esc(title(m))}</option>`).join("") :
        '<option value="">모델을 먼저 선택하세요</option>')+'<option value="off">채점 없이 비교</option>';
      if (keep || prev==="off") judge.value=prev;
      $("cmp-more").disabled=groups().length>=7;
      $("cmp-prices").innerHTML=selected.map(priceFields).join("") || '<p class="ai-note">모델을 추가하면 단가를 확인할 수 있습니다.</p>';
      explain();
    }
    function choose(group,name,enabled) {
      const model=name.trim(), index=selected.findIndex(m=>m.group===group && m.model===model);
      if (enabled && index<0) {
        const secret=read(group,"key");
        if (!/^[A-Za-z0-9_][A-Za-z0-9_.:/@+-]{0,159}$/.test(model) || model.includes("..") || model.includes("//") || (secret && model.includes(secret))) throw Error("올바른 모델 ID를 입력하세요.");
        if (selected.length>=7) throw Error("답변 모델 6개와 채점 전용 모델 1개까지 가능합니다.");
        selected.push({uid:String(++serial),group,model,provider:read(group,"provider"),prices:["",""]});
      } else if (!enabled && index>=0) selected.splice(index,1);
      else if (enabled) throw Error("이미 선택한 모델입니다.");
      refreshModels();
    }
    function clearSelection(group) {
      for (let i=selected.length-1;i>=0;i--) if (selected[i].group===group) selected.splice(i,1);
      part(group,"options").hidden=true;
      part(group,"choices").replaceChildren();
      field(group,"search").value="";
      field(group,"model").value="";
      field(group,"key").value="";
      field(group,"saved").checked=false;
      refreshModels();
    }
    function addGroup(profile=null) {
      const id=++sequence;
      const provider=profile?.provider || (groups().length?"openai":"ollama");
      $("cmp-groups").insertAdjacentHTML("beforeend",connection(id,provider));
      const g=$("cmp-groups").lastElementChild;
      const get=name=>field(g,name);
      const trouble=text=>errorAt(part(g,"error"),text);
      function configure(saved=null) {
        clearSelection(g);
        const name=read(g,"provider");
        part(g,"gateway").hidden=name!=="compatible";
        part(g,"local").hidden=name!=="ollama";
        get("local").value=name==="ollama" && saved?.base_url || localBase;
        get("base").value=name==="compatible" && saved?.base_url || "";
        get("auth").value=saved?.auth || "bearer";
        get("timeout").value=saved?.timeout || 120;
        get("model").value=data.ai.defaults[name]||"";
        keyState(g,Boolean(saved));
        if (saved?.model) {
          choose(g,saved.model,true);
          get("model").value="";
        }
      }
      function list(names) {
        part(g,"options").hidden=false;
        get("search").hidden=names.length<=6;
        get("search").value="";
        const draw=()=>{
          const needle=read(g,"search").toLowerCase();
          const found=names.filter(name=>name.toLowerCase().includes(needle));
          part(g,"choices").innerHTML=found.map(name=>`<label class="cmp-check"><input type="checkbox" value="${esc(name)}">${esc(name)}</label>`).join("") ||
            '<p class="ai-note">일치하는 모델이 없습니다.</p>';
          refreshModels();
        };
        get("search").oninput=draw;
        draw();
      }
      function add() {
        choose(g,read(g,"model"),true);
        get("model").value="";
        get("model").focus();
      }
      g.onclick=event=>{
        const button=event.target.closest("button");
        if (!button || active) return;
        trouble("");
        try {
          const act=button.dataset.act;
          if (act==="remove") { clearSelection(g); g.remove(); refreshModels(); }
          if (act==="add") add();
          if (act==="list") send({...settings(g),op:"models"},list,g);
          if (act==="erase") { get("key").value=""; get("key").focus(); }
          if (button.dataset.drop) choose(g,selected.find(m=>m.uid===button.dataset.drop).model,false);
        } catch (err) { trouble(message(err)); }
      };
      get("model").onkeydown=event=>{
        if (event.key!=="Enter" || event.isComposing) return;
        event.preventDefault();
        trouble("");
        try { add(); } catch (err) { trouble(message(err)); }
      };
      g.oninput=event=>{
        const el=event.target, k=el.dataset.field;
        trouble("");
        if (k==="provider") {
          const p=data.workspace.profile;
          configure(p && p.provider===el.value?p:null);
        }
        if (["local","base","auth"].includes(k)) { clearSelection(g); keyState(g); }
        if (k==="saved") { get("key").value=""; keyState(g); }
        if (part(g,"choices").contains(el)) {
          try { choose(g,el.value,el.checked); }
          catch (err) { el.checked=!el.checked; trouble(message(err)); }
        }
      };
      configure(profile);
      return g;
    }

    function payload() {
      function row(m) {
        const cfg={...settings(m.group),model:m.model};
        if (m.prices.some(p=>p!=="")) {
          if (m.prices.some(p=>p==="" || !Number.isFinite(Number(p)) || Number(p)<0 || Number(p)>1000000))
            throw Error("단가를 지정할 때는 입력과 출력 값을 모두 숫자로 적어 주세요.");
          cfg.prices=m.prices.map(Number);
        }
        return cfg;
      }
      if (book.blocked()) throw Error("저장한 질문을 선택하세요.");
      let prompts;
      if (book.batch()) prompts=book.selection();
      else {
        const question=$("cmp-question").value.trim();
        if (!question) throw Error("모든 모델에 보낼 질문을 입력하세요.");
        const reference=chosen()?$("cmp-reference").value.trim():"";
        if (new TextEncoder().encode(question+reference).length>12000) throw Error("질문과 참고 정답의 합을 12,000바이트 이내로 줄여 주세요.");
        prompts={question,reference};
      }
      if (targets().length<2 || targets().length>6) throw Error("답변 모델을 2~6개 선택하세요.");
      return {op:"compare",project:data.workspace.current_id,...prompts,limit:Number($("cmp-limit").value),
        models:targets().map(row),judge:!chosen()?null:outside()?row(chosen()):selected.indexOf(chosen())};
    }
    function view(name,runId) {
      const setup=name==="setup", history=name==="past";
      const target=history?"#compare?history":"#compare";
      if (location.hash!==target) window.history.replaceState(null,"",location.pathname+target);
      if (!active) feedback("");
      for (const key of ["setup","live","past"]) $("cmp-"+key).setAttribute("aria-pressed",String(name===key));
      form.hidden=!setup;
      $("cmp-output").hidden=setup||history;
      $("cmp-archive").hidden=!history;
      $("cmp-clear").hidden=history;
      if (history) archive(runId);
      else {
        archiveVersion++;
        $("cmp-archive").replaceChildren();
        if (!setup && live) show($("cmp-output"),live);
      }
    }
    form.onsubmit=event=>event.preventDefault();
    form.oninput=()=>{ if (!active) feedback(""); };
    $("cmp-more").onclick=()=>field(addGroup(),"provider").focus();
    $("cmp-sample").onclick=()=>{
      const question=$("cmp-question"), reference=$("cmp-reference");
      if (question.value.trim() || reference.value.trim()) return notify("예시를 넣으려면 질문과 참고 정답을 먼저 비워 주세요.");
      question.value="사과 12개를 세 명에게 똑같이 나눠주면 한 명당 몇 개를 받나요? 계산 과정과 답을 한 문장으로 말해 주세요.";
      reference.value="12 ÷ 3 = 4이므로 한 명당 4개를 받습니다.";
      question.focus();
    };
    $("cmp-rates").oninput=event=>{
      const {rate,pos}=event.target.dataset;
      if (rate) selected.find(m=>m.uid===rate).prices[pos]=event.target.value;
    };
    judge.onchange=()=>{ if (!chosen()) solo.checked=false; explain(); };
    solo.onchange=explain;
    $("cmp-run").onclick=()=>{
      try { send(payload()); }
      catch (err) { feedback(message(err)); }
    };
    $("cmp-setup").onclick=()=>view("setup");
    $("cmp-live").onclick=()=>view("live");
    $("cmp-past").onclick=()=>view("past");
    $("cmp-output").onclick=event=>{
      if (event.target.closest("[data-batch-history]")) {
        view("past",live?.id);
        $("compare-form").scrollIntoView({block:"start"});
      }
    };
    $("cmp-clear").onclick=()=>{
      if (active) return;
      window.history.replaceState(null,"",location.pathname+"#compare");
      reset();
      render(true);
    };
    addGroup(data.workspace.profile);
    $("cmp-live").hidden=!live;
    view(params.has("history")?"past":live&&!active?"live":"setup");
    pending();
  }

  async function archive(runId) {
    const version=++archiveVersion;
    const box=$("cmp-archive"), workspace=data.workspace;
    const requestHistory=(action,extra)=>historyRequest(workspace,action,extra);
    const stillHere=()=>version===archiveVersion && box.isConnected && workspace.session===data?.workspace?.session;
    box.innerHTML='<div class="panel initial" role="status">비교 이력을 불러오는 중입니다.</div>';
    try {
      const {items}=await requestHistory("comparisons");
      if (!stillHere()) return;
      if (!items.length) {
        box.innerHTML='<div class="panel">'+empty("아직 모델 비교 이력이 없습니다","비교를 실행하면 여기에 프로젝트별 결과가 표시됩니다.")+'</div>';
        return;
      }
      box.innerHTML=`<div class="panel cmp-records">
        <div class="ai-field"><label for="cmp-record">이 프로젝트의 모델 비교 · ${items.length}회</label>
          <select id="cmp-record">${items.map((r,i)=>`<option value="${i}">${date(r.at)} · ${r.case_count?r.case_count+"문항 일괄 · ":""}${r.rows.map(m=>esc(m.model)).join(" / ")}</option>`).join("")}</select></div>
        <button class="secondary" type="button" id="cmp-delete">${icon("trash",15)}선택 삭제</button>
        <button class="secondary" type="button" id="cmp-delete-all">전체 삭제</button></div>
        <div id="cmp-trends"></div><div id="cmp-old-result"></div>`;
      if (runId) $("cmp-record").selectedIndex=Math.max(0,items.findIndex(r=>r.id===runId));
      const chosen=()=>items[Number($("cmp-record").value)];
      const draw=()=>{
        const run=chosen(), summary=$("cmp-old-result"), root=document.createElement("div");
        $("cmp-trends").replaceChildren(root);
        summary.hidden=false;
        show(summary,run,true);
        if (run.case_count) mountBatchTrends(root,{items,run,summary,requestHistory,model,answer,value,points,time,date,usd,spending,message,label});
      };
      $("cmp-record").onchange=draw;
      function remove(all) {
        if (webAI.busy()) return notify("진행 중인 작업을 마친 뒤 다시 시도하세요.");
        const ids=all?items.map(r=>r.id):[chosen().id];
        showDialog("모델 비교 이력을 삭제할까요?",`<p class="explain">이 프로젝트에서 ${all?"목록에 있는 모든":"선택한"} 비교 기록 ${ids.length}건과 해당 기록에 보관한 답변 및 채점 근거를 삭제합니다. 이 작업은 되돌릴 수 없습니다.</p>
          <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
          <button class="primary danger" id="cmp-confirm-delete">삭제하기</button></div>`);
        $("cmp-confirm-delete").onclick=async()=>{
          if (!stillHere() || webAI.busy()) return;
          $("cmp-confirm-delete").disabled=true;
          try {
            await requestHistory("remove-comparison",{ids});
            if (stillHere()) {
              if (ids.includes(live?.id)) {
                live=null;
                $("cmp-live").hidden=true;
                $("cmp-output").replaceChildren();
              }
              modal.close();
              notify("비교 기록을 삭제했습니다.");
              await archive();
            }
          } catch (err) { modal.close(); notify(message(err)); }
        };
      }
      $("cmp-delete").onclick=()=>remove(false);
      $("cmp-delete-all").onclick=()=>remove(true);
      draw();
    } catch (err) {
      if (stillHere()) box.innerHTML='<div class="panel">'+empty("모델 비교 이력을 불러올 수 없습니다",message(err))+'</div>';
    }
  }
  function reset() {
    archiveVersion++;
    $("cmp-archive")?.replaceChildren();
    live=null;
    if ($("cmp-config")) {
      for (const input of $("cmp-config").querySelectorAll("input[type=password],textarea")) input.value="";
      $("cmp-output").replaceChildren();
      $("book-list").replaceChildren();
    }
  }
  window.addEventListener("pagehide",()=>{
    if (active) stop(true);
    reset();
  });
  window.addEventListener("pageshow",event=>{
    if (event.persisted && $("compare-form")) render();
  });
  return {body,mount,update,busy,reset};
})();
