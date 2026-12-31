/* LLMTest console – vanilla JS SPA (no build step) */
"use strict";

/* ---------------- icons ---------------- */
const P = {
  gauge: "M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm0-4V4m7.4 12.6 1.4 1.4M4.6 18.6l-1.4 1.4M20 14a8 8 0 1 0-16 0",
  server: "M4 5h16v5H4zM4 14h16v5H4zM7 7.5h.01M7 16.5h.01",
  cpu: "M6 6h12v12H6zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3",
  flask: "M9 3h6M10 3v5.5L5.5 17a2.5 2.5 0 0 0 2.2 3.6h8.6a2.5 2.5 0 0 0 2.2-3.6L14 8.5V3M7.5 14h9",
  folder: "M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z",
  play: "M8 5.5v13l11-6.5z",
  list: "M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01",
  plus: "M12 5v14M5 12h14",
  edit: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
  refresh: "M20 11a8 8 0 1 0-2.3 6M20 5v6h-6",
  check: "M4 12.5 9 17.5 20 6.5",
  x: "M6 6l12 12M18 6 6 18",
  sun: "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v3M12 20v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M1 12h3M20 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1",
  moon: "M21 12.8A8.5 8.5 0 1 1 11.2 3a6.5 6.5 0 0 0 9.8 9.8z",
  copy: "M9 9h10v10H9zM5 15V5h10",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  zap: "M13 2 4 14h6l-1 8 9-12h-6z",
  download: "M12 3v12m0 0 4-4m-4 4-4-4M4 19h16",
  stop: "M6 6h12v12H6z",
  arrowUp: "M12 19V5m0 0-6 6m6-6 6 6",
  arrowDown: "M12 5v14m0 0-6-6m6 6 6-6",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8h.01",
  terminal: "M4 5h16v14H4zM8 9l3 3-3 3M13 15h4",
  link: "M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2z"
};
function icon(name, cls = "") {
  const d = P[name] || P.info;
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.8");
  s.setAttribute("stroke-linecap", "round");
  s.setAttribute("stroke-linejoin", "round");
  if (cls) s.setAttribute("class", cls);
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", d);
  s.appendChild(p);
  return s;
}

/* ---------------- dom helpers ---------------- */
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "html") e.innerHTML = v;
    else if (k === "text") e.textContent = v;
    else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
    else if (k.startsWith("on") && typeof v === "function") e.addEventListener(k.slice(2).toLowerCase(), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(9)) {
    if (kid == null || kid === false) continue;
    e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return e;
}
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

async function api(path, opts = {}) {
  const o = { headers: { "Content-Type": "application/json" }, ...opts };
  if (o.body && typeof o.body !== "string") o.body = JSON.stringify(o.body);
  const r = await fetch(path, o);
  const txt = await r.text();
  let data = null;
  try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = txt; }
  if (!r.ok) throw new Error((data && data.detail) || (typeof data === "string" ? data : r.statusText));
  return data;
}

function toast(msg, type = "") {
  const t = h("div", { class: "toast " + type }, msg);
  $("#toasts").append(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "0.3s"; setTimeout(() => t.remove(), 300); }, 3600);
}

function num(v, d = 1, suffix = "") {
  if (v == null || v === "" || isNaN(v)) return "—";
  const n = Number(v);
  const s = Math.abs(n) >= 1000 ? n.toLocaleString("en-US", { maximumFractionDigits: 0 })
    : n.toFixed(d);
  return s + suffix;
}
function dur(sec) {
  if (sec == null) return "—";
  sec = Math.round(sec);
  if (sec < 60) return sec + "s";
  if (sec < 3600) return Math.floor(sec / 60) + "m" + (sec % 60 ? (sec % 60) + "s" : "");
  return Math.floor(sec / 3600) + "h" + Math.floor((sec % 3600) / 60) + "m";
}
function ago(ts) {
  if (!ts) return "—";
  const t = new Date(ts.replace(" ", "T")).getTime();
  if (isNaN(t)) return ts;
  const d = (Date.now() - t) / 1000;
  if (d < 60) return "刚刚";
  if (d < 3600) return Math.floor(d / 60) + " 分钟前";
  if (d < 86400) return Math.floor(d / 3600) + " 小时前";
  return Math.floor(d / 86400) + " 天前";
}

/* ---------------- state ---------------- */
const S = { services: [], machines: [], cases: [], projects: [], runs: [], overview: null };
let activeSSE = null;

const STATUS = {
  queued: ["排队中", "info"], running: ["运行中", "purple"], success: ["成功", "ok"],
  failed: ["失败", "bad"], cancelled: ["已取消", "warn"], pending: ["待运行", "plain"],
  skipped: ["已跳过", "plain"], online: ["在线", "ok"], offline: ["离线", "bad"], unknown: ["未检测", "plain"],
  error: ["异常", "bad"]
};
function statusBadge(s) {
  const [label, cls] = STATUS[s] || [s || "—", "plain"];
  return h("span", { class: "badge " + cls }, label);
}

/* ---------------- nav / router ---------------- */
const NAV = [
  { g: "总览" },
  { href: "#/", label: "仪表盘", icon: "gauge", key: "dashboard" },
  { g: "测试资产" },
  { href: "#/services", label: "被测服务", icon: "server", key: "services" },
  { href: "#/machines", label: "测试机器", icon: "cpu", key: "machines" },
  { href: "#/cases", label: "测试用例", icon: "flask", key: "cases" },
  { href: "#/projects", label: "测试工程", icon: "folder", key: "projects" },
  { g: "执行" },
  { href: "#/runs", label: "运行记录", icon: "list", key: "runs" }
];
function buildNav() {
  const nav = $("#nav");
  nav.innerHTML = "";
  for (const n of NAV) {
    if (n.g) { nav.append(h("div", { class: "group" }, n.g)); continue; }
    nav.append(h("a", { href: n.href, "data-key": n.key }, icon(n.icon), h("span", { class: "label" }, n.label)));
  }
}

async function route() {
  if (activeSSE) { activeSSE.close(); activeSSE = null; }
  closeModal();
  const hash = location.hash || "#/";
  const parts = hash.replace(/^#\//, "").split("/").filter(Boolean);
  const page = parts[0] || "dashboard";
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.key === (page === "runs" && parts[1] ? "runs" : page)));
  const titleMap = { dashboard: "仪表盘", services: "被测服务", machines: "测试机器", cases: "测试用例", projects: "测试工程", runs: "运行记录" };
  const c = $("#content");
  c.innerHTML = "";
  try {
    if (page === "services") await renderServices(c);
    else if (page === "machines") await renderMachines(c);
    else if (page === "cases") await renderCases(c);
    else if (page === "projects") await renderProjects(c);
    else if (page === "runs" && parts[1]) { $("#title").textContent = "运行详情"; $("#crumb").textContent = "运行记录 / #" + parts[1]; await renderRunDetail(c, +parts[1]); return; }
    else if (page === "runs") await renderRuns(c);
    else await renderDashboard(c);
    $("#title").textContent = titleMap[page] || "仪表盘";
    const crumbMap = { dashboard: "", services: "被测服务", machines: "测试机器", cases: "测试用例", projects: "测试工程", runs: "运行记录" };
    $("#crumb").textContent = parts[1] ? `${crumbMap[parts[0]] || parts[0]} / #${parts[1]}` : (crumbMap[page] || "");
  } catch (e) {
    c.append(h("div", { class: "card" }, h("div", { class: "empty" }, icon("info"), h("div", {}, "加载失败：" + e.message))));
  }
}

/* ---------------- dashboard ---------------- */
function kpi(label, value, hint, ic) {
  return h("div", { class: "card" }, h("div", { class: "label" }, icon(ic), label),
    h("div", { class: "value" }, value), hint ? h("div", { class: "hint" }, hint) : null);
}
function runsTable(runs, compact = false) {
  if (!runs.length) return h("div", { class: "empty" }, icon("list"), h("div", {}, "还没有运行记录"));
  const rows = runs.map(r => {
    const prog = r.total_cases ? Math.round((r.done_cases || 0) / r.total_cases * 100) : 0;
    const durS = r.started_at && r.finished_at ? (new Date(r.finished_at.replace(" ", "T")) - new Date(r.started_at.replace(" ", "T"))) / 1000 : null;
    return h("tr", {},
      h("td", {}, h("a", { href: "#/runs/" + r.id, class: "mono" }, "#" + r.id)),
      h("td", {}, h("div", { class: "name" }, r.project_name || "—")),
      h("td", {}, r.service_name || "—"),
      h("td", { class: "small muted" }, r.machine_name || "—"),
      h("td", {}, statusBadge(r.status)),
      h("td", { style: { minWidth: "120px" } }, h("div", { class: "row", style: { gap: "8px" } },
        h("div", { class: "progress", style: { flex: "1" } }, h("i", { style: { width: prog + "%" }, class: r.status === "failed" ? "bad" : r.status === "success" ? "ok" : "" })),
        h("span", { class: "small muted" }, `${r.done_cases || 0}/${r.total_cases || 0}`))),
      h("td", { class: "small muted" }, durS != null ? dur(durS) : "—"),
      h("td", { class: "small muted" }, ago(r.started_at)),
      h("td", {}, h("a", { class: "btn sm", href: "#/runs/" + r.id }, "查看")));
  });
  return h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["#", "工程", "服务", "机器", "状态", "进度", "耗时", "开始", ""].map(x => h("th", {}, x)))),
    h("tbody", {}, rows)));
}

async function renderDashboard(c) {
  const [ov, runs] = await Promise.all([api("/api/overview"), api("/api/runs?limit=8")]);
  S.overview = ov; S.runs = runs;
  const cnt = ov.counts;
  const running = runs.filter(r => r.status === "running" || r.status === "queued");
  const okRuns = ov.by_status.success || 0, failRuns = ov.by_status.failed || 0, fin = okRuns + failRuns;
  const kpis = h("div", { class: "grid kpi" },
    kpi("被测服务", cnt.service, "已纳管的推理端点", "server"),
    kpi("测试机器", cnt.machine, "承载压测的执行机", "cpu"),
    kpi("测试用例", cnt.case, "性能 + 精度用例", "flask"),
    kpi("测试工程", cnt.project, "用例编排集合", "folder"),
    kpi("累计运行", ov.total_runs, running.length ? `${running.length} 个进行中` : "空闲", "zap"),
    kpi("运行成功率", fin ? Math.round(okRuns / fin * 100) + "%" : "—", `${okRuns} 成功 / ${failRuns} 失败`, "target"));

  c.append(kpis);

  if (running.length) {
    const items = running.map(r => {
      const prog = r.total_cases ? Math.round((r.done_cases || 0) / r.total_cases * 100) : 0;
      return h("div", { class: "case-item running" },
        h("div", { class: "idx" }, "▶"),
        h("div", { class: "meta" },
          h("b", {}, `#${r.id} ${r.project_name}`),
          h("div", { class: "m" }, `${r.service_name} · ${r.machine_name} · ${r.done_cases}/${r.total_cases} 用例`),
          h("div", { class: "progress", style: { marginTop: "6px" } }, h("i", { style: { width: prog + "%" } }))),
        h("a", { class: "btn sm", href: "#/runs/" + r.id }, "查看"));
    });
    c.append(h("div", { class: "card" }, h("h2", {}, icon("zap"), "正在运行 ", h("span", { class: "sub" }, "实时进度")), ...items));
  }

  const quick = h("div", { class: "card" },
    h("h2", {}, icon("plus"), "快速开始"),
    h("div", { class: "row" },
      h("a", { class: "btn primary", href: "#/services" }, icon("server"), "添加被测服务"),
      h("a", { class: "btn", href: "#/machines" }, icon("cpu"), "添加测试机器"),
      h("a", { class: "btn", href: "#/cases" }, icon("flask"), "新建测试用例"),
      h("a", { class: "btn", href: "#/projects" }, icon("folder"), "创建测试工程")),
    h("p", { class: "small muted", style: { marginBottom: "0" } },
      "流程：维护被测服务与测试机器 → 定义性能/精度用例 → 在工程中编排多条用例 → 一键运行并实时查看日志与指标。"));
  c.append(quick);

  c.append(h("div", { class: "card" }, h("h2", {}, icon("list"), "最近运行 ", h("a", { class: "btn sm", href: "#/runs", style: { marginLeft: "auto" } }, "全部")), runsTable(runs.slice(0, 6))));
}

