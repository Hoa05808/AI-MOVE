"use strict";
const STAGES = ["recognize", "translate", "script", "render", "review"];
const STAGE_NAMES = {
  recognize: "1 · Nhận dạng", translate: "2 · Dịch tiếng Việt", script: "3 · Kịch bản mới",
  render: "4 · Vẽ cảnh & dựng video", review: "5 · Kiểm duyệt",
};
const STAGE_HELP = {
  recognize: "AI nghe lời thoại gốc và xem diễn biến, nhân vật, bối cảnh.",
  translate: "Dịch toàn bộ lời thoại sang tiếng Việt (sửa tay được).",
  script: "Sáng tác câu chuyện mới bằng tiếng Việt, chỉ lấy cảm hứng.",
  render: "Vẽ nhân vật + khung cảnh Việt Nam mới, lồng tiếng, phụ đề, dựng video.",
  review: "Kiểm tra nội dung, độ nguyên bản, kỹ thuật. Bạn duyệt cuối.",
};
const DUB_NAMES = { ...STAGE_NAMES, script: "3 · Trau chuốt & tách giọng", render: "4 · Lồng tiếng & phụ đề" };
const DUB_HELP = {
  ...STAGE_HELP,
  script: "AI biên tập lời thoại cho tự nhiên, hấp dẫn, vừa thời lượng; tách giọng gốc, giữ nhạc nền; tìm phụ đề chữ cũ.",
  render: "Lồng tiếng Việt từng nhân vật đúng thời điểm, che phụ đề cũ, gắn phụ đề Việt trên hình gốc.",
};
const isDub = (p) => p && p.options && p.options.mode === "dub";
const namesOf = (p) => (isDub(p) ? DUB_NAMES : STAGE_NAMES);
const STATUS_VI = { pending: "Chưa chạy", running: "Đang chạy", completed: "Xong", failed: "Lỗi" };
const SETTINGS_PRESETS = ["Việt Nam hiện đại", "Hà Nội phố cổ", "Sài Gòn sôi động", "Hội An cổ kính", "Đà Lạt mộng mơ",
  "Miền Tây sông nước", "Tây Bắc núi rừng", "Làng quê Bắc Bộ", "Biển Nha Trang", "Huế trầm mặc"];
const STYLES = ["Điện ảnh chân thực", "Phim truyền hình Việt", "Cổ trang Việt Nam", "Hoạt hình 3D", "Anime", "Tranh màu nước"];

let state = { view: "home", pid: null, project: null, tab: "overview", voices: [], lastJobStatus: null, timer: null };

const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (s) => { s = Math.max(0, +s || 0); const m = Math.floor(s / 60); return `${m}:${(s % 60).toFixed(1).padStart(4, "0")}`; };
const fileUrl = (rel, download) => `/api/projects/${state.pid}/files/${rel}${download ? "?download=1" : "?t=" + Date.now()}`;

function toast(msg, bad = false) {
  const t = document.createElement("div");
  t.className = "toast" + (bad ? " bad" : "");
  t.textContent = msg;
  $("#toast").appendChild(t);
  setTimeout(() => t.remove(), bad ? 9000 : 4000);
}

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {} };
  if (opts.form) init.body = opts.form;
  else if (opts.body !== undefined) { init.body = JSON.stringify(opts.body); init.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch { /* not json */ }
  if (!r.ok) {
    let msg = data && data.detail ? data.detail : `Lỗi ${r.status}`;
    if (Array.isArray(msg)) msg = msg.map((x) => x.msg).join("; ");
    throw new Error(msg);
  }
  return data;
}

async function guard(fn) {
  try { return await fn(); } catch (e) { toast(e.message, true); }
}

// ------------------------------------------------------------------ sidebar
async function loadProjects() {
  const list = await api("/api/projects");
  $("#projectList").innerHTML = list.length ? list.map((p) => `
    <div class="proj ${p.id === state.pid ? "active" : ""}" onclick="openProject('${p.id}')">
      <div class="proj-head"><div class="t">${esc(p.title)}</div>
        ${p.job && ["queued", "running"].includes(p.job.status)
          ? `<button class="del" title="Dừng tác vụ để ưu tiên dự án khác hoặc để xoá" onclick="event.stopPropagation(); stopJob('${p.id}')"
              ${p.job.cancel_requested ? "disabled" : ""}>${p.job.cancel_requested ? "Đang dừng…" : "⏹ Dừng"}</button>`
          : `<button class="del" title="Xoá dự án" onclick="event.stopPropagation(); deleteProjectById('${p.id}', this)">🗑 Xoá</button>`}</div>
      <div class="dots">${STAGES.map((s) => `<span class="dot ${p.stages[s]}" title="${STAGE_NAMES[s]}: ${STATUS_VI[p.stages[s]]}"></span>`).join("")}</div>
    </div>`).join("") : `<div class="muted small">Chưa có dự án.</div>`;
}

async function loadHealth() {
  const h = await api("/api/health");
  const row = (ok, text) => `<span class="${ok ? "ok" : "no"}">${ok ? "●" : "○"} ${text}</span>`;
  $("#healthBox").innerHTML = [
    row(h.ffmpeg, h.ffmpeg ? "FFmpeg sẵn sàng" : "Chưa có FFmpeg"),
    row(h.gemini_key && !h.gemini_error, h.gemini_key ? (h.gemini_error ? "Gemini key lỗi" : `Gemini: ${h.text_models[0] || ""}`) : "Chưa nhập Gemini key"),
    row(h.stock_key, h.stock_key ? "Thư viện video thật: sẵn sàng" : "Chưa có key Pixabay/Pexels"),
    row(true, `Vẽ ảnh: ${h.image_provider === "gemini" ? "Gemini" : "Pollinations (miễn phí)"}`),
  ].join("");
  return h;
}

// ------------------------------------------------------------------ views
function setView(view) {
  state.view = view;
  if (view !== "project") { state.pid = null; state.project = null; stopPoll(); }
  loadProjects();
}

async function showHome() {
  setView("home");
  const h = await guard(loadHealth);
  $("#main").innerHTML = `
    <h1>Chào mừng 👋</h1>
    <p class="muted">Tải video lên, phần mềm sẽ chạy 5 bước để tạo ra một phim ngắn tiếng Việt <b>hoàn toàn mới</b> — không dùng lại khung hình của video gốc.</p>
    <div class="steps-intro">${STAGES.map((s) => `<span>${STAGE_NAMES[s]}</span>`).join("")}</div>
    ${h && !h.gemini_key ? `<div class="card" style="border-color:var(--warn)"><h3>Bước đầu tiên: nhập Gemini API key</h3>
      <p class="muted">Bước nhận dạng, dịch và viết kịch bản dùng Google Gemini (có gói miễn phí). Lấy key tại
      <a href="https://aistudio.google.com/apikey" target="_blank">aistudio.google.com/apikey</a> rồi dán vào Cài đặt.</p>
      <button class="primary" onclick="showSettings()">Mở Cài đặt</button></div>` : ""}
    ${h && !h.ffmpeg ? `<div class="card" style="border-color:var(--bad);margin-top:12px"><h3>Chưa tìm thấy FFmpeg</h3><p class="muted">Cài FFmpeg và thêm vào PATH (cần cả ffmpeg và ffprobe).</p></div>` : ""}
    <div style="margin-top:16px"><button class="primary" onclick="showNew()">＋ Tạo dự án mới</button></div>`;
}

