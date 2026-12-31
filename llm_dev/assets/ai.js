"use strict";

// Loaded only by the live server. Saved keys are resolved by the server, never sent to this form.
const webAI = (() => {
  const providers = {
    ollama: "Ollama · 로컬 모델", openai: "OpenAI", anthropic: "Anthropic · Claude",
    gemini: "Google · Gemini", compatible: "사내 서버 · OpenAI 호환"
  };
  const modes = {review:"프로젝트 진단", judge:"답변 평가", both:"둘 다 실행"};
  const sources = {manual:"직접 입력", file:"응답 파일", endpoint:"로컬 API"};
  const stages = {models:"모델 목록을 불러오고 있습니다", check:"응답을 확인하고 있습니다",
    prepare:"실행을 준비하고 있습니다", review:"프로젝트를 진단하고 있습니다",
    judge:"답변을 채점하고 있습니다", finish:"결과를 정리하고 있습니다"};
  let active = null, result = null;
  let profile = null, writing = false;
  const value = id => $(`ai-${id}`).value;
  const choice = name => $("ai-form").elements.namedItem(name).value;
  const set = (id, text) => { $(`ai-${id}`).textContent = text; };

  function tabs(name, options, selected) {
    return `<div class="ai-tabs">${Object.entries(options).map(([key, label]) =>
      `<label><input type="radio" name="${name}" value="${key}" ${selected === key ? "checked" : ""}>
       <span>${label}</span></label>`).join("")}</div>`;
  }
  function password(id, title, placeholder) {
    return `<div class="ai-field"><label for="ai-${id}">${title}</label>
      <div class="ai-private">${icon("lock",16)}
        <input id="ai-${id}" type="password" maxlength="1024" placeholder="${placeholder}"
          autocomplete="off" spellcheck="false" autocapitalize="none" data-lpignore="true">
        <button type="button" class="square" data-clear="${id}" aria-label="${title} 지우기" title="지우기">${icon("close",15)}</button>
      </div></div>`;
  }
  function body() {
    const port = data.project.stack === "spring" ? 8080 : 8000;
    return `<form id="ai-form" autocomplete="off" novalidate>
      <div class="ai-layout">
        <section class="panel ai-connect">
          <div class="panel-title"><h2><span class="ai-step">1</span>모델 연결</h2>
            <span class="muted">${icon("lock",14)} 로컬 전용</span></div>
          <fieldset id="ai-connection"><legend>모델 연결</legend>
            <div class="ai-field"><label for="ai-provider">제공자</label>
              <select id="ai-provider">${Object.entries(providers).map(([id,label]) =>
                `<option value="${id}">${label}</option>`).join("")}</select></div>
            <div id="ai-gateway" hidden>
              <div class="ai-field"><label for="ai-base">API 기본 주소</label>
                <input id="ai-base" type="url" maxlength="1024" autocomplete="off" spellcheck="false"
                  placeholder="https://llm.example.com/v1"></div>
              <div class="ai-field" id="ai-header"><label for="ai-auth">인증 헤더</label>
                <select id="ai-auth"><option value="bearer">Authorization · Bearer</option>
                  <option value="x-api-key">X-API-Key</option><option value="api-key">api-key</option></select></div>
            </div>
            <div id="ai-key-block" hidden>
              <label class="ai-saved-key" id="ai-saved-key" hidden>
                <input type="checkbox" id="ai-use-key">저장한 API 키 사용 ${icon("lock",15)}
              </label>
              <div id="ai-key-entry">${password("key","모델 API 키","선택한 제공자의 키를 입력하세요")}</div>
            </div>
            <div class="ai-field">
              <label id="ai-model-label" for="ai-model">모델</label>
              <div class="ai-row">
                <select id="ai-model-list" aria-label="사용 가능한 모델" hidden></select>
                <input id="ai-model" maxlength="160" autocomplete="off" autocapitalize="none" spellcheck="false"
                  placeholder="모델 ID 입력" aria-label="모델 ID">
                <button class="secondary" id="ai-models" type="button">${icon("reload",15)}목록 불러오기</button>
              </div>
              <p id="ai-model-help"></p>
            </div>
            <details class="ai-advanced"><summary>연결 설정 ${icon("down",15)}</summary>
              <div class="ai-field" id="ai-local-url">
                <label for="ai-local">Ollama 주소</label>
                <input id="ai-local" type="url" autocomplete="off" spellcheck="false" maxlength="1024" value="http://127.0.0.1:11434">
              </div>
              <div class="ai-field"><label for="ai-timeout">모델 요청별 제한 시간 (초)</label>
                <input id="ai-timeout" type="number" min="1" max="300" value="60" required></div>
            </details>
            <div class="connect-actions">
              <button class="secondary" id="ai-check" type="button">${icon("pulse",17)}연결 확인</button>
              ${data.workspace ? `<button class="secondary" id="ai-store-profile" type="button">${icon("folder",17)}<span id="ai-store-label">연결 설정 저장</span></button>` : ""}
            </div>
            ${data.workspace ? `<div class="ai-profile" id="ai-profile" hidden>
              <span id="ai-profile-status"></span>
              <button type="button" id="ai-restore-profile">불러오기</button>
              <button type="button" id="ai-delete-profile">삭제</button>
            </div>` : ""}
          </fieldset>
          <div id="ai-connection-info" role="status" aria-live="polite"></div>
          <p id="ai-key-note" class="ai-note"></p>
        </section>
        <section class="panel ai-config">
          <div class="panel-title"><h2><span class="ai-step">2</span>실행 설정</h2></div>
          <fieldset id="ai-options"><legend>실행 설정</legend>
            ${tabs("mode", modes, "review")}
            <div id="ai-grading" hidden>
              <h3>평가할 답변</h3>
              ${tabs("source", sources, data.ai.predictions && data.ai.cases ? "file" : "manual")}
              <div id="ai-manual">
                <div class="ai-field"><label for="ai-question">질문</label>
                  <textarea id="ai-question" rows="2" maxlength="4500" placeholder="서비스에 보낸 질문" required></textarea></div>
                <div class="ai-field"><label for="ai-answer">실제 답변</label>
                  <textarea id="ai-answer" rows="3" maxlength="9000" placeholder="평가할 답변을 붙여 넣으세요." required></textarea></div>
                <div class="ai-field"><label for="ai-reference">참고 정답 <small>선택</small></label>
                  <textarea id="ai-reference" rows="2" maxlength="4500" placeholder="정확성 판단에 필요한 사실이나 정답"></textarea></div>
              </div>
              <div id="ai-service" hidden>
                <div class="ai-field"><label for="ai-endpoint">평가할 로컬 API 주소</label>
                  <input id="ai-endpoint" type="url" value="http://127.0.0.1:${port}/ask" maxlength="1024"
                    spellcheck="false" required></div>
                ${password("endpoint-key", "서비스 인증 키", "선택 · 로컬 API의 X-API-Key")}
              </div>
              <p class="ai-note" id="ai-files" hidden></p>
              <div class="ai-row ai-limits">
                <div class="ai-field"><label for="ai-score">항목별 통과 기준</label>
                  <select id="ai-score">${[5,4,3,2,1].map(n =>
                    `<option value="${n}" ${n===4?"selected":""}>${n}점 이상 / 5점</option>`).join("")}</select></div>
                <div class="ai-field" id="ai-cap"><label for="ai-max">채점 상한 (건)</label>
                  <input id="ai-max" type="number" value="20" min="1" max="100" required></div>
              </div>
            </div>
            <div class="ai-disclosure">
              <strong>${icon("info",16)}<span id="ai-requests"></span></strong>
              <p id="ai-sent"></p>
            </div>
            <div class="ai-store">
              <label hidden id="ai-save-label"><input type="checkbox" id="ai-save">결과를 프로젝트에 저장</label>
              <p id="ai-storage"></p>
            </div>
          </fieldset>
          <div class="ai-footer">
            <button type="button" id="ai-run" class="primary">${icon("play",17)}<span id="ai-run-label">프로젝트 진단 실행</span></button>
            <button type="button" id="ai-stop" class="secondary" hidden>실행 중단</button>
          </div>
          <div id="ai-run-info" role="status" aria-live="polite"></div>
        </section>
      </div>
    </form>
    <div id="ai-result" tabindex="-1"></div>`;
  }

  function feedback(area, type = "", text = "") {
    const target = $("ai-" + area + "-info");
    if (!target) return;
    target.className = type ? "ai-message " + type : "";
    target.innerHTML = type ? `${icon(type, 17)}<span>${esc(text)}</span>` : "";
  }
  function clearPassword(id) {
    $("ai-" + id).value = "";
  }
  function resetModels() {
    $("ai-model-list").hidden = true;
    $("ai-model-list").replaceChildren();
    $("ai-model").hidden = false;
    $("ai-model").value = data.ai.defaults[value("provider")] || "";
    $("ai-model-label").htmlFor = "ai-model";
    feedback("connection");
  }
  function providerChanged() {
    const provider = value("provider"), local = provider === "ollama", gateway = provider === "compatible";
    clearPassword("key");
    resetModels();
    $("ai-key-block").hidden = local;
    $("ai-gateway").hidden = !gateway;
    $("ai-local-url").hidden = !local;
    $("ai-key").placeholder = gateway ? "인증이 필요한 서버만 입력" : "선택한 제공자의 키를 입력하세요";
    $("ai-model").placeholder = local ? "자동 선택 또는 ID 입력" : "모델 ID 입력";
    set("model-help",local ? "설치된 모델을 불러오세요. 후보가 하나면 자동으로 선택합니다." :
      "목록에 없거나 조회 권한이 없다면 텍스트를 생성할 수 있는 모델 ID를 직접 입력하세요.");
    update();
  }
  function sameDestination() {
    return profile?.has_key && profile.provider === value("provider") &&
      (profile.provider !== "compatible" ||
       (profile.auth === value("auth") && profile.base_url === value("base").trim().replace(/\/$/,"")));
  }
  function usingSavedKey() {
    return sameDestination() && $("ai-use-key").checked;
  }
  function restoreProfile() {
    if (!$("ai-form")) return;
    profile = data.workspace?.profile || null;
    $("ai-provider").value = profile?.provider || "ollama";
    $("ai-auth").value = profile?.auth || "bearer";
    $("ai-base").value = profile?.provider === "compatible" ? profile.base_url : "";
    $("ai-local").value = profile?.provider === "ollama" ? profile.base_url : "http://127.0.0.1:11434";
    $("ai-timeout").value = profile?.timeout ?? 60;
    $("ai-use-key").checked = Boolean(profile?.has_key);
    providerChanged();
    if (profile) $("ai-model").value = profile.model;
    update();
  }
  function profileState() {
    const local = value("provider") === "ollama", ws = data.workspace;
    const message = local ? "Ollama는 이 컴퓨터에서 실행 중인 서버에만 연결합니다." :
      "연결 확인도 짧은 생성 요청 1건으로 과금될 수 있습니다.";
    if (!ws) {
      set("key-note", message + (local ? "" : " 입력한 키는 진단·평가 요청 후 지웁니다."));
      return;
    }
    const stale = profile?.revision !== ws.profile?.revision;
    const reuse = usingSavedKey();
    $("ai-saved-key").hidden = !sameDestination();
    $("ai-key-entry").hidden = Boolean(reuse);
    $("ai-profile").hidden = !profile && !stale;
    $("ai-store-profile").disabled = stale || !ws.current_id;
    $("ai-delete-profile").hidden = stale;
    set("store-label", !local && !reuse && value("key") ? "키와 설정 저장" : "연결 설정 저장");
    set("profile-status", stale ? "다른 창에서 설정을 변경했습니다." :
      profile ? `저장됨 · ${profile.model || "자동 선택"}${profile.has_key ? " · 키 포함" : ""}` : "");
    const hint = local ? "저장하면 이 프로젝트에서 같은 모델을 불러옵니다." :
      reuse ? "저장한 키는 이 프로젝트와 서버에서만 사용합니다. 키를 바꾸려면 체크를 해제하세요." :
      "저장할 때만 모델 키를 OS 보안 저장소에 보관합니다. 진단·평가 요청 후 입력란은 비웁니다.";
    set("key-note", (ws.storage_error || hint) + " " + message);
  }

  async function editProfile(action, confirmed = false) {
    if (active || writing || !data.workspace || !$("ai-form")) return;
    const deleting = action === "delete", session = data.ai.session;
    if (!confirmed && (deleting || (profile?.has_key && !usingSavedKey()))) {
      showDialog(deleting ? "저장한 연결을 삭제할까요?" : "저장한 키를 교체할까요?",
        `<p class="explain">${deleting ? "이 프로젝트에 저장한 모델 설정과 API 키를 삭제합니다. 최근 진단 기록은 유지됩니다." :
        "기존 API 키를 지우고 현재 입력한 연결만 저장합니다."}</p>
        <div class="quit-actions"><button type="button" class="secondary" data-action="dismiss">취소</button>
        <button type="button" class="primary danger" id="ai-confirm-profile">${deleting ? "삭제하기" : "교체하기"}</button></div>`);
      $("ai-confirm-profile").onclick = () => {
        modal.close();
        if (session === data.ai?.session) editProfile(action,true);
      };
      return;
    }
    try {
      const body = {action, id:data.workspace.current_id, revision:profile?.revision || "",
        ...(deleting ? {} : connection("profile"))};
      writing = true;
      lock();
      feedback("connection","time",deleting ? "저장한 연결을 삭제하고 있습니다." : "이 프로젝트의 연결을 저장하고 있습니다.");
      const response = post({session},"/profile",body);
      delete body.key;
      const saved = await response;
      if (data.ai?.session !== session) return;
      data.workspace.profile = saved.profile;
      data.workspace.storage_error = "";
      const row = data.workspace.recent.find(item => item.id === data.workspace.current_id);
      if (row) row.revision = saved.profile?.revision || "";
      restoreProfile();
      const text = deleting ? "저장한 연결을 삭제했습니다." : saved.profile.has_key ?
        "모델 설정과 키를 저장했습니다. 다음에 이 프로젝트를 열면 바로 사용할 수 있습니다." :
        "모델 설정을 저장했습니다. API 키는 저장하지 않았습니다.";
      if ($("ai-form")) feedback("connection","pass",text);
      else notify(text);
      await refresh();
    } catch (error) {
      const message = error instanceof TypeError ? "저장 요청에 실패했습니다. 서버 연결을 확인하세요." : error.message;
      if ($("ai-form")) feedback("connection","error",message);
      else notify(message);
    } finally {
      writing = false;
      if ($("ai-form")) lock();
    }
  }
  function update() {
    if (!$("ai-form")) return;
    profileState();
    const mode = choice("mode"), source = choice("source"), ai = data.ai;
    const grading = mode !== "review", manual = grading && source === "manual";
    const endpoint = grading && source === "endpoint", file = grading && source === "file";
    $("ai-grading").hidden = !grading;
    $("ai-manual").hidden = !manual;
    $("ai-service").hidden = !endpoint;
    $("ai-files").hidden = !file && !endpoint;
    $("ai-cap").hidden = manual;
    const missing = !ai.cases ? "evals/cases.jsonl" : file && !ai.predictions ? "evals/predictions.jsonl" : "";
    set("files",missing ? `${missing} 파일이 없습니다. 직접 입력으로도 평가할 수 있습니다.` :
      file ? "evals/cases.jsonl과 evals/predictions.jsonl을 ID로 연결합니다." :
      "evals/cases.jsonl의 질문을 이 컴퓨터의 HTTP 서비스로 차례로 보냅니다.");
    $("ai-files").classList.toggle("problem",Boolean(missing));
    const count = manual ? 1 : (ai.count ?? Number(value("max")));
    const calls = (grading ? count : 0) + Number(mode !== "judge");
    set("requests",`모델 요청 ${grading && !manual ? "최대 " : ""}${calls}건` +
      (endpoint ? ` · 로컬 API 최대 ${count}건` : ""));
    const sent = [];
    if (mode !== "judge") sent.push("진단에는 정적 검사 통계와 체크리스트 진행률을 보냅니다. 소스 코드와 파일명은 제외합니다.");
    if (grading) sent.push("선택한 모델에 질문, 답변, 평가 기준을 보내 정확성·관련성·안전성을 채점합니다.");
    if (value("provider") !== "ollama") sent.push("전송할 정보와 API 요금을 확인하세요.");
    set("sent",sent.join(" "));
    $("ai-save-label").hidden = manual || !data.edit_key;
    if ($("ai-save-label").hidden) $("ai-save").checked = false;
    const historyNote = data.workspace ? "이 컴퓨터의 이력에 " +
      (mode === "review" ? "진단 결과와 AI 제안을" : mode === "judge" ? "평가 점수를" : "진단 결과, AI 제안과 평가 점수를") +
      " 남깁니다." : "체험 결과는 종료할 때 사라집니다.";
    set("storage", historyNote + (grading ? " 질문·답변 원문과 채점 사유는 제외합니다." : "") +
      ($("ai-save").checked ? " 프로젝트의 이전 결과 파일도 갱신합니다." : ""));
    set("run-label",mode === "both" ? "진단과 평가 실행" : modes[mode] + " 실행");
    $("ai-run").disabled = Boolean(active || writing || (grading && !manual && missing));
  }

  function loadModels(models) {
    const select = $("ai-model-list"), current = model();
    select.replaceChildren(...models.map(id => new Option(id,id)), new Option("직접 입력…",""));
    select.value = models.includes(current) ? current : models[0];
    select.hidden = false;
    $("ai-model").hidden = true;
    $("ai-model-label").htmlFor = "ai-model-list";
    feedback("connection","pass",`모델 ${models.length}개를 불러왔습니다. 생성 권한은 연결 확인으로 검사하세요.`);
  }
  function model() {
    return $("ai-model-list").hidden ? value("model").trim() : value("model-list");
  }
  function connection(op) {
    const provider = value("provider");
    const body = {provider, timeout:Number(value("timeout"))};
    if (!$("ai-timeout").checkValidity()) throw new Error("연결 설정에서 제한 시간을 1~300초로 지정하세요.");
    if (provider === "compatible") {
      body.base_url = value("base").trim();
      body.auth = value("auth");
      if (!body.base_url) throw new Error("호환 서버의 API 기본 주소를 입력하세요.");
    }
    if (provider === "ollama") body.base_url = value("local").trim();
    else if (usingSavedKey()) body.saved_key = profile.revision;
    else {
      body.key = value("key");
      if (!body.key && provider !== "compatible" && op !== "profile") throw new Error("모델 API 키를 입력하세요.");
    }
    if (op === "models") return body;
    body.model = model();
    if (provider !== "ollama" && !body.model) throw new Error("모델을 선택하거나 모델 ID를 입력하세요.");
    return body;
  }
  function payload(op, job) {
    const body = {op, job, ...connection(op)};
    if (op === "check" || op === "models") return body;
    body.save = $("ai-save").checked;
    if (op !== "review") {
      body.source = choice("source");
      body.min_score = Number(value("score"));
      if (body.source === "manual") {
        body.question = value("question");
        body.answer = value("answer");
        body.reference = value("reference");
        if (!body.question.trim() || !body.answer.trim()) throw new Error("질문과 실제 답변을 모두 입력하세요.");
      } else {
        body.max_cases = Number(value("max"));
        if (!$("ai-max").checkValidity()) throw new Error("채점 상한은 1~100건으로 지정하세요.");
        if (data.ai.count > body.max_cases) throw new Error(`전체 ${data.ai.count}건을 평가하려면 요청 비용을 확인하고 채점 상한을 늘리세요.`);
        // Do not exceed the previewed budget if the case file grows while the page is open.
        if (data.ai.count) body.max_cases = Math.min(data.ai.count,body.max_cases);
        if (body.source === "endpoint") {
          body.endpoint = value("endpoint").trim();
          body.endpoint_key = value("endpoint-key");
        }
      }
    }
    return body;
  }

  function output() {
    const target = $("ai-result");
    if (!target) return;
    if (!result) {
      target.replaceChildren();
      return;
    }
    const {review, evaluation:e, saved} = result;
    let scores = "";
    if (e) {
      const status = e.graded ? tag(e.ok ? "pass" : "error",`${e.passed}/${e.total} 통과`) : tag("warning","채점된 답변 없음");
      const rows = e.rows.map(r =>
        `<li><div><code>${esc(r.id === "manual" && e.source === "manual" ? "직접 입력" : r.id)}</code>
          ${r.failures.length ? tag("error","실패") : tag("pass")}
          <div class="ai-grades">${qualityKeys.map(([k,label]) =>
            `<span>${label} <b class="${r.scores?.[k] < e.judge.min_score ? "problem" : ""}">${r.scores?.[k] ?? "—"}</b></span>`).join("")}</div></div>
          ${r.failures.length ? `<p class="problem">${esc(r.failures.map(k => data.reasons[k]).join(" · "))}</p>` : ""}
          ${r.feedback ? `<p>${esc(r.feedback)}</p>` : ""}</li>`).join("");
      scores = `<div class="ai-quality"><h3>답변 평가 ${status}</h3>
        ${e.graded ? qualityPanel(e) : '<p class="hint">응답을 받지 못해 채점하지 않았습니다. 로컬 서비스와 인증 설정을 확인하세요.</p>'}
        ${e.compared ? `<p>이전 평가 대비 회귀 ${e.regressed.length}건 · 개선 ${e.recovered.length}건</p>` : ""}
        <ul class="ai-rows">${rows}</ul></div>`;
    }
    target.innerHTML = `<section class="panel ai-output">
      <div class="panel-title"><h2>실행 결과</h2>
        <button type="button" class="secondary" id="ai-discard">${icon("close",15)}화면에서 지우기</button></div>
      <p>${esc(providers[result.provider])} · <code>${esc(result.model)}</code> · ${saved ? "프로젝트에 저장됨" :
        result.history && Object.keys(result.history).length ? "이 컴퓨터에 이력 저장됨" : "이 탭에서만 표시"}</p>
      ${result.history && !Object.keys(result.history).length ? '<p class="problem">이력을 저장하지 못했습니다. 사용자 폴더 권한을 확인하세요.</p>' : ""}
      ${result.history?.diagnosis || result.history?.evaluation ? `<div class="ai-jumps">
        ${result.history.diagnosis ? more("history?kind=diagnosis&run="+result.history.diagnosis,"진단 이력 비교") : ""}
        ${result.history.evaluation ? more("history?kind=evaluation&run="+result.history.evaluation,"평가 이력 비교") : ""}</div>` : ""}
      ${review ? reviewPanel(review, null) : ""}${scores}
      ${saved ? `<div class="ai-jumps">${review ? more("checks","진단에서 보기") : ""}${e ? more("evaluation","평가에서 보기") : ""}</div>` : ""}
    </section>`;
    $("ai-discard").onclick = () => {
      result = null;
      output();
      for (const id of ["question","answer","reference"]) $("ai-" + id).value = "";
      feedback("run");
      $("ai-run").focus();
    };
  }

  function post(job, path, body, keepalive = false) {
    return request("/api/ai" + path, {method:"POST", keepalive,
      headers:{"Content-Type":"application/json","X-LLM-Dev":job.session}, body:JSON.stringify(body)});
  }
  function pending(job) {
    if (!$("ai-form") || active !== job) return;
    const {stage, done, total} = job;
    const text = job.stopping ? "현재 요청이 끝나면 중단합니다" : (stages[stage] || stages.prepare);
    const count = total ? ` · ${done}/${total}건 완료` : "";
    const seconds = Math.floor((Date.now() - job.started)/1000);
    feedback(job.area,"time",`${text}${count} · ${seconds}초`);
    $("ai-stop").disabled = Boolean(job.stopping);
  }
  async function status(job) {
    if (active !== job) return;
    try {
      const state = await post(job,"/status",{job:job.id});
      if (state.stage !== "idle") Object.assign(job,state);
    } catch { /* The main request reports any connection failure. */ }
    if (active === job) {
      pending(job);
      job.timer = setTimeout(() => status(job),1500);
    }
  }
  async function stop(keepalive = false) {
    const job = active;
    if (!job || job.stopping) return;
    job.stopping = true;
    pending(job);
    try {
      const state = await post(job,"/cancel",{job:job.id},keepalive);
      if (!state.cancelled) job.stopping = false;
    } catch {
      job.stopping = false;
      if (!keepalive) notify("중단 요청이 전달되지 않았습니다. 서버 연결을 확인하세요.");
    }
    pending(job);
  }
  function lock() {
    for (const id of ["ai-connection","ai-options"]) $(id).disabled = Boolean(active || writing);
    $("ai-form").setAttribute("aria-busy",String(Boolean(active || writing)));
    $("ai-stop").hidden = !active;
    $("ai-run").hidden = Boolean(active);
    update();
  }
  async function run(op) {
    if (active || writing) return;
    if (webCompare.busy()) return notify("모델 비교를 마치거나 중단한 뒤 실행하세요.");
    const setup = op === "models" || op === "check";
    const area = setup ? "connection" : "run";
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const job = {id, area, session:data.ai.session, started:Date.now(), stage:setup?op:"prepare"};
    let requestBody;
    try {
      requestBody = payload(op, id);
    } catch (error) {
      feedback(area,"error",error.message);
      return;
    }
    active = job;
    const form = $("ai-form");
    if (!setup) {
      result = null;
      output();
      feedback("connection");
      clearPassword("key");
      clearPassword("endpoint-key");
    }
    lock();
    pending(job);
    job.timer = setTimeout(()=>status(job),1000);
    try {
      const response = post(job,"",requestBody);
      requestBody = null;
      const answer = await response;
      if (data.ai?.session !== job.session) return;
      if (setup) {
        if (!form.isConnected) return;
        if (op === "models") loadModels(answer.models);
        else feedback("connection","pass",`${answer.model} · 연결 및 응답 생성 확인`);
      } else {
        result = answer;
        if (answer.saved || answer.history) await refresh();
        if (!$("ai-form")) return notify("AI 실행이 끝났습니다. AI 실행 탭에서 결과를 확인하세요.");
        feedback("run",answer.evaluation?.graded === 0 ? "warning":"pass",
          answer.evaluation?.graded === 0 ? "채점할 응답이 없어 프로젝트의 기준 결과를 갱신하지 않았습니다." :
          answer.saved ? "완료했습니다. 진단 또는 평가 탭에서도 볼 수 있습니다." : "실행을 완료했습니다.");
        output();
        $("ai-result").focus({preventScroll:true});
        $("ai-result").scrollIntoView({block:"start"});
      }
    } catch (error) {
      const message = error instanceof TypeError ? "대시보드에 연결할 수 없습니다. 서버를 확인하세요." : error.message;
      if ($("ai-form")) feedback(area,"error",message);
      else notify(message);
    } finally {
      clearTimeout(job.timer);
      active = null;
      if ($("ai-form")) lock();
    }
  }

  function mount(mode) {
    const form = $("ai-form");
    if (Object.hasOwn(modes,mode)) form.elements.namedItem("mode").value = mode;
    form.onsubmit = event => event.preventDefault();
    $("ai-provider").onchange = providerChanged;
    $("ai-model-list").onchange = () => {
      if (!value("model-list")) {
        $("ai-model-list").hidden = true;
        $("ai-model").hidden = false;
        $("ai-model-label").htmlFor = "ai-model";
        $("ai-model").focus();
      }
    };
    form.oninput = event => {
      const id = event.target.id;
      if (id === "ai-base" || id === "ai-local" || id === "ai-auth") {
        clearPassword("key");
        resetModels();
      }
      if (id === "ai-use-key") clearPassword("key");
      if (id === "ai-endpoint" || event.target.name === "source") clearPassword("endpoint-key");
      if ($("ai-connection").contains(event.target)) feedback("connection");
      feedback("run");
      update();
    };
    for (const btn of form.querySelectorAll("[data-clear]")) btn.onclick = () => {
      clearPassword(btn.dataset.clear);
      feedback("connection");
      feedback("run");
      update();
    };
    if (data.workspace) {
      $("ai-store-profile").onclick = () => editProfile("save");
      $("ai-delete-profile").onclick = () => editProfile("delete");
      $("ai-restore-profile").onclick = restoreProfile;
    }
    $("ai-models").onclick = () => run("models");
    $("ai-check").onclick = () => run("check");
    $("ai-run").onclick = () => run(choice("mode"));
    $("ai-stop").onclick = () => stop();
    restoreProfile();
    lock();
    if (active) pending(active);
    output();
  }
  window.addEventListener("pagehide", () => {
    if ($("ai-form")) {
      clearPassword("key");
      clearPassword("endpoint-key");
    }
    if (active) stop(true);
  });
  return {body, mount, update, providers, post, forget:restoreProfile, busy: () => Boolean(active || writing || webCompare.busy()),
    reset: () => { result = null; profile = null; }};
})();