/* ---------------- services ---------------- */
const svcMachine = { id: null };
async function renderServices(c) {
  S.services = await api("/api/services");
  S.machines = await api("/api/machines");
  const head = h("div", { class: "row between", style: { marginBottom: "16px" } },
    h("div", { class: "muted small" }, `共 ${S.services.length} 个被测服务`),
    h("button", { class: "btn primary", onclick: () => serviceForm() }, icon("plus"), "添加被测服务"));
  const rows = S.services.map(s => h("tr", {},
    h("td", {}, h("div", { class: "name" }, s.name), h("div", { class: "sub" }, s.description || "")),
    h("td", {}, h("span", { class: "badge purple plain" }, s.model)),
    h("td", { class: "mono small", style: { maxWidth: "340px" } },
      h("span", { title: s.base_url }, s.base_url.length > 60 ? s.base_url.slice(0, 58) + "…" : s.base_url),
      h("span", { class: "copy", title: "复制", style: { marginLeft: "6px" }, onclick: () => { navigator.clipboard.writeText(s.base_url); toast("已复制端点", "ok"); } }, icon("copy"))),
    h("td", { class: "num" }, cardsLabel(s)),
    h("td", {}, h("span", { class: "badge plain" }, s.has_key ? "已配置 Key" : "无 Key")),
    h("td", {}, (s.tags || "").split(",").filter(Boolean).map(t => h("span", { class: "tag" }, t.trim()))),
    h("td", {}, h("div", { class: "row", style: { gap: "6px" } },
      h("button", { class: "btn sm", onclick: () => checkServiceModal(s) }, icon("zap"), "检测"),
      h("button", { class: "btn sm icon", title: "编辑", onclick: () => serviceForm(s) }, icon("edit")),
      h("button", { class: "btn sm icon danger", title: "删除", onclick: () => confirmDelete("service", s.id, s.name, renderServices) }, icon("trash"))))));
  c.append(head);
  c.append(S.services.length ? h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["名称", "模型", "端点", "卡数", "密钥", "标签", ""].map(x => h("th", {}, x)))),
    h("tbody", {}, rows))) : h("div", { class: "card" }, h("div", { class: "empty" }, icon("server"), h("div", {}, "还没有被测服务"), h("div", { class: "small" }, "点击右上角「添加被测服务」纳管一个 OpenAI 兼容端点"))));
}

function cardsLabel(s) {
  if ((s.deploy_mode || "pd") === "pd") {
    const p = +s.p_cards || 0, d = +s.d_cards || 0;
    return (p || d) ? h("span", { title: "PD 分离：P 卡 " + p + " 张 / D 卡 " + d + " 张" }, `${s.cards} (P${p}+D${d})`)
      : h("span", { class: "badge warn plain", title: "PD 分离，尚未填写 P/D 卡数，单卡输出暂按总卡数折算" }, `${s.cards} (PD 未填P/D)`);
  }
  return h("span", { title: "混部：P/D 同卡" }, `${s.cards} (混部)`);
}

function serviceForm(s) {
  const isEdit = !!s;
  s = s || { cards: 8, deploy_mode: "pd", p_cards: 0, d_cards: 0, base_url: "", model: "", api_key: "", tags: "", description: "" };
  const mode = s.deploy_mode || "pd";
  const f = {
    name: h("input", { class: "input", value: s.name || "", placeholder: "例如 my-model 生产网关" }),
    base_url: h("input", { class: "input mono", value: s.base_url || "", placeholder: "http://host/v1/chat/completions" }),
    model: h("input", { class: "input", value: s.model || "", placeholder: "served-model 名，如 my-model" }),
    api_key: h("input", { class: "input mono", type: "password", value: "", placeholder: isEdit ? (s.api_key_masked || "留空则不修改") : "sk-..." }),
    cards: h("input", { class: "input", type: "number", min: "1", value: s.cards || 8 }),
    p_cards: h("input", { class: "input", type: "number", min: "0", value: s.p_cards || (isEdit ? 0 : 4) }),
    d_cards: h("input", { class: "input", type: "number", min: "0", value: s.d_cards || (isEdit ? 0 : 4) }),
    tags: h("input", { class: "input", value: s.tags || "", placeholder: "逗号分隔，如 生产,网关" }),
    description: h("textarea", { class: "input", value: s.description || "" })
  };
  let curMode = mode;
  const segBtn = (label, val) => h("button", { class: curMode === val ? "on" : "", onclick: (e) => { curMode = val; syncMode(); $$(".seg button", body).forEach(b => b.classList.remove("on")); e.target.classList.add("on"); } }, label);
  const modeSeg = h("div", { class: "seg" }, segBtn("PD 分离", "pd"), segBtn("混部", "mixed"));
  const pdBox = h("div", { class: "form-grid", style: { gridTemplateColumns: "repeat(2, minmax(0, 1fr))" } },
    field("P 卡数 (Prefill) *", f.p_cards, "预填充节点卡数"),
    field("D 卡数 (Decode) *", f.d_cards, "解码节点卡数；单卡输出吞吐 = 输出吞吐 ÷ D 卡数"));
  const mixedBox = h("div", { class: "form-grid", style: { gridTemplateColumns: "1fr" } },
    field("推理卡数", f.cards, "P/D 同卡部署；单卡吞吐 = 总吞吐 ÷ 卡数"));
  const syncMode = () => {
    pdBox.style.display = curMode === "pd" ? "grid" : "none";
    mixedBox.style.display = curMode === "mixed" ? "grid" : "none";
  };
  const body = h("div", {},
    h("div", { class: "form-grid" },
      field("服务名称 *", f.name),
      field("served-model *", f.model),
      field("标签", f.tags)),
    h("div", { class: "field", style: { marginBottom: "14px" } }, h("label", {}, "部署模式 *"), modeSeg,
      h("div", { class: "help" }, "PD 分离：P 卡负责预填充、D 卡负责解码，总卡数 = P + D；混部：同一批卡既做预填充又做解码")),
    pdBox, mixedBox,
    field("端点地址 (chat/completions) *", f.base_url, "填完整的 /v1/chat/completions 地址"),
    field("API Key", f.api_key, isEdit ? "留空表示保持原有密钥不变" : "仅保存在本机数据库，运行时以文件方式下发到执行机"),
    field("备注", f.description));
  syncMode();
  openModal({
    title: isEdit ? "编辑被测服务" : "添加被测服务", body,
    footer: [
      h("button", { class: "btn", onclick: closeModal }, "取消"),
      h("button", { class: "btn primary", onclick: async () => {
        const payload = { name: f.name.value.trim(), base_url: f.base_url.value.trim(), model: f.model.value.trim(), api_key: f.api_key.value, cards: +f.cards.value || 1, tags: f.tags.value, description: f.description.value,
          deploy_mode: curMode, p_cards: +f.p_cards.value || 0, d_cards: +f.d_cards.value || 0 };
        if (curMode === "pd" && !(payload.p_cards || payload.d_cards)) return toast("PD 分离模式需填写 P 卡数或 D 卡数", "bad");
        if (curMode === "pd") payload.cards = payload.p_cards + payload.d_cards;
        if (!payload.name || !payload.base_url || !payload.model) return toast("名称/端点/模型为必填", "bad");
        try { if (isEdit) await api("/api/services/" + s.id, { method: "PUT", body: payload }); else await api("/api/services", { method: "POST", body: payload }); closeModal(); toast("已保存", "ok"); route(); } catch (e) { toast(e.message, "bad"); }
      } }, "保存")
    ]
  });
}

function checkServiceModal(s) {
  if (!S.machines.length) return toast("请先在「测试机器」添加一台能访问该端点的机器", "warn");
  const sel = h("select", { class: "select" }, S.machines.map(m => h("option", { value: m.id }, `${m.name} (${m.kind === "local" ? "本地" : m.host})`)));
  const out = h("div", { class: "code", style: { display: "none" } });
  const body = h("div", {},
    field("从哪台机器发起检测", sel, "该机器需要能访问被测服务端点（VPC/白名单）"),
    h("button", { class: "btn cyan", onclick: async (ev) => {
      ev.target.disabled = true; ev.target.textContent = "检测中…";
      try {
        const r = await api(`/api/services/${s.id}/check?machine_id=${sel.value}`, { method: "POST" });
        out.style.display = "block";
        out.textContent = `HTTP ${r.http_code || "?"}   ${r.latency_s ? r.latency_s + "s" : ""}\nGET ${r.url}\n\n${r.body || r.error || ""}`;
        toast(r.ok ? `端点可达 HTTP ${r.http_code}` : `端点检测失败 ${r.http_code || r.error || ""}`, r.ok ? "ok" : "bad");
      } catch (e) { toast(e.message, "bad"); }
      ev.target.disabled = false; ev.target.textContent = "开始检测";
    } }, icon("zap"), "开始检测"),
    out);
  openModal({ title: `检测服务连通性 · ${s.name}`, body, footer: [h("button", { class: "btn", onclick: closeModal }, "关闭")] });
}

/* ---------------- machines ---------------- */
async function renderMachines(c) {
  S.machines = await api("/api/machines");
  const head = h("div", { class: "row between", style: { marginBottom: "16px" } },
    h("div", { class: "muted small" }, `共 ${S.machines.length} 台测试机器`),
    h("button", { class: "btn primary", onclick: () => machineForm() }, icon("plus"), "添加测试机器"));
  const rows = S.machines.map(m => h("tr", {},
    h("td", {}, h("div", { class: "name" }, m.name), h("div", { class: "sub" }, m.description || "")),
    h("td", {}, h("span", { class: "badge plain" }, m.kind === "local" ? "本地" : "SSH")),
    h("td", { class: "mono small" }, m.kind === "local" ? "localhost" : `${m.username}@${m.host}:${m.port}`),
    h("td", { class: "mono small" }, m.workdir),
    h("td", { class: "mono small" }, m.evalscope_bin),
    h("td", {}, statusBadge(m.status), m.checked_at ? h("div", { class: "sub small", style: { marginTop: "3px" } }, ago(m.checked_at)) : null),
    h("td", {}, h("div", { class: "row", style: { gap: "6px" } },
      h("button", { class: "btn sm", onclick: (ev) => doCheckMachine(m, ev.currentTarget) }, icon("zap"), "检测"),
      h("button", { class: "btn sm icon", onclick: () => machineForm(m) }, icon("edit")),
      h("button", { class: "btn sm icon danger", onclick: () => confirmDelete("machine", m.id, m.name, renderMachines) }, icon("trash"))))));
  c.append(head);
  c.append(S.machines.length ? h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["名称", "类型", "地址", "工作目录", "evalscope", "状态", ""].map(x => h("th", {}, x)))),
    h("tbody", {}, rows))) : h("div", { class: "card" }, h("div", { class: "empty" }, icon("cpu"), h("div", {}, "还没有测试机器"), h("div", { class: "small" }, "添加一台运行 evalscope 的 Linux 机器（SSH）或本机（local）"))));
}