function modeFields(o = {}) {
  const dub = (o.mode || "dub") === "dub";
  return `
    <label>Chế độ</label>
    <select name="mode" onchange="toggleMode(this.form)">
      <option value="dub" ${dub ? "selected" : ""}>🎙 Lồng tiếng video gốc — giữ hình gốc, thay giọng bằng tiếng Việt + phụ đề Việt</option>
      <option value="remake" ${!dub ? "selected" : ""}>🎬 Dựng phim mới — viết truyện mới, hình ảnh mới hoàn toàn</option>
    </select>
    <div class="dub-only" ${dub ? "" : "hidden"}>
      <label class="row" style="color:var(--text);margin-top:10px"><input type="checkbox" name="rights_confirmed" value="true" style="width:auto" ${o.rights_confirmed ? "checked" : ""}>
        Tôi xác nhận có quyền sử dụng / phát hành video này (tự quay, được chủ sở hữu cho phép hoặc đã mua bản quyền)</label>
      <p class="muted small">Logo/watermark của chủ sở hữu sẽ được giữ nguyên. Nếu bạn có quyền, hãy xin chủ sở hữu bản gốc không logo.</p>
    </div>`;
}

function toggleMode(form) {
  const dub = form.mode.value === "dub";
  form.querySelectorAll(".dub-only").forEach((el) => { el.hidden = !dub; });
  form.querySelectorAll(".remake-only").forEach((el) => { el.hidden = dub; });
}

