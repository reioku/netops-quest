/* NetOps Quest 前端：无构建链，直接操作 DOM + xterm.js + WebSocket。 */
const $ = (id) => document.getElementById(id);
let levels = [];
let current = null;
let ws = null;
let term = null;
let lineBuf = "";
let busy = false;

const PROMPT = "lab> ";

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (e) {}
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("json") ? res.json() : res.text();
}

async function boot() {
  const data = await api("/api/levels");
  levels = data.levels;
  const sel = $("level-select");
  levels.forEach((lv, i) => {
    const opt = document.createElement("option");
    opt.value = lv.id;
    opt.textContent = `${lv.id} · ${lv.title}`;
    if (i === 0) opt.selected = true;
    sel.appendChild(opt);
  });
  $("backend-badge").textContent = data.docker ? "Docker 可用" : "Docker 不可用 · 纯 Python 回退";
  initTerminal();
  sel.addEventListener("change", () => renderBrief(levels.find((l) => l.id === sel.value)));
  renderBrief(levels[0]);
}

function renderBrief(level) {
  if (!level) return;
  $("brief").innerHTML = `
    <h2>简报</h2>
    <h1>${escapeHtml(level.id)} · ${escapeHtml(level.title)}</h1>
    <p class="story">${escapeHtml(level.story)}</p>
    <div class="faults"><b>已注入的故障：</b>
      <ul>${level.faults.map((f) => `<li>${escapeHtml(f.desc)}</li>`).join("")}</ul></div>`;
  $("topology").innerHTML = `
    <h2>拓扑</h2>
    <p class="muted">${escapeHtml(level.topology.summary)}</p>
    ${level.topology.nodes.map((n) =>
      `<div class="node"><span>${escapeHtml(n.label)}</span><code>${escapeHtml(n.ip || "")}</code></div>`).join("")}`;
}

function initTerminal() {
  term = new Terminal({
    cursorBlink: true,
    fontFamily: '"Cascadia Code", Consolas, monospace',
    fontSize: 13,
    theme: { background: "#0b0f14", foreground: "#e6edf3", cursor: "#4c8dff" },
  });
  term.open($("terminal"));
  term.write("选择关卡并点「开始」连接实验终端。\r\n");
  term.onData((data) => {
    if (!ws || ws.readyState !== 1) return;
    for (const ch of data) {
      if (ch === "\r") {
        term.write("\r\n");
        const cmd = lineBuf;
        lineBuf = "";
        if (cmd.trim()) ws.send(cmd);
        else term.write(PROMPT);
      } else if (ch === "\u007f") {
        if (lineBuf.length) {
          lineBuf = lineBuf.slice(0, -1);
          term.write("\b \b");
        }
      } else if (ch === "\u0003") {
        lineBuf = "";
        term.write("^C\r\n" + PROMPT);
      } else if (ch >= " ") {
        lineBuf += ch;
        term.write(ch);
      }
    }
  });
}