async function doCheckMachine(m, btn) {
  btn.disabled = true; btn.innerHTML = ""; btn.append(icon("refresh"), "检测中");
  try {
    const r = await api(`/api/machines/${m.id}/check`, { method: "POST" });
    if (r.ok) toast(`${m.name} 在线 · ${r.hostname} ${r.arch} ${r.cpus}C ${r.mem} · ${r.evalscope || ""}`, "ok");
    else toast(`${m.name} 检测失败：${(r.raw || "").slice(0, 160)}`, "bad");
    S.machines = await api("/api/machines");
    route();
  } catch (e) { toast(e.message, "bad"); btn.disabled = false; }
}

function machineForm(m) {
  const isEdit = !!m;
  m = m || { kind: "ssh", port: 22, username: "root", workdir: "~/llmtest", evalscope_bin: "evalscope", python_bin: "python3", tags: "", description: "" };
  const kind = m.kind || "ssh";
  const f = {
    name: h("input", { class: "input", value: m.name || "", placeholder: "例如 test-machine-1" }),
    kind: h("select", { class: "select" }, h("option", { value: "ssh", selected: kind === "ssh" }, "SSH 远程机器"), h("option", { value: "local", selected: kind === "local" }, "本地机器（当前进程）")),
    host: h("input", { class: "input", value: m.host || "", placeholder: "IP 或域名" }),
    port: h("input", { class: "input", type: "number", value: m.port || 22 }),
    username: h("input", { class: "input", value: m.username || "root" }),
    password: h("input", { class: "input", type: "password", value: "", placeholder: isEdit ? (m.password_masked || "留空不修改") : "" }),
    workdir: h("input", { class: "input mono", value: m.workdir || "~/llmtest" }),
    evalscope_bin: h("input", { class: "input mono", value: m.evalscope_bin || "evalscope" }),
    python_bin: h("input", { class: "input mono", value: m.python_bin || "python3" }),
    tags: h("input", { class: "input", value: m.tags || "" }),
    description: h("textarea", { class: "input", value: m.description || "" })
  };
  const sshBox = h("div", {},
    field("主机地址 *", f.host), field("SSH 端口", f.port), field("用户名", f.username),
    field("密码", f.password, isEdit ? "留空表示保持原有密码不变" : "仅存于本机数据库，不下发到日志"));
  function syncKind() { sshBox.style.display = f.kind.value === "ssh" ? "block" : "none"; }
  f.kind.addEventListener("change", syncKind);
  const body = h("div", {},
    h("div", { class: "form-grid" }, field("机器名称 *", f.name), field("类型", f.kind), field("工作目录", f.workdir, "压测脚本/数据集/结果存放目录，默认 ~/llmtest"), field("evalscope 可执行文件", f.evalscope_bin, "如 /path/to/venv/bin/evalscope"), field("python 解释器", f.python_bin)),
    sshBox,
    field("标签", f.tags), field("备注", f.description));
  syncKind();
  openModal({
    title: isEdit ? "编辑测试机器" : "添加测试机器", body,
    footer: [h("button", { class: "btn", onclick: closeModal }, "取消"),
      h("button", { class: "btn primary", onclick: async () => {
        const payload = { name: f.name.value.trim(), kind: f.kind.value, host: f.host.value.trim(), port: +f.port.value || 22, username: f.username.value.trim(), password: f.password.value, workdir: f.workdir.value.trim(), evalscope_bin: f.evalscope_bin.value.trim(), python_bin: f.python_bin.value.trim(), tags: f.tags.value, description: f.description.value };
        if (!payload.name) return toast("名称为必填", "bad");
        if (payload.kind === "ssh" && !payload.host) return toast("SSH 机器需填写主机地址", "bad");
        try { if (isEdit) await api("/api/machines/" + m.id, { method: "PUT", body: payload }); else await api("/api/machines", { method: "POST", body: payload }); closeModal(); toast("已保存", "ok"); route(); } catch (e) { toast(e.message, "bad"); }
      } }, "保存")]
  });
}

/* ---------------- cases ---------------- */
function slaText(p) {
  const L = { avg: "avg", p50: "P50", p90: "P90", p95: "P95", p99: "P99" };
  const parts = [];
  if (+p.sla_ttft_ms > 0) parts.push(`${L[p.sla_ttft_metric] || "P90"} TTFT≤${p.sla_ttft_ms}ms`);
  if (+p.sla_tpot_ms > 0) parts.push(`${L[p.sla_tpot_metric] || "P90"} TPOT≤${p.sla_tpot_ms}ms`);
  return parts.join(" / ") || "仅成功率";
}
const SLA_OPTS = [["p90", "P90（默认）"], ["p95", "P95"], ["p99", "P99"], ["p50", "P50"], ["avg", "平均值 avg"]];
const PERF_DEF = { peak_enabled: true, parallels: "4", numbers: "", warmups: "", peak_mode: "stop_on_fail", max_tokens: 256, input_mode: "chars", input_tokens: "", chars_per_token: 2.7, input_chars: 4200, thinking: false, dataset: "custom", tokenizer_path: "", prefix_len: 0, prompt_len: 1024, read_timeout: 3600, seed: 1234, sla_enabled: true, sla_ttft_metric: "p90", sla_tpot_metric: "p90", sla_ttft_ms: 20000, sla_tpot_ms: 50, prefix_enabled: false, prefix_ratio: 90, prefix_count: 1, prefix_warmup: true };
const WARMUP_DEF = { warmup_kind: "hixl", parallel: 512, number: 1024, max_tokens: 1024, input_mode: "tokens", input_tokens: "1024", chars_per_token: 2.7, thinking: false };
const ACC_DEF = { datasets: "gsm8k", limit: 20, eval_batch_size: 8, rounds: 1, max_tokens: 131072, temperature: "", top_p: "", top_k: "", n: "", seed: "", repetition_penalty: "", frequency_penalty: "", presence_penalty: "", do_sample: "", stop_seqs: "", timeout: 3600, thinking: "", reasoning_effort: "", few_shot: "", judge: "", dataset_args: "" };

async function renderCases(c) {
  S.cases = await api("/api/cases");
  S.services = await api("/api/services");
  S.machines = await api("/api/machines");
  const head = h("div", { class: "row between", style: { marginBottom: "16px" } },
    h("div", { class: "muted small" }, `共 ${S.cases.length} 条测试用例`),
    h("button", { class: "btn primary", onclick: () => caseForm() }, icon("plus"), "新建测试用例"));
  const rows = S.cases.map(k => {
    const p = k.params || {};
    const desc = k.type === "perf"
      ? `并发档位 ${(p.parallels || p.parallel || "4")} · 输入 ${p.input_mode === "tokens" ? (p.input_tokens || "?") + " tok" : "≈" + (p.input_chars || 4200) + " 字符"} · 输出 ${p.max_tokens} tok · 思考${p.thinking ? "开" : "关"}${p.prefix_enabled ? " · 前缀 " + (p.prefix_ratio || 90) + "%×" + (p.prefix_count || 1) + (p.prefix_warmup !== false ? " + 预热" : "") : ""}${p.peak_enabled === false ? " · 不摸高(仅成功率)" : (p.sla_enabled !== false && (p.sla_ttft_ms || p.sla_tpot_ms) ? " · 摸高 SLA " + slaText(p) : " · 摸高 仅成功率")}`
      : k.type === "warmup" ? `hixl 预热 并发 ${p.parallel || 512} × ${p.number || 1024} 请求 · 输入 ${p.input_tokens || "1024"} tok · 输出 ${p.max_tokens || 1024} tok`
      : `数据集 ${(p.datasets || "gsm8k")} · limit ${p.limit}${+p.limit === 0 ? "(全量)" : ""} · 并发 ${p.eval_batch_size} · ${p.rounds > 1 ? p.rounds + "轮均值±std · " : ""}max_tokens ${p.max_tokens} · temp ${p.temperature === "" || p.temperature == null ? "默认" : p.temperature} / top_p ${p.top_p === "" || p.top_p == null ? "默认" : p.top_p}${p.few_shot ? " · few-shot " + p.few_shot : ""}`;
    const typeBadge = k.type === "perf" ? h("span", { class: "badge purple plain" }, "性能")
      : k.type === "warmup" ? h("span", { class: "badge warn plain" }, "预热")
      : h("span", { class: "badge info plain" }, "精度");
    return h("tr", {},
      h("td", {}, h("div", { class: "name" }, k.name), h("div", { class: "sub" }, k.description || "")),
      h("td", {}, typeBadge),
      h("td", { class: "small muted", style: { maxWidth: "520px" } }, desc),
      h("td", {}, h("div", { class: "row", style: { gap: "6px" } },
        h("button", { class: "btn sm icon", title: "编辑", onclick: () => caseForm(k) }, icon("edit")),
        h("button", { class: "btn sm icon", title: "复制", onclick: () => caseForm(null, k) }, icon("copy")),
        h("button", { class: "btn sm icon danger", title: "删除", onclick: () => confirmDelete("case", k.id, k.name, renderCases) }, icon("trash")))));
  });
  c.append(head);
  c.append(S.cases.length ? h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["用例", "类型", "参数摘要", ""].map(x => h("th", {}, x)))),
    h("tbody", {}, rows))) : h("div", { class: "card" }, h("div", { class: "empty" }, icon("flask"), h("div", {}, "还没有测试用例"), h("div", { class: "small" }, "新建一条性能或精度用例，随后可在测试工程中编排运行"))));
}

function field(label, input, help) {
  return h("div", { class: "field" }, h("label", {}, label), input, help ? h("div", { class: "help" }, help) : null);
}

