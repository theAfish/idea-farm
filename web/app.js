const $ = (id) => document.getElementById(id),
  page = $("page"),
  dialog = $("dialog");
const icons = {
  home: "M3 9l9-6 9 6v12H3z M9 21v-7h6v7 M10 9h4",
  clock: "M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2",
  book: "M12 6Q6 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  plus: "M12 5v14M5 12h14",
  x: "M5 5l14 14M5 19L19 5",
  play: "M6 4l13 8-13 8z",
  right: "M4 12h15m-6-6 6 6-6 6",
  back: "M20 12H5m6-6-6 6 6 6",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5",
  sprout: "M12 21v-7Q3 14 3 5q9 0 9 9M12 11Q12 3 21 3q0 8-9 8M5 21h14",
  archive: "M3 4h18v5H3zM5 9v11h14V9M10 13h4",
  molecule: "M12 2l8.7 5v10L12 22l-8.7-5V7zM12 22V12l8.7-5M12 12 3.3 7M7 9V17l5 3",
  batch: "M3 5h9M3 11h7M3 17h7M14 9l7 5-7 5z",
  chart: "M3 4v16h18M7 15l4-5 3 2 6-7",
  layers: "M2 8l10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5",
  folder: "M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v10H2zM2 10h20",
  settings: "M4 7h4m4 0h8M4 17h9m4 0h3M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  upload: "M12 16V3M6 9l6-6 6 6M4 15v5h16v-5",
  code: "M7 6l-6 6 6 6M17 6l6 6-6 6M14 3l-4 18",
  check: "M4 13l5 5L20 6",
};
const icon = (k) =>
  `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[k]}"/></svg>`;
const h = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (y) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[y],
  );
const fmt = (n) =>
  typeof n === "number"
    ? n.toLocaleString("en-US", { maximumFractionDigits: 4 })
    : typeof n === "object" && n !== null
      ? JSON.stringify(n)
      : String(n ?? "—");
const val = (n) => h(fmt(n)),
  date = (t) => new Date(t * 1000).toLocaleString("zh-CN", { hour12: false }),
  tag = (s, c = "") => `<span class="tag ${c}">${h(s)}</span>`;
const btn = (id, label, ic = "", cl = "", v = "") =>
  `<button type="button" data-do="${id}" data-v="${h(v)}" class="${cl}" aria-label="${h(label || id)}">${ic ? icon(ic) : ""}${h(label)}</button>`;
const stat = (name, n, unit = "", note = "") =>
  `<div class="stat"><div class="muted">${h(name)}</div><strong>${val(n)}<em>${h(unit)}</em></strong>${note ? `<small>${h(note)}</small>` : ""}</div>`;
const opts = (pairs, v) =>
  pairs
    .map(
      ([k, label]) =>
        `<option value="${h(k)}" ${String(k) === String(v) ? "selected" : ""}>${h(label)}</option>`,
    )
    .join("");
const empty = (title, note, extra = "") =>
  `<div class="empty"><div class="symbol">${icon("sprout")}</div><h3>${title}</h3>${note}<div>${extra}</div></div>`;
const txt = (id, label, v = "", type = "text", more = "") =>
  `<label class="label" for="${id}">${label}</label><input id="${id}" type="${type}" value="${h(v)}" ${more}>`;
const area = (id, label, v, rows = 3, extra = "") =>
  `<label class="label" for="${id}">${label}</label><textarea id="${id}" rows="${rows}" ${extra}>${h(v)}</textarea>`;
const modal = (title, body, foot = "", wide = false) => {
  dialog.className = wide ? "wide" : "";
  dialog.innerHTML = `<div class="row"><h2>${h(title)}</h2>${btn("close", "", "x", "flat close")}</div>${body}<div id="error" class="error"></div>${foot ? `<div class="foot">${btn("close", "取消")}${foot}</div>` : ""}`;
  if (!dialog.open) dialog.showModal();
};
let state = { fields: [] },
  route,
  f,
  tab,
  timer,
  seq = 0,
  stageFilter = "all",
  metric = "",
  dirty = false,
  config,
  query = "",
  filter = "all",
  busy = 0;
function notify(s) {
  clearTimeout(timer);
  $("toast").textContent = s;
  timer = setTimeout(() => ($("toast").textContent = ""), 3800);
}
function error(e) {
  if (dialog.open && $("error")) $("error").textContent = e.message;
  else notify(e.message);
}
async function api(action, data = {}, headers = {}) {
  const res = await fetch("/" + action, {
    method: "POST",
    headers: { "X-Idea-Farm": "local", ...headers },
    body: data instanceof File ? data : JSON.stringify(data),
  });
  if (!res.ok) throw Error("连接失败，请检查本机管理服务");
  const j = await res.json();
  if (j.error) throw Error(j.error);
  return j.value;
}
function status(x) {
  const a = x.active;
  if (a && a.state !== "finished") return a.state === "running" ? "运行中" : "排队中";
  if (x.mcp) return x.runs.some((r) => r.status === "running") ? "实验中 · MCP" : "MCP 已连接";
  if (x.archive) return "只读档案";
  if (x.jobs[0]?.status === "failed") return "运行失败";
  if (x.task.approved) return "已封存";
  return "草稿";
}
const badge = (x) =>
  tag(status(x), x.archive ? "" : x.active || x.mcp ? "green" : status(x) === "运行失败" ? "red" : "amber");
const completed = (x) => x.runs.filter((r) => r.status === "done");
const logo = (x) =>
  `<div class="symbol ${x.archive ? "archive" : ""}">${icon(x.archive ? "molecule" : "sprout")}</div>`;
const progress = (x) =>
  x.active
    ? `<div class="track"><div style="width:${(100 * (x.active.round - (x.active.state === "running" ? 1 : 0))) / x.active.total}%"></div></div><small>${x.paused ? "本轮后暂停 · " : ""}${h(modes[x.active.mode])} · 第 ${x.active.round} / ${x.active.total} 轮</small>`
    : "";