function connectTerminal() {
  if (ws) ws.close();
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/terminal`);
  ws.onopen = () => {};
  ws.onmessage = (ev) => {
    let msg = ev.data;
    try {
      const obj = JSON.parse(msg);
      if (obj.cmd !== undefined) {
        term.write(`\r\n${obj.output || ""}`.replace(/\n/g, "\r\n"));
        term.write("\r\n" + PROMPT);
        return;
      }
    } catch (e) {}
    term.write(String(msg).replace(/\n/g, "\r\n"));
  };
  ws.onclose = () => term.write("\r\n[终端已断开，点「开始」重连]\r\n");
}

async function startLevel() {
  if (busy) return;
  busy = true;
  try {
    const levelId = $("level-select").value;
    const status = await api("/api/session/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level_id: levelId, prefer_docker: true }),
    });
    current = status;
    $("backend-badge").textContent = status.backend_label || status.backend;
    if (status.errors && status.errors.length) {
      $("save-msg").textContent = "实验服务启动告警：" + status.errors.join("；");
    }
    renderHints(status);
    renderFiles(status.files);
    renderResult(status.last_result);
    connectTerminal();
    term.clear();
    term.write(`已进入 ${levelId}。输入 help 查看命令。\r\n${PROMPT}`);
  } catch (err) {
    alert("启动失败：" + err.message);
  } finally {
    busy = false;
  }
}

function renderHints(status) {
  $("hint-count").textContent = `${status.hints_used || 0}/3`;
  const lv = levels.find((l) => l.id === $("level-select").value);
  $("hints").innerHTML = (lv ? lv.hints.slice(0, status.hints_used || 0) : [])
    .map((h) => `<li>${escapeHtml(h)}</li>`).join("");
}

function renderFiles(files) {
  const box = $("file-list");
  box.innerHTML = "";
  (files || []).forEach((f) => {
    const b = document.createElement("button");
    b.textContent = f.path;
    b.onclick = async () => {
      const data = await api(`/api/session/file?path=${encodeURIComponent(f.path)}`);
      $("editor").value = data.content;
      $("editor").dataset.path = f.path;
    };
    box.appendChild(b);
  });
  if (files && files.length) {
    const first = files.find((f) => f.path === "lab.yaml") || files[0];
    api(`/api/session/file?path=${encodeURIComponent(first.path)}`).then((d) => {
      $("editor").value = d.content;
      $("editor").dataset.path = first.path;
    });
  }
}

function renderResult(result) {
  const box = $("result");
  if (!result) {
    box.innerHTML = '<p class="muted">还没验证。修完再点。</p>';
    return;
  }
  const stars = "★".repeat(result.stars) + "☆".repeat(3 - result.stars);
  box.innerHTML = `
    <p class="stars">${result.passed ? stars : "未通过"}</p>
    <p class="muted">提示 ${result.hints_used} 次 · 尝试 ${result.attempts} 次</p>
    ${result.probes.map((p) => `
      <div class="probe ${p.ok ? "ok" : "bad"}">
        <div class="name">${p.ok ? "✅" : "❌"} ${escapeHtml(p.name)}</div>
        <div class="reason">${escapeHtml(p.reason)}</div>
        <details><summary>查看真实证据</summary>
          <pre>${escapeHtml(JSON.stringify(p.evidence, null, 2))}</pre>
        </details>
      </div>`).join("")}`;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function verify() {
  if (busy) return;
  busy = true;
  try {
    const result = await api("/api/session/verify", { method: "POST" });
    renderResult(result);
  } catch (err) {
    alert("验证失败：" + err.message);
  } finally {
    busy = false;
  }
}

async function saveFile() {
  const path = $("editor").dataset.path;
  if (!path) return;
  const res = await api("/api/session/file", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, content: $("editor").value }),
  });
  $("save-msg").textContent = res.hint || "已保存";
}

async function takeHint() {
  const res = await api("/api/session/hint", { method: "POST" });
  const status = await api("/api/session/status");
  renderHints(status);
  if (res.last) $("save-msg").textContent = "这是最后一条提示（直接给答案），本关最多 2 星。";
}

setInterval(async () => {
  if (!current) return;
  try {
    const s = await api("/api/session/status");
    const sec = s.elapsed;
    $("elapsed").textContent =
      `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
  } catch (e) {}
}, 1000);

$("btn-start").onclick = startLevel;
$("btn-reset").onclick = async () => {
  await api("/api/session/reset", { method: "POST" });
  const s = await api("/api/session/status");
  renderHints(s);
  renderFiles(s.files);
  renderResult(null);
  term.write("\r\n[环境已重置]\r\n" + PROMPT);
};
$("btn-verify").onclick = verify;
$("btn-hint").onclick = takeHint;
$("btn-save").onclick = saveFile;
$("btn-reload").onclick = async () => {
  const res = await api("/api/session/reload", { method: "POST" });
  if (res.errors && res.errors.length) {
    $("save-msg").textContent = "实验服务告警：" + res.errors.join("；");
  } else {
    $("save-msg").textContent = "";
  }
  term.write(`\r\n${res.output}\r\n` + PROMPT);
};
$("btn-browser").onclick = async () => {
  try {
    const res = await api("/api/session/browser");
    $("save-msg").textContent = `已启动隔离浏览器：${res.hosts.join(", ")}（记得带端口）`;
  } catch (err) {
    alert(err.message);
  }
};
$("btn-export").onclick = () => { location.href = "/api/session/export"; };

boot();
// 注：部分内容可能由AI生成