function caseForm(existing, clone) {
  const isEdit = !!existing;
  const base = existing || clone || { type: "perf", params: {} };
  const type = base.type || "perf";
  const pp = Object.assign({}, PERF_DEF, type === "perf" ? (base.params || {}) : {});
  const wp = Object.assign({}, WARMUP_DEF, type === "warmup" ? (base.params || {}) : {});
  const ap = Object.assign({}, ACC_DEF, type === "accuracy" ? (base.params || {}) : {});
  let curType = type;

  const name = h("input", { class: "input", value: (existing ? base.name : (clone ? base.name + " 副本" : "")) || "", placeholder: "例如 128K输入-1K输出-并发摸高" });
  const desc = h("input", { class: "input", value: base.description || "", placeholder: "可选备注" });

  // perf inputs
  const pf = {
    parallels: h("input", { class: "input mono", value: pp.parallels, placeholder: "4, 8, 16, 32" }),
    numbers: h("input", { class: "input mono", value: pp.numbers, placeholder: "留空=各档并发×4；或 16,32,64,128 与档位对应" }),
    warmups: h("input", { class: "input mono", value: pp.warmups, placeholder: "留空=各档并发数（稳态预热）" }),
    peak_mode: h("select", { class: "select" },
      h("option", { value: "stop_on_fail", selected: pp.peak_mode === "stop_on_fail" }, "逐档摸高：首个不达标即停"),
      h("option", { value: "all", selected: pp.peak_mode === "all" }, "跑完全部档位")),
    max_tokens: h("input", { class: "input", type: "number", value: pp.max_tokens }),
    input_mode: h("select", { class: "select" },
      h("option", { value: "tokens", selected: pp.input_mode === "tokens" }, "按 token（NK，推荐）"),
      h("option", { value: "chars", selected: pp.input_mode !== "tokens" }, "按字符")),
    input_tokens: h("input", { class: "input mono", value: pp.input_tokens, placeholder: "128k / 65536 / 1m" }),
    chars_per_token: h("input", { class: "input", type: "number", step: "0.1", value: pp.chars_per_token }),
    input_chars: h("input", { class: "input", type: "number", value: pp.input_chars }),
    thinking: h("input", { type: "checkbox", checked: !!pp.thinking }),
    dataset: h("select", { class: "select" }, ["custom", "random", "file"].map(v => h("option", { value: v, selected: pp.dataset === v }, v === "custom" ? "自建文本(custom)" : v === "random" ? "随机生成(random,需tokenizer)" : "已有文件(file)"))),
    tokenizer_path: h("input", { class: "input mono", value: pp.tokenizer_path || "", placeholder: "/path/to/tokenizer" }),
    prefix_len: h("input", { class: "input", type: "number", value: pp.prefix_len }),
    prompt_len: h("input", { class: "input", type: "number", value: pp.prompt_len }),
    dataset_path: h("input", { class: "input mono", value: pp.dataset_path || "", placeholder: "执行机上的 .txt 路径" }),
    read_timeout: h("input", { class: "input", type: "number", value: pp.read_timeout }),
    seed: h("input", { class: "input", type: "number", value: pp.seed }),
    sla_ttft: h("input", { class: "input", type: "number", value: pp.sla_ttft_ms }),
    sla_tpot: h("input", { class: "input", type: "number", value: pp.sla_tpot_ms }),
    sla_enabled: h("input", { type: "checkbox", checked: pp.sla_enabled !== false }),
    sla_ttft_metric: h("select", { class: "select" }, SLA_OPTS.map(o => h("option", { value: o[0], selected: pp.sla_ttft_metric === o[0] }, o[1]))),
    sla_tpot_metric: h("select", { class: "select" }, SLA_OPTS.map(o => h("option", { value: o[0], selected: pp.sla_tpot_metric === o[0] }, o[1]))),
    prefix_enabled: h("input", { type: "checkbox", checked: !!pp.prefix_enabled }),
    prefix_ratio: h("input", { class: "input", type: "number", min: 0, max: 98, value: pp.prefix_ratio }),
    prefix_count: h("input", { class: "input", type: "number", min: 1, value: pp.prefix_count }),
    prefix_warmup: h("input", { type: "checkbox", checked: pp.prefix_warmup !== false }),
    peak_enabled: h("input", { type: "checkbox", checked: pp.peak_enabled !== false })
  };
  const randomBox = h("div", { class: "form-grid" }, field("tokenizer 路径", pf.tokenizer_path), field("共享前缀长度(tok)", pf.prefix_len), field("随机后缀长度(tok)", pf.prompt_len));
  const fileBox = h("div", {}, field("数据集文件路径", pf.dataset_path));
  const tokensBox = h("div", { class: "form-grid" },
    field("输入长度 (token)", pf.input_tokens, "NK = N×1024：128K=131072，64K=65536；按字符/token 比折算生成"),
    field("字符 / token 比", pf.chars_per_token, "默认 2.7，按结果表「输入 tok」校准后修正"));
  const charsBox = h("div", {}, field("输入长度(字符)", pf.input_chars));
  const prefixBox = h("div", { class: "form-grid" },
    field("前缀缓存占比 (%)", pf.prefix_ratio, "如 90 = 90% 输入为共享前缀，目标命中率≈该值"),
    field("前缀数量", pf.prefix_count, "多前缀按行轮转"),
    h("div", { class: "field" }, h("label", { class: "check" }, pf.prefix_warmup, "测量前做前缀预热"),
      h("div", { class: "help" }, "并发=前缀数×16，请求数=并发×5，max_tokens=1，不加 warmup-num；预热成功率须 100%")));
  const slaDetail = h("div", { class: "form-grid", style: { gridTemplateColumns: "repeat(2, minmax(0, 1fr))" } },
    field("TTFT 判定指标", pf.sla_ttft_metric, "取该指标（分位或平均值）与上限比较"),
    field("TTFT 上限 (ms)", pf.sla_ttft, "超过即判 FAIL；留 0 不判 TTFT"),
    field("TPOT 判定指标", pf.sla_tpot_metric, "取该指标（分位或平均值）与上限比较"),
    field("TPOT 上限 (ms)", pf.sla_tpot, "超过即判 FAIL；留 0 不判 TPOT"));
  const syncSla = () => { slaDetail.style.display = (pf.sla_enabled.checked && pf.peak_enabled.checked) ? "grid" : "none"; };
  pf.sla_enabled.addEventListener("change", syncSla);
  const peakModeField = field("摸高策略", pf.peak_mode, "首个不达标即停 / 跑完全部档位，结果给出最大达标并发");
  const slaCheck = h("label", { class: "check", style: { marginBottom: "8px" } }, pf.sla_enabled, "启用 SLA 判定（不勾选则只按成功率判定达标）");
  const peakOffHint = h("div", { class: "small muted", style: { margin: "6px 0 10px" } }, "摸高关闭：跑完全部并发档位，不计算最大达标并发，只按成功率判定");
  const perfBox = h("div", {},
    h("label", { class: "check", style: { marginBottom: "10px" } }, pf.peak_enabled, "开启摸高（逐档升并发找最大达标并发）"),
    peakOffHint,
    h("div", { class: "form-grid" },
      field("并发档位 *", pf.parallels, "多个用逗号分隔，升序逐档执行"),
      field("请求数 (各档)", pf.numbers, "留空=各档并发×4（技能口径）"),
      field("预热数 (各档)", pf.warmups, "留空=各档并发数")),
    h("div", { class: "form-grid" },
      peakModeField,
      field("输出长度 max_tokens", pf.max_tokens),
      field("输入长度口径", pf.input_mode)),
    tokensBox, charsBox,
    h("div", { class: "form-grid" }, field("数据集来源", pf.dataset), field("读超时(秒)", pf.read_timeout), field("随机种子", pf.seed)),
    h("label", { class: "check", style: { marginBottom: "8px" } }, pf.prefix_enabled, "启用前缀缓存（共享前缀 + 独立后缀；各档并发使用从未发送过的行）"),
    prefixBox,
    h("label", { class: "check", style: { marginBottom: "12px" } }, pf.thinking, "开启思考 (thinking=true，默认关)"),
    randomBox, fileBox,
    slaCheck, slaDetail);
  const syncPeak = () => {
    const on = pf.peak_enabled.checked;
    peakModeField.style.display = on ? "" : "none";
    slaCheck.style.display = on ? "" : "none";
    peakOffHint.style.display = on ? "none" : "";
    syncSla();
  };
  pf.peak_enabled.addEventListener("change", syncPeak);
  const syncInput = () => {
    tokensBox.style.display = pf.input_mode.value === "tokens" ? "grid" : "none";
    charsBox.style.display = pf.input_mode.value === "chars" ? "block" : "none";
  };
  pf.input_mode.addEventListener("change", syncInput);
  const syncDataset = () => {
    randomBox.style.display = pf.dataset.value === "random" ? "grid" : "none";
    fileBox.style.display = pf.dataset.value === "file" ? "block" : "none";
    prefixBox.style.display = (pf.dataset.value === "custom" && pf.prefix_enabled.checked) ? "grid" : "none";
  };
  pf.dataset.addEventListener("change", syncDataset);
  pf.prefix_enabled.addEventListener("change", syncDataset);

  // warm-up (A5 hixl) inputs
  const wf = {
    parallel: h("input", { class: "input", type: "number", value: wp.parallel }),
    number: h("input", { class: "input", type: "number", value: wp.number }),
    max_tokens: h("input", { class: "input", type: "number", value: wp.max_tokens }),
    input_tokens: h("input", { class: "input mono", value: wp.input_tokens, placeholder: "1024 / 1k" }),
    thinking: h("input", { type: "checkbox", checked: !!wp.thinking })
  };
  const warmBox = h("div", {},
    h("div", { class: "small muted", style: { marginBottom: "10px" } },
      "A5 机型压测前必做的 hixl 预热（打通底层 KV 传输链路）：并发 512 / 1024 请求 / 输入 1k / 输出 1k，不加 warmup-num，成功率必须 100%。放到测试工程最前面执行。"),
    h("div", { class: "form-grid" },
      field("并发", wf.parallel), field("请求数", wf.number),
      field("输入长度 (token)", wf.input_tokens), field("输出长度 max_tokens", wf.max_tokens)),
    h("label", { class: "check" }, wf.thinking, "开启思考"));

  // accuracy inputs — every sampling knob can be left empty = not sent = server default
  const optSel = (name, val, opts) => h("select", { class: "select" },
    opts.map(o => h("option", { value: o[0], selected: String(val || "") === o[0] }, o[1])));
  const af = {
    datasets: h("input", { class: "input", value: ap.datasets, placeholder: "gsm8k gpqa_diamond mmlu aime25 aime26（空格分隔）" }),
    limit: h("input", { class: "input", type: "number", value: ap.limit, placeholder: "0=全量" }),
    eval_batch_size: h("input", { class: "input", type: "number", value: ap.eval_batch_size }),
    rounds: h("input", { class: "input", type: "number", min: "1", max: "10", value: ap.rounds || 1 }),
    max_tokens: h("input", { class: "input", type: "number", value: ap.max_tokens }),
    timeout: h("input", { class: "input", type: "number", value: ap.timeout }),
    temperature: h("input", { class: "input mono", value: ap.temperature, placeholder: "留空=不传" }),
    top_p: h("input", { class: "input mono", value: ap.top_p, placeholder: "留空=不传" }),
    top_k: h("input", { class: "input mono", value: ap.top_k, placeholder: "留空=不传" }),
    n: h("input", { class: "input mono", value: ap.n, placeholder: "留空=不传" }),
    seed: h("input", { class: "input mono", value: ap.seed, placeholder: "留空=不传" }),
    repetition_penalty: h("input", { class: "input mono", value: ap.repetition_penalty, placeholder: "留空=不传" }),
    frequency_penalty: h("input", { class: "input mono", value: ap.frequency_penalty, placeholder: "留空=不传" }),
    presence_penalty: h("input", { class: "input mono", value: ap.presence_penalty, placeholder: "留空=不传" }),
    do_sample: optSel("do_sample", ap.do_sample, [["", "服务默认（不传）"], ["false", "false（贪心）"], ["true", "true（采样）"]]),
    stop_seqs: h("input", { class: "input mono", value: ap.stop_seqs, placeholder: "逗号分隔，留空=不传" }),
    thinking: optSel("thinking", ap.thinking, [["", "服务默认（不传）"], ["false", "关闭思考 thinking=false"], ["true", "开启思考 thinking=true"]]),
    reasoning_effort: optSel("reasoning_effort", ap.reasoning_effort, [["", "不传"], ["low", "low"], ["medium", "medium"], ["high", "high"]]),
    few_shot: h("input", { class: "input mono", value: ap.few_shot, placeholder: "如 gsm8k=4 mmlu=5；留空=数据集默认" }),
    judge: h("textarea", { class: "input", value: ap.judge, placeholder: '{"strategy":"llm","models":[...]}（HLE 等需 judge）' }),
    dataset_args: h("textarea", { class: "input", value: ap.dataset_args, placeholder: '{"mmlu":{"subset_list":[...],"eval_split":"test"},"hle":{"extra_params":{"include_multi_modal":false}}}' })
  };
  const fTemp = field("temperature", af.temperature), fTopP = field("top_p", af.top_p), fTopK = field("top_k", af.top_k), fN = field("n（每题采样数）", af.n);
  const fReason = field("reasoning_effort", af.reasoning_effort, "仅支持该参数的模型有效；关闭思考后不可用");
  const greedyHint = h("div", { class: "small muted", style: { margin: "4px 0 8px" } }, "do_sample=false 为贪心解码，temperature / top_p / top_k / n 不生效，已隐藏");
  const accBox = h("div", {},
    h("div", { class: "form-grid" },
      field("数据集 *", af.datasets, "evalscope 注册名：gsm8k / gpqa_diamond / mmlu / aime25 / aime26"),
      field("题数上限 limit", af.limit, "0 = 全量数据集"),
      field("并发 eval_batch_size", af.eval_batch_size, "推理与 judge 共用此并发"),
      field("轮数 rounds", af.rounds, ">1 时每轮独立进程+独立目录，报均值±标准差（aime 口径建议 5 轮）")),
    h("div", { class: "small", style: { margin: "10px 0 4px", color: "var(--text-2)", fontWeight: 600 } }, "采样参数（留空=请求不传，服务端按模型默认，与开源口径一致）"),
    h("div", { class: "form-grid" },
      fTemp, fTopP, fTopK, fN, field("seed", af.seed), field("do_sample", af.do_sample, "选 false 则采样参数不生效并隐藏")),
    greedyHint,
    h("div", { class: "small", style: { margin: "10px 0 4px", color: "var(--text-2)", fontWeight: 600 } }, "惩罚与停止"),
    h("div", { class: "form-grid" },
      field("repetition_penalty", af.repetition_penalty), field("frequency_penalty", af.frequency_penalty),
      field("presence_penalty", af.presence_penalty), field("stop_seqs", af.stop_seqs)),
    h("div", { class: "small", style: { margin: "10px 0 4px", color: "var(--text-2)", fontWeight: 600 } }, "生成长度与思考"),
    h("div", { class: "form-grid" },
      field("max_tokens", af.max_tokens, "思考模型建议 131072"), field("读超时(秒)", af.timeout),
      field("思考开关", af.thinking, "thinking=false 走 chat_template_kwargs（vLLM）；关闭后思考强度不可选"),
      fReason),
    h("div", { class: "small", style: { margin: "10px 0 4px", color: "var(--text-2)", fontWeight: 600 } }, "数据集超参（few-shot 等）"),
    h("div", { class: "form-grid" },
      field("few-shot（按数据集）", af.few_shot, "留空=数据集默认：gsm8k 4 / mmlu 5 / gpqa 0 / aime 0")),
    field("dataset-args(JSON，高级)", af.dataset_args, "可覆盖 few_shot_split / train_split / eval_split / subset_list / prompt_template / system_prompt / extra_params"),
    field("judge 配置(JSON)", af.judge, "LLM-as-judge 基准才需要；建议 response_format=json_object"));
  const syncAccDeps = () => {
    const off = af.thinking.value === "false";
    fReason.style.display = off ? "none" : "";
    const greedy = af.do_sample.value === "false";
    [fTemp, fTopP, fTopK, fN].forEach(f => { f.style.display = greedy ? "none" : ""; });
    greedyHint.style.display = greedy ? "" : "none";
  };
  af.thinking.addEventListener("change", syncAccDeps);
  af.do_sample.addEventListener("change", syncAccDeps);
  syncAccDeps();

  const segBtn = (label, val) => h("button", { class: curType === val ? "on" : "", onclick: (e) => { curType = val; syncType(); $$("button", typeSeg).forEach(b => b.classList.remove("on")); e.target.classList.add("on"); } }, label);
  const typeSeg = h("div", { class: "seg" }, segBtn("性能 perf", "perf"), segBtn("精度 accuracy", "accuracy"), segBtn("预热 warmup", "warmup"));
  function syncType() {
    perfBox.style.display = curType === "perf" ? "block" : "none";
    accBox.style.display = curType === "accuracy" ? "block" : "none";
    warmBox.style.display = curType === "warmup" ? "block" : "none";
  }

  const previewBox = h("div", {});

  function collectParams() {
    if (curType === "perf") return {
      parallels: pf.parallels.value.trim(), numbers: pf.numbers.value.trim(), warmups: pf.warmups.value.trim(),
      peak_mode: pf.peak_mode.value, max_tokens: +pf.max_tokens.value,
      input_mode: pf.input_mode.value, input_tokens: pf.input_tokens.value.trim(), chars_per_token: +pf.chars_per_token.value,
      input_chars: +pf.input_chars.value, thinking: pf.thinking.checked, dataset: pf.dataset.value,
      tokenizer_path: pf.tokenizer_path.value.trim(), prefix_len: +pf.prefix_len.value, prompt_len: +pf.prompt_len.value,
      dataset_path: pf.dataset_path.value.trim(), read_timeout: +pf.read_timeout.value, seed: +pf.seed.value,
      sla_ttft_ms: +pf.sla_ttft.value, sla_tpot_ms: +pf.sla_tpot.value,
      peak_enabled: pf.peak_enabled.checked,
      peak_mode: pf.peak_enabled.checked ? pf.peak_mode.value : "all",
      sla_enabled: pf.peak_enabled.checked && pf.sla_enabled.checked, sla_ttft_metric: pf.sla_ttft_metric.value, sla_tpot_metric: pf.sla_tpot_metric.value,
      prefix_enabled: pf.prefix_enabled.checked, prefix_ratio: +pf.prefix_ratio.value, prefix_count: +pf.prefix_count.value,
      prefix_warmup: pf.prefix_warmup.checked
    };
    if (curType === "warmup") return {
      warmup_kind: "hixl", parallel: +wf.parallel.value, number: +wf.number.value, max_tokens: +wf.max_tokens.value,
      input_mode: "tokens", input_tokens: wf.input_tokens.value.trim(), chars_per_token: wp.chars_per_token, thinking: wf.thinking.checked
    };
    const greedy = af.do_sample.value === "false";
    return {
      datasets: af.datasets.value.trim(), limit: +af.limit.value, eval_batch_size: +af.eval_batch_size.value,
      rounds: +af.rounds.value || 1, max_tokens: +af.max_tokens.value,
      temperature: greedy ? "" : af.temperature.value.trim(), top_p: greedy ? "" : af.top_p.value.trim(), top_k: greedy ? "" : af.top_k.value.trim(),
      n: greedy ? "" : af.n.value.trim(), seed: af.seed.value.trim(),
      repetition_penalty: af.repetition_penalty.value.trim(), frequency_penalty: af.frequency_penalty.value.trim(),
      presence_penalty: af.presence_penalty.value.trim(), do_sample: af.do_sample.value, stop_seqs: af.stop_seqs.value.trim(),
      timeout: +af.timeout.value, thinking: af.thinking.value, reasoning_effort: af.thinking.value === "false" ? "" : af.reasoning_effort.value,
      few_shot: af.few_shot.value.trim(), judge: af.judge.value.trim(), dataset_args: af.dataset_args.value.trim()
    };
  }

  const body = h("div", {},
    field("用例名称 *", name),
    h("div", { class: "row", style: { marginBottom: "12px" } }, h("label", { style: { fontSize: "12px", fontWeight: "600", color: "var(--text-2)" } }, "用例类型"), typeSeg),
    perfBox, accBox, warmBox, field("备注", desc),
    h("div", { class: "row", style: { marginTop: "8px", gap: "10px" } },
      h("span", { class: "small muted" }, "命令预览（仅核对，不发送请求；服务与机器在测试工程里选择，预览默认用第一个服务/机器）："),
      h("button", { class: "btn sm", onclick: async () => {
        const svc = S.services[0], mac = S.machines[0];
        if (!svc) return toast("还没有被测服务，请先在「被测服务」里添加", "warn");
        try { const r = await api("/api/cases/preview", { method: "POST", body: { case: { type: curType, params: collectParams() }, service_id: svc.id, machine_id: mac ? mac.id : null } }); previewBox.innerHTML = ""; previewBox.append(h("div", { class: "code", style: { marginTop: "10px" } }, r.script)); }
        catch (e) { toast(e.message, "bad"); }
      } }, icon("terminal"), "预览命令")),
    previewBox);
  syncDataset(); syncType(); syncInput(); syncPeak();

  openModal({
    title: isEdit ? "编辑测试用例" : (clone ? "复制测试用例" : "新建测试用例"), body, size: "lg",
    footer: [h("button", { class: "btn", onclick: closeModal }, "取消"),
      h("button", { class: "btn primary", onclick: async () => {
        const nm = name.value.trim(); if (!nm) return toast("用例名称为必填", "bad");
        const payload = { name: nm, type: curType, params: collectParams(), service_id: null, description: desc.value };
        try { if (isEdit) await api("/api/cases/" + existing.id, { method: "PUT", body: payload }); else await api("/api/cases", { method: "POST", body: payload }); closeModal(); toast("已保存", "ok"); route(); }
        catch (e) { toast(e.message, "bad"); }
      } }, "保存")]
  });
}

