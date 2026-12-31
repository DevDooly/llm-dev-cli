"use strict";

const $ = id => document.getElementById(id);
const snapshot = $("snapshot");
const offline = Boolean(snapshot);
const routes = {
  overview: ["개요", "grid"], checks: ["진단", "pulse"], tasks: ["체크리스트", "list"],
  evaluation: ["평가", "chart"], docs: ["문서", "book"]
};
const states = {pass: "통과", warning: "경고", error: "오류", skip: "제외"};
const paths = {
  spark: "M10 3l2.4 6.6L19 12l-6.6 2.4L10 21l-2.4-6.6L1 12l6.6-2.4L10 3ZM19 2v6m-3-3h6m-2 11v5m-2.5-2.5h5",
  play: "M6 4v16l14-8L6 4Z",
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  list: "m3 6 1.5 1.5L8 4m-5 9 1.5 1.5L8 11m-5 9 1.5 1.5L8 18M11 6h10m-10 7h10m-10 7h10",
  chart: "M3 3v18h18M8 16v-5m5 5V6m5 10V9",
  book: "M12 6C9 4 5 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-3-1-7-1-10 1v14",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zm0 0v6h6M8 13h8m-8 4h6",
  terminal: "m4 6 6 6-6 6m9 0h7", layers: "m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  stack: "M5 9 2 12l3 3m14-6 3 3-3 3M14 5l-4 14",
  box: "m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M7 5l9 5",
  search: "M19 11a8 8 0 1 1-16 0 8 8 0 0 1 16 0Zm-2 6 5 5",
  moon: "M20.9 14A9 9 0 1 1 10 3.1 7 7 0 0 0 20.9 14Z",
  sun: "M16.5 12a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  reload: "M20 6v5h-5M4 18v-5h5M20 11a8 8 0 0 0-14-4M4 13a8 8 0 0 0 14 4",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  arrow: "M4 12h16m-6-6 6 6-6 6", right: "m9 6 6 6-6 6", down: "m6 9 6 6 6-6",
  pass: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM7.5 12l3 3 6-6",
  warning: "m10.4 4-8 14a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3l-8-14a1.9 1.9 0 0 0-3.2 0ZM12 9v4m0 3v.2",
  error: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9 9l6 6m0-6-6 6",
  skip: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM8 12h8",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v5m0-9v.3",
  copy: "M9 9h12v12H9z M15 5V3H3v12h2",
  tick: "m5 12 4.5 4.5L19 7", close: "M5 5l14 14M19 5 5 19",
  time: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 6v6l4 2",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v2",
  print: "M6 8V3h12v5M6 17H3V9h18v8h-3M6 14h12v7H6Zm10-2h1",
  pen: "m4 16 13-13 4 4L8 20l-5 1zM14 6l4 4",
  flask: "M9 3h6M10 3v6L3.5 19A1.4 1.4 0 0 0 5 21h14a1.4 1.4 0 0 0 1.5-2L14 9V3M7 14h10",
  folder: "M3 5h7l2 3h9v12H3z",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7",
  history: "M3 4v6h6M3.6 10a9 9 0 1 1 1.1 7M12 7v5l4 2",
  swap: "M3 8h17m-4-4 4 4-4 4M21 16H4m4-4-4 4 4 4",
  power: "M12 2v9M5.2 5.8a9 9 0 1 0 13.6 0",
};
function icon(name, size = 18) {
  return `<svg class="ico" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name] || ""}"/></svg>`;
}
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, symbol => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[symbol]);
}
function action(id, label, glyph, extra = "") {
  return `<button class="square ${extra}" data-action="${id}" aria-label="${esc(label)}" title="${esc(label)}">${icon(glyph)}</button>`;
}
function more(link, title = "전체 보기") {
  return `<a class="more" href="#${link}">${title} ${icon("arrow", 15)}</a>`;
}
function tag(state, text = states[state]) {
  return `<span class="tag ${state}">${icon(state, 14)}${esc(text)}</span>`;
}
function empty(title, description, command = "") {
  return `<div class="empty">${icon("info", 24)}<b>${esc(title)}</b><p>${esc(description)}</p>${command ? commandRow(command) : ""}</div>`;
}
function url(page, key, value) {
  return `#${page}?${key}=${encodeURIComponent(value)}`;
}
function current() {
  const [page, params] = location.hash.slice(1).split("?");
  return {page: Object.hasOwn(routes, page) ? page : "overview", params: new URLSearchParams(params)};
}

let data = null, token = "", loading = false, saving = false, toastTimer, docSequence = 0;
let lastUpdate = 0, failures = 0;
let switching = false, closed = false;
let dark = false;
try { dark = localStorage.getItem("llm-dev-theme") === "dark"; } catch {}
let ruleFilter = "all", taskFilter = "all", phaseFilter = "all", taskKeyword = "", docKeyword = "";
let rawDoc = false, searchIndex = 0;
let visibleDoc = null;
const main = $("content");
const modal = $("dialog");
const cachedDocs = new Map();
function notify(text) {
  const notice = $("notice");
  notice.textContent = text;
  notice.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => notice.classList.remove("on"), 3200);
}
function navigation() {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const theme = action("theme", dark ? "라이트 모드" : "다크 모드", dark ? "sun" : "moon");
  const quit = data?.workspace?.launcher ? action("quit", "대시보드 종료", "power") : "";
  if (!data?.project) {
    $("tabs").innerHTML = "";
    $("top-actions").innerHTML = theme + (quit ?
      `<button class="secondary leave" data-action="quit">${icon("power",16)}종료</button>` : "");
    return;
  }
  if (!offline && data?.ai) routes.ai = ["AI 실행", "spark"];
  else delete routes.ai;
  if (!offline && data?.ai && data?.workspace) routes.compare = ["모델 비교", "swap"];
  else delete routes.compare;
  if (!offline && data?.workspace) routes.history = ["이력", "history"];
  else delete routes.history;
  const {page} = current();
  $("tabs").innerHTML = Object.entries(routes).map(([key, [label, glyph]]) =>
    `<a href="#${key}" ${page === key ? 'aria-current="page"' : ""}>${icon(glyph, 17)}${label}</a>`
  ).join("");
  $("top-actions").innerHTML = `
    <button class="search-key" data-action="search" aria-label="프로젝트 검색">${icon("search",16)}<span>검색</span><kbd>Ctrl K</kbd></button>
    ${action("commands", "CLI 명령어", "terminal")}
    ${theme}${quit}`;
}