function optionFields(o = {}) {
  const setting = o.setting || SETTINGS_PRESETS[0];
  const hide = (o.mode || "dub") === "dub" ? "hidden" : "";
  return `<div class="remake-only" ${hide}>
    <div class="grid g2">
      <div><label>Bối cảnh Việt Nam</label>
        <input name="setting" list="settingList" value="${esc(setting)}" placeholder="Chọn hoặc tự gõ">
        <datalist id="settingList">${SETTINGS_PRESETS.map((s) => `<option value="${esc(s)}">`).join("")}</datalist></div>
      <div><label>Phong cách hình ảnh</label>
        <select name="style">${STYLES.map((s) => `<option ${s === o.style ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></div>
      <div><label>Khung hình</label>
        <select name="aspect"><option value="9:16" ${o.aspect !== "16:9" ? "selected" : ""}>Dọc 9:16 (TikTok, Reels, Shorts)</option>
        <option value="16:9" ${o.aspect === "16:9" ? "selected" : ""}>Ngang 16:9 (YouTube)</option></select></div>
      <div><label>Số cảnh (3–30)</label><input name="scenes" type="number" min="3" max="30" value="${esc(o.scenes || 8)}"></div>
    </div>
    <label>Nguồn hình ảnh</label>
    <select name="visual_source">
      <option value="pexels" ${o.visual_source !== "ai" ? "selected" : ""}>🎥 Video quay thật (Pixabay/Pexels) — mỗi câu thoại một cảnh quay khớp nội dung</option>
      <option value="ai" ${o.visual_source === "ai" ? "selected" : ""}>🖼 Ảnh AI vẽ — mỗi cảnh một ảnh có chuyển động máy quay</option>
    </select>
    <label>Ghi chú cho biên kịch AI (tuỳ chọn)</label>
    <textarea name="direction" rows="3" placeholder="Ví dụ: kết thúc có hậu, nhân vật chính là cô giáo trẻ, thêm chút hài hước...">${esc(o.direction || "")}</textarea>
    </div>`;
}

function showNew() {
  setView("new");
  $("#main").innerHTML = `
    <h1>Dự án mới</h1>
    <p class="muted">Video gốc chỉ dùng để AI nghe và hiểu cốt truyện. Video kết quả được vẽ và lồng tiếng mới hoàn toàn.</p>
    <form id="newForm" class="card" style="max-width:820px">
      <label>Video gốc <span class="muted">(tên dự án tự lấy theo tên file video)</span></label>
      <div class="drop" id="drop" onclick="$('#fileInput').click()">
        <div id="dropText">📁 Bấm để chọn video (mp4, mkv, mov...)</div>
        <input type="file" id="fileInput" name="file" accept="video/*" hidden>
      </div>
      ${modeFields()}
      ${optionFields()}
      <div class="row" style="margin-top:16px">
        <label class="row" style="margin:0;color:var(--text)"><input type="checkbox" name="autorun" checked style="width:auto"> Chạy luôn cả 5 bước sau khi tải lên</label>
        <span class="spacer"></span>
        <button class="primary" type="submit" id="createBtn">Tải lên & tạo dự án</button>
      </div>
      <div class="progress" id="upProg" hidden><div style="width:0"></div></div>
    </form>`;
  $("#fileInput").onchange = (e) => {
    const f = e.target.files[0];
    $("#dropText").textContent = f ? `🎞 ${f.name} — ${(f.size / 1048576).toFixed(1)} MB · dự án: “${f.name.replace(/\.[^.]+$/, "")}”` : "📁 Bấm để chọn video";
  };
  $("#newForm").onsubmit = (e) => { e.preventDefault(); createProject(e.target); };
}

function createProject(form) {
  const fd = new FormData(form);
  if (!$("#fileInput").files[0]) return toast("Hãy chọn video.", true);
  if (fd.get("mode") === "dub" && !fd.get("rights_confirmed")) return toast("Chế độ lồng tiếng video gốc cần bạn tích ô xác nhận quyền sử dụng video.", true);
  const autorun = fd.get("autorun"); fd.delete("autorun");
  $("#createBtn").disabled = true;
  const bar = $("#upProg"); bar.hidden = false;
  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/projects");
  xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) bar.firstElementChild.style.width = `${(ev.loaded / ev.total) * 100}%`; };
  xhr.onload = async () => {
    let data = {}; try { data = JSON.parse(xhr.responseText); } catch { /* */ }
    if (xhr.status !== 200) { $("#createBtn").disabled = false; return toast(data.detail || "Tải lên thất bại", true); }
    toast("Đã tạo dự án.");
    if (autorun) await guard(() => api(`/api/projects/${data.id}/run`, { method: "POST", body: { stage: "all" } }));
    openProject(data.id);
  };
  xhr.onerror = () => { $("#createBtn").disabled = false; toast("Mất kết nối khi tải lên.", true); };
  xhr.send(fd);
}

async function showSettings() {
  setView("settings");
  const s = await api("/api/settings");
  const h = await guard(loadHealth) || {};
  $("#main").innerHTML = `
    <h1>Cài đặt</h1>
    <div class="card" style="max-width:760px">
      <h3>Google Gemini (nhận dạng · dịch · viết kịch bản · kiểm duyệt)</h3>
      <p class="muted small">Lấy key miễn phí tại <a href="https://aistudio.google.com/apikey" target="_blank">aistudio.google.com/apikey</a>. Key chỉ lưu trong file <code>.env</code> trên máy bạn.</p>
      <label>API key ${s.has_key ? `<span class="chip completed">đã lưu ${esc(s.key_hint)}</span>` : ""}</label>
      <input id="key" type="password" placeholder="${s.has_key ? "Để trống nếu không đổi" : "Dán API key vào đây"}" autocomplete="off">
      ${h.gemini_error ? `<div class="err" style="margin-top:6px">${esc(h.gemini_error)}</div>` : ""}
      ${h.text_models && h.text_models.length ? `<p class="small muted">Model đang dùng: viết chữ <b>${esc(h.text_models.join(", "))}</b> · vẽ ảnh <b>${esc((h.image_models || []).join(", "))}</b></p>` : ""}
      <div class="grid g2">
        <div><label>Model viết chữ (để trống = tự chọn mới nhất)</label><input id="tm" value="${esc(s.GEMINI_TEXT_MODEL)}" placeholder="tự động"></div>
        <div><label>Model vẽ ảnh Gemini (để trống = tự chọn)</label><input id="im" value="${esc(s.GEMINI_IMAGE_MODEL)}" placeholder="tự động"></div>
      </div>
      <h3 style="margin-top:20px">Thư viện video quay thật (cho chế độ "Video quay thật")</h3>
      <p class="muted small">Chỉ cần một trong hai. Pixabay: đăng ký tại pixabay.com rồi mở
        <a href="https://pixabay.com/api/docs/" target="_blank">pixabay.com/api/docs</a> — key hiện ở dòng <b>key (required)</b>.</p>
      <div class="grid g2">
        <div><label>Key Pixabay ${s.has_pixabay_key ? `<span class="chip completed">đã lưu</span>` : ""}</label>
          <input id="pbk" type="password" autocomplete="off" placeholder="${s.has_pixabay_key ? "Để trống nếu không đổi" : "Dán key Pixabay"}"></div>
        <div><label>Key Pexels (tuỳ chọn) ${s.has_pexels_key ? `<span class="chip completed">đã lưu</span>` : ""}</label>
          <input id="pxk" type="password" autocomplete="off" placeholder="${s.has_pexels_key ? "Để trống nếu không đổi" : "Không bắt buộc"}"></div>
      </div>
      <h3 style="margin-top:20px">Vẽ khung cảnh & nhân vật (cho chế độ "Ảnh AI vẽ")</h3>
      <select id="ip">
        <option value="auto" ${s.IMAGE_PROVIDER === "auto" ? "selected" : ""}>Tự động — dùng Gemini nếu có key, lỗi/hết lượt thì chuyển sang Pollinations</option>
        <option value="pollinations" ${s.IMAGE_PROVIDER === "pollinations" ? "selected" : ""}>Luôn dùng Pollinations (miễn phí, không cần key)</option>
        <option value="gemini" ${s.IMAGE_PROVIDER === "gemini" ? "selected" : ""}>Luôn dùng Gemini (đẹp, giữ nhân vật đồng nhất hơn; có thể cần bật thanh toán)</option>
      </select>
      <p class="muted small">Pollinations miễn phí giới hạn 1 ảnh mỗi 45 giây, nên 8 cảnh mất khoảng 6–7 phút. Nhập key Pollinations (tuỳ chọn) để bỏ giới hạn này.</p>
      <div class="grid g2">
        <div><label>Model Pollinations</label><input id="pm" value="${esc(s.POLLINATIONS_MODEL)}"></div>
        <div><label>Key Pollinations (tuỳ chọn) ${s.has_pollinations_key ? `<span class="chip completed">đã lưu</span>` : ""}</label>
          <input id="pk" type="password" autocomplete="off" placeholder="${s.has_pollinations_key ? "Để trống nếu không đổi" : "Không bắt buộc"}"></div>
      </div>
      <div class="row" style="margin-top:16px">
        ${s.has_key ? `<button class="danger" onclick="saveSettings(true)">Xoá key</button>` : ""}
        <span class="spacer"></span><button class="primary" onclick="saveSettings(false)">Lưu cài đặt</button>
      </div>
    </div>`;
}

async function saveSettings(clear) {
  const body = { GEMINI_TEXT_MODEL: $("#tm").value, GEMINI_IMAGE_MODEL: $("#im").value, IMAGE_PROVIDER: $("#ip").value, POLLINATIONS_MODEL: $("#pm").value };
  if (clear) body.clear_key = true; else if ($("#key").value.trim()) body.GEMINI_API_KEY = $("#key").value.trim();
  if ($("#pk").value.trim()) body.POLLINATIONS_KEY = $("#pk").value.trim();
  if ($("#pbk").value.trim()) body.PIXABAY_API_KEY = $("#pbk").value.trim();
  if ($("#pxk").value.trim()) body.PEXELS_API_KEY = $("#pxk").value.trim();
  await guard(async () => { await api("/api/settings", { method: "PUT", body }); toast("Đã lưu cài đặt."); showSettings(); });
}

// ------------------------------------------------------------------ project
async function openProject(pid, tab) {
  state.view = "project";
  if (state.pid !== pid) state.tab = tab || "overview";
  else if (tab) state.tab = tab;
  state.pid = pid;
  const p = await guard(() => api(`/api/projects/${pid}`));
  if (!p) return showHome();
  state.project = p;
  state.lastJobStatus = p.job ? p.job.status : null;
  renderProject();
  loadProjects();
  ensurePoll();
}

const busy = () => state.project && state.project.job && ["queued", "running"].includes(state.project.job.status);

function ensurePoll() {
  stopPoll();
  if (busy()) state.timer = setInterval(poll, 2000);
}
function stopPoll() { if (state.timer) clearInterval(state.timer); state.timer = null; }

async function poll() {
  if (state.view !== "project") return stopPoll();
  let p;
  try { p = await api(`/api/projects/${state.pid}`); } catch { return; }
  state.project = p;
  const status = p.job ? p.job.status : null;
  if (status !== state.lastJobStatus && !["queued", "running"].includes(status)) {
    state.lastJobStatus = status;
    stopPoll();
    if (status === "completed") toast("✅ Tác vụ hoàn tất.");
    if (status === "failed") toast("Tác vụ bị lỗi: " + (p.job.error || ""), true);
    if (status === "cancelled") toast("⏹ Đã dừng tác vụ.");
    renderProject();
    loadProjects();
    return;
  }
  state.lastJobStatus = status;
  $("#pipeline").innerHTML = pipelineHtml(p);
  $("#jobbar").innerHTML = jobHtml(p);
  loadProjects();
}

function renderProject() {
  const p = state.project;
  const tabs = [["overview", "Tổng quan"], ["transcript", isDub(p) ? "Lời thoại & lồng tiếng" : "Bản gốc & bản dịch"], ["analysis", "Phân tích"],
    ["script", isDub(p) ? "Giọng & phụ đề" : "Kịch bản mới"], ["render", isDub(p) ? "Video lồng tiếng" : "Dựng video"],
    ["review", "Kiểm duyệt & xuất"], ["options", "Tuỳ chọn"]];
  $("#main").innerHTML = `
    <div class="head">
      <div><h1>${esc(p.title)}</h1>
      <div class="muted small">Video gốc: ${esc(p.source ? p.source.original_name : "—")} ${p.source && p.source.size_mb ? `· ${p.source.size_mb} MB` : ""}
        ${p.source && p.source.duration ? `· ${fmtTime(p.source.duration)}` : ""} ${p.source && p.source.language ? `· ngôn ngữ: ${esc(p.source.language)}` : ""}
        · ${isDub(p) ? "🎙 Lồng tiếng video gốc" : `🎬 Dựng phim mới · ${esc(p.options.setting)} · ${esc(p.options.style)} · ${esc(p.options.aspect)}`}</div></div>
      <span class="spacer"></span>
      <button class="primary" onclick="runStage('all')" ${busy() ? "disabled" : ""}>▶ Chạy các bước còn lại</button>
      <button onclick="resetProject()" title="Giữ video gốc và tuỳ chọn, xoá mọi kết quả để chạy lại" ${busy() ? "disabled" : ""}>↺ Làm lại từ đầu</button>
      <button class="danger" onclick="deleteProject()" ${busy() ? "disabled" : ""}>🗑 Xoá</button>
    </div>
    <div id="pipeline" class="grid g5">${pipelineHtml(p)}</div>
    <div id="jobbar" class="jobbar">${jobHtml(p)}</div>
    <div class="tabs">${tabs.map(([k, v]) => `<button class="tab ${state.tab === k ? "active" : ""}" onclick="switchTab('${k}')">${v}</button>`).join("")}</div>
    <div id="tabBody">${tabHtml(p)}</div>`;
  afterTab(p);
}

function switchTab(t) { state.tab = t; renderProject(); }

function pipelineHtml(p) {
  const help = isDub(p) ? DUB_HELP : STAGE_HELP;
  return STAGES.map((s) => {
    const st = p.stages[s];
    return `<div class="card stage">
      <div class="name">${namesOf(p)[s]}</div>
      <span class="chip ${st.status}">${STATUS_VI[st.status]}</span>
      <div class="msg">${esc(st.message || help[s])}</div>
      <div class="row">
        <button class="sm" onclick="runStage('${s}')" ${busy() ? "disabled" : ""}>${st.status === "completed" ? "Chạy lại" : "Chạy"}</button>
        ${s !== "review" ? `<button class="sm ghost" title="Chạy bước này và tất cả các bước sau" onclick="runStage('${s}', true)" ${busy() ? "disabled" : ""}>→ đến hết</button>` : ""}
      </div></div>`;
  }).join("");
}

function jobHtml(p) {
  const j = p.job;
  if (!j) return "";
  if (["queued", "running"].includes(j.status)) {
    const stopping = j.cancel_requested;
    return `<div class="card"><div class="row"><b>${j.status === "queued" ? "🕒 Đang chờ tới lượt" : "⏳"} ${esc(j.label)}</b><span class="spacer"></span>
        <span class="muted small">${j.progress}%</span>
        <button class="sm danger" onclick="stopJob('${p.id}')" ${stopping ? "disabled" : ""}>${stopping ? "Đang dừng…" : "⏹ Dừng"}</button></div>
      <div class="progress"><div style="width:${j.progress}%"></div></div><div class="muted small">${esc(j.message)}
        ${stopping ? " — nếu đang chờ AI trả lời thì sẽ dừng ngay khi AI trả lời xong." : ""}</div></div>`;
  }
  if (j.status === "cancelled") return `<div class="card"><span class="muted">⏹ Đã dừng: ${esc(j.label)}. Các bước đã xong vẫn được giữ — bấm Chạy để tiếp tục.</span></div>`;
  if (j.status === "failed") return `<div class="card" style="border-color:var(--bad)"><b>Tác vụ lỗi:</b> ${esc(j.label)}<div class="err">${esc(j.error)}</div></div>`;
  return "";
}

async function runStage(stage, cont = false, extra = {}) {
  await guard(async () => {
    state.project = await api(`/api/projects/${state.pid}/run`, { method: "POST", body: { stage, continue: cont, ...extra } });
    state.lastJobStatus = "queued";
    renderProject(); ensurePoll(); loadProjects();
  });
}

async function deleteProject() {
  await deleteProjectById(state.pid);
}

async function stopJob(pid) {
  await guard(async () => {
    const p = await api(`/api/projects/${pid}/cancel`, { method: "POST" });
    if (pid === state.pid) { state.project = p; $("#jobbar").innerHTML = jobHtml(p); $("#pipeline").innerHTML = pipelineHtml(p); ensurePoll(); }
    toast(p.job.status === "cancelled" ? "Đã bỏ khỏi hàng chờ." : "Đang dừng tác vụ...");
    loadProjects();
  });
}

async function resetProject() {
  if (!confirm(`Làm lại dự án "${state.project.title}" từ đầu?\nGiữ video gốc và tuỳ chọn; xoá nhận dạng, bản dịch, kịch bản/lời lồng tiếng, video đã dựng và kết quả kiểm duyệt.`)) return;
  await guard(async () => {
    state.project = await api(`/api/projects/${state.pid}/reset`, { method: "POST" });
    state.tab = "overview";
    toast("Đã reset dự án. Bấm ▶ Chạy các bước còn lại để làm lại.");
    renderProject(); loadProjects();
  });
}

async function deleteProjectById(pid, btn) {
  const title = btn ? btn.closest(".proj").querySelector(".t").textContent : state.project.title;
  if (!confirm(`Xoá vĩnh viễn dự án "${title}" cùng toàn bộ video, âm thanh, phụ đề trong dự án?\n` +
    "Không thể hoàn tác. (Thư mục phim đã xuất ở ổ D vẫn được giữ.)")) return;
  await guard(async () => {
    await api(`/api/projects/${pid}`, { method: "DELETE" });
    toast("Đã xoá dự án.");
    if (pid === state.pid) showHome(); else loadProjects();
  });
}

// ------------------------------------------------------------------ tabs
function tabHtml(p) {
  switch (state.tab) {
    case "transcript": return transcriptTab(p);
    case "analysis": return analysisTab(p);
    case "script": return isDub(p) ? dubTab(p) : scriptTab(p);
    case "render": return isDub(p) ? dubRenderTab(p) : renderTab(p);
    case "review": return reviewTab(p);
    case "options": return optionsTab(p);
    default: return overviewTab(p);
  }
}

function afterTab(p) {
  if (state.tab === "script" && (p.script || p.dub)) bindScriptEditor();
}

function overviewTab(p) {
  const r = p.render;
  return `<div class="grid g2">
    <div class="card"><h3>Video kết quả</h3>
      ${r && r.video ? `<video controls src="${fileUrl(r.video)}"></video>` : `<div class="empty">Chưa có video. Chạy các bước để tạo.</div>`}</div>
    <div class="card">${isDub(p) ? `<h3>Lồng tiếng video gốc</h3>
      ${p.dub ? `<p class="small">${p.transcript.filter((s) => s.dub).length} câu lồng tiếng đã trau chuốt · ${Object.keys(p.dub.voices).length} người nói ·
        ${p.dub.band.present ? "che phụ đề chữ cũ" : "không có phụ đề chữ cũ"}</p>
        <p class="muted small">${esc((p.analysis || {}).summary || "")}</p>` : `<div class="empty">Chạy bước 3 để trau chuốt lời thoại và tách giọng.</div>`}`
      : `<h3>${p.script ? esc(p.script.title) : "Kịch bản mới"}</h3>
      ${p.script ? `<p>${esc(p.script.logline)}</p><p class="muted small">${esc(p.script.inspiration_note || "")}</p>
        <p class="small">${p.script.characters.length} nhân vật · ${p.script.scenes.length} cảnh</p>` : `<div class="empty">Chưa có kịch bản.</div>`}`}
      ${p.review ? `<h3 style="margin-top:14px">Kiểm duyệt: <span class="chip ${p.review.decision}">${p.review.decision}</span> ${p.review.score}/100</h3>
        <p class="muted small">${p.approval ? (p.approval.approved ? "✅ Bạn đã duyệt." : "❌ Bạn đã từ chối.") : "Chờ bạn duyệt ở tab Kiểm duyệt & xuất."}</p>` : ""}
      ${p.approval && p.approval.approved && p.export ? `<div class="row" style="margin-top:8px"><span class="small" style="overflow-wrap:anywhere">📦 ${esc(p.export.folder)}</span>
        <button class="sm primary" onclick="openExport()">📂 Mở thư mục</button>
        <a href="/api/projects/${state.pid}/export.zip"><button class="sm">⬇ ZIP</button></a></div>` : ""}
    </div></div>`;
}

function transcriptTab(p) {
  if (!p.transcript.length) return `<div class="empty">${p.stages.recognize.status === "completed" ? "Video không có lời thoại." : "Chạy bước 1 để nhận dạng lời thoại."}</div>`;
  const hasVi = p.transcript.some((s) => s.vi);
  const hasDub = p.transcript.some((s) => s.dub);
  return `<div class="row" style="margin-bottom:10px"><span class="muted small">${p.transcript.length} câu. Bản dịch này dùng để hiểu truyện; video mới sẽ có lời thoại khác.</span><span class="spacer"></span>
      ${hasVi ? `<a href="${fileUrl("work/ban_dich_goc_vi.srt", true)}"><button class="sm">⬇ Tải SRT bản dịch</button></a>` : ""}
      <button class="sm primary" onclick="saveTranslation()" ${busy() ? "disabled" : ""}>Lưu bản dịch</button></div>
    ${hasDub ? `<p class="muted small">Cột cuối là lời lồng tiếng AI đã trau chuốt (tự nhiên, vừa thời lượng). Sửa cột này rồi Lưu, sau đó chạy lại bước 4 — không cần tách giọng lại.</p>` : ""}
    <div class="card" style="padding:4px 10px"><table><tr><th>Thời gian</th><th>Người nói</th><th>Lời gốc</th><th>Bản dịch sát nghĩa</th>${hasDub ? "<th>Lời lồng tiếng</th>" : ""}</tr>
    ${p.transcript.map((s, i) => `<tr><td class="time">${fmtTime(s.start)}<br>${fmtTime(s.end)}</td><td class="spk">${esc(s.speaker)}</td>
      <td class="orig">${esc(s.text)}</td><td><textarea class="vi" data-i="${i}" rows="1">${esc(s.vi)}</textarea></td>
      ${hasDub ? `<td><textarea class="dubline" data-i="${i}" rows="1">${esc(s.dub || "")}</textarea></td>` : ""}</tr>`).join("")}
    </table></div>`;
}

async function saveTranslation() {
  const vi = [...document.querySelectorAll("textarea.vi")].map((t) => t.value);
  const dubEls = [...document.querySelectorAll("textarea.dubline")];
  const body = { vi };
  if (dubEls.length) body.dub = dubEls.map((t) => t.value);
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/translation`, { method: "PUT", body }); toast("Đã lưu."); renderProject(); });
}