/* ---------------- projects ---------------- */
function caseBadge(k) {
  return k.type === "perf" ? h("span", { class: "badge purple plain" }, "性能")
    : k.type === "warmup" ? h("span", { class: "badge warn plain" }, "预热")
    : h("span", { class: "badge info plain" }, "精度");
}
async function renderProjects(c) {
  [S.projects, S.services, S.machines, S.cases] = await Promise.all([api("/api/projects"), api("/api/services"), api("/api/machines"), api("/api/cases")]);
  const head = h("div", { class: "row between", style: { marginBottom: "16px" } },
    h("div", { class: "muted small" }, `共 ${S.projects.length} 个测试工程`),
    h("button", { class: "btn primary", onclick: () => projectForm() }, icon("plus"), "创建测试工程"));
  const svcName = id => (S.services.find(s => s.id === id) || {}).name || "—";
  const mName = id => (S.machines.find(m => m.id === id) || {}).name || "—";
  const rows = S.projects.map(p => h("tr", {},
    h("td", {}, h("div", { class: "name" }, p.name), h("div", { class: "sub" }, p.description || "")),
    h("td", {}, svcName(p.service_id)),
    h("td", { class: "small muted" }, mName(p.machine_id)),
    h("td", { class: "num" }, (p.case_ids || []).length),
    h("td", { class: "small muted" }, ago(p.created_at)),
    h("td", {}, h("div", { class: "row", style: { gap: "6px" } },
      h("button", { class: "btn sm primary", onclick: () => runProject(p) }, icon("play"), "运行"),
      h("button", { class: "btn sm icon", onclick: () => projectForm(p) }, icon("edit")),
      h("button", { class: "btn sm icon danger", onclick: () => confirmDelete("project", p.id, p.name, renderProjects) }, icon("trash"))))));
  c.append(head);
  c.append(S.projects.length ? h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, ["工程", "被测服务", "测试机器", "用例数", "创建", ""].map(x => h("th", {}, x)))),
    h("tbody", {}, rows))) : h("div", { class: "card" }, h("div", { class: "empty" }, icon("folder"), h("div", {}, "还没有测试工程"), h("div", { class: "small" }, "创建工程把多条用例编排在一起，一键顺序执行"))));
}

async function runProject(p) {
  if (!p.case_ids || !p.case_ids.length) return toast("该工程还没有用例", "warn");
  try { const r = await api(`/api/projects/${p.id}/run`, { method: "POST" }); toast(`已提交运行 #${r.id}`, "ok"); location.hash = "#/runs/" + r.id; }
  catch (e) { toast(e.message, "bad"); }
}