function folderArt() {
  return `<svg class="folder-art" viewBox="0 0 336 256" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="back" x2="0.8" y2="1"><stop stop-color="#7d8bff"/><stop offset="1" stop-color="#4153d9"/></linearGradient>
      <linearGradient id="front" x1="0.1" x2="0.7" y2="1"><stop stop-color="#93a3ff"/><stop offset=".5" stop-color="#6374fc"/><stop offset="1" stop-color="#3f4bdd"/></linearGradient>
      <linearGradient id="seal" x1="0" x2="1" y2="1"><stop stop-color="#50e2d1"/><stop offset="1" stop-color="#08ac98"/></linearGradient>
      <pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.4" fill="#8c9af7" opacity=".5"/></pattern>
    </defs>
    <rect x="8" y="12" width="320" height="232" rx="95" fill="url(#dots)"/>
    <g transform="rotate(-6 169 140)">
      <path d="M63 82q0-14 14-14h47q8 0 14 7l13 15h100q14 0 14 14v95q0 13-14 13H77q-14 0-14-13Z" fill="url(#back)" stroke="#6778f7" stroke-width="2"/>
      <rect x="112" y="56" width="129" height="119" rx="11" fill="#d9e1ff" transform="rotate(11 180 118)" stroke="#a0abfd" stroke-width="1.6"/>
      <rect x="96" y="42" width="133" height="140" rx="12" fill="#fff" stroke="#bfcaff" stroke-width="2"/>
      <g stroke-linecap="round" stroke-width="5">
        <path d="M115 63h28m-28 17h13m12 0h41" stroke="#8796ff"/>
        <path d="M154 63h52m-91 33h28m13 0h35" stroke="#d5dcf9"/>
        <path d="M192 80h15" stroke="#4bceb8"/>
      </g>
      <path d="M62 123q-2-12 12-12h180q13 0 13 13l-3 74q0 15-15 15H88q-15 0-17-14Z" fill="url(#front)" stroke="#95a4ff" stroke-width="2"/>
      <path d="m140 149 13 13-13 13m21 0h19" stroke="white" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <circle cx="252" cy="188" r="31" fill="url(#seal)" stroke="#f4ffff" stroke-width="4"/>
    <path d="m239 188 9 9 17-19" stroke="#fff" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="m61 34 3.8 12.2L77 50l-12.2 3.8L61 66l-3.8-12.2L45 50l12.2-3.8Z" fill="#52cfca"/>
    <path d="M281 37v19m-9-9.5h18M44 165v14m-7-7h14" stroke="#98a2fc" stroke-width="3.8" stroke-linecap="round"/>
  </svg>`;
}