// ---- dubbing mode tabs
function dubTab(p) {
  const d = p.dub;
  if (!d) return `<div class="empty">Chạy bước 3 để AI trau chuốt lời thoại, chọn giọng và tách giọng gốc.</div>`;
  const b = d.band;
  const counts = {};
  p.transcript.forEach((s) => { counts[s.speaker || "?"] = (counts[s.speaker || "?"] || 0) + 1; });
  return `<div class="row" style="margin-bottom:12px"><span class="muted small">Đổi giọng, vùng che phụ đề hoặc âm lượng nền xong bấm Lưu, rồi chạy lại bước 4.</span>
      <span class="spacer"></span><button class="primary" onclick="saveDubSettings()" ${busy() ? "disabled" : ""}>Lưu</button></div>
    <h2>Giọng từng người nói</h2>
    <div class="grid g2" id="dubVoices">${Object.entries(d.voices).map(([label, v]) => `
      <div class="card" data-label="${esc(label)}"><b>${esc(label)}</b> <span class="muted small">${esc(v.gender)} · ${esc(v.age)} tuổi · ${counts[label] || 0} câu</span>
        <div class="grid g3"><div><label>Giọng</label><select data-v="voice">${voiceOptions(v.voice)}</select></div>
        <div><label>Tốc độ %</label><input data-v="rate" type="number" min="-50" max="50" value="${v.rate}"></div>
        <div><label>Cao độ Hz</label><input data-v="pitch" type="number" min="-50" max="50" value="${v.pitch}"></div></div>
        <button class="sm" style="margin-top:8px" onclick="previewDubVoice(this)">🔊 Nghe thử</button></div>`).join("")}</div>
    <h2>Phụ đề chữ cũ trên hình</h2>
    <div class="card">
      <label class="row" style="color:var(--text)"><input type="checkbox" id="bandOn" style="width:auto" ${b.present ? "checked" : ""}> Che dải phụ đề chữ cũ (làm mờ) và đặt phụ đề Việt vào đó</label>
      <div class="grid g2"><div><label>Mép trên dải (% chiều cao)</label><input id="bandTop" type="number" min="0" max="99" value="${Math.round(b.top * 100)}"></div>
      <div><label>Mép dưới dải (% chiều cao)</label><input id="bandBottom" type="number" min="1" max="100" value="${Math.round(b.bottom * 100)}"></div></div>
      <p class="muted small">Chỉ che dòng phụ đề lời thoại. Logo / watermark của chủ sở hữu được giữ nguyên.</p>
      <label>Âm lượng nhạc nền & tiếng động gốc: <b id="bgLabel">${Math.round((d.bg_volume ?? 1) * 100)}%</b></label>
      <input type="range" id="bgVol" min="0" max="150" value="${Math.round((d.bg_volume ?? 1) * 100)}" oninput="$('#bgLabel').textContent=this.value+'%'">
    </div>`;
}