function projectForm(existing) {
  const isEdit = !!existing;
  const p = existing || { case_ids: [] };
  const name = h("input", { class: "input", value: p.name || "", placeholder: "例如 my-model 基线冒烟" });
  const svcSel = h("select", { class: "select" }, h("option", { value: "" }, "选择服务…"), S.services.map(s => h("option", { value: s.id, selected: p.service_id === s.id }, s.name)));
  const mSel = h("select", { class: "select" }, h("option", { value: "" }, "选择机器…"), S.machines.map(m => h("option", { value: m.id, selected: p.machine_id === m.id }, m.name)));
  const desc = h("input", { class: "input", value: p.description || "" });
  let selected = [...(p.case_ids || [])];
  const avail = h("div", { class: "list" });
  const chosen = h("div", { class: "list" });
  function redraw() {
    avail.innerHTML = ""; chosen.innerHTML = "";
    S.cases.filter(k => !selected.includes(k.id)).forEach(k => {
      avail.append(h("div", { class: "item", onclick: () => { selected.push(k.id); redraw(); }, style: { cursor: "pointer" } },
        caseBadge(k), k.name,
        h("span", { class: "x" }, "+")));
    });
    if (!S.cases.length) avail.append(h("div", { class: "empty small" }, "暂无用例"));
    selected.forEach((id, i) => {
      const k = S.cases.find(x => x.id === id); if (!k) return;
      chosen.append(h("div", { class: "item" },
        h("span", { class: "idx", style: { width: "18px", height: "18px", borderRadius: "50%", background: "var(--accent)", color: "#fff", fontSize: "10px", display: "grid", placeItems: "center" } }, i + 1),
        caseBadge(k), k.name,
        h("span", { class: "x", title: "上移", onclick: (e) => { e.stopPropagation(); if (i > 0) { [selected[i - 1], selected[i]] = [selected[i], selected[i - 1]]; redraw(); } } }, "↑"),
        h("span", { class: "x", title: "下移", onclick: (e) => { e.stopPropagation(); if (i < selected.length - 1) { [selected[i + 1], selected[i]] = [selected[i], selected[i + 1]]; redraw(); } } }, "↓"),
        h("span", { class: "x", title: "移除", onclick: (e) => { e.stopPropagation(); selected.splice(i, 1); redraw(); } }, "✕")));
    });
    if (!selected.length) chosen.append(h("div", { class: "empty small" }, "从左侧添加用例"));
  }
  redraw();
  const body = h("div", {},
    h("div", { class: "form-grid" }, field("工程名称 *", name), field("被测服务 *", svcSel), field("测试机器 *", mSel)),
    field("备注", desc),
    h("div", { class: "field" }, h("label", {}, "用例编排（按顺序执行）"),
      h("div", { class: "transfer" },
        h("div", {}, h("div", { class: "title" }, "可用用例"), avail),
        h("div", {}, h("div", { class: "title" }, "已选用例（顺序执行）"), chosen))));
  openModal({
    title: isEdit ? "编辑测试工程" : "创建测试工程", body, size: "lg",
    footer: [h("button", { class: "btn", onclick: closeModal }, "取消"),
      h("button", { class: "btn primary", onclick: async () => {
        const payload = { name: name.value.trim(), service_id: svcSel.value ? +svcSel.value : null, machine_id: mSel.value ? +mSel.value : null, case_ids: selected, description: desc.value };
        if (!payload.name) return toast("工程名称为必填", "bad");
        if (!payload.service_id || !payload.machine_id) return toast("请选择被测服务与测试机器", "bad");
        if (!selected.length) return toast("请至少添加一条用例", "bad");
        try { if (isEdit) await api("/api/projects/" + existing.id, { method: "PUT", body: payload }); else await api("/api/projects", { method: "POST", body: payload }); closeModal(); toast("已保存", "ok"); route(); }
        catch (e) { toast(e.message, "bad"); }
      } }, "保存")]
  });
}

/* ---------------- runs list ---------------- */
async function renderRuns(c) {
  S.runs = await api("/api/runs?limit=200");
  const head = h("div", { class: "row between", style: { marginBottom: "16px" } },
    h("div", { class: "muted small" }, `共 ${S.runs.length} 条运行记录`),
    h("button", { class: "btn", onclick: () => route() }, icon("refresh"), "刷新"));
  c.append(head);
  c.append(runsTable(S.runs));
}

/* ---------------- run detail ---------------- */
const consoleState = { autoscroll: true, filter: "", lines: 0 };

function lineClass(t) {
  if (/\[llmtest\]/.test(t) || /^=====/.test(t)) return "t-sys";
  if (/error|traceback|exception|failed to|refused|超时|失败/i.test(t)) return "t-err";
  if (/warn|retry|deprecat/i.test(t)) return "t-warn";
  if (/success|完成|done|finished/i.test(t)) return "t-ok";
  if (/^\s*[│├└─┌┐┘|+]/.test(t)) return "t-muted";
  return "";
}

async function renderRunDetail(c, rid) {
  const run = await api("/api/runs/" + rid);
  // header
  const prog = run.total_cases ? Math.round((run.done_cases || 0) / run.total_cases * 100) : 0;
  const headCard = h("div", { class: "card" },
    h("div", { class: "row between" },
      h("div", { class: "row" },
        h("div", { style: { fontSize: "18px", fontWeight: "700" } }, `${run.project_name}`),
        statusBadge(run.status),
        h("span", { class: "badge plain" }, run.service_name || "—"),
        h("span", { class: "badge plain" }, run.machine_name || "—"),
        h("span", { class: "small muted" }, `#${run.id}`)),
      h("div", { class: "row" },
        h("button", { class: "btn sm", onclick: () => downloadLog(rid) }, icon("download"), "下载日志"),
        h("button", { class: "btn sm", onclick: () => openReport(rid) }, icon("file"), "生成报告"),
        (run.status === "running" || run.status === "queued") ? h("button", { class: "btn sm danger", onclick: async () => { if (confirm("确认取消本次运行？")) { await api(`/api/runs/${rid}/cancel`, { method: "POST" }); toast("已发送取消", "warn"); } } }, icon("stop"), "取消") : null)),
    h("div", { class: "row", style: { marginTop: "12px", gap: "14px" } },
      h("div", { class: "progress", style: { flex: "1" } }, h("i", { id: "runProg", style: { width: prog + "%" }, class: run.status === "failed" ? "bad" : run.status === "success" ? "ok" : "" })),
      h("span", { class: "small muted", id: "runProgText" }, `${run.done_cases || 0}/${run.total_cases || 0} 用例 · 通过 ${run.passed_cases || 0}`),
      h("span", { class: "small muted" }, "开始 " + (run.started_at || "—")),
      h("span", { class: "small muted" }, "结束 " + (run.finished_at || "—"))));
  c.append(headCard);
  const headStatus = headCard.querySelector(".badge");
  const headBtns = headCard.querySelector(".row.between > .row:last-child");
  const headMeta = headCard.querySelector(".row[style]");
  function refreshHeader(d) {
    headStatus.className = "badge " + (STATUS[d.status] || ["", "plain"])[1];
    headStatus.textContent = (STATUS[d.status] || [d.status])[0];
    const cancelBtn = headBtns.querySelector(".danger");
    if (cancelBtn && !(d.status === "running" || d.status === "queued")) cancelBtn.remove();
    const spans = headMeta.querySelectorAll("span");
    if (spans.length >= 2) spans[spans.length - 1].textContent = "结束 " + (d.finished_at || "—");
  }

  // console + case list. Logs are bucketed per case: the runner emits a
  // "===== [i/N] 用例《name》 … =====" separator before each case; everything after it
  // belongs to that case until the next separator. Lines before the first separator are "overview".
  const consoleBody = h("div", { class: "body", id: "consoleBody" });
  const filter = h("input", { class: "filter", placeholder: "过滤 / 高亮关键字…" });
  const autoBtn = h("button", { class: "btn sm", onclick: () => { consoleState.autoscroll = !consoleState.autoscroll; autoBtn.classList.toggle("primary", consoleState.autoscroll); } }, "自动滚动");
  autoBtn.classList.add("primary");
  const caseTabs = h("div", { class: "case-tabs" });
  const wrap = h("div", { class: "console" },
    h("div", { class: "bar" }, h("span", { class: "dots" }, h("i"), h("i"), h("i")), icon("terminal"),
      h("span", { id: "consoleTitle" }, "实时日志"), h("span", { class: "spacer", style: { flex: "1" } }),
      filter, autoBtn,
      h("button", { class: "btn sm", onclick: () => { consoleBody.innerHTML = ""; } }, "清屏")),
    caseTabs,
    consoleBody);

  const caseList = h("div", { id: "caseList" });
  const rightCol = h("div", {}, h("div", { class: "card" }, h("h2", {}, icon("list"), "用例进度", h("span", { class: "sub" }, "点击用例查看其日志")), caseList));

  c.append(h("div", { class: "grid two", style: { alignItems: "start" } }, wrap, rightCol));

  const resultsBox = h("div", { id: "resultsBox", style: { marginTop: "16px" } });
  c.append(resultsBox);

  filter.addEventListener("input", () => { consoleState.filter = filter.value.trim(); reFilter(); });
  function reFilter() {
    const q = consoleState.filter.toLowerCase();
    $$("#consoleBody div").forEach(d => {
      const t = d.textContent.toLowerCase();
      if (!q) { d.classList.remove("hl"); return; }
      d.style.display = t.includes(q) ? "" : "none";
      d.classList.toggle("hl", t.includes(q));
    });
  }
  let progressEl = null;
  const ANSI = /\x1b\[[0-9;?]*[A-Za-z]/g;
  const isProgress = t => /%\|[^|]*\|\s*\d+\/\d+/.test(t) && /(it\/s|s\/it|it\]|s\/[a-z]+\])/.test(t);
  const SEP = /^=+ \[(\d+)\/(\d+)\] 用例/;
  const allLines = [];            // {t, bucket, progress}
  let curBucket = 0;              // 0 = overview, n = case n (1-based)
  let selected = "all";           // "all" | case index
  const caseName = i => { const k = (run.cases || []).find(x => x.idx === i - 1); return k ? (k.name || k.case_name) : ("用例 " + i); };
  const cname = k => k.name || k.case_name || "";

  const MAX_RENDER = 1500;        // per bucket: only the tail is rendered, older lines are counted
  const pending = [];             // live lines waiting for the next animation frame
  let flushScheduled = false;

  function renderLine(e, frag) {
    if (selected !== "all" && e.bucket !== selected) return;
    const t = e.t;
    const append = d => (frag || consoleBody).append(d);
    if (e.progress) {
      const pm = t.match(/(\d+)%\|/);
      const text = t.replace(/[█▏▎▍▌▋▊▉|]+/g, " ").replace(/\s{2,}/g, " ").trim();
      if (!progressEl || !progressEl.isConnected) {
        // inside a batch (fragment) nothing is connected yet: reuse the last progress row in the fragment
        progressEl = (frag && frag.lastChild && frag.lastChild.classList && frag.lastChild.classList.contains("t-dim") && frag.lastChild.querySelector(".pbar")) ? frag.lastChild : h("div", { class: "t-dim", style: { display: "flex", alignItems: "center", gap: "8px" } });
        if (!progressEl.parentNode) append(progressEl);
      }
      progressEl.innerHTML = "";
      progressEl.append(h("span", { class: "pbar" }, h("i", { style: { width: (pm ? pm[1] : 0) + "%" } })), text.slice(0, 120));
      return;
    }
    progressEl = null;
    const d = h("div", { class: lineClass(t) }, t);
    append(d);
    if (consoleState.filter && !t.toLowerCase().includes(consoleState.filter.toLowerCase())) d.style.display = "none";
  }
  function scrollEnd() {
    if (!consoleState.autoscroll) return;
    consoleBody.scrollTop = consoleBody.scrollHeight;
  }
  let omitted = 0, noticeEl = null;
  function trimHead() {
    const over = consoleBody.children.length - MAX_RENDER - (noticeEl && noticeEl.isConnected ? 1 : 0);
    if (over <= 0) return;
    let removed = 0;
    Array.from(consoleBody.children).forEach(ch => { if (removed < over && ch !== noticeEl) { ch.remove(); removed++; } });
    omitted += removed;
    if (!noticeEl || !noticeEl.isConnected) { noticeEl = h("div", { class: "t-dim" }); consoleBody.prepend(noticeEl); }
    noticeEl.textContent = `… 已省略前 ${omitted} 行，完整内容请下载日志 …`;
  }
  function flush() {
    if (!flushScheduled && !pending.length) return;
    flushScheduled = false;
    if (!pending.length) return;
    const frag = document.createDocumentFragment();
    pending.splice(0).forEach(e => renderLine(e, frag));
    consoleBody.append(frag);
    trimHead();
    scrollEnd();
  }
  function pushLine(raw) {
    const t = String(raw).replace(ANSI, "");
    const m = t.match(SEP);
    if (m && +m[1] !== curBucket) { curBucket = +m[1]; renderTabs(); }
    const e = { t, bucket: curBucket, progress: isProgress(t) };
    allLines.push(e);
    consoleState.lines++;
    if (selected !== "all" && e.bucket !== selected) return;
    pending.push(e);
    if (!flushScheduled) {
      flushScheduled = true;
      // rAF gives frame-aligned batching; the timer is a fallback for background tabs where rAF is paused
      requestAnimationFrame(flush);
      setTimeout(flush, 80);
    }
  }
  function renderAll() {
    consoleBody.innerHTML = ""; progressEl = null; omitted = 0; noticeEl = null;
    const list = selected === "all" ? allLines : allLines.filter(e => e.bucket === selected);
    const frag = document.createDocumentFragment();
    const skip = Math.max(0, list.length - MAX_RENDER);
    omitted = skip;
    if (skip) { noticeEl = h("div", { class: "t-dim" }, `… 已省略前 ${skip} 行（共 ${list.length} 行），完整内容请下载日志 …`); frag.append(noticeEl); }
    list.slice(skip).forEach(e => renderLine(e, frag));
    consoleBody.append(frag);
    scrollEnd();
  }
  function selectBucket(b) {
    if (b === selected) { wrap.scrollIntoView({ block: "nearest" }); return; }
    selected = b;
    renderTabs(); renderCases((lastRun && lastRun.cases) || run.cases); renderAll();
    const title = $("#consoleTitle");
    title.textContent = b === "all" ? "实时日志" : `用例 ${b} · ${caseName(b)}`;
    const r = wrap.getBoundingClientRect();
    if (r.top < 0 || r.top > window.innerHeight * 0.6) wrap.scrollIntoView({ block: "start" });
  }
  function renderTabs() {
    caseTabs.innerHTML = "";
    const mk = (label, b, tip) => {
      const btn = h("button", { class: "case-tab" + (selected === b ? " on" : ""), title: tip || "", onclick: () => selectBucket(b) }, label);
      caseTabs.append(btn);
    };
    mk("全部", "all", "所有用例的完整日志");
    (run.cases || []).forEach(k => { const n = cname(k); mk(`${k.idx + 1} ${n.length > 16 ? n.slice(0, 15) + "…" : n}`, k.idx + 1, n); });
  }
  let lastRun = run;
  function renderCases(cases) {
    caseList.innerHTML = "";
    cases.forEach(k => {
      caseList.append(h("div", { class: "case-item " + k.status + (selected === k.idx + 1 ? " sel" : ""), style: { cursor: "pointer" }, onclick: () => selectBucket(k.idx + 1) },
        h("div", { class: "idx" }, k.status === "success" ? "✓" : k.status === "failed" ? "✕" : k.status === "running" ? "▶" : k.idx + 1),
        h("div", { class: "meta" }, h("b", {}, cname(k)),
          h("div", { class: "m" }, `${k.status}${k.duration_s ? " · " + dur(k.duration_s) : ""}${k.error ? " · " + k.error.slice(0, 80) : ""}`)),
        h("span", { class: "small muted" }, "看日志 ›")));
    });
  }
  function renderResults(run) {
    resultsBox.innerHTML = "";
    const perf = run.cases.filter(k => (k.metrics || {}).kind === "perf");
    const warm = run.cases.filter(k => (k.metrics || {}).kind === "warmup");
    const acc = run.cases.filter(k => (k.metrics || {}).kind === "accuracy");
    if (!perf.length && !acc.length && !warm.length) return;
    if (warm.length) resultsBox.append(warmResultsCard(warm));
    if (perf.length) resultsBox.append(perfResultsCard(perf));
    if (acc.length) resultsBox.append(accResultsCard(acc));
  }

  renderTabs();
  renderCases(run.cases);
  renderResults(run);

  // replay existing log then follow live
  const startCursor = 0;
  let es = new EventSource(`/api/runs/${rid}/events?frm=${startCursor}`);
  activeSSE = es;
  let cursor = 0;
  es.addEventListener("log", e => {
    const d = JSON.parse(e.data);
    if (Array.isArray(d.lines)) { d.lines.forEach(t => pushLine(t)); if (d.i != null) cursor = d.i + d.lines.length; }
    else if (d.i >= cursor) { pushLine(d.t); cursor = d.i + 1; }
  });
  let lastStatus = null;
  es.addEventListener("status", e => {
    const d = JSON.parse(e.data);
    cursor = d.cursor || cursor;
    if (d.cases) lastRun = Object.assign({}, lastRun, { cases: d.cases });
    if (d.line_total && selected === "all") $("#consoleTitle").textContent = `实时日志 · ${d.line_total} 行`;
    $("#runProg").style.width = (d.total ? Math.round(d.done / d.total * 100) : 0) + "%";
    $("#runProg").className = d.status === "failed" ? "bad" : d.status === "success" ? "ok" : "";
    $("#runProgText").textContent = `${d.done}/${d.total} 用例 · 通过 ${d.passed}`;
    renderCases(d.cases);
    // header refresh only when the run status actually changes (avoids re-fetching the whole run every poll)
    if (d.status !== lastStatus) { lastStatus = d.status; api("/api/runs/" + rid).then(refreshHeader).catch(() => {}); }
  });
  es.addEventListener("result", e => { const run2 = JSON.parse(e.data); renderResults(run2); });
  es.addEventListener("end", () => { es.close(); if (activeSSE === es) activeSSE = null; });
}