const hi = (x) => x.runs.find((r) => r.id === x.highlight) || completed(x).at(-1);
const modes = {
  doctor: "环境自检",
  "check-isolation": "Agent 隔离自检",
  auto: "自动演化 · 托管 Agent",
  "test-queue": "离线实验",
};
function fieldCard(x) {
  let r = hi(x),
    m = r?.metrics || {},
    n = completed(x).length;
  return `<article class="card field" data-do="open" data-v="${x.id}" tabindex="0">
 <div class="row"><div class="cell">${logo(x)}<div><div class="flex"><h2>${h(x.name)}</h2>${badge(x)}</div><div class="muted">${h(x.task.goal || "还没设置研究目标")}</div></div></div>
 ${btn("open", x.archive ? "查看演化" : "进入研究田", "right", "flat link", x.id)}</div>
 ${progress(x)}
 <div class="stats">${
   x.archive
     ? stat("培养批次", x.stages.length, "批") +
       stat("完整评测", n, "份") +
       stat("能量 MAE", m["能量 MAE"], "meV/atom") +
       stat("力 MAE", m["力 MAE"], "meV/Å")
     : stat("当前阶段", x.task.stage.title) +
       stat("完整评测", n, "份") +
       stat("研究指标", Object.keys(x.task.metrics).length, "项") +
       stat("数据与参考", x.files.length, "份")
 }</div>
 <div class="fieldFoot row"><span>${r ? `<span class="pill">${x.highlight === r.id ? "送测版本" : "最近完成"}</span>　<span class="mono">${h(r.id)}</span>` : "等待首次实验"}</span>
 <span>${x.archive ? `${val(r?.steps)} 步 · ${x.runs.length - n} 次未完成` : x.jobs.length ? date(x.jobs[0].start) : "尚未运行"}</span></div></article>`;
}
function fields() {
  const list = state.fields.filter(
    (x) =>
      (filter === "all" ||
        (filter === "archive" ? x.archive : filter === "live" ? x.active || x.mcp : !x.archive)) &&
      (x.name + " " + x.task.goal).toLowerCase().includes(query.toLowerCase()),
  );
  $("fields").innerHTML =
    (list.length
      ? list.map(fieldCard).join("")
      : empty(
          state.fields.length ? "没有匹配的研究田" : "开辟第一块研究田",
          "从一个问题开始，目标和评测方式都由你决定。",
        )) + btn("new", "新建研究田", "plus", "add");
}
function home() {
  const created = state.fields.filter((x) => !x.archive);
  page.innerHTML = `<section class="hero"><div class="eyebrow">IDEA FARM</div><h1>我的农场</h1><p><span><strong>${state.fields.length}</strong> 块研究田</span><span><strong>${created.filter((x) => x.active?.state === "running" || (x.mcp && x.runs.some((r) => r.status === "running"))).length}</strong> 运行中</span><span><strong>${state.fields.reduce((s, x) => s + completed(x).length, 0)}</strong> 份评测</span></p>
 <div class="flex">${btn("new", "新建研究田", "plus", "primary")}${btn("batch", "批量运行", "batch")}</div></section>
 <div class="bar"><h2>研究田<span>${state.fields.length}</span></h2><div class="tools"><div class="search">${icon("search")}<input id="search" placeholder="搜索研究田" value="${h(query)}"></div>
 <select id="filter" aria-label="状态筛选">${opts(
   [
     ["all", "全部状态"],
     ["manage", "可管理"],
     ["live", "批次中"],
     ["archive", "只读档案"],
   ],
   filter,
 )}</select></div></div><div id="fields"></div>
 <footer>${icon("check")} 所有研究记录保存在本机 · 每 5 秒自动同步</footer>`;
  fields();
}
function chart(rs, key, reference) {
  const values = rs.map((r, i) => ({ id: r.id, y: r.metrics[key], i })).filter((p) => Number.isFinite(p.y));
  if (!values.length) return "";
  let all = values.map((p) => p.y),
    ref = reference?.metrics[key];
  if (Number.isFinite(ref)) all.push(ref);
  const lo = Math.min(...all),
    hi = Math.max(...all),
    log = lo > 0 && hi / lo > 15,
    scale = (v) => (log ? Math.log(v) : v),
    min = scale(lo),
    max = scale(hi);
  const X = (i) => 72 + (858 * i) / Math.max(1, rs.length - 1),
    Y = (v) => (max === min ? 98 : 176 - (149 * (scale(v) - min)) / (max - min));
  const grid = (min === max ? [0] : [0, 0.25, 0.5, 0.75, 1])
    .map((t) => {
      let v = min + (max - min) * t;
      if (log) v = Math.exp(v);
      return `<path d="M72 ${Y(v)}H942" stroke="#e1e9df"/><text x="64" y="${Y(v) + 4}" text-anchor="end">${Number(v.toPrecision(4))}</text>`;
    })
    .join("");
  return `<div class="plot"><svg class="chart" viewBox="0 0 970 212" font-size="12" fill="#63796c">${grid}
 <path d="M${values.map((p) => X(p.i) + " " + Y(p.y)).join(" L")}" fill="none" stroke="#388969" stroke-width="2.2"/>
 ${Number.isFinite(ref) ? `<path d="M72 ${Y(ref)}H942" fill="none" stroke="#c67f2e" stroke-width="1.6" stroke-dasharray="6 5"/>` : ""}
 ${values.map((p) => `<circle class="dot" data-do="run" data-v="${h(p.id)}" cx="${X(p.i)}" cy="${Y(p.y)}" r="${p.id === f.highlight ? 6 : 4.2}" fill="${p.id === f.highlight ? "#cf802b" : "#277e59"}"><title>${h(p.id)} · ${val(p.y)}</title></circle>`).join("")}
 ${rs.map((r, i) => (i % Math.ceil(rs.length / 9) === 0 ? `<text x="${X(i)}" y="202" text-anchor="middle">#${i + 1}</text>` : "")).join("")}</svg></div>
 <div class="row hint"><span>按本页完整评测的完成顺序 · ${log ? "纵轴为对数刻度 · " : ""}点击数据点查看详情</span>${Number.isFinite(ref) ? `<span style="color:#a96220">┄ ${h(reference.name)}　${val(ref)}</span>` : ""}</div>`;
}
const stageName = (i) => f.stages.find((s) => s.id === i)?.title || "未归类";
function results() {
  const rs = f.runs.filter((r) => stageFilter === "all" || String(r.stage) === stageFilter);
  const done = rs.filter((r) => r.status === "done");
  const keys = [...new Set(done.flatMap((r) => Object.keys(r.metrics)))];
  if (!keys.includes(metric)) metric = keys[0];
  const pick = done.find((r) => r.id === f.highlight) || done.at(-1);
  const vs = pick?.metrics || {};
  const names = Object.keys(vs)
    .filter((k) => !f.archive || !["维里 MAE", "力 P95"].includes(k))
    .slice(0, 4);
  const unit = (k) => (f.archive ? (k === "dev20" || k === "cell512" ? "×" : f.task.metrics[k]) : "");
  const label = (k) => (f.archive && ["dev20", "cell512"].includes(k) ? f.task.metrics[k] : k);
  const order = new Map(done.map((r, i) => [r.id, i + 1]));
  const showGraph = done.length && (stageFilter !== "all" || f.archive || f.stages.length === 1);
  return `<div class="row"><h2>实验结果</h2><select id="stageFilter" aria-label="阶段">${opts([["all", f.archive ? "全部批次" : "全部阶段"], ...f.stages.map((s) => [s.id, s.title])], stageFilter)}</select></div>
 ${
   pick
     ? `<div class="top flex">${tag(pick.id === f.highlight ? "送测版本" : "最近评测", "green")}<button class="flat link mono" data-do="run" data-v="${h(pick.id)}">${h(pick.id)} ${icon("right")}</button>${pick.steps ? `<small>${val(pick.steps)} 步</small>` : ""}</div>
 <div class="stats" style="margin-top:8px">${names.map((k) => stat(label(k), vs[k], unit(k))).join("")}</div>`
     : ""
 }
 ${f.archive ? `<div class="notice">${val(f.reference.frames)} 帧蒸馏开发集 · 10 类结构等权。加速比以 ${h(f.reference.name)} 为参考。含复评，未进行独立 DFT 盲测。</div>` : ""}
 ${
   showGraph && keys.length
     ? `<section class="card top"><div class="row"><h3>指标变化</h3><select id="metric" aria-label="选择指标">${opts(
         keys.map((k) => [k, label(k) + " " + unit(k)]),
         metric,
       )}</select></div>${chart(done, metric, f.reference) || '<p class="muted pad">该指标为非数值结果，请查看单次详情。</p>'}</section>`
     : ""
 }
 ${!showGraph && done.length ? '<div class="notice">不同阶段的评测口径可能变化。选择一个阶段后查看指标曲线。</div>' : ""}
 <section class="card top"><div class="row"><h3>各代记录 · ${rs.length}</h3><small>完成 ${done.length}　未完成 ${rs.length - done.length}</small></div>
 ${
   !rs.length
     ? empty(
         "还没有实验结果",
         "完成评测后，这里会显示每次提交的指标和演化曲线。",
         btn("tab", "查看阶段设置", "settings", "mini", "settings"),
       )
     : `<div class="scroll"><table><thead><tr><th>序号</th><th>运行名</th><th>阶段</th><th>状态</th>${keys
         .slice(0, 4)
         .map((k) => `<th>${h(k)}</th>`)
         .join("")}<th></th></tr></thead>
 <tbody>${[...rs]
   .reverse()
   .map(
     (r) =>
       `<tr data-do="run" data-v="${h(r.id)}" class="${r.id === f.highlight ? "chosen" : ""}"><td>${order.get(r.id) || "—"}</td><td class="mono">${h(r.id)} ${r.id === f.highlight ? tag("送测", "green") : ""}</td><td>${h(stageName(r.stage))}</td><td>${r.status === "done" ? tag(r.verified ? "等价检查通过" : "已完成", "green") : tag({ failed: "失败", running: "运行中" }[r.status] || "未完成", r.status === "failed" ? "red" : "amber") + (r.step ? " · " + val(r.step) + " 步" : "")}</td>${keys
         .slice(0, 4)
         .map((k) => `<td>${val(r.metrics[k])}</td>`)
         .join("")}<td>${icon("right")}</td></tr>`,
   )
   .join("")}</tbody></table></div>`
 }</section>`;
}

function stages() {
  return `<div class="row"><h2>${f.archive ? "历史批次" : "培养阶段"}</h2>${f.archive ? "" : btn("next", "新增阶段", "plus", "primary")}</div>
 <p class="muted pad">${f.archive ? "四批原始记录只读展示，复评保留为独立记录。" : "阶段之间保留历史与已添加的资料。新阶段可以自由探索，也能选一代作为起点，锁定允许改动的范围。"}</p>
 ${[...f.stages]
   .reverse()
   .map((s) => {
     const rs = f.runs.filter((r) => r.stage === s.id),
       current = s.id === f.task.stage.id && !f.archive;
     return `<section class="card stage ${current ? "current" : ""}"><div class="row"><div class="flex"><span class="symbol">${String(s.id).padStart(2, "0")}</span><h3>${h(s.title)}</h3>${tag(current ? "当前阶段" : f.archive ? "只读" : "已封存", current ? "green" : "")}${s.locked ? tag("文件锁定 + 等价检查", "amber") : ""}</div><div class="flex">${f.archive ? "" : btn("protocol", "阶段协议", "book", "mini", s.id)}${btn("byStage", "查看结果", "right", "mini", s.id)}</div></div>
 <p class="pad break">${h(s.goal || "尚未填写目标")}</p><div class="metrics">${Object.keys(s.metrics)
   .map((k) => tag(k))
   .join("")}</div>
 <div class="line muted">${rs.filter((r) => r.status === "done").length} / ${rs.length} 次完成 ${s.base ? " · 起点 " + h(s.base) : ""} ${s.locked ? " · 允许修改 " + h(s.editable.join("、")) : ""}</div></section>`;
   })
   .join("")}`;
}
function details(r) {
  let ks = Object.keys(r.metrics);
  modal(
    r.id,
    `<div class="flex pad">${tag(stageName(r.stage))}${tag(r.status === "done" ? "已完成" : r.status === "failed" ? "失败" : r.status === "running" ? "运行中" : "未完成", r.status === "done" ? "green" : "amber")}${r.verified ? tag("已通过本阶段等价检查", "green") : ""} <small>${date(r.time)}</small></div>
 <p class="muted">方案　${h(r.idea || "—")}　${r.base ? "起点　" + h(r.base) : ""}　${r.steps ? val(r.steps) + " 步" : ""}</p>
 ${r.error ? `<pre>${h(r.error)}</pre>` : ""}<p class="pad wrap">${h(r.hypothesis || "没有记录假设")}</p>
 <div class="scroll"><table><thead><tr><th>指标</th><th>本次结果</th><th>${f.archive ? "参考值" : "判定说明"}</th></tr></thead><tbody>${ks.map((k) => `<tr><td>${h(k)}</td><td class="long">${val(r.metrics[k])}</td><td class="long">${f.archive ? val(f.reference.metrics[k] ?? 1) : h(f.stages.find((s) => s.id === r.stage)?.metrics[k])}</td></tr>`).join("")}</tbody></table></div>
 ${r.passed === undefined || r.passed === null ? "" : `<div class="notice ${r.passed ? "" : "warn"}">${r.passed ? "已通过开发集全部筛选条件" : "未通过项　" + h(r.failed.join("、"))}</div>`}
 ${
   r.families && Object.keys(r.families).length
     ? `<h3 class="top">分体系表现</h3><small>能量与维里使用 meV/atom，力使用 meV/Å</small><div class="scroll"><table><thead><tr><th>结构</th>${ks
         .slice(0, 4)
         .map((k) => `<th>${h(k)}</th>`)
         .join("")}</tr></thead><tbody>${Object.entries(r.families)
         .map(
           ([k, v]) =>
             `<tr><td>${h(k)}</td>${ks
               .slice(0, 4)
               .map((m) => `<td>${val(v[m])}</td>`)
               .join("")}</tr>`,
         )
         .join("")}</tbody></table></div>`
     : ""
 }
 ${!f.archive && r.status === "done" && f.task.approved ? `<div class="foot">${btn("next", "从这一代开启新阶段", "layers", "primary", r.id)}</div>` : ""}`,
    "",
    true,
  );
}
function metricRow(k = "", v = "") {
  return `<div class="metric"><input aria-label="指标名称" placeholder="指标名称" maxlength="100" value="${h(k)}"><input aria-label="判定规则" placeholder="含义、单位与判定规则" value="${h(v)}">${btn("remove", "", "x", "flat")}</div>`;
}
function settings() {
  const t = config.task,
    s = t.stage,
    locked = t.approved || f.active;
  return `<div class="row"><h2>阶段设置</h2>${locked ? btn("next", "新增阶段", "plus", "primary") : btn("save", "保存设置", "check", "primary")}</div>
 <div class="notice ${locked ? "warn" : ""}">${locked ? "当前协议只读。如需调整目标、指标或评测程序，请开启新阶段。" : "先保存研究目标与评测方法。运行实验时需明确批准，首次批准会封存本阶段的协议。"}</div>
 <fieldset class="card" style="min-width:0" ${locked ? "disabled" : ""}>
 <h3>目标与指标</h3>
 ${txt("stageTitle", "阶段名称", s.title)}${area("goal", "研究目标", t.goal, 3, 'placeholder="在这一阶段，你希望解决什么问题？"')}
 <div class="row pad"><b>评测指标</b>${btn("addMetric", "添加指标", "plus", "mini")}</div>
 <div id="metrics">${
   Object.keys(t.metrics).length
     ? Object.entries(t.metrics)
         .map(([k, v]) => metricRow(k, v))
         .join("")
     : metricRow()
 }</div>
 ${area("constraints", "额外约束（每行一项）", t.constraints.join("\n"), 2)}
 <div class="line"><h3>计算预算</h3><div class="in">${txt("budget", "每轮最多提交次数", t.max_jobs, "number", "min=1 max=10000")}${txt("seconds", "每次作业超时（秒）", t.job_seconds, "number", "min=1 max=604800")}</div>
 <label class="flex top"><input type="checkbox" id="gpu" ${t.gpu ? "checked" : ""}>使用本机 WSL GPU · 同批 GPU 田依次运行</label></div>
 <div class="line"><div class="row"><h3>评测程序</h3><label class="link" style="cursor:pointer">导入 .py<input hidden type="file" accept=".py" id="loadCode"></label></div>
 <p class="muted pad">在离线进程实现 evaluate(candidate, output, task)，返回含 metrics 字典的对象。使用 /project/data 和 /project/references 读取本田资料。指标的计算与判定由程序负责。</p>
 ${s.locked ? `<div class="notice warn">起点 ${h(s.base)} · 只允许修改 ${h(s.editable.join("、"))}。还需实现 verify(reference, candidate, output, task)，检查原实现与新实现，只有返回 True 才继续评测。</div>` : ""}
 ${area("code", "engine/evaluate.py", config.code, 12, 'class="code" spellcheck="false"')}</div>
 ${locked ? "" : `<div class="foot">${btn("save", "保存设置", "check", "primary")}</div>`}
 </fieldset>`;
}
const size = (n) =>
  n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB";
function assets() {
  return `<div class="row"><h2>数据与参考资料</h2>${btn("info", "存储位置", "folder", "mini")}</div><div class="notice">上传的材料只放入本田，后续阶段默认继承。研究 Agent 可以读取并将内容发送到模型服务。请勿添加盲测数据、密钥或未授权资料。</div>
 <div class="layout">${["data", "references"]
   .map(
     (
       k,
       i,
     ) => `<section class="card"><h3>${i ? "参考资料" : "研究数据"}</h3><p class="muted">/project/${k}</p>
 ${!f.active && !f.task.approved ? `<label class="drop" data-kind="${k}">${icon("upload")}点击添加或拖入文件<br><small>支持多个文件 · 同名不覆盖</small><input multiple type="file" data-kind="${k}"></label>` : '<p class="pad muted">当前阶段只读。</p>'}
 ${
   f.files
     .filter((a) => a.kind === k)
     .map(
       (a) =>
         `<div class="row line"><div class="grow break">${h(a.name)}<br><small>${size(a.size)}</small></div>${f.task.approved || f.active ? "" : btn("detach", "移除", "", "flat mini", f.files.indexOf(a))}</div>`,
     )
     .join("") || '<p class="muted top">暂无文件</p>'
 }</section>`,
   )
   .join("")}</div>`;
}
function jobs(x) {
  const rows = (x ? [x] : state.fields)
    .flatMap((y) => y.jobs.map((j) => ({ ...j, field: y })))
    .sort((a, b) => b.start - a.start);
  return `<div class="row"><h2>运行记录</h2>${btn("batch", "运行批次", "batch", "primary", x?.id || "")}</div><div class="card top">${rows.map((j) => `<div class="row job"><div><div class="flex"><b>${h(j.field.name)}</b>${tag(modes[j.mode])}${j.agent ? tag(j.agent.name) : ""}${tag({ running: "进行中", ok: "已退出", failed: "失败", interrupted: "服务中断" }[j.status], j.status === "failed" ? "red" : "green")}</div><small>${date(j.start)}　·　阶段 ${j.stage}　·　第 ${j.round} / ${j.total} 轮　${j.end ? " · " + Math.round(j.end - j.start) + " 秒" : ""}</small></div>${btn("log", "查看日志", "code", "mini", j.field.id + "|" + j.id)}</div>`).join("") || empty("还没有管理台运行记录", "自检、离线实验与自动演化的日志将保存在各自的田里。")}</div>`;
}
function guide() {
  return `<h1>使用指南</h1><p class="muted pad">一块田，研究一个问题。先定义什么算进展，再让 Agent 尝试不同的路径。</p>${[
    [
      "01　开田",
      "新建研究田时只需命名。填入本阶段的目标、指标及约束，在评测程序中实现对应的计算。可直接导入自己编写的 Python 文件。",
    ],
    [
      "02　准备资料",
      "数据和参考资料会复制到本机的独立目录，研究命令只能读。也可以在本田 data/ 和 references/ 下直接准备有目录结构的资料。研究过程中可见的内容都可能进入模型上下文，隐藏测试始终放在田外。",
    ],
    [
      "03　先做自检",
      "环境自检检查 Bubblewrap 和离线工作进程，不调用模型。可在 lab/ideas/ 下放入候选目录，选择离线实验。在「研究 Agent」设置启动命令和程序包，或选择内置 Codex。隔离自检通过后，选择自动演化。外部 MCP 客户端需要自行隔离。",
    ],
    [
      "04　分批演化",
      "一轮中各田独立运行。全部退出后进入下一轮。每轮可提交多次，失败也占提交预算。暂停只阻止后续轮次，当前会话继续。运行日志和实验评测分开记录，一个会话可包含多个实验。",
    ],
    [
      "05　阶段交接",
      "进入培养阶段，选择已完成的一代作为起点。锁定模式要求候选至少拆成两个文件。只勾选允许修改的文件，其余逐字节比对，禁止新增和删除。保留架构文件、放开算子文件后，可在 verify 中比较固定输入的输出、梯度与数值容差。等价性取决于检查的覆盖程度。",
    ],
    [
      "06　理解记录",
      "代次按每次实验记录展示。复评也会保留，不把不同阶段的指标拼成一份成绩。开发记录可以指导下一轮，最终结论仍需在独立环境验证。",
    ],
  ]
    .map(([t, p]) => `<section class="card"><h3>${t}</h3><p class="pad">${p}</p></section>`)
    .join("")}${btn("info", "查看本机存储位置", "folder")}`;
}

function runModal(id) {
  if (busy) throw Error("请等待资料上传完成");
  if (state.busy) throw Error("当前已有管理台批次，请等待结束");
  const fields = state.fields.filter((x) => !x.archive);
  if (!fields.length) {
    modal(
      "批量运行",
      '<p class="pad">请先开一块研究田。只读档案不参与运行。</p>',
      btn("new", "新建研究田", "plus", "primary"),
    );
    return;
  }
  modal(
    "运行批次",
    `<div class="label">选择研究田</div><div class="checklist">${fields.map((x) => `<label class="flex break"><input name="fid" type="checkbox" value="${x.id}" ${id === x.id || (!id && fields.length === 1) ? "checked" : ""}>${h(x.name)} <small>${h(x.task.stage.title)} · ${x.agent ? h(x.agent.name) + " · " + h(x.agent.access) : "未配置 Agent"} · 每轮最多 ${x.task.max_jobs} 次</small></label>`).join("")}</div>
 <label class="label" for="mode">运行模式</label><select id="mode" style="width:100%">${opts(Object.entries(modes), "doctor")}</select>
 <div id="params"></div>`,
    btn("launch", "确认运行", "play", "primary"),
  );
  params();
}
function params() {
  const m = $("mode").value;
  $("params").innerHTML =
    `<div class="in">${txt("parallel", "同时运行的田数", 1, "number", "min=1 max=16")}${m === "auto" ? txt("rounds", "轮数", 1, "number", "min=1 max=100") : ""}</div>
 ${m === "test-queue" ? txt("idea", "各田 lab/ideas 下已备好的候选目录名") : ""}
 <div class="notice ${m === "auto" ? "warn" : ""}">${m === "auto" ? "由农场在各田沙箱中启动已配置的 Agent。代理或 Codex 可能向模型发送本田材料并消耗额度。轮数和提交次数不限制会话总时长或费用。" : m === "check-isolation" ? "检查本田 Agent 的沙箱、程序路径与代理通道，不调用模型。" : m === "doctor" ? "只测试隔离与依赖，不启动模型或训练。" : "每田提交一次已准备好的方案，使用离线工作进程。"}</div>
 ${!["doctor", "check-isolation"].includes(m) ? '<label class="flex"><input id="confirm" type="checkbox">已检查输入和程序，批准运行并封存所选田的当前阶段</label>' : ""}`;
}
async function editable() {
  const id = $("base").value;
  $("allow").innerHTML = "";
  if (!$("locked").checked) return;
  if (!id) {
    $("allow").innerHTML = '<p class="error">请先选择已完成的实验。</p>';
    return;
  }
  const files = await api("source", { id: f.id, run: id });
  if (!$("base") || $("base").value !== id || !$("locked").checked) return;
  $("allow").innerHTML =
    `<p class="label">勾选允许修改的文件，未勾选的保持不变</p><div class="checklist">${files.map((n) => `<label class="flex break"><input type="checkbox" name="editable" value="${h(n)}">${h(n)}</label>`).join("")}</div>
 <p class="hint top">${files.length < 2 ? "当前候选没有足够的独立文件。请先将架构和算子分开，再完成一次评测。" : "不可新增或删除文件，至少保留一个冻结文件。还需在新阶段配置 verify 等价性检查。"}</p>`;
}
function nextModal(id) {
  if (f.active) throw Error("请等当前批次结束再切换阶段");
  if (f.mcp) throw Error("请先关闭外部 MCP 提交连接");
  if (!f.task.approved) throw Error("当前阶段仍是草稿，请先完成设置并运行实验");
  modal(
    "新增培养阶段",
    `<p class="muted pad">保留前一阶段的协议与历史。数据和资料继续共用，新阶段先保存为草稿。</p>
 ${txt("title", "新阶段名称", "阶段 " + (f.task.stage.id + 1))}
 ${area("newGoal", "新需求", "", 2)}
 <label class="label" for="base">选择起点</label><select id="base" style="width:100%">${opts(
   [
     ["", "自由探索，不指定起点"],
     ...completed(f)
       .reverse()
       .map((r) => [r.id, stageName(r.stage) + " · " + r.id]),
   ],
   id,
 )}</select>
 <label class="flex top"><input id="inherit" type="checkbox" checked>继承指标、约束和评测程序，稍后调整</label>
 <label class="flex top"><input id="locked" type="checkbox">锁定文件范围，要求新实现通过等价检查</label><div id="allow"></div>`,
    btn("advance", "建立新阶段", "plus", "primary"),
  );
}
function agentPage(profile = config.profile || {}) {
  const codex = profile.kind === "codex",
    locked = f?.active || f?.mcp;
  const title = f ? "本田研究 Agent" : "研究 Agent";
  return `<div class="row"><div><h2>${title}</h2><p class="muted pad">${f ? "只影响本田之后的自动演化。" : "新田会复制本机默认配置，已有田保持原来的设置。"}</p></div>
  <div class="flex">${tag("Idea Farm 托管", "green")}<span id="agentStatus">${profile.name ? tag(profile.name) : tag("待配置", "amber")}</span></div></div>
  <div class="agent-layout top">
  <fieldset class="card agent-form" id="agentForm" ${locked ? "disabled" : ""}>
    <div class="row"><h3>启动配置</h3><div class="flex">${f && config.saved ? btn("reuseAgent", "使用本机默认", "", "flat mini") : ""}<label class="link">导入 JSON<input type="file" accept=".json" hidden id="agentImport"></label>${btn("exportAgent", "导出 JSON", "", "flat mini")}</div></div>
    <div class="in"><div><label for="agentType" class="label">运行方式</label><select id="agentType">${opts(
      [
        ["command", "通用 Linux 命令"],
        ["codex", "内置 Codex · 本机登录"],
      ],
      codex ? "codex" : "command",
    )}</select></div>
    <div>${txt("agentName", "Agent 名称", profile.name || "", "text", 'maxlength="128" placeholder="给 Agent 起个名字"')}</div></div>
    <div id="genericFields" ${codex ? "hidden" : ""}>
    ${area("agentCommand", "启动命令 · 每行一个参数", (profile.command || []).join("\n"), 4, 'class="code" spellcheck="false" placeholder="/usr/bin/python3&#10;/opt/harness/agent.py&#10;{prompt}"')}
    <small>直接传参，不经过 Shell。可用 {prompt}、{model}、{base_url}。不要填写密钥。</small>
    <label class="flex top"><input type="checkbox" id="agentStdin" ${profile.stdin ? "checked" : ""}>通过标准输入传入本轮任务</label>
    <div class="in"><div>${txt("agentBundle", "程序包别名（可选）", profile.bundle, "text", 'placeholder="如 my-agent"')}</div>
    <div>${txt("agentProvider", "模型代理别名（留空离线）", profile.provider, "text", 'placeholder="如 LAB"')}</div></div>
    </div>
    <div class="in"><div>${txt("agentModel", "模型（可选）", profile.model, "text", 'placeholder="使用程序默认模型"')}</div>
    <div id="agentEffortWrap" ${codex ? "" : "hidden"}><label for="agentEffort" class="label">推理强度</label><select id="agentEffort">${opts([["", "使用本机默认"], ...["minimal", "low", "medium", "high", "xhigh"].map((x) => [x, x])], profile.effort || "")}</select></div></div>
    ${f ? '<label class="flex top"><input id="agentRemember" type="checkbox">同时用作新田默认配置</label>' : ""}
    <div id="agentReport" aria-live="polite"></div>
    <div class="foot">${btn("testAgent", "隔离自检", "check")}${btn("saveAgent", f ? "保存到本田" : "保存为新田默认", "check", "primary")}</div>
  </fieldset>
  <aside class="agent-side"><section class="card"><div class="eyebrow">MANAGED</div><h3 class="top">沙箱权限</h3>
    <div class="row line"><span>本田资料、协议和历史</span>${tag("只读")}</div>
    <div class="row line"><span>方案与实验队列</span>${tag("可写", "green")}</div>
    <div class="row line"><span>用户主目录与其他田</span>${tag("不挂载")}</div>
    <div class="row line"><span>实验工作进程</span>${tag("独立离线")}</div>
    <div id="agentAccess"></div>
    <small>自检使用临时空白田，不启动自定义 Agent 或调用模型。隐藏测试与评分程序请独立保管。</small>
    </section>
    <section class="card"><h3>接入说明</h3><p class="pad muted" id="agentHelp"></p>
    ${f ? btn("mcp", "外部 MCP 配置", "code", "mini") : "<small>外部 MCP 在具体田内配置。外部客户端需自行隔离。</small>"}</section>
  </aside></div>`;
}
function agentAccess() {
  const codex = $("agentType").value === "codex";
  $("genericFields").hidden = codex;
  $("agentEffortWrap").hidden = !codex;
  if (dirty) $("agentStatus").innerHTML = tag("未保存", "amber");
  const alias = $("agentProvider").value.trim().toUpperCase();
  $("agentAccess").innerHTML = codex
    ? '<p class="notice warn">兼容模式。农场隔离文件系统，Codex CLI 主进程可联网、读取登录凭据。内层研究命令另行禁网。</p>'
    : alias
      ? `<p class="notice">仅可访问 ${h(alias)} 模型代理。密钥由宿主持有，模型服务可能收到研究资料。</p>`
      : '<p class="notice">离线运行。禁用外网，不传入宿主密钥。</p>';
  $("agentHelp").textContent = codex
    ? "使用 Linux 原生 Codex CLI 和本机登录状态。保存后在田内选择自动演化。"
    : `Linux 程序放在 /usr 下，或将专用程序包放入 ~/.local/share/idea-farm/agents/${$("agentBundle").value.trim() || "包名"}/，沙箱内通过 /opt/harness 读取。${alias ? " 在启动管理台前设置 IDEA_FARM_" + alias + "_URL 和 IDEA_FARM_" + alias + "_KEY。" : " 使用在线模型请填写代理别名。"}`;
}
function agentProfile() {
  const value = (id) => $(id).value.trim();
  const p = { kind: value("agentType"), name: value("agentName"), model: value("agentModel") };
  if (p.kind === "codex") p.effort = value("agentEffort");
  else
    Object.assign(p, {
      command: value("agentCommand").split(/\r?\n/),
      stdin: $("agentStdin").checked,
      bundle: value("agentBundle"),
      provider: value("agentProvider").toUpperCase(),
    });
  return p;
}
function editAgent(p) {
  if (
    !p ||
    !["command", "codex"].includes(p.kind) ||
    (p.kind === "command" &&
      (!Array.isArray(p.command) || p.command.some((a) => typeof a !== "string" || /[\n\r]/.test(a))))
  )
    throw Error("请导入有效的 Agent 配置");
  const wrapper = $("agentEditor");
  wrapper.innerHTML = agentPage(p);
  dirty = true;
  agentAccess();
}

async function refresh(force = false) {
  const token = ++seq;
  const next = await api("state");
  if (seq !== token) return;
  $("nav").nextElementSibling.innerHTML = "<i></i>本机运行";
  let [path = "home", sub] = (location.hash.slice(1) || "home").split("/");
  if (
    !force &&
    (dirty ||
      dialog.open ||
      document.activeElement?.matches("input,textarea") ||
      busy ||
      (!next.busy && !state.busy && JSON.stringify(state) === JSON.stringify(next)))
  )
    return;
  const previous = f?.id;
  state = next;
  f = state.fields.find((x) => x.id === path);
  if (previous !== f?.id) {
    stageFilter = f && !f.archive ? String(f.task.stage.id) : "all";
    metric = "";
  }
  route = f ? "home" : path;
  $("nav").innerHTML = [
    ["home", "我的农场", "home"],
    ["agents", "研究 Agent", "code"],
    ["jobs", "运行记录", "clock"],
    ["guide", "使用指南", "book"],
  ]
    .map(([id, l, k]) =>
      `<a href="###" class="${route === id ? "on" : ""}">${icon(k)}${l}</a>`.replace("###", "#" + id),
    )
    .join("");
  const scroll = page.querySelector(".scroll"),
    offset = scroll ? [scroll.scrollLeft, scroll.scrollTop] : null;
  if (!f) {
    if (route === "agents") {
      config = await api("agent");
      if (token !== seq || dirty) return;
      page.innerHTML = '<section id="agentEditor">' + agentPage() + "</section>";
      agentAccess();
    } else if (route === "jobs") page.innerHTML = jobs();
    else if (route === "guide") page.innerHTML = guide();
    else home();
  } else {
    const links = [
      ["results", "演化记录", "chart"],
      ["phases", "培养阶段", "layers"],
    ];
    if (!f.archive)
      links.push(
        ["settings", "阶段设置", "settings"],
        ["files", "数据与参考", "folder"],
        ["agent", "研究 Agent", "code"],
        ["logs", "运行日志", "clock"],
      );
    tab = links.some((l) => l[0] === sub) ? sub : "results";
    if (tab === "agent") {
      config = await api("agent", { id: f.id });
      if (token !== seq || dirty) return;
    }
    if (tab === "settings") {
      config = await api("config", { id: f.id, stage: f.task.stage.id });
      if (token !== seq || dirty) return;
    }

    page.innerHTML = `<a href="#home" class="back">${icon("back")} 返回农场</a><div class="row"><div class="cell">${logo(f)}<div><div class="flex"><h1 class="break">${h(f.name)}</h1>${badge(f)}</div><p class="muted">${h(f.task.goal || "尚未设置目标")}</p></div></div>
  ${f.archive ? "" : `<div class="flex">${btn("tab", f.agent ? f.agent.name : "配置 Agent", "code", "", "agent")}${f.active ? btn("pause", f.paused ? "已申请暂停" : "本轮后暂停") : f.mcp ? "" : btn("batch", "运行", "play", "primary", f.id)}</div>`}</div>
  ${progress(f)}
  <div class="tabs">${links.map(([id, l, k]) => btn("tab", l, k, "tab " + (id === tab ? "on" : ""), id)).join("")}</div>
  ${{ results, phases: stages, settings, files: assets, agent: () => '<section id="agentEditor">' + agentPage() + "</section>", logs: () => jobs(f) }[tab]()}`;
    if (tab === "agent") agentAccess();
  }
  if (!force && offset && page.querySelector(".scroll")) page.querySelector(".scroll").scrollTo(...offset);
}
async function save() {
  const metrics = [...document.querySelectorAll(".metric")]
    .map((el) => [...el.querySelectorAll("input")].map((i) => i.value))
    .filter((a) => a.some(Boolean));
  await api("save", {
    id: f.id,
    stage: f.task.stage.id,
    metrics,
    title: $("stageTitle").value,
    goal: $("goal").value,
    constraints: $("constraints").value.split("\n"),
    gpu: $("gpu").checked,
    max_jobs: +$("budget").value,
    job_seconds: +$("seconds").value,
    code: $("code").value,
  });
  dirty = false;
  notify("阶段设置已保存");
  await refresh(true);
}
const checked = (n) => [...dialog.querySelectorAll('input[name="' + n + '"]:checked')].map((i) => i.value);
const go = (s) => {
  dialog.close();
  location.hash = s;
};
async function connection(submit = false) {
  const task = f.task;
  const config = await api("mcp", {
    id: f.id,
    stage: task.stage.id,
    submit,
    confirm: $("approveMcp")?.checked,
  });
  const action = f.active
    ? ""
    : submit
      ? btn("mcp", "查看只读配置")
      : btn("mcpWrite", task.approved ? "生成提交配置" : "批准并生成提交配置");
  modal(
    submit ? "接入 MCP · 可提交" : "接入 MCP · 只读",
    `<p class="pad break">${h(f.name)} · ${h(task.stage.title)}</p>
    <p class="muted">在本机客户端添加 stdio 服务。可复制整段 JSON，也可单独填写 command 和 args。连接后先调用 field_context。</p>
    <pre id="mcpConfig">${h(JSON.stringify(config, null, 2))}</pre>
    <p class="notice">外部客户端不受农场沙箱约束。模型可能收到田内资料。请关闭外部 Agent 的宿主终端和其他文件工具，隐藏评测应保存在田外。</p>
    ${
      f.active
        ? "批次运行期间仅提供只读配置。"
        : `<p class="pad">提交连接可新增方案、追加笔记并运行实验。每次连接最多 ${task.max_jobs} 次，每次 ${task.job_seconds} 秒。切换阶段前请断开连接。</p>
    ${!task.approved && !submit ? '<label class="flex"><input id="approveMcp" type="checkbox">已核对资料、评测程序和预算，同意封存当前阶段。生成配置不会启动模型。</label>' : ""}`
    }`,
    action + btn("copyMcp", "复制配置", "code", "primary"),
    true,
  );
}
async function click(el) {
  const v = el.dataset.v,
    a = el.dataset.do;
  if (dirty && ["batch", "tab", "next", "open", "mcp"].includes(a)) throw Error("设置有改动，请先保存");
  switch (a) {
    case "saveAgent":
      await api("set-agent", { id: f?.id, profile: agentProfile(), remember: $("agentRemember")?.checked });
      dirty = false;
      await refresh(true);
      notify(f ? "本田 Agent 已保存" : "新田默认 Agent 已保存");
      break;
    case "testAgent": {
      const out = $("agentReport"),
        before = JSON.stringify(agentProfile());
      out.innerHTML = '<p class="notice">正在临时田检查沙箱…</p>';
      try {
        const result = await api("test-agent", { profile: agentProfile() });
        if (before === JSON.stringify(agentProfile()))
          out.innerHTML = `<p class="notice ${result.ok ? "" : "warn"}">${result.ok ? "隔离自检通过。未调用模型。" : "自检失败，请检查配置。"}</p><pre>${h(result.log)}</pre>`;
      } catch (err) {
        out.innerHTML = `<p class="notice warn">${h(err.message)}</p>`;
      }
      break;
    }
    case "reuseAgent":
      editAgent(config.saved);
      break;
    case "exportAgent": {
      const approved = await api("validate-agent", { profile: agentProfile() });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(approved, null, 2)], { type: "application/json" }),
      );
      link.download = "idea-farm-agent.json";
      link.click();
      URL.revokeObjectURL(link.href);
      break;
    }
    case "mcp":
      if (busy) throw Error("请等待资料上传完成");
      await connection();
      break;
    case "mcpWrite":
      if (!f.task.approved && !$("approveMcp")?.checked) throw Error("请核对当前协议和预算后勾选批准");
      await connection(true);
      await refresh(true);
      break;
    case "copyMcp":
      await navigator.clipboard.writeText($("mcpConfig").textContent);
      el.textContent = "已复制";
      break;
    case "info":
      modal(
        "本机存储",
        `<p class="pad">研究田目录</p><p class="mono break">${h(state.root)}${f && !f.archive ? "/" + f.id : ""}</p><p class="notice">仅监听本机。资料保存在仓库外，不随 Git 发布。模型服务可能接收会话读到的内容。</p>`,
      );
      break;
    case "close":
      dialog.close();
      break;
    case "new":
      modal(
        "新建研究田",
        `<p class="muted pad">从一块空白田开始，随后再配置研究目标与指标。</p>${txt("fieldName", "研究田名称", "", "text", 'maxlength=70 placeholder="给这块田取个名字"')}`,
        btn("create", "创建并配置", "plus", "primary"),
      );
      $("fieldName").focus();
      break;
    case "create": {
      let id = await api("create", { name: $("fieldName").value });
      filter = "all";
      query = "";
      go(id + "/settings");
      break;
    }
    case "open":
      go(v + "/results");
      break;
    case "tab":
      go(f.id + "/" + v);
      break;
    case "byStage":
      stageFilter = v;
      go(f.id + "/results");
      break;
    case "save":
      await save();
      break;
    case "remove":
      el.closest(".metric").remove();
      dirty = true;
      break;
    case "addMetric":
      $("metrics").insertAdjacentHTML("beforeend", metricRow());
      $("metrics").lastElementChild.querySelector("input").focus();
      dirty = true;
      break;
    case "run":
      details(f.runs.find((r) => r.id === v));
      break;
    case "next":
      nextModal(v);
      break;
    case "protocol": {
      const s = await api("config", { id: f.id, stage: +v });
      modal(
        stageName(+v),
        `<h3 class="top">阶段协议</h3><pre>${h(JSON.stringify(s.task, null, 2))}</pre><h3>资料清单</h3><p class="pad break">${s.files.map((a) => h(a.kind + "/" + a.name)).join(" · ") || "无"}</p><h3>评测程序</h3><pre>${h(s.code)}</pre>`,
        "",
        true,
      );
      break;
    }
    case "advance":
      await api("advance", {
        id: f.id,
        stage: f.task.stage.id,
        title: $("title").value,
        base: $("base").value,
        editable: checked("editable"),
        locked: $("locked").checked,
        goal: $("newGoal").value,
        inherit: $("inherit").checked,
      });
      stageFilter = String(f.task.stage.id + 1);
      go(f.id + "/settings");
      await refresh(true);
      break;
    case "batch":
      runModal(v);
      break;
    case "launch":
      await api("launch", {
        ids: checked("fid"),
        mode: $("mode").value,
        rounds: +$("rounds")?.value || 1,
        parallel: +$("parallel").value,
        confirm: $("confirm")?.checked,
        idea: $("idea")?.value,
      });
      go(f ? f.id + "/logs" : "jobs");
      await refresh(true);
      notify("批次已提交");
      break;
    case "pause":
      await api("pause", { id: f.id });
      await refresh(true);
      notify("不会启动本田的后续轮次");
      break;
    case "log": {
      const [id, job] = v.split("|");
      modal(
        "运行日志",
        `<p class="hint top">最近 32 KB · 重新打开可读取最新内容</p><pre>${h((await api("log", { id, job })) || "等待输出…")}</pre>`,
        "",
        true,
      );
      break;
    }
    case "detach": {
      const a = f.files[+v];
      if (confirm("将 " + a.name + " 从本田移除？原文件会保留在本机归档中。")) {
        await api("detach", { id: f.id, kind: a.kind, name: a.name });
        await refresh(true);
      }
      break;
    }
  }
}
async function upload(files, kind) {
  const id = f.id,
    stage = f.task.stage.id;
  busy++;
  files = Array.from(files);
  try {
    let n = 0;
    for (const file of files) {
      notify("上传 " + ++n + " / " + files.length + "　" + file.name);
      await api("upload", file, {
        "X-Name": encodeURIComponent(file.name),
        "X-Kind": kind,
        "X-Field": id,
        "X-Stage": String(stage),
      });
    }
    notify("已添加 " + files.length + " 份文件");
  } finally {
    busy--;
    if (!busy && !dirty) await refresh(true);
  }
}
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-do]");
  if (!el) return;
  if (el.dataset.pending) return;
  el.dataset.pending = "1";
  try {
    await click(el);
  } catch (err) {
    error(err);
  } finally {
    delete el.dataset.pending;
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "fieldName") dialog.querySelector("[data-do=create]").click();
  if (e.key === "Enter" && e.target.matches("article.field")) e.target.click();
});
document.addEventListener("input", (e) => {
  if (e.target.id === "search") {
    query = e.target.value;
    fields();
  } else if (e.target.closest("#agentForm")) {
    if (e.target.id === "agentImport") return;
    dirty = true;
    $("agentReport").innerHTML = "";
    agentAccess();
  } else if (page.contains(e.target) && f && tab === "settings") dirty = true;
});
document.addEventListener("change", async (e) => {
  try {
    const t = e.target;
    if (t.id === "agentType") {
      if (t.value === "codex" && !$("agentName").value) $("agentName").value = "Codex";
      agentAccess();
    }
    if (t.id === "agentImport" && t.files[0])
      editAgent(await api("validate-agent", { profile: JSON.parse(await t.files[0].text()) }));
    if (t.id === "mode") params();
    if (t.id === "locked" || t.id === "base") await editable();
    if (t.id === "filter") {
      filter = t.value;
      fields();
    }
    if (t.id === "stageFilter") {
      stageFilter = t.value;
      await refresh(true);
    }
    if (t.id === "metric") {
      metric = t.value;
      await refresh(true);
    }
    if (t.id === "loadCode" && t.files[0]) {
      $("code").value = await t.files[0].text();
      dirty = true;
    }
    if (t.dataset.kind && t.files?.length) await upload(t.files, t.dataset.kind);
  } catch (err) {
    error(err);
  }
});
for (const ev of ["dragover", "dragleave", "drop"])
  document.addEventListener(ev, (e) => {
    const d = e.target.closest(".drop");
    if (!d) return;
    e.preventDefault();
    d.classList.toggle("over", ev === "dragover");
    if (ev === "drop") upload(e.dataTransfer.files, d.dataset.kind).catch(error);
  });
let last = location.hash;
window.onhashchange = () => {
  if (dirty && !confirm("放弃未保存的设置？")) {
    history.replaceState(null, "", last);
    return;
  }
  dirty = false;
  last = location.hash;
  dialog.close();
  window.scrollTo(0, 0);
  refresh(true).catch(error);
};
window.onbeforeunload = (e) => {
  if (dirty || busy) {
    e.preventDefault();
    e.returnValue = true;
  }
};
refresh(true).catch(error);
setInterval(() => {
  if (!dialog.open && !dirty && !busy)
    refresh().catch(() => {
      $("nav").nextElementSibling.textContent = "同步中断";
    });
}, 5000);