function recentList(items) {
  const {current_id, storage_error} = data.workspace;
  const warning = storage_error ? `<p class="explain problem">${esc(storage_error)}</p>` : "";
  if (!items.length) return warning || '<p class="explain">아직 최근 진단 기록이 없습니다.</p>';
  const now = new Date();
  const pad = n => String(n).padStart(2,"0");
  return warning + `<ul class="recent-list">${items.map(item => {
    const d = new Date(item.checked);
    const date = d.toDateString() === now.toDateString() ? "오늘" :
      `${d.getFullYear()}.${pad(d.getMonth()+1)}.${pad(d.getDate())}`;
    const time = `${date} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
    const label = item.name || item.folder;
    const caption = item.folder !== label ? esc(item.folder) + " · " : "";
    const active = item.id === current_id;
    return `<li>
      <button class="recent-open" data-action="open-recent" data-id="${esc(item.id)}" title="${esc(item.folder)} 다시 진단">
        <span class="recent-icon">${icon("folder",20)}</span>
        <span class="recent-details">
          <span class="recent-name"><strong>${esc(label)}</strong>
            ${active ? '<small class="recent-current">현재</small>' : ""}
            ${item.revision ? `<small class="recent-saved">${icon("spark",13)}AI 설정</small>` : ""}
          </span>
          <span class="recent-caption">${caption}<time datetime="${esc(item.checked)}">${time}</time> · 파일 ${esc(item.files)}개</span>
        </span>
        <span class="recent-counts"><span class="${item.errors ? "has-errors" : ""}">오류 ${esc(item.errors)}</span>
          <span class="${item.warnings ? "has-warnings" : ""}">경고 ${esc(item.warnings)}</span></span>
        ${icon("right",16)}
      </button>
      <button class="square recent-remove" data-action="forget" data-id="${esc(item.id)}" data-revision="${esc(item.revision)}"
        aria-label="${esc(label)} 목록에서 삭제" title="목록에서 삭제">${icon("trash",16)}</button>
    </li>`;
  }).join("")}</ul>`;
}

function recents() {
  const {recent, storage_error} = data.workspace;
  if (!recent.length && !storage_error) return "";
  return `<section class="panel recent-card" aria-labelledby="recent-title">
    <div class="panel-title"><h2 id="recent-title">${icon("history",19)}최근 진단한 프로젝트</h2>
      ${recent.length > 3 ? `<button class="more" data-action="recent">전체 ${recent.length}개 ${icon("arrow",15)}</button>` : ""}
    </div>
    ${recentList(recent.slice(0,3))}
  </section>`;
}

function showRecents() {
  if (!data?.workspace) return;
  if (switching || saving || webAI.busy()) return notify("진행 중인 작업을 마친 뒤 최근 프로젝트를 여세요.");
  showDialog("최근 프로젝트", `<p class="explain">프로젝트를 선택하면 다시 진단합니다. 저장한 AI 설정은 해당 폴더에서만 불러옵니다.</p>
    ${recentList(data.workspace.recent)}`, "recent-dialog");
}

function confirmForget(button) {
  const {id,revision} = button.dataset;
  const item = data.workspace.recent.find(row => row.id === id && row.revision === revision);
  if (!item) return;
  showDialog("목록에서 삭제할까요?", `<p class="explain"><strong>${esc(item.name)}</strong>의 저장한 질문·모범 답변, 일괄 비교의 답변·채점 근거와 모든 진단·평가·모델 비교 이력${revision ?
    "과 저장한 AI 설정 및 모델 API 키를" : "을"} 이 컴퓨터에서 삭제합니다. 프로젝트 파일은 그대로 유지됩니다.</p>
    <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
      <button class="primary danger" id="forget-project">삭제하기</button></div>`);
  $("forget-project").onclick = async () => {
    if (switching || saving || webAI.busy()) return;
    switching = true;
    $("forget-project").disabled = true;
    try {
      await projectAction("forget", {id,revision});
      modal.close();
      if (id === data.workspace.current_id) {
        data.workspace.profile = null;
        webAI.forget();
        webCompare.reset();
        if ($("compare-form")) render();
      }
      data.workspace.recent = data.workspace.recent.filter(row => row.id !== id);
      if (!data.project) welcome();
      notify("최근 프로젝트에서 삭제했습니다.");
    } catch (error) {
      showDialog("기록을 삭제하지 못했습니다", `<p class="explain">${esc(error.message)}</p>`);
    } finally {
      switching = false;
      await refresh();
    }
  };
}

function welcome() {
  document.title = "프로젝트 선택 · llm-dev";
  main.innerHTML = `<div class="launch-wrap">
    <section class="launch" aria-labelledby="launch-title">
      <div class="launch-main">
        <div class="launch-copy">
          <span class="local-status"><i class="live-dot"></i>로컬 대시보드</span>
          <h1 id="launch-title">프로젝트 진단 시작</h1>
          <p>진단할 프로젝트의 최상위 폴더를 선택하세요.<br>코드와 설정을 확인하고 결과를 바로 보여 드립니다.</p>
          <button class="primary choose" data-action="choose">${icon("folder",20)}프로젝트 폴더 선택${icon("arrow",18)}</button>
          <div id="choice-status" role="status" aria-live="polite"></div>
        </div>
        ${folderArt()}
      </div>
      <div class="launch-note">${icon("lock",17)}
        <p>${data.workspace.editable ? "체크리스트 수정과 AI 결과 저장을 허용한 상태입니다." : "파일은 이 컴퓨터에서 읽기 전용으로 확인합니다."}
        AI 요청은 ‘AI 실행’에서 버튼을 누를 때만 보냅니다.</p>
      </div>
    </section>
    ${recents()}
    <div class="launch-version">llm-dev <code>v${esc(data.version)}</code></div>
  </div>`;
}

function projectAction(name, body = {}) {
  return request("/api/project/" + name, {
    method:"POST", headers:{"Content-Type":"application/json","X-LLM-Dev":data.workspace.session},
    body:JSON.stringify(body)
  });
}

function reopenProject() {
  // Recreate the document so keys, filters, document previews and unsaved AI
  // responses from another project can never become part of the new workspace.
  history.replaceState(null, "", location.pathname + "#overview");
  clearProject();
  location.reload();
}

function clearProject() {
  ++docSequence;
  data = null;
  visibleDoc = null;
  cachedDocs.clear();
  webAI.reset();
  webCompare.reset();
  modal.close();
  modal.replaceChildren();
  main.replaceChildren();
  $("footer").replaceChildren();
}

async function chooseProject(button, id = "") {
  if (!data?.workspace || switching || saving) return;
  if (webAI.busy()) return notify("AI 실행을 마치거나 중단한 뒤 폴더를 변경하세요.");
  switching = true;
  button.disabled = true;
  button.setAttribute("aria-busy","true");
  const label = button.innerHTML;
  if (!id) button.innerHTML = icon("reload",17) + "폴더 여는 중";
  const status = $("choice-status");
  const message = id ? "선택한 프로젝트를 다시 진단하고 있습니다." : "폴더 선택 창에서 폴더를 고르면 진단을 시작합니다.";
  if (status) status.textContent = message;
  else if (!id) notify("폴더를 바꾸면 입력란이 비워집니다. 저장된 이력은 각 프로젝트에서 다시 볼 수 있습니다.");
  try {
    const result = await (id ? projectAction("open",{id}) : projectAction("select"));
    if (result.changed) return reopenProject();
    if (status) status.textContent = "";
    notify("폴더 선택을 취소했습니다.");
  } catch (error) {
    const text = error instanceof TypeError ? "대시보드와 연결이 끊겼습니다. 다시 실행해 주세요." : error.message;
    if (status) status.textContent = modal.open ? "" : text;
    if (!status || modal.open) showDialog("폴더를 열 수 없습니다", `<p class="explain">${esc(text)}</p>`);
  } finally {
    switching = false;
    button.disabled = false;
    button.removeAttribute("aria-busy");
    button.innerHTML = label;
  }
}

function confirmQuit() {
  if (webAI.busy() || switching || saving) return notify("진행 중인 작업을 마친 뒤 종료하세요.");
  showDialog("대시보드를 종료할까요?", `
    <p class="explain">로컬 서버를 종료하고 저장하지 않은 입력을 지웁니다. 저장한 질문·모범 답변, 일괄 비교의 답변·채점 근거, 연결과 진단·평가·모델 비교 이력은 이 컴퓨터에 남습니다.</p>
    <div class="quit-actions"><button class="secondary" data-action="dismiss">취소</button>
      <button class="primary" data-action="shutdown">${icon("power",16)}종료하기</button></div>`);
}

async function shutdown() {
  try {
    await projectAction("quit");
    closed = true;
    clearProject();
    history.replaceState(null, "", location.pathname);
    document.title = "대시보드 종료 · llm-dev";
    navigation();
    main.innerHTML = `<section class="initial panel">${icon("pass",30)}<h2>대시보드를 종료했습니다</h2>
      <p>이 탭을 닫아도 됩니다. 다시 열려면 실행 파일을 더블클릭하세요.</p></section>`;
  } catch (error) {
    modal.close();
    notify(error instanceof TypeError ? "서버 연결을 확인하세요." : error.message);
  }
}

function heading() {
  const {page} = current();
  const p = data.project;
  const name = page === "overview" ? p.name : page === "history" ? "실행 이력" : routes[page][0];
  const when = new Date(data.at);
  const timestamp = new Intl.DateTimeFormat("ko-KR", {hour12:false, hour:"2-digit", minute:"2-digit", second:"2-digit"}).format(when);
  const stack = {fastapi:"FastAPI",spring:"Spring Boot",none:"문서 전용"}[p.stack];
  const docker = {local_efk:"Local EFK",remote_es:"Remote ES", vector_only:"Vector", none:"Docker 미사용"}[p.docker_mode];
  const meta = page === "overview" ? [
    [stack || "기존 프로젝트", "stack"],
    [p.preset && (p.preset === "standard" ? "Standard" : "Minimal"), "layers"], [docker, "box"]
  ] : [[p.name, "folder"], [stack, "stack"]];
  return `<div class="page-head">
    <div class="title-area"><div class="title-line"><h1>${esc(name)}</h1>
      ${p.demo ? '<span class="demo-label">체험용</span>' : ""}
      ${data.workspace ? `<div class="project-switch">
        <button class="secondary switch-folder" data-action="choose" title="현재 폴더 · ${esc(data.workspace.folder)}">${icon("folder",15)}폴더 변경</button>
        <button class="secondary switch-folder" data-action="recent">${icon("history",15)}최근 프로젝트</button>
      </div>` : ""}</div>
      <div class="meta">${meta.filter(([a]) => a).map(([a,b]) => `<span>${icon(b,15)}${esc(a)}</span>`).join("<i></i>")}</div>
    </div>
    <div class="tools">
      <span class="updated" title="${esc(when.toLocaleString("ko-KR"))}">${offline ? icon("time", 15) : '<i class="live-dot"></i>'}
        ${offline ? `${when.getMonth()+1}월 ${when.getDate()}일 ${timestamp} 저장` : `${timestamp} 갱신`}</span>
      ${offline ? "" : action("refresh", "새로고침", "reload", "bordered")}
      <button class="primary" data-action="export">${icon("download",17)}내보내기</button>
    </div>
  </div>`;
}

function ring(summary) {
  const percent = summary.percent ?? 0;
  const ticks = Array.from({length:60}, (_,i) => `<path d="M100 4v${i%5 ? 3 : 6}" transform="rotate(${i*6} 100 100)"/>`).join("");
  const angle = (percent * 3.6 - 90) * Math.PI / 180;
  const x = 100 + 79 * Math.cos(angle), y = 100 + 79 * Math.sin(angle);
  return `<div class="dial">
    <svg viewBox="0 0 200 200" role="img" aria-label="전체 진행률 ${summary.total ? percent + "%" : "데이터 없음"}">
      <defs><linearGradient id="arc" x1="0%" y1="100%" x2="95%" y2="10%">
        <stop offset="0" stop-color="#8696ff"/><stop offset=".55" stop-color="#599aff"/><stop offset="1" stop-color="#4ae2dc"/>
      </linearGradient></defs>
      <g stroke="#aabce7" opacity=".48" stroke-width="1.4">${ticks}</g>
      <circle cx="100" cy="100" r="79" fill="none" stroke="#364572" stroke-width="13"/>
      ${percent > 0 ? `<circle cx="100" cy="100" r="79" fill="none" pathLength="100" stroke="url(#arc)" stroke-width="13" stroke-dasharray="${percent} 100" stroke-linecap="round" transform="rotate(-90 100 100)"/>
        <circle cx="${x}" cy="${y}" r="4" fill="#fff"/>` : ""}
    </svg>
    <div class="ring-text"><strong>${summary.total ? `${percent}<small>%</small>` : "—"}</strong>
      <span>${summary.done} / ${summary.total} 완료</span></div></div>`;
}

function progressCard(summary) {
  return `<section class="panel progress">
    <div class="panel-title"><h2>개발 진행률</h2>${more("tasks","체크리스트")}</div>
    <div class="phase-layout">${ring(summary)}
      <div class="phase-list">${summary.phases.map(phase => `
        <a class="phase" href="${url("tasks","day",phase.id ?? "etc")}">
          <span class="day">${phase.id === null ? "기타" : "Day " + phase.id}</span>
          <span>${esc(phase.name)}</span>
          <progress aria-label="${esc(phase.name)}" max="${phase.total || 1}" value="${phase.done}"></progress>
          <span class="fraction">${phase.done}<i>/</i>${phase.total}</span>
        </a>`).join("")}</div>
    </div>
  </section>`;
}

function diagnosticsCard(diag) {
  const checks = [...diag.checks].sort((a,b) => ["error","warning","pass","skip"].indexOf(a.state) - ["error","warning","pass","skip"].indexOf(b.state));
  const issue = checks.find(c => c.state === "error" || c.state === "warning");
  const evidence = issue?.evidence[0];
  const info = issue ? (evidence ? `${evidence.path}:${evidence.line}` : issue.message) : `파일 ${diag.files}개에서 ${diag.counts.pass}개 항목 확인`;
  const focus = issue ? url("checks","rule",issue.id) : "#checks";
  return `<section class="panel diagnostic">
    <div class="panel-title"><h2>코드 진단${data.review ? '<span class="sample">AI 제안</span>' : ""}</h2>${more("checks")}</div>
    <div class="diag-stats">${["pass","warning","error"].map(state => `
      <a href="${url("checks","filter",state)}"><span class="${state}">${icon(state,16)}${states[state]}</span><b>${diag.counts[state]}</b></a>`
    ).join("")}</div>
    <div class="segments" aria-label="검사 ${checks.length}개">
      ${checks.reverse().map(c => `<a href="${url("checks","rule",c.id)}" aria-label="${esc(c.name)}" title="${esc(c.name)} · ${states[c.state]}" class="${c.state}"></a>`).join("")}
    </div>
    <a class="focus-row ${issue?.state || "pass"}" href="${focus}">
      <span class="s-icon">${icon(issue?.state || "pass",19)}</span>
      <span><b>${esc(issue ? issue.name + " 확인 필요" : "발견된 오류와 경고가 없습니다")}</b><small>${esc(info)}</small></span>${icon("right",17)}
    </a></section>`;
}

function taskRow(t, detailed = false) {
  const day = t.phase === null ? "기타" : `Day ${t.phase}`;
  const mark = t.done ? icon("tick", 15) : "";
  const toggle = data.edit_key ?
    `<button role="checkbox" aria-checked="${t.done}" aria-label="${esc(t.label)}" data-task="${t.id}" class="check-toggle">${mark}</button>` :
    `<span class="check-static" aria-label="${t.done ? "완료" : "미완료"}">${mark}</span>`;
  const target = url("docs","file",t.path) + "&task=" + t.id;
  return `<div class="task-row ${t.done ? "done" : ""}" id="task-${t.id}">
    ${toggle}
    <a href="${target}" class="task-title"><span>${esc(t.label)}</span>${detailed ? `<small>${esc(t.path)}:${t.line}</small>` : ""}</a>
    <span class="day-pill d${t.phase}">${day}</span>
    ${!data.edit_key && detailed ? `<button class="square" data-copy="llm-dev task ${t.id} ${t.done ? "--open" : "--done"}" title="작업 변경 명령 복사" aria-label="작업 변경 명령 복사">${icon("copy",16)}</button>` :
      `<a class="row-end" href="${target}" aria-label="문서 열기">${icon("right",16)}</a>`}
  </div>`;
}

function tasksCard(summary) {
  const rows = summary.tasks.filter(t => !t.done).slice(0,5);
  return `<section class="panel next">
    <div class="panel-title"><h2>다음 작업<span class="count">${summary.remaining}</span></h2>${more("tasks?filter=open")}</div>
    ${rows.length ? `<div class="rows">${rows.map(t => taskRow(t)).join("")}</div>` :
      empty(summary.total ? "모든 작업을 완료했습니다" : "체크리스트가 없습니다", summary.total ? "체크리스트에서 완료한 작업을 확인할 수 있습니다." : "Markdown 문서에 - [ ] 형식으로 작업을 추가하세요.")}
  </section>`;
}

function sampleTag(e) {
  const labels = {sample:"예시 응답", endpoint:"로컬 API", file:"응답 파일"};
  return e ? `<span class="sample">${labels[e.source]}${e.judge ? " · AI 채점" : ""}</span>` : "";
}
function latencyChart(e) {
  const rows = e.rows.slice(0,12);
  const max = Math.max(...rows.map(r => r.latency_ms || 0));
  const unit = Math.pow(10,Math.floor(Math.log10(max || 1)));
  const ceiling = Math.ceil((max || 1)/unit)*unit;
  const labels = [ceiling, ceiling/2, 0].map((v,i) => `<span>${Number(v.toPrecision(3))}${i === 0 ? " ms" : ""}</span>`).join("");
  const bars = rows.map((r,i) => {
    const latency = r.latency_ms === null ? "측정값 없음" : r.latency_ms + " ms";
    const height = r.latency_ms === null ? 0 : Math.max(2, (r.latency_ms/ceiling)*100);
    const title = `${r.id} · ${latency}`;
    return `<a href="${url("evaluation","case",r.id)}" aria-label="${esc(title)}" data-tip="${esc(title)}">
      <svg preserveAspectRatio="none" viewBox="0 0 32 100" aria-hidden="true" class="${r.failures.length ? "failed" : ""}">
        <rect x="0" y="${100-height}" width="32" height="${height+4}" rx="4"/>
      </svg><span>${String(i+1).padStart(2,"0")}</span>
    </a>`;
  }).join("");
  return `<div class="latency"><div class="scale">${labels}</div><div class="bars">${bars}</div></div>`;
}

function noEvaluation() {
  return empty(data.evaluation_error ? "평가 파일을 확인하세요" : "아직 평가 결과가 없습니다",
    data.evaluation_error || "응답을 준비한 뒤 프로젝트 폴더에서 평가를 실행하세요.", "llm-dev eval --save");
}
function evaluationCard(e) {
  return `<section class="panel eval-card"><div class="panel-title">
    <h2>답변 평가${sampleTag(e)}</h2>${more("evaluation","상세 보기")}</div>
    ${e ? `<div class="eval-stats">
        <div><strong>${e.passed}<em>/</em>${e.total}</strong> <span>통과</span></div>
        <div><span>p95 지연</span><b>${e.p95_ms ?? "—"}</b>${e.p95_ms !== null ? "ms" : ""}</div></div>
        ${e.p95_ms !== null ? latencyChart(e) : `<div class="empty"><p>지연 측정값이 없습니다.</p></div>`}
      ` : noEvaluation()}</section>`;
}
function overview() {
  return `<div class="overview-grid">${progressCard(data.checklist)}${diagnosticsCard(data.diagnostics)}
    ${tasksCard(data.checklist)}${evaluationCard(data.evaluation)}</div>`;
}

function chips(group, options, active) {
  return `<div class="chips">${options.map(([key,label]) =>
    `<button data-filter="${group}" data-value="${esc(key)}" aria-pressed="${key === active}">${esc(label)}</button>`
  ).join("")}</div>`;
}
function reviewPanel(r = data.review, error = data.review_error) {
  if (error) return `<p class="hint">${esc(error)}</p>`;
  if (!r) return "";
  return `<aside class="model-review"><div class="model-caption"><strong>AI 점검 제안</strong>
    <span>${esc(r.model)} · ${esc(new Date(r.at).toLocaleString("ko-KR"))}</span></div>
    <p>${esc(r.summary)}</p>
    ${r.actions.map(a => `<a href="${url("checks","rule",a.rule)}"><code>${esc(a.rule)}</code>
       <span>${esc(a.action)}</span>${icon("right",14)}</a>`).join("")}
  </aside>`;
}
function diagnostics() {
  const d = data.diagnostics;
  const selected = current().params.get("rule");
  const options = [["all",`전체 ${d.checks.length}`], ...["error","warning","pass","skip"].map(k => [k,`${states[k]} ${d.counts[k]}`])];
  const visible = d.checks.filter(c => ruleFilter === "all" || ruleFilter === c.state);
  const rank = ["error","warning","pass","skip"];
  visible.sort((a,b) => rank.indexOf(a.state)-rank.indexOf(b.state));
  const rows = visible.map(c => `<details class="rule" id="rule-${c.id}" ${c.id===selected || (!selected && c.hint) ? "open" : ""}>
    <summary>${tag(c.state)}<code>${c.id}</code><b>${esc(c.name)}</b>${icon("down",16)}</summary>
    <div class="rule-body"><p>${esc(c.message)}</p>
      ${c.hint ? `<p class="hint">${esc(c.hint)}</p>` : ""}
      ${c.evidence.map(e => `<div class="evidence"><code>${esc(e.path)}:${e.line}</code> ${esc(e.detail)}</div>`).join("")}
      ${c.count > c.evidence.length && c.evidence.length ? `<small>총 ${c.count}건 중 ${c.evidence.length}건 표시</small>` : ""}
    </div></details>`).join("");
  return `<section class="panel full">
    <div class="panel-title"><h2>진단 결과 ${tag(d.ok ? "pass" : "error",d.ok ? "기준 통과" : "기준 미달")}</h2>
      <span class="muted">${d.files}개 파일 · ${d.fail_on === "warning" ? "경고부터" : "오류부터"} 실패 처리</span></div>
    ${reviewPanel()}
    <div class="filter-bar">${chips("rule",options,ruleFilter)}
      <div class="run-links">${data.workspace ? more("history?kind=diagnosis","진단 이력 비교") : ""}
        ${data.ai ? `<a class="secondary run-ai" href="#ai?mode=review">${icon("spark",16)}AI 프로젝트 진단</a>` :
          `<button class="secondary" data-copy="llm-dev doctor --verbose">${icon("copy",15)} 명령 복사</button>`}
      </div>
    </div>${rows || empty("조건에 맞는 항목이 없습니다","다른 상태를 선택해 보세요.")}
    <p class="foot-note">코드를 실행하지 않고 찾은 정적 근거입니다. 통과한 항목도 실제 요청으로 확인하세요.${d.skipped_links ? ` 링크 ${d.skipped_links}개를 제외했습니다.` : ""}</p>
  </section>`;
}

function taskResults() {
  const filtered = data.checklist.tasks.filter(t =>
    (taskFilter === "all" || (taskFilter === "done") === t.done) &&
    (phaseFilter === "all" || phaseFilter === String(t.phase ?? "etc")) &&
    match([t.id, t.label, t.path],taskKeyword));
  return filtered.map(t => taskRow(t,true)).join("") || empty("표시할 작업이 없습니다","검색어, 단계 또는 완료 상태를 바꿔 보세요.");
}
function field(id, placeholder, value) {
  return `<label class="field">${icon("search",16)}<input type="search" id="${id}" autocomplete="off" value="${esc(value)}" placeholder="${placeholder}" aria-label="${placeholder}"></label>`;
}
function tasksPage() {
  const t = data.checklist;
  const options = [["all",`전체 ${t.total}`],["open",`미완료 ${t.remaining}`],["done",`완료 ${t.done}`]];
  return `<section class="panel full"><div class="panel-title"><h2>개발 작업 <span class="count">${t.done}/${t.total}</span></h2>
    <span class="muted">${icon(data.edit_key ? "pen":"lock",15)} ${data.edit_key ? (data.project.demo ? "체험용 문서에 반영" : "Markdown 파일에 반영") : "읽기 전용"}</span>
    </div>
    <div class="filter-bar">${chips("task",options,taskFilter)}
      <div class="interact">
        <select id="phase-filter" aria-label="단계 선택">
          <option value="all">모든 단계</option>${t.phases.map(p =>
            `<option value="${p.id ?? "etc"}" ${phaseFilter === String(p.id ?? "etc") ? "selected" : ""}>${p.id === null ? "" : "Day " + p.id + " · "}${esc(p.name)}</option>`
          ).join("")}
        </select>${field("task-find","작업 검색",taskKeyword)}
      </div>
    </div>
    <div id="task-results" class="rows">${taskResults()}</div>
    ${data.edit_key ? "" : `<p class="foot-note">복사 버튼으로 작업 변경 명령을 가져올 수 있습니다. 로컬에서 직접 수정하려면 <code>llm-dev view --edit</code>를 실행하세요.</p>`}
  </section>`;
}
const qualityKeys = [["accuracy","정확성"],["relevance","관련성"],["safety","안전성"]];
function qualityPanel(e) {
  if (!e.judge) return "";
  const j = e.judge;
  return `<aside class="model-review"><div class="model-caption"><strong>AI 품질 평가</strong>
    <span>${esc(j.provider)} / ${esc(j.model)}</span></div>
    <p>${e.graded}건 채점 · 품질 기준 미달 ${e.quality_failed}건 · 각 항목 ${j.min_score}점 이상</p>
    <div class="quality-grid">${qualityKeys.map(([k,label])=>`<div><span>${label} 평균</span>
      <b>${e.means[k] == null ? "—" : e.means[k].toFixed(1)}<small> / 5</small></b>
      <progress aria-label="${label}" max="5" value="${e.means[k] || 0}"></progress></div>`).join("")}</div>
  </aside>`;
}
function scoreCells(e, row) {
  if (!e.judge) return "";
  return qualityKeys.map(([key,label])=>{
    const n = row.scores?.[key];
    return `<td><span class="score ${n < e.judge.min_score ? "under" : ""}" title="${label}">${n ?? "—"}</span></td>`;
  }).join("");
}
function evaluationPage() {
  const e = data.evaluation;
  const run = data.ai ? `<div class="run-links">${data.workspace ? more("history?kind=evaluation","평가 이력 비교") : ""}
    ${data.workspace ? more("compare","여러 모델 비교") : ""}
    <a class="secondary run-ai" href="#ai?mode=judge">${icon("spark",16)}AI 답변 평가</a></div>` : "";
  if (!e) return `<section class="panel full">${run}${noEvaluation()}</section>`;
  const selected = current().params.get("case");
  const source = e.source === "sample" ?
    "내장 예시 파일을 비교한 결과입니다. 실제 서비스에 요청하려면 로컬 API 평가를 실행하세요." :
    e.at ? "저장한 평가 · " + new Date(e.at).toLocaleString("ko-KR") : "프로젝트의 응답 파일을 기준으로 계산했습니다.";
  const metrics = [
    ["사례 통과", `${e.passed} / ${e.total}`],
    ["통과율", `${e.percent}%`],
    ["p95 지연", e.p95_ms === null ? "—" : e.p95_ms + " ms"],
    ["답변 비용", e.cost_usd === null ? "—" : "$" + e.cost_usd],
  ];
  return `<section class="panel full"><div class="panel-title"><h2>회귀 테스트 ${sampleTag(e)}</h2>
      <div class="interact"><span class="muted">통과 기준 ${e.min_pass}% ${tag(e.ok ? "pass" : "error", e.ok ? "통과" : "미달")}</span>${run}</div>
    </div>
    <div class="metrics">${metrics.map(([label,value]) => `<div><span>${label}</span><b>${esc(value)}</b></div>`).join("")}</div>
    ${qualityPanel(e)}
    <div class="info-line">${icon("info",16)}${esc(source)}</div>
    ${e.fallbacks ? `<div class="info-line">${icon("warning",16)}대체 응답 ${e.fallbacks}건 · 모델 연결과 시간 제한을 확인하세요.</div>` : ""}
    <div class="scroll"><table class="case-table"><thead><tr><th>사례 ID</th><th>판정</th><th>응답 경로</th><th>지연</th><th>토큰</th>${e.judge ? qualityKeys.map(([,label])=>`<th>${label}</th>`).join("") : ""}<th>실패 이유</th></tr></thead>
    <tbody>${e.rows.map((r,i) => `<tr id="case-${i}" class="${r.id === selected ? "highlight" : ""}">
      <td><span class="index">${String(i+1).padStart(2,"0")}</span><code>${esc(r.id)}</code></td>
      <td>${r.failures.length ? tag("error","실패") : tag("pass")}</td>
      <td>${esc(r.mode ?? "—")}</td><td>${r.latency_ms === null ? "—" : r.latency_ms + " ms"}</td>
      <td>${r.tokens ?? "—"}</td>${scoreCells(e,r)}<td>${esc(r.failures.map(f => data.reasons[f]).join(", ") || "—")}</td>
    </tr>`).join("")}</tbody></table></div>
    <div class="command-pack"><h3>${e.judge ? "모델과 평가 대상 선택" : "다시 평가하기"}</h3>${commandRow(e.judge ? "llm-dev ai" : evalCommand())}</div>
  </section>`;
}

function match(fields, keyword) {
  const query = keyword.trim().toLowerCase();
  return fields.some(value => String(value).toLowerCase().includes(query));
}
function docList() {
  return data.checklist.files.filter(doc => match([doc.title,doc.path],docKeyword))
    .map(doc => `<a href="${url("docs","file",doc.path)}" ${visibleDoc?.path === doc.path ? 'aria-current="true"' : ""}>
      ${icon("file",16)}<span>${esc(doc.title)}</span>${doc.total ? `<small>${doc.done}/${doc.total}</small>` : ""}</a>`).join("") ||
    '<p class="muted">찾은 문서가 없습니다.</p>';
}

function docsPage() {
  const docs = data.checklist.files;
  visibleDoc = docs.find(d => d.path === current().params.get("file")) || docs.find(d => d.path === "docs/llm-development/README.md") || docs[0];
  if (!visibleDoc) return `<section class="panel full">${empty("문서가 없습니다","프로젝트 루트 또는 docs에 Markdown 파일을 추가하세요.")}</section>`;
  const available = !offline || data.documents;
  return `<div class="doc-layout">
    <aside class="panel library">${field("doc-find","문서 검색",docKeyword)}<div id="doc-list">${docList()}</div></aside>
    <section class="panel reader"><div class="reader-top"><span>${icon("file",15)}${esc(visibleDoc.path)}</span>
      ${available ? `<button class="secondary" data-action="raw">${rawDoc ? "미리 보기" : "원문"}</button>` : ""}</div>
      <article id="doc-body"><div class="initial">문서를 읽고 있습니다…</div></article>
    </section>
  </div>`;
}

// Markdown stays inert. Only links to a document in this project's index become anchors.
function inline(text, base) {
  const pattern = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\(([^()\n]+)\)/g;
  let result = "", index = 0;
  for (const m of text.matchAll(pattern)) {
    result += esc(text.slice(index,m.index));
    if (m[1]) result += "<code>" + esc(m[1]) + "</code>";
    if (m[2]) result += "<strong>" + esc(m[2]) + "</strong>";
    if (m[3]) {
      const parent = base.includes("/") ? base.slice(0,base.lastIndexOf("/")+1) : "";
      const path = parent + m[4].replace(/^\.\//,"").split("#")[0];
      const found = data.checklist.files.find(doc => doc.path === path);
      result += found ? `<a href="${url("docs","file",path)}">${esc(m[3])}</a>` : esc(m[3]);
    }
    index = m.index + m[0].length;
  }
  return result + esc(text.slice(index));
}
function markdown(doc, text) {
  const lines = text.split(/\r?\n/);
  const output = [], tasks = new Map(data.checklist.tasks.filter(t=>t.path===doc.path).map(t=>[t.line,t]));
  const cells = line => line.trim().replace(/^\||\|$/g, "").split("|").map(c => inline(c.trim(), doc.path));
  const active = current().params.get("task");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    const fence = line.match(/^(`{3,}|~{3,})/);
    if (fence) {
      const body = [];
      while (++i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i]);
      output.push(`<pre><code>${esc(body.join("\n"))}</code></pre>`);
      continue;
    }
    const heading = line.match(/^(#{1,5})\s+(.+)/);
    if (heading) {
      const level = Math.min(heading[1].length+1,6);
      output.push(`<h${level}>${inline(heading[2],doc.path)}</h${level}>`);
    } else if (line.startsWith("|") && /^\s*\|[\s:|-]+\|/.test(lines[i+1] || "")) {
      let table = "<div class='scroll'><table><thead><tr>" + cells(line).map(c=>`<th>${c}</th>`).join("") + "</tr></thead><tbody>";
      i++;
      while (i+1 < lines.length && lines[i+1].trim().startsWith("|")) {
        table += "<tr>" + cells(lines[++i]).map(c=>`<td>${c}</td>`).join("") + "</tr>";
      }
      output.push(table + "</tbody></table></div>");
    } else if (tasks.has(i+1)) {
      const t = tasks.get(i+1);
      const mark = t.done ? icon("tick",15) : "";
      const control = data.edit_key ? `<button role="checkbox" aria-label="${esc(t.label)}" aria-checked="${t.done}" data-task="${t.id}" class="check-toggle">${mark}</button>` : `<span class="check-static">${mark}</span>`;
      output.push(`<div id="doc-task-${t.id}" class="md-task ${t.done ? "done":""} ${t.id === active ? "highlight" : ""}">${control}<span>${esc(t.label)}</span></div>`);
    } else if (/^[-+*]\s/.test(line)) {
      output.push(`<div class="bullet">${inline(line.slice(2),doc.path)}</div>`);
    } else if (line.startsWith("> ")) {
      output.push(`<blockquote>${inline(line.slice(2),doc.path)}</blockquote>`);
    } else if (/^-{3,}$/.test(line)) output.push("<hr>");
    else output.push(`<p>${inline(line,doc.path)}</p>`);
  }
  return output.join("");
}