function perfLevels(k) {
  const m = k.metrics;
  if (m.levels && m.levels.some(l => l.metrics)) return m.levels.filter(l => l.metrics);
  return [{ parallel: m.concurrency, number: null, metrics: m }];
}

function perfResultsCard(perf) {
  const m0 = (perfLevels(perf[0])[0] || {}).metrics || {};
  const isPD = (m0.deploy_mode || "pd") === "pd";
  const outCol = isPD ? (m0.d_cards ? `单D卡输出(÷${m0.d_cards})` : "单卡输出(÷总卡数)") : `单卡输出(÷${m0.cards})`;
  const totCol = `单卡总吞吐(÷${m0.cards})`;
  const cols = ["用例", "输入 tok", "并发", "平均 TTFT", "P90 TTFT", "P95 TTFT", "平均 TPOT", "P90 TPOT", "输出吞吐 tok/s", outCol, "总吞吐 tok/s", totCol, "KV命中", "成功率", "SLA"];
  const flat = [];
  perf.forEach(k => {
    const levels = perfLevels(k);
    levels.forEach(lv => flat.push({ m: lv.metrics, parallel: lv.parallel, label: k.case_name + (levels.length > 1 ? ` @并发${lv.parallel}` : ""), short: (levels.length > 1 ? `${k.case_name}\n@并发${lv.parallel}` : k.case_name) }));
  });
  const rows = flat.map(f => {
    const m = f.m; const sla = m.sla;
    const verdict = !sla ? h("span", { class: "muted" }, "—") : h("span", { class: "badge " + (sla.pass ? "ok" : "bad") , title: (sla.reasons || []).join("；") }, sla.pass ? "PASS" : "FAIL");
    return h("tr", {},
      h("td", {}, h("div", { class: "name" }, f.label)),
      h("td", { class: "num" }, num(m.input_tokens_avg, 0)),
      h("td", { class: "num" }, num(f.parallel, 0)),
      h("td", { class: "num" }, num(m.ttft_avg_ms, 0, " ms")),
      h("td", { class: "num" }, num(m.ttft_p90_ms, 0, " ms")),
      h("td", { class: "num" }, num(m.ttft_p95_ms, 0, " ms")),
      h("td", { class: "num" }, num(m.tpot_avg_ms, 2, " ms")),
      h("td", { class: "num" }, num(m.tpot_p90_ms, 2, " ms")),
      h("td", { class: "num" }, num(m.output_tput, 1)),
      h("td", { class: "num" }, num(m.output_tput_per_card, 1)),
      h("td", { class: "num" }, num(m.total_tput, 1)),
      h("td", { class: "num" }, num(m.total_tput_per_card, 1)),
      h("td", { class: "num" }, num(m.kv_hit_rate, 1, "%")),
      h("td", { class: "num" }, h("span", { class: "badge " + (m.success_rate >= 99.99 ? "ok" : "bad") + " plain" }, num(m.success_rate, 2, "%"))),
      h("td", {}, verdict, sla && sla.enabled === false ? h("span", { class: "badge plain", style: { marginLeft: "6px" } }, "仅成功率") : null));
  });
  const card = h("div", { class: "card" },
    h("h2", {}, icon("target"), "性能结果 ", h("span", { class: "sub" },
      isPD ? `PD 分离：总卡数 ${m0.cards}（P${m0.p_cards || "?"}+D${m0.d_cards || "?"}）· 单卡总吞吐 ÷ 总卡数 · 单卡输出 ÷ D 卡数${m0.d_cards ? "" : "（未填 D 卡数，暂 ÷ 总卡数）"} · 成功率必须 100%`
           : `混部：总卡数 ${m0.cards} · 单卡吞吐 = 总吞吐 ÷ 卡数 · 成功率必须 100%`)),
    h("div", { class: "table-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, cols.map(x => h("th", {}, x)))), h("tbody", {}, rows))));

  // charts
  const g1 = barChart(flat.map(f => ({ label: f.short, value: f.m.output_tput || 0 })), "输出吞吐 (tok/s)", "#22d3ee");
  const g2 = barChart(flat.map(f => ({ label: f.short, value: f.m.ttft_p90_ms || 0 })), "P90 TTFT (ms)", "#8b5cf6");
  card.append(h("div", { class: "grid two", style: { marginTop: "16px" } },
    h("div", { class: "card" }, h("h2", {}, "吞吐对比"), g1),
    h("div", { class: "card" }, h("h2", {}, "P90 TTFT 对比"), g2)));

  // per-case detail: peak verdict + per-level metric grids
  perf.forEach(k => {
    const m = k.metrics;
    const levels = perfLevels(k);
    const head = h("h2", {}, k.case_name);
    if (m.levels && m.peak_enabled !== false) {
      head.append(h("span", { class: "badge " + (m.peak_pass ? "ok" : "bad"), style: { marginLeft: "8px" } },
        m.peak_pass ? `最大达标并发 ${m.peak_parallel}` : "无达标档位"));
      if (m.target_input_tokens) head.append(h("span", { class: "badge plain", style: { marginLeft: "8px" } },
        `目标输入 ${m.target_input_tokens} tok / 实测 ${num(m.input_tokens_avg, 0)} tok`));
      if (m.prefix_enabled) head.append(h("span", { class: "badge purple plain", style: { marginLeft: "8px" } },
        `前缀 ${m.prefix_ratio}% × ${m.prefix_count}`));
      if (m.sla && m.sla.enabled && (m.sla.ttft_ms || m.sla.tpot_ms)) {
        const L = { avg: "avg", p50: "P50", p90: "P90", p95: "P95", p99: "P99" };
        const t = [];
        if (m.sla.ttft_ms) t.push(`${L[m.sla.ttft_metric] || "P90"} TTFT≤${m.sla.ttft_ms}ms`);
        if (m.sla.tpot_ms) t.push(`${L[m.sla.tpot_metric] || "P90"} TPOT≤${m.sla.tpot_ms}ms`);
        head.append(h("span", { class: "badge info plain", style: { marginLeft: "8px" } }, "SLA " + t.join(" / ")));
      }
      if (m.stopped_reason) head.append(h("span", { class: "badge warn", style: { marginLeft: "8px" } }, m.stopped_reason));
    } else if (m.levels) {
      head.append(h("span", { class: "badge plain", style: { marginLeft: "8px" } }, "阶梯压测（不摸高）· 仅按成功率判定"));
    }
    const block = h("div", { style: { marginTop: "16px" } }, head);
    if (m.warmup) block.append(h("div", { class: "small muted", style: { marginBottom: "6px" } },
      `前缀预热：成功率 ${m.warmup.success_rate}% · 平均 TTFT ${num(m.warmup.ttft_avg_ms, 0)}ms · KV命中 ${num(m.warmup.kv_hit_rate, 1)}%`));
    levels.forEach(lv => {
      const mm = lv.metrics;
      if (levels.length > 1) block.append(h("div", { class: "small", style: { margin: "10px 0 4px", color: "var(--text-2)", fontWeight: 600 } },
        `并发 ${lv.parallel} · 请求数 ${lv.number == null ? "—" : lv.number}` + (mm.sla && !mm.sla.pass ? " · " + mm.sla.reasons.join("；") : "")));
      block.append(h("div", { class: "metric-grid" },
        metric("成功/总数", `${mm.success}/${mm.total}`, ""),
        metric("平均 TTFT", num(mm.ttft_avg_ms, 0), "ms"), metric("P50 TTFT", num(mm.ttft_p50_ms, 0), "ms"),
        metric("P90 TTFT", num(mm.ttft_p90_ms, 0), "ms"),
        metric("P95 TTFT", num(mm.ttft_p95_ms, 0), "ms"), metric("P99 TTFT", num(mm.ttft_p99_ms, 0), "ms"),
        metric("平均 TPOT", num(mm.tpot_avg_ms, 2), "ms"), metric("P50 TPOT", num(mm.tpot_p50_ms, 2), "ms"),
        metric("P90 TPOT", num(mm.tpot_p90_ms, 2), "ms"),
        metric("P95 TPOT", num(mm.tpot_p95_ms, 2), "ms"), metric("P99 TPOT", num(mm.tpot_p99_ms, 2), "ms"),
        metric("ITL", num(mm.itl_avg_ms, 2), "ms"),
        metric("输出吞吐", num(mm.output_tput, 1), "tok/s"), metric("总吞吐", num(mm.total_tput, 1), "tok/s"),
        metric(outCol, num(mm.output_tput_per_card, 1), "tok/s"), metric(totCol, num(mm.total_tput_per_card, 1), "tok/s"),
        metric("平均输入", num(mm.input_tokens_avg, 0), "tok"), metric("平均输出", num(mm.output_tokens_avg, 0), "tok"),
        metric("KV 命中率", num(mm.kv_hit_rate, 1), "%"), metric("投机接受率", mm.accept_rate == null ? "—" : (mm.accept_rate * 100).toFixed(1), "%")));
    });
    block.append(h("details", { style: { marginTop: "10px" } }, h("summary", {}, "原始 summary JSON"),
      h("div", { class: "code", style: { marginTop: "8px" } }, JSON.stringify(m.raw_summary, null, 2))));
    card.append(block);
  });
  return card;
}

function warmResultsCard(warm) {
  const rows = warm.map(k => {
    const m = k.metrics;
    return h("tr", {}, h("td", {}, k.case_name), h("td", { class: "num" }, num(m.concurrency, 0)),
      h("td", { class: "num" }, num(m.total, 0)),
      h("td", { class: "num" }, h("span", { class: "badge " + (m.success_rate >= 99.99 ? "ok" : "bad") + " plain" }, num(m.success_rate, 2, "%"))),
      h("td", { class: "num" }, num(m.ttft_avg_ms, 0, " ms")), h("td", { class: "num" }, num(m.output_tput, 1)),
      h("td", { class: "num" }, num(m.kv_hit_rate, 1, "%")));
  });
  return h("div", { class: "card" }, h("h2", {}, icon("zap"), "预热结果 ", h("span", { class: "sub" }, "A5 hixl / 前缀预热 · 成功率必须 100%")),
    h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, ["用例", "并发", "请求数", "成功率", "平均 TTFT", "输出吞吐 tok/s", "KV命中"].map(x => h("th", {}, x)))),
      h("tbody", {}, rows))));
}