async function saveDubSettings() {
  const voices = {};
  document.querySelectorAll("#dubVoices [data-label]").forEach((el) => {
    voices[el.dataset.label] = { voice: el.querySelector('[data-v="voice"]').value, rate: +el.querySelector('[data-v="rate"]').value || 0,
      pitch: +el.querySelector('[data-v="pitch"]').value || 0 };
  });
  const body = { voices, bg_volume: +$("#bgVol").value / 100,
    band: { present: $("#bandOn").checked, top: +$("#bandTop").value / 100, bottom: +$("#bandBottom").value / 100 } };
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/dub-settings`, { method: "PUT", body }); toast("Đã lưu. Chạy lại bước 4 để áp dụng."); renderProject(); });
}

async function previewDubVoice(btn) {
  const el = btn.closest("[data-label]");
  const label = el.dataset.label;
  const line = (state.project.transcript.find((s) => (s.speaker || "?") === label) || {}).dub || "Xin chào, đây là giọng thử.";
  const body = { voice: el.querySelector('[data-v="voice"]').value, rate: +el.querySelector('[data-v="rate"]').value || 0,
    pitch: +el.querySelector('[data-v="pitch"]').value || 0, text: line };
  try {
    const r = await fetch("/api/voice-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json()).detail);
    new Audio(URL.createObjectURL(await r.blob())).play();
  } catch (e) { toast(e.message, true); }
}

function dubRenderTab(p) {
  const r = p.render;
  return `<div class="card"><h3>Video lồng tiếng</h3>
    ${r && r.video ? `<video controls src="${fileUrl(r.video)}"></video><p class="small muted">${r.size} · ${r.duration}s</p>
      <a href="${fileUrl(r.srt, true)}"><button class="sm">⬇ Phụ đề SRT</button></a>` : `<div class="empty">${p.dub ? "Bấm nút dưới để lồng tiếng." : "Cần chạy bước 3 trước."}</div>`}
    <div class="row" style="margin-top:12px">
      <button class="primary" onclick="runStage('render', true)" ${busy() || !p.dub ? "disabled" : ""}>🎙 Lồng tiếng & xuất video nháp</button></div></div>`;
}

function analysisTab(p) {
  const a = p.analysis;
  if (!a) return `<div class="empty">Chạy bước 1 để phân tích video.</div>`;
  return `<div class="grid g2">
    <div class="card"><h3>Tóm tắt cốt truyện gốc</h3><p>${esc(a.summary)}</p>
      <p class="small muted">Thể loại: ${esc(a.genre)} · Không khí: ${esc(a.tone)}</p>
      <h3>Các nút truyện</h3><ol>${(a.plot_beats || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ol>
      <h3>Chủ đề</h3><p>${(a.themes || []).map(esc).join(" · ")}</p></div>
    <div class="card"><h3>Nhân vật gốc</h3>${(a.characters || []).map((c) => `<div style="margin-bottom:10px"><b>${esc(c.name)}</b>
      <span class="muted small">${esc(c.gender)} · ${esc(c.age)} · ${esc(c.role)}</span><div class="small">${esc(c.appearance)} — ${esc(c.personality)}</div></div>`).join("")}
      <h3 style="margin-top:14px">Phân cảnh gốc</h3>${(a.scenes || []).map((s) => `<div class="small" style="margin-bottom:6px"><span class="muted">${fmtTime(s.start)}–${fmtTime(s.end)}</span>
      <b>${esc(s.location)}</b>: ${esc(s.description)}</div>`).join("")}</div></div>`;
}

// ---- script editor
function voiceOptions(sel) {
  const list = state.voices.length ? state.voices : [{ id: "vi-VN-HoaiMyNeural", name: "Hoài My (nữ)" }, { id: "vi-VN-NamMinhNeural", name: "Nam Minh (nam)" }];
  return list.map((v) => `<option value="${v.id}" ${v.id === sel ? "selected" : ""}>${esc(v.name)}</option>`).join("");
}

function scriptTab(p) {
  const s = p.script;
  if (!s) return `<div class="empty">Chạy bước 3 để AI sáng tác kịch bản mới.</div>`;
  const portraits = (p.render && p.render.portraits) || {};
  const speakerOpts = (sel) => `<option value="narrator" ${sel === "narrator" ? "selected" : ""}>🎙 Người dẫn chuyện</option>` +
    s.characters.map((c) => `<option value="${esc(c.id)}" ${sel === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("");
  return `<div class="row" style="margin-bottom:12px"><span class="muted small">Sửa thoải mái rồi bấm Lưu. Lưu xong cần chạy lại bước 4 để dựng video theo kịch bản mới.</span>
      <span class="spacer"></span><a href="${fileUrl("work/kich_ban_moi.md", true)}"><button class="sm">⬇ Tải kịch bản</button></a>
      <button class="primary" onclick="saveScript()" ${busy() ? "disabled" : ""}>Lưu kịch bản</button></div>
    <div class="card"><div class="grid g2">
      <div><label>Tên phim</label><input id="sTitle" value="${esc(s.title)}"></div>
      <div><label>Giới thiệu ngắn</label><input id="sLog" value="${esc(s.logline)}"></div></div>
      <label>Lấy cảm hứng & đã thay đổi</label><textarea id="sNote" rows="2">${esc(s.inspiration_note || "")}</textarea></div>
    <h2>Nhân vật</h2><div class="grid g2" id="chars">${s.characters.map((c, i) => `
      <div class="card charcard" data-i="${i}">
        ${portraits[c.id] ? `<img class="portrait" src="${fileUrl(portraits[c.id])}">` : `<div class="portrait"></div>`}
        <div>
          <div class="grid g3"><div><label>Tên</label><input data-k="name" value="${esc(c.name)}"></div>
          <div><label>Giới tính</label><input data-k="gender" value="${esc(c.gender)}"></div>
          <div><label>Tuổi</label><input data-k="age" value="${esc(c.age)}"></div></div>
          <label>Vai trò · tính cách</label><input data-k="role" value="${esc(c.role)}">
          <label>Ngoại hình (để vẽ, tiếng Anh)</label><textarea data-k="appearance_en" rows="2">${esc(c.appearance_en)}</textarea>
          <div class="grid g3"><div><label>Giọng</label><select data-v="voice">${voiceOptions(c.voice && c.voice.voice)}</select></div>
          <div><label>Tốc độ %</label><input data-v="rate" type="number" min="-50" max="50" value="${c.voice ? c.voice.rate : 0}"></div>
          <div><label>Cao độ Hz</label><input data-v="pitch" type="number" min="-50" max="50" value="${c.voice ? c.voice.pitch : 0}"></div></div>
          <button class="sm" style="margin-top:8px" onclick="previewVoice(${i})">🔊 Nghe thử giọng</button>
        </div></div>`).join("")}</div>
    <h2>Các cảnh</h2><div id="scenes">${s.scenes.map((sc, i) => `
      <div class="card scene" data-i="${i}">
        <div class="row"><h3 style="margin:0">Cảnh ${i + 1}</h3><span class="spacer"></span>
          <button class="sm ghost danger" onclick="removeScene(${i})">Xoá cảnh</button></div>
        <div class="grid g3"><div><label>Địa điểm</label><input data-k="location" value="${esc(sc.location)}"></div>
          <div><label>Thời điểm</label><input data-k="time_of_day" value="${esc(sc.time_of_day)}"></div>
          <div><label>Nhân vật xuất hiện (mã, cách nhau dấu phẩy)</label><input data-k="characters" value="${esc((sc.characters || []).join(", "))}" placeholder="${esc(s.characters.map((c) => c.id + "=" + c.name).join(", "))}"></div></div>
        <label>Diễn biến</label><textarea data-k="summary" rows="2">${esc(sc.summary)}</textarea>
        <label>Mô tả khung hình để vẽ (tiếng Anh)</label><textarea data-k="visual_en" rows="2">${esc(sc.visual_en)}</textarea>
        <label>Lời thoại · <span class="muted">ô bên phải = cảnh quay cần tìm khi câu đó được nói (tiếng Anh, chế độ video thật)</span></label><div class="lines">${sc.lines.map((l) => `
          <div class="line"><select data-l="speaker">${speakerOpts(l.speaker)}</select>
          <textarea data-l="text" rows="1">${esc(l.text)}</textarea>
          <input data-l="shot_en" value="${esc(l.shot_en || "")}" placeholder="vd: asian woman opening door">
          <button class="sm ghost" title="Xoá câu" onclick="this.parentElement.remove()">✕</button></div>`).join("")}</div>
        <button class="sm" onclick="addLine(${i})">＋ Thêm câu</button>
      </div>`).join("")}</div>
    <button onclick="addScene()">＋ Thêm cảnh</button>`;
}

function bindScriptEditor() {
  if (!state.voices.length) api("/api/voices").then((v) => { state.voices = v; }).catch(() => {});
}

function collectScript() {
  const s = JSON.parse(JSON.stringify(state.project.script));
  s.title = $("#sTitle").value; s.logline = $("#sLog").value; s.inspiration_note = $("#sNote").value;
  document.querySelectorAll("#chars .charcard").forEach((el) => {
    const c = s.characters[+el.dataset.i];
    el.querySelectorAll("[data-k]").forEach((f) => { c[f.dataset.k] = f.value; });
    c.voice = { voice: el.querySelector('[data-v="voice"]').value, rate: +el.querySelector('[data-v="rate"]').value || 0, pitch: +el.querySelector('[data-v="pitch"]').value || 0 };
  });
  s.scenes = [...document.querySelectorAll("#scenes .scene")].map((el) => {
    const sc = { ...state.project.script.scenes[+el.dataset.i] };
    el.querySelectorAll("[data-k]").forEach((f) => { sc[f.dataset.k] = f.value; });
    sc.characters = String(sc.characters || "").split(",").map((x) => x.trim()).filter(Boolean);
    sc.lines = [...el.querySelectorAll(".line")].map((ln) => ({ speaker: ln.querySelector('[data-l="speaker"]').value, text: ln.querySelector('[data-l="text"]').value,
      shot_en: ln.querySelector('[data-l="shot_en"]').value }))
      .filter((l) => l.text.trim());
    return sc;
  });
  return s;
}

async function saveScript() {
  const script = collectScript();
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/script`, { method: "PUT", body: { script } }); toast("Đã lưu kịch bản. Chạy lại bước 4 để dựng video mới."); renderProject(); });
}

function addLine(i) {
  const el = document.querySelector(`#scenes .scene[data-i="${i}"] .lines`);
  const first = document.querySelector('[data-l="speaker"]');
  const tpl = document.createElement("div");
  tpl.className = "line";
  tpl.innerHTML = `<select data-l="speaker">${first ? first.innerHTML.replace(/ selected/g, "") : '<option value="narrator">Người dẫn chuyện</option>'}</select>
    <textarea data-l="text" rows="1"></textarea><input data-l="shot_en" placeholder="vd: asian woman opening door">
    <button class="sm ghost" onclick="this.parentElement.remove()">✕</button>`;
  el.appendChild(tpl);
}

function addScene() {
  const s = collectScript();
  s.scenes.push({ location: "", time_of_day: "", summary: "", visual_en: "", characters: [], lines: [{ speaker: "narrator", text: "" }] });
  state.project.script = s; renderProject();
}

function removeScene(i) {
  const s = collectScript();
  if (s.scenes.length <= 1) return toast("Kịch bản cần ít nhất một cảnh.", true);
  s.scenes.splice(i, 1);
  state.project.script = s; renderProject();
}

async function previewVoice(i) {
  const el = document.querySelector(`#chars .charcard[data-i="${i}"]`);
  const body = { voice: el.querySelector('[data-v="voice"]').value, rate: +el.querySelector('[data-v="rate"]').value || 0,
    pitch: +el.querySelector('[data-v="pitch"]').value || 0, text: `Xin chào, tôi là ${el.querySelector('[data-k="name"]').value}.` };
  try {
    const r = await fetch("/api/voice-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json()).detail);
    new Audio(URL.createObjectURL(await r.blob())).play();
  } catch (e) { toast(e.message, true); }
}

// ---- render tab
function renderTab(p) {
  const r = p.render;
  const imgs = (r && r.scene_images) || [];
  return `<div class="grid g2">
    <div class="card"><h3>Video nháp</h3>
      ${r && r.video ? `<video controls src="${fileUrl(r.video)}"></video><p class="small muted">${r.size} · ${r.duration}s · ảnh vẽ bởi ${esc((r.providers || []).join(", ") || "bộ nhớ đệm")}</p>
        <a href="${fileUrl(r.srt, true)}"><button class="sm">⬇ Phụ đề SRT</button></a>` : `<div class="empty">${p.script ? "Bấm “Dựng video” để tạo." : "Cần kịch bản (bước 3) trước."}</div>`}
      <div class="row" style="margin-top:12px">
        <button class="primary" onclick="runStage('render', true)" ${busy() || !p.script ? "disabled" : ""}>🎬 Dựng video (giữ ảnh cũ nếu không đổi)</button>
        ${p.options.visual_source === "ai" ? `<button onclick="if(confirm('Vẽ lại toàn bộ nhân vật và khung cảnh?')) runStage('render', true, {fresh_images:true})" ${busy() || !p.script ? "disabled" : ""}>Vẽ lại tất cả ảnh</button>` : ""}
      </div></div>
    <div class="card"><h3>Nhạc nền (tuỳ chọn)</h3>
      <p class="muted small">Chỉ dùng nhạc bạn có quyền sử dụng (nhạc tự làm, nhạc miễn phí bản quyền, hoặc thư viện nhạc của TikTok khi đăng).</p>
      ${p.bgm ? `<p>🎵 ${esc(p.bgm.original_name)} <button class="sm danger" onclick="removeBgm()">Bỏ nhạc</button></p>` : ""}
      <input type="file" id="bgmFile" accept="audio/*">
      <label>Âm lượng nhạc nền: <b id="volLabel">${Math.round(p.options.bgm_volume * 100)}%</b></label>
      <input type="range" id="bgmVol" min="0" max="60" value="${Math.round(p.options.bgm_volume * 100)}" oninput="$('#volLabel').textContent=this.value+'%'">
      <div class="row" style="margin-top:10px"><button onclick="saveBgm()" ${busy() ? "disabled" : ""}>Lưu nhạc nền</button></div>
    </div></div>
    ${r && r.source === "pexels" ? shotsHtml(p) : `<h2>Khung cảnh</h2>
    ${imgs.length ? `<div class="shots">${imgs.map((src, i) => `<div class="shot"><img src="${fileUrl(src)}" loading="lazy">
      <div class="cap">Cảnh ${i + 1}: ${esc((p.script.scenes[i] || {}).location || "")}</div>
      <button class="sm" onclick="regenScene(${i})" ${busy() ? "disabled" : ""}>↻ Vẽ lại cảnh này</button></div>`).join("")}</div>`
      : `<div class="empty">Ảnh sẽ hiện ở đây sau khi dựng.</div>`}`}`;
}

function shotsHtml(p) {
  const shots = p.render.shots || [];
  return `<h2>Cảnh quay theo từng câu thoại</h2>
    <p class="muted small">Câu nào hình chưa khớp: vào tab <b>Kịch bản mới</b>, sửa ô cảnh quay (tiếng Anh) của câu đó, Lưu, rồi bấm Dựng video.</p>
    <div class="shots">${shots.map((s) => {
      const line = ((p.script.scenes[s.scene] || {}).lines || [])[s.line] || {};
      return `<div class="shot"><img src="${fileUrl(s.thumb)}" loading="lazy">
        <div class="cap"><b>Cảnh ${s.scene + 1} · câu ${s.line + 1}</b> — ${esc(line.text || "")}</div>
        <div class="cap">🔎 ${esc(s.query)} · <a href="${esc(s.page)}" target="_blank">${esc(s.provider)}${s.author ? " / " + esc(s.author) : ""}</a></div></div>`;
    }).join("")}</div>`;
}

async function regenScene(i) {
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/scenes/${i}/image`, { method: "POST" }); state.lastJobStatus = "queued"; renderProject(); ensurePoll(); });
}

async function saveBgm() {
  await guard(async () => {
    const f = $("#bgmFile").files[0];
    if (f) { const fd = new FormData(); fd.append("file", f); await api(`/api/projects/${state.pid}/bgm`, { method: "POST", form: fd }); }
    state.project = await api(`/api/projects/${state.pid}/options`, { method: "PUT", body: { bgm_volume: +$("#bgmVol").value / 100 } });
    toast("Đã lưu nhạc nền. Bấm Dựng video để áp dụng."); renderProject();
  });
}

async function removeBgm() {
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/bgm`, { method: "DELETE" }); renderProject(); });
}

// ---- review tab
function reviewTab(p) {
  const r = p.review;
  if (!r) {
    const why = busy() ? "Phần mềm đang chạy các bước — nút Duyệt sẽ hiện khi bước 5 (kiểm duyệt) chạy xong."
      : p.render && p.render.video ? "Bấm Chạy ở ô “5 · Kiểm duyệt” phía trên, xong sẽ duyệt được."
      : "Cần dựng video (bước 4) rồi kiểm duyệt (bước 5) trước khi duyệt và xuất.";
    return `<div class="empty">${why}</div>`;
  }
  const approved = p.approval && p.approval.approved;
  return `<div class="grid g2">
    <div class="card"><h3>Kết quả tự động: <span class="chip ${r.decision}">${r.decision}</span> · ${r.score}/100</h3>
      <p class="muted small">${esc(r.note)}</p>
      ${r.findings.map((f) => `<div class="finding"><span class="sev ${f.severity}">${f.severity.toUpperCase()}</span><div><b class="small">${esc(f.category)}</b><div>${esc(f.message)}</div></div></div>`).join("")}</div>
    <div class="card"><h3>Duyệt cuối của bạn</h3>
      ${p.render && p.render.video ? `<video controls src="${fileUrl(p.render.video)}"></video>` : ""}
      ${p.approval ? `<p>${approved ? "✅ Đã duyệt" : "❌ Đã từ chối"} lúc ${esc(p.approval.at)} ${p.approval.note ? "— " + esc(p.approval.note) : ""}</p>` : ""}
      <label class="row" style="color:var(--text)"><input type="checkbox" id="watched" style="width:auto"
        onchange="$('#approveBtn').disabled = !this.checked || ${r.decision === "REJECT"}; $('#approveHint').hidden = this.checked">
        Tôi đã xem hết video và chịu trách nhiệm về nội dung trước khi đăng</label>
      <label>Ghi chú</label><input id="apNote" placeholder="Tuỳ chọn">
      <div class="row" style="margin-top:12px">
        <button class="danger" onclick="approve(false)">Từ chối</button><span class="spacer"></span>
        <button class="primary" id="approveBtn" onclick="approve(true)" disabled>✔ Duyệt & xuất video</button></div>
      <p class="small muted" id="approveHint">${r.decision === "REJECT" ? "Kiểm duyệt REJECT: cần sửa lỗi nghiêm trọng rồi chạy lại bước 5." : "Tích ô xác nhận ở trên để bật nút Duyệt."}</p>
      <div style="margin-top:16px">${approved ? exportHtml(p) : `<button class="wide" disabled>📦 Xuất thư mục phim (cần duyệt trước)</button>`}</div>
    </div></div>`;
}

function exportHtml(p) {
  const e = p.export;
  if (!e) return `<button class="primary wide" onclick="reExport()">📦 Xuất thư mục phim</button>`;
  return `<div class="card" style="background:var(--panel2)">
    <h3>📦 Thư mục phim đã xuất</h3>
    <div class="small" style="overflow-wrap:anywhere"><b>${esc(e.folder)}</b></div>
    <ul class="small muted" style="margin:8px 0 12px;padding-left:18px">${e.files.filter((f) => !f.startsWith("anh_khung_canh/")).map((f) => `<li>${esc(f)}</li>`).join("")}
      ${e.files.some((f) => f.startsWith("anh_khung_canh/")) ? `<li>anh_khung_canh/ (${e.files.filter((f) => f.startsWith("anh_khung_canh/")).length} ảnh)</li>` : ""}</ul>
    <div class="grid g2">
      <button class="primary" onclick="openExport()">📂 Mở thư mục</button>
      <a href="/api/projects/${state.pid}/export.zip"><button class="wide">⬇ Tải cả thư mục (ZIP)</button></a>
      <a href="${fileUrl(p.render.video, true)}"><button class="wide">⬇ Chỉ tải video</button></a>
      <button onclick="reExport()">↻ Xuất lại</button>
    </div>
    <p class="small muted" style="margin-top:8px">Xuất lúc ${esc(e.at)}</p></div>`;
}

async function openExport() {
  await guard(() => api(`/api/projects/${state.pid}/open-export`, { method: "POST" }));
}

async function reExport() {
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/export`, { method: "POST" }); toast("Đã xuất thư mục phim."); renderProject(); });
}

async function approve(ok) {
  await guard(async () => {
    state.project = await api(`/api/projects/${state.pid}/approve`, { method: "POST", body: { approved: ok, confirm_watched: $("#watched").checked, note: $("#apNote").value } });
    toast(ok ? "Đã duyệt và xuất thư mục phim." : "Đã ghi nhận từ chối.");
    renderProject(); loadProjects();
  });
}

// ---- options tab
function optionsTab(p) {
  return `<form id="optForm" class="card" style="max-width:820px">
    <label>Tên dự án</label><input name="title" value="${esc(p.title)}">
    ${modeFields({ ...p.options, mode: p.options.mode || "remake" })}
    ${optionFields({ ...p.options, mode: p.options.mode || "remake" })}
    <label>Giọng người dẫn chuyện</label><select name="narrator_voice">${voiceOptions(p.options.narrator_voice)}</select>
    <p class="muted small">Đổi bối cảnh / số cảnh / ghi chú → chạy lại bước 3. Đổi phong cách / khung hình / giọng dẫn → chạy lại bước 4.</p>
    <div class="row"><span class="spacer"></span><button class="primary" type="submit" ${busy() ? "disabled" : ""}>Lưu tuỳ chọn</button></div></form>`;
}

document.addEventListener("submit", async (e) => {
  if (e.target.id !== "optForm") return;
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  body.rights_confirmed = e.target.rights_confirmed.checked;
  if (body.mode !== (state.project.options.mode || "remake") &&
      !confirm("Đổi chế độ sẽ phải chạy lại từ bước 3. Tiếp tục?")) return;
  await guard(async () => { state.project = await api(`/api/projects/${state.pid}/options`, { method: "PUT", body }); toast("Đã lưu tuỳ chọn."); renderProject(); });
});

// ------------------------------------------------------------------ boot
api("/api/voices").then((v) => { state.voices = v; }).catch(() => {});
loadHealth().catch(() => {});
showHome();