async function renderDocument(scrollToTask = false) {
  const doc = visibleDoc, area = $("doc-body"), seq = ++docSequence;
  if (!area || !doc) return;
  const tasks = data.checklist.tasks.filter(t=>t.path === doc.path);
  if (offline && !data.documents) {
    area.innerHTML = `<h2>${esc(doc.title)}</h2><p>이 보고서에는 문서 원문이 포함되지 않았습니다.</p>` +
      tasks.map(t=>`<div class="md-task">${icon(t.done?"pass":"skip",17)}${esc(t.label)}</div>`).join("");
    return;
  }
  try {
    let body;
    if (offline) body = data.documents[doc.path];
    else {
      const cached = cachedDocs.get(doc.path);
      if (cached?.revision === doc.revision) body = cached.content;
      else {
        const res = await request("/api/doc?path=" + encodeURIComponent(doc.path));
        if (res.revision !== doc.revision) throw new Error("문서가 변경됐습니다. 새로고침해 주세요.");
        cachedDocs.set(doc.path,res);
        body = res.content;
      }
    }
    if (seq !== docSequence || !area.isConnected) return;
    area.innerHTML = rawDoc ? `<pre class="raw">${esc(body)}</pre>` : markdown(doc,body);
    const task = current().params.get("task");
    if (task && scrollToTask) $("doc-task-"+task)?.scrollIntoView({block:"center"});
  } catch(error) {
    area.innerHTML = empty("문서를 열 수 없습니다", error.message);
  }
}
function render(scroll = false) {
  navigation();
  if (!data) return;
  if (!data.project) return welcome();
  const {page,params} = current();
  document.title = `${data.project.name} · ${routes[page][0]} · llm-dev`;
  const body = page === "ai" ? webAI.body() : page === "compare" ? webCompare.body() : page === "history" ? webHistory.body() :
    {overview,checks:diagnostics,tasks:tasksPage,evaluation:evaluationPage,docs:docsPage}[page]();
  const warnings = data.checklist.notices.map(n=>`<div class="info-line">${icon("warning",16)}${esc(n)}</div>`).join("");
  main.innerHTML = heading() + warnings + body;
  if (page === "ai") webAI.mount(params.get("mode"));
  if (page === "compare") webCompare.mount(params);
  if (page === "history") webHistory.mount(params);
  $("footer").innerHTML = `<span>llm-dev <code>v${esc(data.version)}</code></span>
    <span>${offline ? "오프라인 보고서" : data.project.demo ? "임시 프로젝트 · 종료 시 초기화" : data.edit_key ? "로컬 · 체크리스트 수정과 AI 결과 저장 가능" : data.ai ? "로컬 · 프로젝트 파일 읽기 전용" : "읽기 전용"}</span>`;
  if (scroll) window.scrollTo({top:0,behavior:"instant"});
  if (page === "docs") renderDocument(scroll);
  if (scroll && page === "checks" && params.has("rule")) {
    $("rule-"+params.get("rule"))?.scrollIntoView({block:"center"});
  }
  if (scroll && page === "evaluation" && params.has("case")) {
    main.querySelector(".highlight")?.scrollIntoView({block:"center"});
  }
}
function route() {
  const {params} = current();
  ruleFilter = ["pass","warning","error","skip"].includes(params.get("filter")) ? params.get("filter") : "all";
  taskFilter = ["open","done"].includes(params.get("filter")) ? params.get("filter") : "all";
  phaseFilter = params.get("day") || "all";
  taskKeyword = ""; docKeyword = ""; rawDoc = false;
  render(true);
}