function metric(label, value, unit) {
  return h("div", { class: "metric" }, h("div", { class: "l" }, label), h("div", { class: "v" }, value, unit ? h("small", {}, " " + unit) : null));
}

function accResultsCard(acc) {
  const rows = [];
  acc.forEach(k => {
    const rounds = k.metrics.rounds || 1;
    (k.metrics.results || []).forEach(r => {
      let sc = "—";
      if (r.score != null) sc = (typeof r.score === "number" ? (r.unit === "%" ? r.score.toFixed(1) + "%" : r.score.toFixed(4)) : r.score);
      if (rounds > 1 && Array.isArray(r.scores)) {
        sc = h("span", {}, (r.unit === "%" ? r.score.toFixed(1) + "%" : r.score.toFixed(4)),
          h("span", { class: "muted small", style: { marginLeft: "6px" } }, `±${r.std}`),
          h("div", { class: "small muted" }, `各轮: ${r.scores.map(s => s + (r.unit === "%" ? "%" : "")).join(" / ")}`));
      }
      const numTxt = (r.num_correct != null ? r.num_correct + " / " : "") + (r.num == null ? "—" : r.num);
      rows.push(h("tr", {}, h("td", {}, k.case_name), h("td", {}, r.dataset),
        h("td", { class: "num" }, sc), h("td", { class: "num" }, numTxt)));
    });
    const notes = [].concat(
      (k.status === "failed" || k.status === "cancelled") ? [`用例未完成(${k.status})`] : [],
      k.metrics.partial ? ["部分轮次未完成"] : [],
      k.metrics.warnings || []);
    if (notes.length) rows.push(h("tr", {}, h("td", { colspan: "4", class: "muted small" }, "⚠ " + notes.join("；"))));
  });
  const multi = acc.some(k => (k.metrics.rounds || 1) > 1);
  return h("div", { class: "card" }, h("h2", {}, icon("target"), "精度结果",
    multi ? h("span", { class: "sub" }, "多轮：得分 = 各轮均值 ± 样本标准差") : ""),
    h("div", { class: "table-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["用例", "数据集", "得分", "正确/题数"].map(x => h("th", {}, x)))), h("tbody", {}, rows))));
}

function barChart(items, title, color) {
  const W = 520, H = 236, pad = { l: 44, r: 12, t: 14, b: 58 };
  const max = Math.max(1, ...items.map(i => i.value));
  const bw = (W - pad.l - pad.r) / Math.max(1, items.length) * 0.6;
  const gap = (W - pad.l - pad.r) / Math.max(1, items.length);
  const svgns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("class", "chart");
  const axis = document.createElementNS(svgns, "line");
  axis.setAttribute("x1", pad.l); axis.setAttribute("y1", H - pad.b); axis.setAttribute("x2", W - pad.r); axis.setAttribute("y2", H - pad.b);
  axis.setAttribute("stroke", "var(--border-2)"); svg.append(axis);
  for (let i = 0; i <= 4; i++) {
    const y = pad.t + (H - pad.t - pad.b) * i / 4;
    const ln = document.createElementNS(svgns, "line");
    ln.setAttribute("x1", pad.l); ln.setAttribute("y1", y); ln.setAttribute("x2", W - pad.r); ln.setAttribute("y2", y);
    ln.setAttribute("stroke", "var(--border)"); ln.setAttribute("stroke-dasharray", "3 4"); svg.append(ln);
    const tx = document.createElementNS(svgns, "text");
    tx.setAttribute("x", pad.l - 6); tx.setAttribute("y", y + 3); tx.setAttribute("text-anchor", "end");
    tx.setAttribute("fill", "var(--muted)"); tx.setAttribute("font-size", "9");
    tx.textContent = compact(max * (1 - i / 4)); svg.append(tx);
  }
  items.forEach((it, i) => {
    const hgt = (H - pad.t - pad.b) * (it.value / max);
    const x = pad.l + gap * i + (gap - bw) / 2;
    const y = H - pad.b - hgt;
    const rect = document.createElementNS(svgns, "rect");
    rect.setAttribute("x", x); rect.setAttribute("y", y); rect.setAttribute("width", bw); rect.setAttribute("height", Math.max(0, hgt));
    rect.setAttribute("rx", 4); rect.setAttribute("fill", color); rect.setAttribute("opacity", "0.85"); svg.append(rect);
    const vt = document.createElementNS(svgns, "text");
    vt.setAttribute("x", x + bw / 2); vt.setAttribute("y", y - 4); vt.setAttribute("text-anchor", "middle");
    vt.setAttribute("fill", "var(--text)"); vt.setAttribute("font-size", "9"); vt.textContent = compact(it.value); svg.append(vt);
    const lt = document.createElementNS(svgns, "text");
    lt.setAttribute("x", x + bw / 2); lt.setAttribute("y", H - pad.b + 14); lt.setAttribute("text-anchor", "middle");
    lt.setAttribute("fill", "var(--muted)"); lt.setAttribute("font-size", "9");
    const parts = String(it.label).split("\n");
    parts.forEach((part, pi) => {
      const ts = document.createElementNS(svgns, "tspan");
      ts.setAttribute("x", x + bw / 2); ts.setAttribute("dy", pi === 0 ? 0 : 11);
      ts.textContent = part.length > 14 ? part.slice(0, 13) + "…" : part;
      lt.append(ts);
    });
    svg.append(lt);
  });
  return svg;
}
function compact(v) {
  if (v >= 1000) return (v / 1000).toFixed(1) + "k";
  if (v >= 10) return v.toFixed(0);
  return v.toFixed(1);
}

async function downloadLog(rid) {
  const r = await api(`/api/runs/${rid}/log?offset=0&limit=100000`);
  const text = (r.lines || []).join("\n");
  const blob = new Blob([text], { type: "text/plain" });
  const a = h("a", { href: URL.createObjectURL(blob), download: `run_${rid}.log` });
  a.click();
}
async function openReport(rid) {
  try {
    const r = await api(`/api/runs/${rid}/report`);
    const w = window.open("", "_blank");
    w.document.write(r.html); w.document.close();
  } catch (e) { toast(e.message, "bad"); }
}

/* ---------------- modal / confirm ---------------- */
function openModal({ title, body, footer, size }) {
  closeModal();
  const root = $("#modal-root");
  const bg = h("div", { class: "modal-bg", onclick: (e) => { if (e.target === bg) closeModal(); } },
    h("div", { class: "modal " + (size === "sm" ? "sm" : size === "lg" ? "" : "") },
      h("header", {}, h("h3", {}, title), h("button", { class: "btn sm icon", onclick: closeModal }, icon("x"))),
      h("div", { class: "body" }, body),
      footer ? h("footer", {}, ...footer) : null));
  root.append(bg);
  setTimeout(() => { const i = bg.querySelector("input,select,textarea"); if (i) i.focus(); }, 40);
}
function closeModal() { $("#modal-root").innerHTML = ""; }
function confirmDelete(kind, id, name, after) {
  const body = h("div", {}, h("p", {}, `确定要删除 ${kind} 「${name}」吗？此操作不可恢复。`));
  openModal({
    title: "确认删除", body, size: "sm",
    footer: [h("button", { class: "btn", onclick: closeModal }, "取消"),
      h("button", { class: "btn danger", onclick: async () => {
        try { await api(`/api/${kind}s/${id}`, { method: "DELETE" }); closeModal(); toast("已删除", "ok"); route(); } catch (e) { toast(e.message, "bad"); }
      } }, "删除")]
  });
}

/* ---------------- theme ---------------- */
function applyTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  localStorage.setItem("llmtest-theme", t);
  const b = $("#themeBtn"); b.innerHTML = ""; b.append(icon(t === "dark" ? "sun" : "moon"));
}
$("#themeBtn").addEventListener("click", () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"));

/* ---------------- boot ---------------- */
buildNav();
applyTheme(localStorage.getItem("llmtest-theme") || "dark");
window.addEventListener("hashchange", route);
route();
setInterval(() => { if ((location.hash || "#/") === "#/") { /* keep dashboard fresh */ } }, 15000);