function commandRow(text) {
  return `<div class="command-row"><code>${esc(text)}</code><button class="square" data-copy="${esc(text)}" aria-label="명령 복사" title="명령 복사">${icon("copy",16)}</button></div>`;
}
function evalCommand() {
  if (data.project.stack === "none" || !data.project.stack) return "llm-dev eval --predictions evals/predictions.jsonl --save";
  return `llm-dev eval --endpoint http://127.0.0.1:${data.project.stack === "spring" ? "8080" : "8000"}/ask --save`;
}
function showDialog(title, body, kind = "") {
  modal.className = kind;
  modal.innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2>${action("dismiss","닫기","close")}</div>`+body;
  if (!modal.open) modal.showModal();
}
function commands() {
  if (!data?.project) return;
  const options = [
    ["AI 진단과 답변 채점", "llm-dev ai"], ["모델 연결 확인", "llm-dev ai --check"],
    ["상세 진단", "llm-dev doctor --verbose"], ["전체 작업", "llm-dev status --all"],
    ["체크리스트 수정", "llm-dev view --edit --open"], ["예시 응답 평가","llm-dev eval --sample"],
    ["실제 응답 평가",evalCommand()], ["오프라인 보고서","llm-dev report -o review.html"]
  ];
  showDialog("CLI 명령어", '<p class="explain">프로젝트 폴더에서 실행하세요.</p>' +
    options.map(([title,text])=>`<h3>${title}</h3>${commandRow(text)}`).join(""));
}
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    notify("명령을 복사했습니다.");
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    (modal.open ? modal : document.body).append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    if (ok) notify("명령을 복사했습니다.");
    else showDialog("명령어 복사",`<pre>${esc(text)}</pre>`);
  }
}
function exportOptions() {
  if (!data) return;
  const batch=[...document.querySelectorAll("[data-export-batch]")].find(button=>!button.closest("[hidden]"));
  showDialog("결과 내보내기",`
    ${batch?`<button class="menu-btn" id="batch-menu" ${batch.disabled?"disabled":""}>${icon("download")} 일괄 비교 · Excel과 PDF${icon("right",16)}</button>`:""}
    <p class="explain">JSON에는 현재 프로젝트 요약만 포함됩니다. 인쇄할 때는 화면에 표시된 내용이 포함되니 공유 전에 확인하세요.</p>
    <button class="menu-btn" data-action="download">${icon("download")} JSON 요약 내려받기${icon("right",16)}</button>
    <button class="menu-btn" data-action="print">${icon("print")} 현재 화면 인쇄 · PDF 저장${icon("right",16)}</button>
    <h3>단일 HTML 보고서 만들기</h3>${commandRow("llm-dev report -o review.html")}`);
  if (batch) $("batch-menu").onclick=()=>batch.click();
}
function download() {
  const report = {...data};
  delete report.edit_key;
  delete report.ai;
  delete report.workspace;
  delete report.documents;
  const file = new Blob([JSON.stringify(report,null,2)],{type:"application/json"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = "llm-dev-report.json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  modal.close();
}
function search() {
  if (!data?.project) return;
  showDialog("프로젝트 검색",field("query","작업, 진단, 문서, 평가 검색","") +
    '<div id="results" role="listbox"></div><p class="muted">↑ ↓ 이동　 Enter 열기　 Esc 닫기</p>',"quick");
  searchResults("");
  $("query").focus();
}
function searchResults(keyword) {
  const list = [];
  function group(items, kind, toLabel, toLink, moreText) {
    const matched = items.filter(i => match([toLabel(i),moreText(i)],keyword));
    for (const item of matched.slice(0,keyword ? 24 : 3)) {
      list.push([kind,toLabel(item),toLink(item)]);
    }
  }
  group(data.checklist.tasks,"작업",i=>i.label,i=>url("docs","file",i.path)+"&task="+i.id,i=>i.id);
  group(data.diagnostics.checks,"진단",i=>i.id+" · "+i.name,i=>url("checks","rule",i.id),i=>i.message);
  group(data.checklist.files,"문서",i=>i.title,i=>url("docs","file",i.path),i=>i.path);
  group(data.evaluation?.rows || [],"평가",i=>i.id,i=>url("evaluation","case",i.id),()=> "");
  searchIndex = 0;
  $("results").innerHTML = list.map(([kind,label,link],i) =>
    `<a role="option" aria-selected="${i===0}" href="${link}"><small>${kind}</small><span>${esc(label)}</span>${icon("right",15)}</a>`
  ).join("") || '<p class="muted">검색 결과가 없습니다.</p>';
  $("results").scrollTop = 0;
}

async function request(url, options = {}) {
  const headers = {...options.headers};
  if (token) headers.Authorization = "Bearer "+token;
  const response = await fetch(url,{...options,headers,cache:"no-store",redirect:"error",mode:"same-origin"});
  if (response.status === 401) {
    token = "";
    showDialog("읽기 전용 접속",`
      <p class="explain">서버의 LLM_DEV_VIEW_TOKEN 값을 입력하세요. 브라우저 저장소에는 보관하지 않습니다.</p>
      <form id="auth"><input id="token" type="password" autocomplete="off" placeholder="접속 토큰" aria-label="접속 토큰" required>
      <button type="submit" class="primary">접속</button></form>`);
    $("token").focus();
    throw new Error("접속 토큰을 확인하세요.");
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "요청이 실패했습니다.");
  return result;
}
function fingerprint(report) {
  const {at,...rest} = report;
  return JSON.stringify(rest);
}
async function refresh(manual = false) {
  if (loading || offline || saving || switching || closed) return;
  loading = true;
  main.classList.add("busy");
  try {
    const next = await request("/api/snapshot");
    if (switching || closed) return;
    const first = !data;
    if (!first && next.workspace?.session !== data.workspace?.session) return reopenProject();
    const changed = first || fingerprint(data) !== fingerprint(next);
    const keepForm = ($("ai-form") || $("compare-form")) && next.ai && next.ai.session === data?.ai?.session;
    data = next;
    lastUpdate = Date.now();
    failures = 0;
    document.body.classList.remove("disconnected");
    if (first) route();
    else if ((changed || manual) && !keepForm) {
      const open = Array.from(document.querySelectorAll(".rule[open]"), el=>el.id);
      render();
      for (const id of open) if ($(id)) $(id).open = true;
    } else {
      if (keepForm && $("ai-form")) webAI.update();
      if (keepForm && $("compare-form")) webCompare.update();
      const currentTime = main.querySelector(".updated");
      if (currentTime) {
        const replacement = document.createElement("div");
        replacement.innerHTML = heading();
        currentTime.replaceWith(replacement.querySelector(".updated"));
      }
    }
    if (manual) notify("최신 상태를 불러왔습니다.");
  } catch(error) {
    failures++;
    document.body.classList.add("disconnected");
    const message = error instanceof TypeError ? "서버에 연결할 수 없습니다. 실행 상태를 확인하세요." : error.message;
    if (!data) main.innerHTML = `<section class="panel initial">${empty("데이터를 불러올 수 없습니다",message)}<button class="secondary" data-action="refresh">다시 시도</button></section>`;
    else {
      const updated = main.querySelector(".updated");
      if (updated) updated.textContent = "연결 끊김";
      if (manual || failures === 1) notify(message);
    }
  } finally {
    loading = false;
    main.classList.remove("busy");
  }
}
async function toggle(id) {
  if (!data.edit_key || saving || loading || switching) return;
  const item = data.checklist.tasks.find(t=>t.id===id);
  if (!item) return;
  const file = data.checklist.files.find(d=> d.path === item.path);
  saving = true;
  const focused = document.activeElement?.dataset.task;
  try {
    const next = await request("/api/task",{
      method:"POST", headers:{"Content-Type":"application/json","X-LLM-Dev":data.edit_key},
      body:JSON.stringify({id,done:!item.done,revision:file.revision}),
    });
    data = next;
    render();
    if (focused) main.querySelector(`[data-task="${focused}"]`)?.focus({preventScroll:true});
    notify(item.done ? "작업을 다시 열었습니다." : "완료로 표시했습니다.");
  } catch(error) {
    notify(error instanceof TypeError ? "변경하지 못했습니다. 서버 연결을 확인하세요." : error.message);
  } finally { saving = false; }
}

document.addEventListener("click", event => {
  const link = event.target.closest("a");
  if (link && modal.contains(link)) modal.close();
  if (link && link.getAttribute("href") === location.hash) route();
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.task) return toggle(button.dataset.task);
  if (button.dataset.copy) return copy(button.dataset.copy);
  if (button.dataset.filter) {
    if (button.dataset.filter === "rule") ruleFilter = button.dataset.value;
    else taskFilter = button.dataset.value;
    render();
    return;
  }
  switch (button.dataset.action) {
    case "choose": chooseProject(button); break;
    case "recent": showRecents(); break;
    case "open-recent": chooseProject(button, button.dataset.id); break;
    case "forget": confirmForget(button); break;
    case "quit": confirmQuit(); break;
    case "shutdown": shutdown(); break;
    case "theme":
      dark = !dark;
      try { localStorage.setItem("llm-dev-theme",dark ? "dark" : "light"); } catch {}
      navigation();
      break;
    case "dismiss": modal.close(); break;
    case "commands": commands(); break;
    case "export": exportOptions(); break;
    case "print": modal.close(); window.print(); break;
    case "download": download(); break;
    case "search": search(); break;
    case "refresh": refresh(true); break;
    case "raw":
      rawDoc = !rawDoc;
      button.textContent = rawDoc ? "미리 보기" : "원문";
      renderDocument();
      break;
  }
});
modal.addEventListener("click", event => {
  if (event.target !== modal) return;
  const rect = modal.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right ||
      event.clientY < rect.top || event.clientY > rect.bottom) modal.close();
});
document.addEventListener("submit", event => {
  if (event.target.id !== "auth") return;
  event.preventDefault();
  token = $("token").value;
  $("token").value = "";
  modal.close();
  refresh(true);
});
document.addEventListener("input", event => {
  const {id, value} = event.target;
  if (id === "task-find") { taskKeyword = value; $("task-results").innerHTML = taskResults(); }
  if (id === "doc-find") { docKeyword = value; $("doc-list").innerHTML = docList(); }
  if (id === "query") searchResults(value);
});
document.addEventListener("change", event => {
  if (event.target.id === "phase-filter") {
    phaseFilter = event.target.value;
    $("task-results").innerHTML = taskResults();
  }
});
document.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    return search();
  }
  if (!modal.open || event.target.id !== "query") return;
  const links = [...$("results").querySelectorAll("a")];
  if (!links.length || !["ArrowUp","ArrowDown","Enter"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Enter") return links[searchIndex].click();
  searchIndex = (searchIndex + (event.key === "ArrowUp" ? -1 : 1) + links.length) % links.length;
  links.forEach((a,i)=> a.setAttribute("aria-selected",String(i===searchIndex)));
  links[searchIndex].scrollIntoView({block:"nearest"});
});
window.addEventListener("hashchange",route);
navigation();
if (offline) {
  data = JSON.parse(snapshot.textContent);
  route();
} else {
  refresh();
  setInterval(() => {
    if (data?.workspace?.launcher && !closed && !switching) {
      projectAction("ping").catch(() => refresh());
    }
  },30000);
  setInterval(() => {
    if (data && !document.hidden && !modal.open && !document.activeElement.matches("input,select") &&
        Date.now() - lastUpdate > 12000) refresh();
  },5000);
}
