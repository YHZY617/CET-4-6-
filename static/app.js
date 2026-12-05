const KIND = {
  writing: "写作",
  listening: "听力",
  banked_cloze: "选词填空",
  matching: "信息匹配",
  reading: "阅读",
  cloze: "完形填空",
  translation: "翻译",
  other: "其他",
};
const LEVEL = { cet4: "四级", cet6: "六级", unknown: "未分级" };
const QTYPE = {
  single: "单选",
  fill: "填空",
  banked: "选词填空",
  matching: "匹配",
  writing: "写作",
  translation: "翻译",
};

const state = {
  includeCommon: localStorage.getItem("cet-common") === "1",
  screen: null,
  answers: {},
  texts: {},
  lexicon: {},
  draft: null,
  sectionIndex: 0,
  levelFilter: "all",
};

const appEl = () => document.getElementById("app");

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

function uid() {
  return Math.random().toString(16).slice(2, 14);
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  let data = {};
  try {
    data = await response.json();
  } catch (_err) {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : "请求没有成功");
  }
  return data;
}

function paint(html) {
  appEl().innerHTML = html;
  const card = document.getElementById("word-card");
  if (card) card.hidden = true;
}

function flash(message, kind) {
  const el = document.getElementById("flash");
  if (!message) {
    el.hidden = true;
    el.textContent = "";
    return;
  }
  el.hidden = false;
  el.className = "banner " + (kind || "ok");
  el.textContent = message;
}

function setNav(hash) {
  const key = hash.startsWith("#/wrong") ? "wrong" : hash.startsWith("#/vocab") ? "vocab" : hash.startsWith("#/practice") || hash.startsWith("#/edit") || hash.startsWith("#/new") || hash.startsWith("#/result") || hash.startsWith("#/retry") || hash.startsWith("#/text") ? "" : "home";
  document.querySelectorAll("nav a").forEach((link) => {
    link.classList.toggle("on", link.dataset.nav === key);
  });
}

function emptyState(kind, message) {
  const art = document.getElementById(`empty-${kind}`);
  const picture = art ? `<div class="empty-illust">${art.innerHTML}</div>` : "";
  return `<div class="empty">${picture}<p>${message}</p></div>`;
}

function levelBadge(level) {
  return `<span class="badge ${esc(level || "unknown")}">${esc(LEVEL[level] || "未分级")}</span>`;
}

function kindLine(kinds) {
  if (!kinds) return "";
  return ["listening", "banked_cloze", "matching", "cloze", "reading", "writing", "translation", "other"]
    .filter((key) => kinds[key])
    .map((key) => `${KIND[key]} ${kinds[key]}`)
    .join(" · ");
}

async function render() {
  const hash = location.hash || "#/";
  setNav(hash);
  try {
    if (hash === "#/" || hash === "#") return await renderHome();
    if (hash === "#/wrong") return await renderWrong();
    if (hash === "#/vocab") return await renderVocab();
    if (hash === "#/new") return renderDraft();
    if (hash === "#/retry") return renderRetry();
    let match = hash.match(/^#\/parts\/([^/]+)$/);
    if (match) return await renderParts(decodeURIComponent(match[1]));
    match = hash.match(/^#\/part\/([^/]+)\/(writing|listening|reading|translation)$/);
    if (match) return await renderPart(decodeURIComponent(match[1]), match[2]);
    match = hash.match(/^#\/part-result\/([^/]+)\/(writing|listening|reading|translation)$/);
    if (match) return await renderPartResult(decodeURIComponent(match[1]), match[2]);
    match = hash.match(/^#\/practice\/([^/]+)$/);
    if (match) {
      location.hash = `#/parts/${match[1]}`;
      return;
    }
    match = hash.match(/^#\/edit\/([^/]+)$/);
    if (match) return await renderEdit(decodeURIComponent(match[1]));
    match = hash.match(/^#\/result\/([^/]+)$/);
    if (match) return await renderResult(decodeURIComponent(match[1]));
    match = hash.match(/^#\/text\/([^/]+)$/);
    if (match) return await renderText(decodeURIComponent(match[1]));
    paint(emptyState("", "没有这一页。"));
  } catch (err) {
    paint(`<section class="panel"><h1>没有打开</h1><p class="banner bad">${esc(err.message)}</p><p><a href="#/">回卷库</a></p></section>`);
  }
}

async function renderHome() {
  const data = await api("/api/home");
  const scanRaw = sessionStorage.getItem("cet-scan");
  sessionStorage.removeItem("cet-scan");
  const scan = scanRaw ? JSON.parse(scanRaw) : null;
  const papers = (data.papers || []).filter((paper) => state.levelFilter === "all" || paper.level === state.levelFilter);
  paint(`
    <div class="page-head">
      <div>
        <h1>卷库</h1>
        <p class="lede">上传 PDF 或 Word，先核对拆题，再做阅读、听力、选词填空和写作翻译。一套卷也可以按写作、听力、阅读、翻译分开做、分开交。客观题在该部分交卷后计分，写作和翻译只对照，不打分。</p>
      </div>
    </div>
    ${data.vocab && data.vocab.ready ? "" : `<div class="banner warn">还没有词表。把 CSV 或 Excel 上传到「词表」，或放到 data/vocab/default.csv（资料文件夹里带「单词」列的表也可以）后点扫描。表头是：单词、出现次数、文档频数、排名、中文释义、固定搭配、常见短语及含义。软件自带 14180 个词的词频表，供本机查询，不是官方大纲。</div>`}
    ${scan ? scanBanner(scan) : ""}
    <div class="drop" id="drop">
      <div class="drop-icon"><svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15.5V7"/><path d="M8.5 10.5 12 7l3.5 3.5"/><path d="M5 17.5v1a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 18.5v-1"/></svg></div>
      <strong>从这台设备选择文件</strong>
      <span class="meta">点下面的按钮，在文件管理里选已经放在本机的 PDF、Word、txt、压缩包，或词频表（CSV / Excel）。电脑上也可以把文件拖进来。文件只留在这台设备上，不会传到网上。已有的卷、词表和错题本会保留，新内容合并进去。</span>
      <div class="actions" style="justify-content:center;margin-top:10px">
        <label class="btn primary file-btn">从本机选择文件
          <input id="file" type="file" multiple>
        </label>
        <button class="btn" type="button" data-act="scan">扫描资料文件夹</button>
      </div>
    </div>
    <p class="meta">资料文件夹：<code>${esc(data.seed_dir || "data/seed")}</code></p>
    <div class="filters">
      ${["all", "cet4", "cet6", "unknown"].map((key) => `<button type="button" class="btn ${state.levelFilter === key ? "on" : ""}" data-act="filter" data-level="${key}">${key === "all" ? "全部" : LEVEL[key]}</button>`).join("")}
    </div>
    ${papers.length ? `<div class="cards">${papers.map(paperCard).join("")}</div>` : emptyState("papers", "还没有练习卷。上传一份可以复制文字的 PDF 或 Word，解析之后先看一眼再做。")}
    ${unparsedBlock(data.unparsed || [])}
    <p class="foot">个人学习用。与全国大学英语四、六级考试的主办方，以及任何培训机构，都没有关系。答案只来自材料里写明的部分，或你之后补上的内容。</p>
  `);
  bindDrop();
}

function scanBanner(scan) {
  const added = scan.added || [];
  const failed = scan.failed || [];
  const bits = [];
  if (added.length) bits.push(`新放入 ${added.length} 份练习卷`);
  if (failed.length) bits.push(`${failed.length} 份没能拆成题目`);
  if (scan.vocab) bits.push(`载入词表 ${scan.vocab.count} 个词`);
  if (!bits.length) return `<div class="banner">这次扫描没有新的练习卷。</div>`;
  return `<div class="banner ok">${esc(bits.join("，"))}。</div>`;
}

function paperCard(paper) {
  const missing = Math.max(0, (paper.objective || 0) - (paper.keyed || 0));
  return `<article class="card">
    <div class="badges">${levelBadge(paper.level)}${missing ? `<span class="badge bad">${missing} 道还没有答案</span>` : ""}</div>
    <h2>${esc(paper.title)}</h2>
    <p class="meta">${esc(kindLine(paper.kinds) || "没有小节")} · 可评分 ${paper.keyed || 0}/${paper.objective || 0}</p>
    ${partChips(paper)}
    <div class="actions">
      <a class="btn primary" href="#/parts/${esc(paper.id)}">${ICON_BOOK}按部分练习</a>
      <a class="btn" href="#/edit/${esc(paper.id)}">核对</a>
      <button class="btn danger" type="button" data-act="delete-paper" data-id="${esc(paper.id)}">删除</button>
    </div>
  </article>`;
}

function unparsedBlock(items) {
  if (!items.length) return "";
  return `<section class="panel">
    <h2>这些文件没能拆成题目</h2>
    <p class="meta">扫描件或讲义笔记会停在这里。可以打开原文查词，或存成一篇阅读再自己加题目。</p>
    ${items.map((item) => `<div class="material">
      <strong>${esc(item.source_name)}</strong>
      <p class="meta">${esc(item.reason)} · ${item.chars || 0} 字</p>
      <div class="actions">
        <a class="btn" href="#/text/${esc(item.id)}">打开原文</a>
        <button class="btn danger" type="button" data-act="delete-text" data-id="${esc(item.id)}">移除</button>
      </div>
    </div>`).join("")}
  </section>`;
}

function bindDrop() {
  const drop = document.getElementById("drop");
  const input = document.getElementById("file");
  if (!drop || !input) return;
  input.onchange = () => {
    const files = [...input.files];
    input.value = "";
    if (files.length) uploadFiles(files);
  };
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    drop.classList.add("drag");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove("drag");
    const files = [...(event.dataTransfer.files || [])];
    if (files.length) uploadFiles(files);
  });
}

async function uploadFiles(files) {
  if (files.length === 1) {
    await uploadFile(files[0]);
    return;
  }
  flash("");
  paint(`<p class="lede">正在读取 ${files.length} 个文件…</p>`);
  let papers = 0;
  let vocabNote = "";
  const failed = [];
  for (const file of files) {
    try {
      const data = await postFile(file);
      if (data.vocab) {
        vocabNote = `词表已合并，现在 ${data.count} 个词（新增 ${data.added || 0}）`;
      } else if (data.batch) {
        papers += (data.added || []).length;
      } else if (paperHasQuestions(data.paper)) {
        await api("/api/papers", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            paper: data.paper,
            raw_text: data.raw_text || "",
            source_name: data.source_name || file.name,
          }),
        });
        papers += 1;
      } else {
        failed.push(file.name);
      }
    } catch (_err) {
      failed.push(file.name);
    }
  }
  const bits = [];
  if (papers) bits.push(`新放入 ${papers} 份练习卷`);
  if (vocabNote) bits.push(vocabNote);
  if (failed.length) bits.push(`${failed.length} 个没有导入：${failed.slice(0, 3).join("、")}`);
  flash(bits.join("。") + (bits.length ? "。" : "没有新内容。"), failed.length ? "warn" : "ok");
  if ((location.hash || "#/") !== "#/") location.hash = "#/";
  else await render();
}

function paperHasQuestions(paper) {
  return !!(paper && (paper.sections || []).some((section) => (section.questions || []).length));
}

async function postFile(file) {
  const body = new FormData();
  body.append("file", file, file.name);
  return api("/api/import", { method: "POST", body });
}

async function uploadFile(file) {
  flash("");
  paint(`<p class="lede">正在读取「${esc(file.name)}」…</p>`);
  const data = await postFile(file);
  if (data.vocab) {
    flash(`已并入词表，新增 ${data.added || 0} 个，现在共 ${data.count} 个。原来的词和错题本都还在。`, "ok");
    location.hash = "#/vocab";
    if ((location.hash || "") === "#/vocab") await render();
    return;
  }
  if (data.batch) {
    sessionStorage.setItem("cet-scan", JSON.stringify(data));
    if ((location.hash || "#/") === "#/") await render();
    else location.hash = "#/";
    return;
  }
  const paper = data.paper || blankPaper(file.name);
  if (!data.paper && data.error) paper.warnings = [data.error];
  state.draft = {
    paper,
    raw_text: data.raw_text || "",
    source_name: data.source_name || file.name,
    paper_id: null,
  };
  sessionStorage.setItem("cet-draft", JSON.stringify(state.draft));
  if ((location.hash || "") === "#/new") await render();
  else location.hash = "#/new";
}

function blankPaper(name) {
  return {
    title: name.replace(/\.[^.]+$/, "") || "未命名练习",
    level: "unknown",
    warnings: [],
    error: "没有提取到文字，没法自动拆题。",
    sections: [],
  };
}

function renderDraft() {
  const saved = sessionStorage.getItem("cet-draft");
  if (!state.draft && saved) {
    try { state.draft = JSON.parse(saved); } catch (_err) { state.draft = null; }
  }
  if (!state.draft || !state.draft.paper) {
    paint(`<div class="empty">没有待核对的试卷。先从卷库上传。</div>`);
    return;
  }
  drawEditor(state.draft);
}

async function renderEdit(id) {
  const paper = await api(`/api/papers/${id}?mode=edit`);
  state.draft = {
    paper,
    raw_text: paper.raw_text || "",
    source_name: paper.source_name || "",
    paper_id: id,
  };
  drawEditor(state.draft);
}

function drawEditor(draft) {
  const paper = draft.paper;
  paint(`
    <div class="page-head">
      <div>
        <h1>核对解析</h1>
        <p class="lede">改题号、选项和答案。空着的答案不会拿来判分，也不会被程序补上。</p>
      </div>
      <div class="actions">
        <button class="btn" type="button" data-act="save">保存</button>
        <button class="btn primary" type="button" data-act="save-start">保存并练习</button>
      </div>
    </div>
    ${paper.error ? `<div class="banner bad">${esc(paper.error)}</div>` : ""}
    ${(paper.warnings || []).length ? `<div class="banner warn">${(paper.warnings || []).map((item) => esc(item)).join("<br>")}</div>` : ""}
    <form class="editor" id="editor">
      <div class="grid-2">
        <label class="field"><span>标题</span><input name="title" value="${esc(paper.title || "")}"></label>
        <label class="field"><span>级别</span>
          <select name="level">
            ${["cet4", "cet6", "unknown"].map((key) => `<option value="${key}" ${paper.level === key ? "selected" : ""}>${LEVEL[key]}</option>`).join("")}
          </select>
        </label>
      </div>
      <div id="sections">${(paper.sections || []).map(sectionEditor).join("")}</div>
      <button class="btn" type="button" data-act="add-section">添加一部分</button>
    </form>
    ${draft.paper_id ? `<p><button class="btn ghost" type="button" data-act="reparse">用原文重新解析</button></p>` : ""}
    <details class="panel"><summary>提取出的原文</summary><div class="raw">${esc(clip(draft.raw_text || paper.raw_text || "", 80000))}</div></details>
  `);
}

function clip(text, max) {
  if (!text || text.length <= max) return text || "";
  return text.slice(0, max) + "\n\n……后面还有文字。";
}

function sectionEditor(section) {
  const kind = section.kind || "other";
  return `<article class="sec-card" data-section-id="${esc(section.id || uid())}">
    <div class="grid-2">
      <label class="field"><span>部分标题</span><input class="sec-title" value="${esc(section.title || "")}"></label>
      <label class="field"><span>类型</span><select class="sec-kind">${Object.keys(KIND).map((key) => `<option value="${key}" ${kind === key ? "selected" : ""}>${KIND[key]}</option>`).join("")}</select></label>
    </div>
    <label class="field"><span>说明</span><textarea class="sec-dir">${esc(section.directions || "")}</textarea></label>
    <label class="field"><span>文章 / 题干材料</span><textarea class="sec-pass">${esc(section.passage || "")}</textarea></label>
    <label class="field"><span>听力原文（可空）</span><textarea class="sec-script">${esc(section.script || "")}</textarea></label>
    <label class="field"><span>词库或段落选项，每行一个，如 A. approach</span><textarea class="sec-choices">${esc(fmtOpts(section.choices))}</textarea></label>
    <div class="qs">${(section.questions || []).map(questionEditor).join("")}</div>
    <div class="actions">
      <button class="btn" type="button" data-act="add-q">添加题目</button>
      <button class="btn danger" type="button" data-act="del-section">删除这一部分</button>
    </div>
  </article>`;
}

function questionEditor(question) {
  const qtype = question.qtype || "single";
  return `<div class="q-edit" data-qid="${esc(question.id || uid())}">
    <div class="grid-2">
      <label class="field"><span>题号</span><input class="q-num" value="${esc(question.number || "")}"></label>
      <label class="field"><span>题型</span><select class="q-type">${Object.keys(QTYPE).map((key) => `<option value="${key}" ${qtype === key ? "selected" : ""}>${QTYPE[key]}</option>`).join("")}</select></label>
    </div>
    <label class="field"><span>题干</span><textarea class="q-stem">${esc(question.stem || "")}</textarea></label>
    <label class="field"><span>选项，每行一个，如 A. ...</span><textarea class="q-opts">${esc(fmtOpts(question.options))}</textarea></label>
    <label class="field"><span>标准答案（可空。填空可写多个，用 / 分开）</span><input class="q-ans" value="${esc(question.answer || "")}"></label>
    <label class="field"><span>解析（可空，交卷后才显示）</span><textarea class="q-exp">${esc(question.explanation || "")}</textarea></label>
    <label class="field"><span>写作范文或翻译参考（可空）</span><textarea class="q-model">${esc(question.model_answer || "")}</textarea></label>
    <button class="btn danger" type="button" data-act="del-q">删除这道题</button>
  </div>`;
}

function fmtOpts(options) {
  return (options || []).map((opt) => `${opt.key}. ${opt.text || ""}`).join("\n");
}

function parseOpts(text) {
  const out = [];
  String(text || "").split(/\n/).forEach((line) => {
    const match = line.match(/^\s*([A-Oa-o])\s*[\.、\)]\s*(.*)$/);
    if (match) out.push({ key: match[1].toUpperCase(), text: match[2].trim() });
    else if (line.trim() && out.length) out[out.length - 1].text += " " + line.trim();
  });
  return out;
}

function scrapeEditor() {
  const form = document.getElementById("editor");
  const draft = state.draft || { paper: {} };
  const paper = {
    title: form.querySelector('[name="title"]').value.trim() || "未命名练习",
    level: form.querySelector('[name="level"]').value,
    warnings: (draft.paper && draft.paper.warnings) || [],
    error: null,
    sections: [],
  };
  form.querySelectorAll("[data-section-id]").forEach((node) => {
    const questions = [];
    node.querySelectorAll(".q-edit").forEach((qnode) => {
      questions.push({
        id: qnode.dataset.qid,
        number: qnode.querySelector(".q-num").value.trim(),
        qtype: qnode.querySelector(".q-type").value,
        stem: qnode.querySelector(".q-stem").value,
        options: parseOpts(qnode.querySelector(".q-opts").value),
        answer: qnode.querySelector(".q-ans").value.trim(),
        explanation: qnode.querySelector(".q-exp").value,
        model_answer: qnode.querySelector(".q-model").value,
      });
    });
    paper.sections.push({
      id: node.dataset.sectionId,
      title: node.querySelector(".sec-title").value.trim() || "未命名部分",
      kind: node.querySelector(".sec-kind").value,
      directions: node.querySelector(".sec-dir").value,
      passage: node.querySelector(".sec-pass").value,
      script: node.querySelector(".sec-script").value,
      choices: parseOpts(node.querySelector(".sec-choices").value),
      questions,
    });
  });
  return paper;
}

async function saveDraft(start) {
  const paper = scrapeEditor();
  const draft = state.draft;
  const payload = { paper, raw_text: draft.raw_text || "", source_name: draft.source_name || "" };
  const saved = draft.paper_id
    ? await api(`/api/papers/${draft.paper_id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
    : await api("/api/papers", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  sessionStorage.removeItem("cet-draft");
  flash("已保存。", "ok");
  location.hash = start ? `#/parts/${saved.id}` : "#/";
}

const PARTS = [
  { key: "writing", label: "写作" },
  { key: "listening", label: "听力" },
  { key: "reading", label: "阅读" },
  { key: "translation", label: "翻译" },
];
const PART_KINDS = {
  writing: ["writing"],
  listening: ["listening"],
  reading: ["reading", "banked_cloze", "matching", "cloze", "other"],
  translation: ["translation"],
};
const PART_STATUS = { none: "未做", active: "进行中", submitted: "已交" };
const PART_CHIP = { none: "todo", active: "doing", submitted: "done" };
const PART_BADGE = { none: "unknown", active: "warn", submitted: "ok" };
const ICON_PLAY = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 6.2v11.6L19 12z"/></svg>`;
const ICON_PAUSE = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 6.5h2.5v11H8z"/><path d="M13.5 6.5H16v11h-2.5z"/></svg>`;
const ICON_IMPORT = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4.5v8"/><path d="M8.5 8.2 12 4.5l3.5 3.7"/><path d="M5 16.5v1A1.5 1.5 0 0 0 6.5 19h11A1.5 1.5 0 0 0 19 17.5v-1"/><path d="M8.5 13.5c.9 1.3 2.1 2 3.5 2s2.6-.7 3.5-2"/></svg>`;
const ICON_BOOK = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 6.5c-1.8-1.4-5-1.7-7-.5v12c2-1.2 5.2-.9 7 .5 1.8-1.4 5-1.7 7-.5v-12c-2-1.2-5.2-.9-7 .5z"/><path d="M12 6.5v12"/></svg>`;
const ICON_WRITE = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 19.5h14"/><path d="M14.5 4.8l2.7 2.7-8.8 8.8H5.7v-2.7l8.8-8.8z"/></svg>`;
const ICON_LISTEN = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 13.5v-2a7 7 0 0 1 14 0v2"/><path d="M5 13.5v2.5A1.5 1.5 0 0 0 6.5 17H8v-4.5H6.5A1.5 1.5 0 0 0 5 13.5z"/><path d="M19 13.5v2.5a1.5 1.5 0 0 1-1.5 1.5H16V13H17.5A1.5 1.5 0 0 1 19 13.5z"/></svg>`;
const ICON_READ = ICON_BOOK;
const ICON_TRANSLATE = `<svg class="icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="10" r="5.2"/><path d="M6.2 10h5.6"/><path d="M9 6.2c1.1 1.3 1.7 2.6 1.7 3.8S10.1 12.5 9 13.8"/><path d="M9 6.2C7.9 7.5 7.3 8.8 7.3 10S7.9 12.5 9 13.8"/><path d="M14.2 8.5h4.3A2 2 0 0 1 20.5 10.5v6A2 2 0 0 1 18.5 18.5h-5A2 2 0 0 1 11.5 16.5"/><path d="M15.2 12.2h3.6"/><path d="M15.2 15h2.6"/></svg>`;
const PART_ICON = { writing: ICON_WRITE, listening: ICON_LISTEN, reading: ICON_READ, translation: ICON_TRANSLATE };
const AUDIO_EMPTY = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 140" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="36" y="22" width="128" height="96" rx="8" stroke-dasharray="5 4" opacity=".7"/><path d="M70 78v-16a30 30 0 0 1 60 0v16"/><path d="M70 72v18a7 7 0 0 0 7 7h5V72H70z"/><path d="M130 72v18a7 7 0 0 1-7 7h-5V72h12z"/><path d="M100 108v0" opacity="0"/><path d="M88 48h24" opacity=".55"/></svg>`;
const AUDIO_NOTICE = "音频只保存在这台设备上，不会上传或同步到网上。";

function partChips(paper) {
  const parts = paper.parts || [];
  if (!parts.length) return "";
  return `<ul class="part-status">${parts.map((part) => `<li class="part-chip ${PART_CHIP[part.status] || "todo"}">${esc(part.label || "")} · ${esc(PART_STATUS[part.status] || "未做")}</li>`).join("")}</ul>`;
}

function groupSections(paper, key) {
  const kinds = PART_KINDS[key] || [];
  return (paper.sections || []).filter((section) => kinds.includes(section.kind));
}

function partRecord(paper, key) {
  return ((paper && paper.parts) || []).find((part) => part.key === key) || { key, status: "none", sections: 0, kinds: {} };
}

function sectionStatus(section) {
  const progress = ((state.screen && state.screen.paper && state.screen.paper.progress) || {})[section.id] || {};
  return progress.status || "none";
}

function firstOpenSection(sections, paper) {
  const index = (sections || []).findIndex((section) => ((paper.progress || {})[section.id] || {}).status !== "submitted");
  return index >= 0 ? index : 0;
}

function joinNames(names) {
  if (names.length <= 1) return names[0] || "";
  if (names.length === 2) return `${names[0]}和${names[1]}`;
  return `${names.slice(0, -1).join("、")}和${names[names.length - 1]}`;
}

async function renderParts(id) {
  const paper = await api(`/api/papers/${id}?mode=practice`);
  state.screen = { name: "parts", mode: "paper", paper };
  const parts = PARTS.map((item) => ({ ...item, ...(partRecord(paper, item.key)) }));
  const named = { none: [], active: [], submitted: [] };
  parts.forEach((part) => {
    if (!(part.sections || groupSections(paper, part.key).length)) return;
    named[part.status === "submitted" || part.status === "active" ? part.status : "none"].push(part.label);
  });
  const bits = [];
  if (named.submitted.length) bits.push(`${joinNames(named.submitted)}已交`);
  if (named.active.length) bits.push(`${joinNames(named.active)}进行中`);
  if (named.none.length) bits.push(`${joinNames(named.none)}还未做`);
  paint(`
    <div class="page-head">
      <div>
        <div class="badges">${levelBadge(paper.level)}</div>
        <h1>${esc(paper.title || "练习卷")}</h1>
        <p class="lede">按写作、听力、阅读、翻译分开练习、分开提交。同一套卷里还没做完的部分，以后仍可继续。客观题在该部分交卷后计分；写作和翻译只对照，不打分。</p>
      </div>
      <div class="actions">
        <a class="btn" href="#/">回卷库</a>
        <a class="btn" href="#/edit/${esc(paper.id)}">核对</a>
      </div>
    </div>
    <div class="part-grid">${parts.map((part) => partCard(paper, part)).join("")}</div>
    <p class="meta" style="margin-top:16px">${esc(bits.length ? `本卷进度：${bits.join("，")}。做完一部分不会清掉其余部分的进度。` : "这份卷还没有可分开交的部分。")}</p>
    <p class="foot">个人学习用。与全国大学英语四、六级考试的主办方，以及任何培训机构，都没有关系。</p>
  `);
  bindPartAudio(paper);
}

function partCard(paper, part) {
  const sections = groupSections(paper, part.key);
  const status = sections.length ? (part.status || "none") : "none";
  const files = paper.audio || [];
  const latest = files[files.length - 1];
  let meta = "这一部分没有题目";
  if (sections.length && part.key === "writing") meta = `${part.questions || countQuestions(sections)} 道 · 不评分，可对照范文`;
  if (sections.length && part.key === "translation") meta = `${part.questions || countQuestions(sections)} 道 · 不评分，可对照参考译文`;
  if (sections.length && part.key === "listening") meta = `${sections.length} 节 · 可评分 ${part.keyed || 0}/${part.objective || 0}`;
  if (sections.length && part.key === "reading") {
    const kinds = part.kinds || {};
    const bits = [];
    if (kinds.banked_cloze) bits.push(`选词填空 ${kinds.banked_cloze}`);
    if (kinds.matching) bits.push(`信息匹配 ${kinds.matching}`);
    if (kinds.cloze) bits.push(`完形 ${kinds.cloze}`);
    if (kinds.reading) bits.push(`阅读 ${kinds.reading}`);
    if (kinds.other) bits.push(`其他 ${kinds.other}`);
    meta = bits.join(" · ") || `${sections.length} 节`;
    if (status === "submitted" && part.scored) meta += ` · 本部分客观题 ${part.correct}/${part.scored}`;
    else if (part.objective) meta += ` · 可评分 ${part.keyed || 0}/${part.objective}`;
  }
  const audioLine = part.key === "listening" && latest
    ? `<p class="meta">已导入 ${esc(latest.filename)} · 音频只保存在这台设备上</p>`
    : "";
  let actions = "";
  if (!sections.length) {
    actions = `<span class="meta">没有这一部分</span>`;
  } else if (status === "submitted") {
    actions = `<a class="btn primary" href="#/part-result/${esc(paper.id)}/${part.key}">查看本部分结果</a>`;
  } else {
    actions = `<a class="btn primary" href="#/part/${esc(paper.id)}/${part.key}">${status === "active" ? "继续本部分" : "开始本部分"}</a>`;
  }
  if (part.key === "listening" && sections.length) {
    actions += `<label class="btn file-btn">${ICON_IMPORT}${latest ? "更换音频" : "导入音频"}<input id="part-audio" type="file" accept=".mp3,.m4a,.wav,audio/mpeg,audio/mp4,audio/wav"></label>`;
  }
  return `<article class="part-card">
    <div class="badges"><span class="badge ${PART_BADGE[status] || "unknown"}">${esc(PART_STATUS[status] || "未做")}</span></div>
    <h2>${PART_ICON[part.key] || ""}${esc(part.label)}</h2>
    <p class="meta">${esc(meta)}</p>
    ${audioLine}
    <div class="actions">${actions}</div>
  </article>`;
}

function countQuestions(sections) {
  return sections.reduce((sum, section) => sum + ((section.questions || []).length), 0);
}

function bindPartAudio(paper) {
  const input = document.getElementById("part-audio");
  if (!input) return;
  input.onchange = async () => {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    const body = new FormData();
    body.append("file", file, file.name);
    await api(`/api/papers/${paper.id}/audio`, { method: "POST", body });
    await render();
  };
}

async function renderPart(id, group) {
  const paper = await api(`/api/papers/${id}?mode=practice`);
  const part = partRecord(paper, group);
  const sections = groupSections(paper, group);
  if (sections.length && part.status === "submitted") {
    location.hash = `#/part-result/${encodeURIComponent(id)}/${group}`;
    return;
  }
  const latestAudio = (paper.audio || []).slice(-1)[0];
  state.screen = { name: "practice", mode: "paper", paper, group, audioId: latestAudio ? latestAudio.id : "" };
  state.answers = { ...(paper.saved_answers || {}) };
  state.sectionIndex = firstOpenSection(sections, paper);
  state.texts = {};
  state.sectionResults = {};
  drawPractice();
}

function renderRetry() {
  const raw = sessionStorage.getItem("cet-retry");
  if (!raw) {
    paint(`<div class="empty">没有正在重做的错题。<a href="#/wrong">回错题本</a></div>`);
    return;
  }
  state.screen = { name: "practice", mode: "retry", paper: JSON.parse(raw) };
  state.answers = {};
  state.sectionIndex = 0;
  state.texts = {};
  drawPractice();
}

function practiceSections() {
  const screen = state.screen;
  if (!screen) return [];
  if (screen.group) return groupSections(screen.paper, screen.group);
  return screen.paper.sections || [];
}

function drawPractice() {
  const paper = state.screen.paper;
  const sections = practiceSections();
  const group = state.screen.group;
  const part = group ? partRecord(paper, group) : null;
  const label = group ? (PARTS.find((item) => item.key === group) || {}).label || "部分" : "";
  const status = part ? part.status || "none" : "none";
  const tabs = sections.length > 1
    ? `<div class="tabs">${sections.map((section, index) => `<button type="button" class="tab ${index === state.sectionIndex ? "on" : ""}" data-act="section" data-index="${index}">${esc(section.title || KIND[section.kind] || "部分")}</button>`).join("")}</div>`
    : "";
  const back = group
    ? `<a class="btn" href="#/parts/${esc(paper.id)}">返回本卷部分</a>`
    : `<a class="btn" href="#/wrong">回错题本</a>`;
  paint(`
    <div class="sheet-head">
      <div class="badges">${levelBadge(paper.level)}${group ? `<span class="badge">本部分 · ${esc(label)}</span><span class="badge ${PART_BADGE[status] || "unknown"}">${esc(PART_STATUS[status] || "未做")}</span>` : `<span class="badge">错题重做</span>`}</div>
      <h1>${esc(paper.title || "练习")}</h1>
      <p class="legend">下划线是词表里的词，底色是排名 5000 名以后的。排名前 400 的词和最常见的功能词默认不划。
        <label><input type="checkbox" id="common-toggle" ${state.includeCommon ? "checked" : ""}> 高频词也划出来</label>
      </p>
    </div>
    <div id="player-slot"></div>
    ${tabs}
    <div id="sheet"></div>
    <div class="submit-bar">
      ${back}
      <span class="meta" id="progress"></span>
      <button class="btn primary" type="button" data-act="${state.screen.mode === "retry" ? "submit" : "submit-group"}" ${sections.some((section) => (section.questions || []).length) ? "" : "disabled"}>${state.screen.mode === "retry" ? "交卷" : "提交本部分"}</button>
    </div>
  `);
  refreshPlayer();
  drawSection();
}

async function drawSection() {
  captureAnswers();
  const paper = state.screen.paper;
  const sections = practiceSections();
  const section = sections[state.sectionIndex] || { questions: [] };
  const sheet = document.getElementById("sheet");
  if (!sheet) return;
  const passage = section.passage || "";
  const wide = (passage.trim().length > 80 || section.kind === "listening") && !["writing", "translation"].includes(section.kind);
  const passageKey = `p:${section.id}`;
  const directionKey = `d:${section.id}`;
  const scriptKey = `s:${section.id}`;
  state.texts[passageKey] = passage;
  state.texts[directionKey] = section.directions || "";
  state.texts[scriptKey] = section.script || "";
  const hasAudio = (paper.audio || []).length > 0;
  const listeningNote = section.kind === "listening" && hasAudio
    ? `<p class="note">播放器在上方。没有倒计时。点「听力原文」可对照文本；导入的音频与文本都留在本机。</p>`
    : "";
  sheet.innerHTML = `
    <div class="practice-body ${wide ? "cols" : ""}">
      ${passage || section.directions || section.script ? `<div class="passage-wrap">
        ${listeningNote}
        ${section.directions ? `<div class="directions annot" data-ann="${esc(directionKey)}"></div>` : ""}
        ${passage ? `<div class="passage annot" data-ann="${esc(passageKey)}" data-blanks="1"></div>` : ""}
        ${section.script ? `<details class="script" open><summary>听力原文</summary><div class="script-body annot" data-ann="${esc(scriptKey)}"></div></details>` : ""}
      </div>` : ""}
      <div class="questions">
        ${section.kind === "banked_cloze" && (section.choices || []).length ? `<ul class="bank">${section.choices.map((opt) => `<li><b>${esc(opt.key)}</b>${esc(opt.text || "")}</li>`).join("")}</ul>` : ""}
        ${(section.questions || []).map((question) => questionCard(section, question, "practice")).join("") || `<p class="empty">这一部分没有题目，可以阅读并用词表查词。</p>`}
      </div>
    </div>
  `;
  fillAnswers(sheet);
  annotateRoot(sheet);
  updateProgress();
  markTabs();
}

function markTabs() {
  document.querySelectorAll(".tab").forEach((tab, index) => {
    tab.classList.toggle("on", index === state.sectionIndex);
  });
}

function refreshPlayer() {
  const slot = document.getElementById("player-slot");
  if (!slot || !state.screen || state.screen.group !== "listening") {
    if (slot) slot.innerHTML = "";
    return;
  }
  const paper = state.screen.paper;
  const files = paper.audio || [];
  if (!files.length) {
    slot.innerHTML = `<div class="player player-empty" role="region" aria-label="导入听力音频">
      <div class="empty">
        <div class="empty-illust">${AUDIO_EMPTY}</div>
        <p>还没有为本部分导入音频。</p>
        <p class="meta">没有音频也可以先看听力文本做题。需要听的时候，再从本机选择文件。</p>
        <div class="actions" style="justify-content:center;margin-top:10px">
          <label class="btn primary file-btn">${ICON_IMPORT}导入音频
            <input id="audio-file" type="file" accept=".mp3,.m4a,.wav,audio/mpeg,audio/mp4,audio/wav">
          </label>
        </div>
        <p class="meta" style="margin-top:10px">支持 mp3、m4a、wav。${AUDIO_NOTICE}</p>
      </div>
    </div>`;
    bindAudio(slot);
    return;
  }
  const current = files.find((file) => file.id === state.screen.audioId) || files[files.length - 1];
  state.screen.audioId = current.id;
  const tracks = files.length > 1
    ? `<div class="actions audio-tracks">${files.map((file) => `<button type="button" class="btn ${file.id === current.id ? "on" : ""}" data-act="audio-pick" data-id="${esc(file.id)}">${esc(file.filename)}</button>`).join("")}</div>`
    : "";
  slot.innerHTML = `<div class="player" role="region" aria-label="听力音频">
      <button type="button" class="player-btn" data-act="audio-toggle" data-id="${esc(current.id)}" aria-label="播放">${ICON_PLAY}</button>
      <div class="player-body">
        <p class="player-title">${esc(current.filename)}</p>
        <input class="player-seek" type="range" min="0" max="0" value="0" data-audio-range="${esc(current.id)}" aria-label="播放进度">
        <div class="player-times"><span data-audio-elapsed="${esc(current.id)}">00:00</span><span data-audio-total="${esc(current.id)}">00:00</span></div>
      </div>
      <label class="btn file-btn">${ICON_IMPORT}更换音频
        <input id="audio-file" type="file" accept=".mp3,.m4a,.wav,audio/mpeg,audio/mp4,audio/wav">
      </label>
      <audio preload="metadata" data-audio="${esc(current.id)}" src="/api/papers/${esc(paper.id)}/audio/${esc(current.id)}"></audio>
    </div>
    <p class="meta audio-note">支持 mp3、m4a、wav。${AUDIO_NOTICE}没有音频也可以先看听力文本做题。</p>
    ${tracks}
    <div class="actions"><button class="btn danger" type="button" data-act="audio-remove" data-id="${esc(current.id)}">移除这段音频</button></div>`;
  bindAudio(slot);
}

function bindAudio(root) {
  const input = root.querySelector("#audio-file");
  if (input) {
    input.onchange = async () => {
      const file = input.files && input.files[0];
      input.value = "";
      if (!file) return;
      const body = new FormData();
      body.append("file", file, file.name);
      const saved = await api(`/api/papers/${state.screen.paper.id}/audio`, { method: "POST", body });
      state.screen.paper.audio = [...(state.screen.paper.audio || []), saved];
      state.screen.audioId = saved.id;
      refreshPlayer();
      drawSection();
    };
  }
  root.querySelectorAll("audio[data-audio]").forEach((audio) => {
    const id = audio.dataset.audio;
    const range = root.querySelector(`[data-audio-range="${CSS.escape(id)}"]`);
    const elapsed = root.querySelector(`[data-audio-elapsed="${CSS.escape(id)}"]`);
    const total = root.querySelector(`[data-audio-total="${CSS.escape(id)}"]`);
    const button = root.querySelector(`[data-act="audio-toggle"][data-id="${CSS.escape(id)}"]`);
    const paintTime = () => {
      const duration = Number.isFinite(audio.duration) ? audio.duration : 0;
      if (range) {
        range.max = duration ? String(duration) : "0";
        if (range.dataset.dragging !== "1") range.value = String(audio.currentTime || 0);
      }
      if (elapsed) elapsed.textContent = clock(audio.currentTime);
      if (total) total.textContent = clock(duration);
    };
    const paintIcon = () => {
      if (!button) return;
      const playing = !audio.paused && !audio.ended;
      button.setAttribute("aria-label", playing ? "暂停" : "播放");
      button.innerHTML = playing ? ICON_PAUSE : ICON_PLAY;
    };
    audio.addEventListener("timeupdate", paintTime);
    audio.addEventListener("loadedmetadata", paintTime);
    audio.addEventListener("play", paintIcon);
    audio.addEventListener("pause", paintIcon);
    audio.addEventListener("ended", paintIcon);
    if (range) {
      range.addEventListener("pointerdown", () => { range.dataset.dragging = "1"; });
      range.addEventListener("pointerup", () => { delete range.dataset.dragging; });
      range.addEventListener("change", () => { delete range.dataset.dragging; });
      range.addEventListener("input", () => {
        if (!Number.isFinite(audio.duration) || !audio.duration) return;
        audio.currentTime = Number(range.value);
        if (elapsed) elapsed.textContent = clock(audio.currentTime);
      });
    }
  });
}

function clock(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const minutes = Math.floor(total / 60);
  return `${String(minutes).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function sectionResultHtml(section, detail) {
  const matched = detail && ((detail.sections || []).find((item) => item.id === section.id) || (detail.sections || [])[0]);
  const questions = (matched && matched.questions) || [];
  const objective = questions.filter((question) => !["writing", "translation"].includes(question.qtype) && question.scored);
  const correct = objective.filter((question) => question.right).length;
  const score = objective.length
    ? `<div class="score-block"><p class="score-num"><strong>${correct}</strong><span> / ${objective.length}</span></p><div><p>这一部分客观题答对 ${correct} 道。</p><p class="meta">没有标准答案的题不会计入。写作和翻译不打分。其他部分可以之后再做。</p></div></div>`
    : `<div class="banner">这一部分没有可评分的客观题。写作和翻译只对照已有的参考，不打分。其他部分可以之后再做。</div>`;
  return `<div class="section-result">${score}<div class="questions">${questions.map((question) => questionCard(matched || section, question, "result")).join("")}</div></div>`;
}

let sectionSaveTimer = 0;

function scheduleSectionSave() {
  window.clearTimeout(sectionSaveTimer);
  sectionSaveTimer = window.setTimeout(() => {
    saveCurrentSection().catch(() => {});
  }, 700);
}

async function saveCurrentSection() {
  if (!state.screen || state.screen.name !== "practice" || state.screen.mode !== "paper") return;
  const paper = state.screen.paper;
  const section = practiceSections()[state.sectionIndex];
  if (!section || !section.id || sectionStatus(section) === "submitted") return;
  captureAnswers();
  const answers = {};
  (section.questions || []).forEach((question) => {
    answers[question.id] = state.answers[question.id] || "";
  });
  const saved = await api(`/api/papers/${paper.id}/sections/${section.id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers }),
  });
  paper.progress = paper.progress || {};
  paper.progress[section.id] = { status: saved.status, attempt_id: saved.attempt_id || "" };
  markTabs();
}

async function submitCurrentGroup() {
  const paper = state.screen.paper;
  const group = state.screen.group;
  if (!group) return;
  const sections = practiceSections();
  captureAnswers();
  const questions = sections.flatMap((section) => section.questions || []);
  const empty = questions.filter((question) => !["writing", "translation"].includes(question.qtype) && !(state.answers[question.id] || "").trim());
  if (empty.length && !confirm(`本部分还有 ${empty.length} 道客观题没做。有标准答案的空题会计入错题。仍要提交本部分吗？`)) return;
  const button = document.querySelector('[data-act="submit-group"]');
  if (button) button.disabled = true;
  const answers = {};
  questions.forEach((question) => {
    answers[question.id] = state.answers[question.id] || "";
  });
  for (const section of sections) {
    if (!section.id || sectionStatus(section) === "submitted") continue;
    await api(`/api/papers/${paper.id}/sections/${section.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
    });
  }
  await api(`/api/papers/${paper.id}/groups/${group}/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers }),
  });
  location.hash = `#/part-result/${encodeURIComponent(paper.id)}/${group}`;
}

async function renderPartResult(id, group) {
  const paper = await api(`/api/papers/${id}?mode=practice`);
  const sections = groupSections(paper, group);
  const label = (PARTS.find((item) => item.key === group) || {}).label || "部分";
  const attemptIds = [...new Set(sections.map((section) => ((paper.progress || {})[section.id] || {}).attempt_id).filter(Boolean))];
  const details = [];
  for (const attemptId of attemptIds) details.push(await api(`/api/attempts/${attemptId}`));
  const merged = sections.map((section) => {
    for (const detail of details) {
      const found = (detail.sections || []).find((item) => item.id === section.id);
      if (found) return found;
    }
    return null;
  }).filter(Boolean);
  state.screen = { name: "result", paper, group };
  state.texts = {};
  const questions = merged.flatMap((section) => section.questions || []);
  const objective = questions.filter((question) => !["writing", "translation"].includes(question.qtype) && question.scored);
  const correct = objective.filter((question) => question.right).length;
  const unscored = group === "writing" || group === "translation";
  let banner = "";
  if (group === "writing") {
    banner = `<div class="banner">写作不评分。这里只保存你提交的作文，并在有参考范文时对照，不会出现分数。</div>`;
  } else if (group === "translation") {
    banner = `<div class="banner">翻译不评分。这里只保存你提交的译文，并在有参考译文时对照，不会出现分数。</div>`;
  } else if (objective.length) {
    banner = `<div class="score-block"><p class="score-num"><strong>${correct}</strong><span> / ${objective.length}</span></p><div><p>本部分客观题答对 ${correct} 道，答错 ${objective.length - correct} 道。</p><p class="meta">这是${esc(label)}部分的结果，不会改写本卷其他部分的进度。写作和翻译若已提交，也仍不评分。</p></div></div>`;
  } else {
    banner = `<div class="banner">这一部分没有可评分的客观题。没有标准答案的题不会计入，也不会编造答案。</div>`;
  }
  const retry = group === "writing" ? "再写一次本部分" : group === "translation" ? "再译一次本部分" : "再做一次本部分";
  paint(`
    <div class="sheet-head">
      <div class="badges">${levelBadge(paper.level)}<span class="badge">本部分结果 · ${esc(label)}</span></div>
      <h1>${esc(paper.title || "练习")}</h1>
    </div>
    ${unscored || objective.length || merged.length ? banner : `<div class="banner">这一部分还没有提交。</div>`}
    <div id="sheet"></div>
    <div class="actions" style="margin-top:16px">
      <a class="btn primary" href="#/parts/${esc(paper.id)}">返回本卷部分</a>
      ${merged.length ? `<button class="btn" type="button" data-act="reopen-group" data-id="${esc(paper.id)}" data-group="${esc(group)}">${retry}</button>` : ""}
    </div>
    <p class="foot">个人学习用。与全国大学英语四、六级考试的主办方，以及任何培训机构，都没有关系。</p>
  `);
  const sheet = document.getElementById("sheet");
  sheet.innerHTML = merged.map((section) => `<section class="panel"><h2>${esc(section.title || KIND[section.kind] || label)}</h2><div class="questions">${(section.questions || []).map((question) => questionCard(section, question, "result")).join("")}</div></section>`).join("") || `<p class="empty">还没有提交这一部分。</p>`;
  annotateRoot(sheet);
}

function questionCard(section, question, mode) {
  const qtype = question.qtype;
  const stemKey = `stem:${question.id}`;
  if (question.stem) state.texts[stemKey] = question.stem;
  if (qtype === "writing" || qtype === "translation") {
    if (mode === "result") {
      const essayKey = `essay:${question.id}`;
      const modelKey = `model:${question.id}`;
      state.texts[essayKey] = question.user_answer || "";
      state.texts[modelKey] = question.model_answer || "";
      return `<article class="qcard">
        <div class="verdict skip">不评分</div>
        <h3>${qtype === "writing" ? "我的作文" : "我的译文"}</h3>
        <div class="essay annot" data-ann="${esc(essayKey)}">${question.user_answer ? "" : "（空白）"}</div>
        ${question.model_answer ? `<h3>参考</h3><div class="model annot" data-ann="${esc(modelKey)}"></div>` : `<p class="meta">没有参考范文或译文。</p>`}
      </article>`;
    }
    return `<article class="qcard" data-qid="${esc(question.id)}" data-qtype="${esc(qtype)}">
      ${question.stem ? `<div class="stem annot" data-ann="${esc(stemKey)}"></div>` : ""}
      <label class="field"><span>${qtype === "writing" ? "在这里写作文" : "在这里写译文"}</span>
        <textarea class="essay" data-input="${esc(question.id)}"></textarea>
      </label>
      <div class="actions">
        <button class="btn" type="button" data-act="preview-essay" data-id="${esc(question.id)}">标注我写下的词</button>
        ${state.screen && state.screen.mode === "paper" ? `<button class="btn" type="button" data-act="model" data-id="${esc(question.id)}">对照参考</button>` : ""}
      </div>
      <div class="essay-preview" data-preview="${esc(question.id)}" hidden></div>
      <div class="model" data-model="${esc(question.id)}" hidden></div>
    </article>`;
  }
  const choices = choicesFor(section, question);
  let control = "";
  if ((qtype === "single" || qtype === "banked" || qtype === "matching") && choices.length && (qtype !== "single" || choices.length <= 6)) {
    if (qtype === "single") {
      control = choices.map((opt) => `<label class="opt"><input type="radio" name="q-${esc(question.id)}" value="${esc(opt.key)}"><span><b>${esc(opt.key)}</b> ${esc(opt.text || "")}</span></label>`).join("");
    } else {
      control = `<select class="choice" data-input="${esc(question.id)}"><option value="">选择</option>${choices.map((opt) => `<option value="${esc(opt.key)}">${esc(optionLabel(opt))}</option>`).join("")}</select>`;
    }
  } else if (qtype === "single" && choices.length) {
    control = `<select class="choice" data-input="${esc(question.id)}"><option value="">选择</option>${choices.map((opt) => `<option value="${esc(opt.key)}">${esc(optionLabel(opt))}</option>`).join("")}</select>`;
  } else {
    control = `<input class="blank-input" data-input="${esc(question.id)}" placeholder="填写答案">`;
  }
  const verdict = mode === "result" ? verdictHtml(question) : "";
  const explain = mode === "result" && question.explanation ? `<p class="meta">解析：${esc(question.explanation)}</p>` : "";
  const yours = mode === "result" ? `<p class="meta">你的答案 ${esc(question.user_answer || "（空）")}${question.scored ? ` · 参考答案 ${esc(question.answer || "")}` : question.answer ? "" : " · 这道题还没有标准答案，未计分"}</p>` : "";
  return `<article class="qcard ${mode === "result" ? resultClass(question) : ""}" data-qid="${esc(question.id)}" data-qtype="${esc(qtype)}">
    <div class="qtop"><span class="qnum">${question.number ? "第 " + esc(question.number) + " 题" : esc(QTYPE[qtype] || "")}</span>${verdict}</div>
    ${question.stem ? `<div class="stem annot" data-ann="${esc(stemKey)}"></div>` : ""}
    ${mode === "result" ? yours + explain : control}
  </article>`;
}

function choicesFor(section, question) {
  if (question.options && question.options.length) return question.options;
  if (question.qtype === "banked" || question.qtype === "matching") return section.choices || [];
  return [];
}

function optionLabel(opt) {
  const text = opt.text || "";
  if (!text) return opt.key;
  if (text.length > 42) return `${opt.key}. ${text.slice(0, 42)}…`;
  return `${opt.key}. ${text}`;
}

function resultClass(question) {
  if (!question.scored) return "";
  return question.right ? "right" : "wrong";
}

function verdictHtml(question) {
  if (question.qtype === "writing" || question.qtype === "translation") return `<span class="verdict skip">不评分</span>`;
  if (!question.scored) return `<span class="verdict skip">${question.user_answer ? "未评分" : "未设答案"}</span>`;
  if (!question.user_answer) return `<span class="verdict wrong">未作答</span>`;
  return question.right ? `<span class="verdict right">正确</span>` : `<span class="verdict wrong">错误</span>`;
}

function fillAnswers(root) {
  root.querySelectorAll("[data-qid]").forEach((box) => {
    const value = state.answers[box.dataset.qid] || "";
    const radio = box.querySelector(`input[type="radio"][value="${CSS.escape(value)}"]`);
    if (radio) {
      radio.checked = true;
      const row = radio.closest(".opt");
      if (row) row.classList.add("selected");
    }
    const field = box.querySelector("[data-input]");
    if (field) field.value = value;
  });
}

function captureAnswers() {
  const sheet = document.getElementById("sheet");
  if (!sheet || !state.screen || state.screen.name !== "practice") return;
  Object.assign(state.answers, collectAnswers(sheet));
}

function collectAnswers(root) {
  const answers = {};
  root.querySelectorAll("[data-qid]").forEach((box) => {
    const id = box.dataset.qid;
    const checked = box.querySelector('input[type="radio"]:checked');
    if (checked) {
      answers[id] = checked.value;
      return;
    }
    const field = box.querySelector("[data-input]");
    if (field) answers[id] = field.value;
  });
  return answers;
}

function updateProgress() {
  const el = document.getElementById("progress");
  if (!el || !state.screen) return;
  captureAnswers();
  const questions = practiceSections().flatMap((section) => section.questions || []);
  const objective = questions.filter((q) => !["writing", "translation"].includes(q.qtype));
  const done = objective.filter((q) => (state.answers[q.id] || "").trim()).length;
  if (state.screen.mode === "retry") {
    el.textContent = objective.length ? `已作答 ${done}/${objective.length}` : "没有可评分的客观题";
    return;
  }
  if (objective.length) el.textContent = `本部分已作答 ${done} / ${objective.length} 道客观题`;
  else if (state.screen.group === "writing" || state.screen.group === "translation") el.textContent = "这一部分不评分，提交后只保存对照";
  else el.textContent = "这一部分没有可评分的客观题";
}

async function submitPractice() {
  captureAnswers();
  const paper = state.screen.paper;
  const questions = (paper.sections || []).flatMap((section) => section.questions || []);
  const empty = questions.filter((q) => !["writing", "translation"].includes(q.qtype) && !(state.answers[q.id] || "").trim());
  if (empty.length && !confirm(`还有 ${empty.length} 道客观题没做。有标准答案的空题会计入错题。仍要交卷吗？`)) return;
  const button = document.querySelector('[data-act="submit"]');
  if (button) button.disabled = true;
  const payload = { answers: state.answers };
  const path = state.screen.mode === "retry" ? "/api/wrong/submit" : `/api/papers/${paper.id}/submit`;
  const result = await api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  location.hash = `#/result/${result.attempt_id}`;
}

async function renderResult(id) {
  const detail = await api(`/api/attempts/${id}`);
  state.screen = { name: "result", paper: detail };
  state.texts = {};
  const score = detail.total
    ? `<div class="score-block"><p class="score-num"><strong>${detail.correct}</strong><span> / ${detail.total}</span></p><div><p>客观题答对 ${detail.correct} 道，答错 ${detail.wrong} 道。</p><p class="meta">写作和翻译共 ${detail.writing_count || 0} 道，不评分。${detail.ungraded ? `另有 ${detail.ungraded} 道客观题没有标准答案，没有计入。` : ""}</p></div></div>`
    : `<div class="banner">这次没有可评分的客观题。写作和翻译不打分。</div>`;
  paint(`
    <div class="sheet-head">
      <div class="badges">${levelBadge(detail.level)}</div>
      <h1>${esc(detail.title || "交卷结果")}</h1>
    </div>
    ${score}
    <p class="legend"><label><input type="checkbox" id="common-toggle" ${state.includeCommon ? "checked" : ""}> 高频词也划出来</label></p>
    <div id="sheet"></div>
    <div class="actions" style="margin-top:16px">
      ${detail.paper_id ? `<a class="btn" href="#/parts/${esc(detail.paper_id)}">回本卷部分</a><a class="btn" href="#/edit/${esc(detail.paper_id)}">去补答案</a>` : `<a class="btn" href="#/wrong">回错题本</a>`}
      <a class="btn primary" href="#/wrong">错题本</a>
    </div>
  `);
  const sheet = document.getElementById("sheet");
  sheet.innerHTML = (detail.sections || []).map((section) => {
    const passageKey = `p:${section.id}`;
    const directionKey = `d:${section.id}`;
    state.texts[passageKey] = section.passage || "";
    state.texts[directionKey] = section.directions || "";
    return `<section class="panel">
      <h2>${esc(section.title || KIND[section.kind] || "部分")}</h2>
      ${section.kind === "listening" ? `<p class="note">听力只显示文字，不播放音频。</p>` : ""}
      ${section.directions ? `<div class="directions annot" data-ann="${esc(directionKey)}"></div>` : ""}
      ${section.passage ? `<div class="passage annot" data-ann="${esc(passageKey)}" data-blanks="1"></div>` : ""}
      <div class="questions">${(section.questions || []).map((q) => questionCard(section, q, "result")).join("")}</div>
    </section>`;
  }).join("");
  annotateRoot(sheet);
}

async function renderWrong() {
  const status = state.wrongStatus || "open";
  const data = await api(`/api/wrong?status=${status}`);
  state.texts = {};
  paint(`
    <div class="page-head">
      <div>
        <h1>错题本</h1>
        <p class="lede">答错的客观题记在这台设备上。每道题下面会标出题干、选项和文章里对得上词频表的高频词和搭配，释义只来自词表。</p>
      </div>
    </div>
    <div class="filters">
      <button class="btn ${status === "open" ? "on" : ""}" type="button" data-act="wrong-tab" data-status="open">未掌握 ${data.open || 0}</button>
      <button class="btn ${status === "mastered" ? "on" : ""}" type="button" data-act="wrong-tab" data-status="mastered">已掌握 ${data.mastered || 0}</button>
      <button class="btn ${status === "all" ? "on" : ""}" type="button" data-act="wrong-tab" data-status="all">全部</button>
    </div>
    ${summaryBlock(data.summary, status)}
    ${(data.items || []).length ? `<div class="actions" style="margin-bottom:12px">
      <button class="btn primary" type="button" data-act="retry-checked">重做勾选的题</button>
      ${status !== "mastered" ? `<button class="btn" type="button" data-act="retry-all">重做全部未掌握</button>` : ""}
    </div>
    ${(data.items || []).map(wrongCard).join("")}` : emptyState("wrong", status === "mastered" ? "还没有标成已掌握的题。" : "还没有错题。做完一套有答案的客观题后，答错的会留在这里。")}
  `);
}

function summaryBlock(summary, status) {
  const data = summary || { words: [], collocations: [], item_count: 0, word_total: 0, collocation_total: 0 };
  const scope = status === "mastered" ? "已掌握的题" : status === "all" ? "还留在错题本里的全部题" : "还没标成已掌握的题";
  const words = data.words || [];
  const phrases = data.collocations || [];
  const empty = !words.length && !phrases.length;
  return `<section class="panel summary-panel">
    <h2>错题集高频词汇总</h2>
    <p class="meta">按这些题里出现的次数排列，统计的是${scope}（${data.item_count || 0} 道）。只列出词频表里有、并且题目原文里确实出现的词和搭配。标成已掌握或移出后，这里会跟着变。</p>
    ${empty ? `<p class="empty">这一栏里还没有能对上词频表的高频词。</p>` : `
      ${summaryList("高频词", words, data.word_total)}
      ${summaryList("搭配", phrases, data.collocation_total)}
    `}
  </section>`;
}

function summaryList(title, rows, total) {
  if (!rows.length) return "";
  const more = total > rows.length ? `<p class="meta">共 ${total} 条，这里列出前 ${rows.length} 条。</p>` : "";
  return `<h3>${title}</h3>
    <ol class="summary-list">${rows.map((row) => {
      const bits = [`出现在 ${row.items} 道错题`];
      if (row.hits && row.hits !== row.items) bits.push(`共 ${row.hits} 处`);
      if (row.rank != null) bits.push(`词表排名 ${row.rank}`);
      if (row.count != null) bits.push(`词表出现 ${row.count} 次`);
      return `<li><b>${esc(row.word)}</b> <span class="meta">${esc(bits.join(" · "))}</span>${row.gloss ? ` ${esc(row.gloss)}` : ""}</li>`;
    }).join("")}</ol>${more}`;
}

function optionList(options) {
  if (!options || !options.length) return "";
  return `<ul class="bank">${options.map((opt) => `<li><b>${esc(opt.key)}</b>${esc(opt.text || "")}</li>`).join("")}</ul>`;
}

function markedHtml(text, ann) {
  if (!text) return "";
  return renderAnnotated(text, ann || { entries: {}, spans: [] }, null);
}

function markedOptions(options, anns) {
  if (!options || !options.length) return "";
  return `<ul class="bank">${options.map((opt, index) => {
    const ann = anns && anns[index] ? anns[index].ann : null;
    return `<li><b>${esc(opt.key)}</b>${markedHtml(opt.text || "", ann)}</li>`;
  }).join("")}</ul>`;
}

function pointList(points) {
  if (!points || !points.length) {
    return `<p class="meta">这道题的题干、选项和文章里，没有对上词频表的高频词或搭配。</p>`;
  }
  return `<ul class="point-list">${points.map((point) => {
    const bits = [];
    if (point.rank != null) bits.push(`排名 ${point.rank}`);
    if (point.count != null) bits.push(`出现 ${point.count} 次`);
    const label = point.kind === "collocation" ? "搭配" : "高频词";
    return `<li><b>${esc(point.word)}</b> <span class="meta">${label}${bits.length ? " · " + esc(bits.join(" · ")) : ""}</span>${point.gloss ? ` ${esc(point.gloss)}` : ""}</li>`;
  }).join("")}</ul>`;
}

function wrongCard(item) {
  const study = item.study || { points: [], stem: null, passage: null, script: null, options: [] };
  const shown = item.options && item.options.length ? item.options : item.choices;
  return `<article class="wrong-card" style="padding:14px;margin-bottom:10px">
    <div class="qtop">
      <label><input type="checkbox" class="wrong-check" value="${esc(item.id)}"> ${item.number ? "第 " + esc(item.number) + " 题" : esc(QTYPE[item.qtype] || "题目")}</label>
      <span>${levelBadge(item.level)} <span class="badge">${esc(KIND[item.section_kind] || item.section_title || "")}</span></span>
    </div>
    <p class="meta">${esc(item.paper_title || "")} · 错过 ${item.wrong_count || 1} 次${item.last_result === "correct" ? " · 最近一次做对了" : ""}</p>
    ${item.stem ? `<div class="stem">${markedHtml(item.stem, study.stem)}</div>` : ""}
    ${markedOptions(shown, study.options)}
    <p class="meta">你的答案 ${esc(item.user_answer || "（空）")} · 参考答案 ${esc(item.answer || "")}</p>
    ${item.explanation ? `<p class="meta">解析：${esc(item.explanation)}</p>` : ""}
    <div class="point-box">
      <h3>词频里对得上的点</h3>
      ${pointList(study.points)}
    </div>
    ${item.passage ? `<details><summary>文章</summary><div class="passage">${markedHtml(item.passage, study.passage)}</div></details>` : ""}
    ${item.script ? `<details><summary>听力原文</summary><div class="passage">${markedHtml(item.script, study.script)}</div></details>` : ""}
    <div class="actions">
      <button class="btn" type="button" data-act="retry-one" data-id="${esc(item.id)}">重做</button>
      <button class="btn" type="button" data-act="master" data-id="${esc(item.id)}" data-on="${item.mastered ? "1" : "0"}">${item.mastered ? "恢复为未掌握" : "已掌握"}</button>
      <button class="btn danger" type="button" data-act="drop-wrong" data-id="${esc(item.id)}">移出</button>
    </div>
  </article>`;
}

async function renderVocab() {
  const status = await api("/api/vocab/status");
  paint(`
    <div class="page-head">
      <div>
        <h1>词表</h1>
        <p class="lede">${status.ready ? `已载入 ${status.count} 个词 · ${esc(status.source_label)}${status.filename ? " · " + esc(status.filename) : ""}` : "还没有载入词表。"}</p>
      </div>
    </div>
    ${status.ready ? "" : `<div class="banner warn">上传 CSV 或 Excel。列名用：单词、出现次数、文档频数、排名、中文释义、固定搭配、常见短语及含义。至少要有「单词」列。</div>`}
    <div class="actions">
      <label class="btn primary file-btn">从本机选择词表
        <input id="vocab-file" type="file" accept=".csv,.xlsx,.xls,text/csv,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet">
      </label>
      <button class="btn" type="button" data-act="restore" ${status.default_available ? "" : "disabled"}>恢复内置词表</button>
    </div>
    <p class="meta">上传会把新词补进当前词表。已经有的词、试卷和错题本不会被清掉。只有点「恢复内置词表」才会换回最初那一份。</p>
    ${status.default_available ? "" : `<p class="meta">内置词表文件不在 data/vocab/default.csv。把你自己的 CSV 放到这个路径，或直接上传。</p>`}
    <form class="lookup" id="lookup-form">
      <input type="search" id="lookup-q" placeholder="查一个词，或一段中文释义" autocomplete="off">
      <button class="btn" type="submit">查询</button>
    </form>
    <div id="lookup-out"></div>
  `);
  document.getElementById("vocab-file").onchange = async (event) => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    const body = new FormData();
    body.append("file", file, file.name);
    const data = await api("/api/vocab/upload", { method: "POST", body });
    flash(`已并入词表，新增 ${data.added || 0} 个，现在共 ${data.count} 个。`, "ok");
    await render();
  };
  document.getElementById("lookup-form").onsubmit = async (event) => {
    event.preventDefault();
    const q = document.getElementById("lookup-q").value.trim();
    const data = await api(`/api/vocab/lookup?q=${encodeURIComponent(q)}`);
    const out = document.getElementById("lookup-out");
    if (!data.items.length) {
      out.innerHTML = emptyState("vocab", `词表里没有「${esc(q)}」。`);
      return;
    }
    out.innerHTML = data.items.map(vocabRow).join("");
  };
}

function vocabRow(item) {
  return `<article class="vrow">
    <h3>${esc(item.word)}</h3>
    <p class="meta">排名 ${item.rank ?? "未提供"} · 出现次数 ${item.count ?? "未提供"} · 文档频数 ${item.doc_freq ?? "未提供"}</p>
    <p>${esc(item.definition || "词表里没有写释义。")}</p>
    ${item.collocations ? `<p class="meta" style="white-space:pre-wrap">${esc(item.collocations)}</p>` : ""}
  </article>`;
}

async function renderText(id) {
  const item = await api(`/api/unparsed/${id}`);
  state.texts = { raw: item.raw_text || "" };
  paint(`
    <div class="page-head">
      <div>
        <h1>${esc(item.source_name || "原文")}</h1>
        <p class="lede">${esc(item.reason || "")}</p>
      </div>
      <div class="actions">
        <button class="btn primary" type="button" data-act="promote" data-id="${esc(item.id)}">存成阅读材料</button>
        <a class="btn" href="#/">回卷库</a>
      </div>
    </div>
    <p class="legend"><label><input type="checkbox" id="common-toggle" ${state.includeCommon ? "checked" : ""}> 高频词也划出来</label></p>
    <div class="passage-wrap"><div class="passage annot" data-ann="raw"></div></div>
  `);
  annotateRoot(appEl());
}

function renderAnnotated(text, ann, blanks) {
  const source = String(text || "");
  if (!ann || !(ann.spans || []).length) return decoratePlain(esc(source), blanks, source);
  let html = "";
  let cursor = 0;
  const spans = [...ann.spans].sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));
  spans.forEach((span) => {
    if (span.start < cursor || span.end <= span.start) return;
    html += esc(source.slice(cursor, span.start));
    const entry = (ann.entries || {})[span.key] || {};
    const rank = entry.rank;
    const klass = rank >= 5000 ? "rare" : rank >= 2000 ? "mid" : "";
    state.lexicon[span.key] = entry;
    html += `<mark class="w ${klass}" data-key="${esc(span.key)}" data-surface="${esc(span.surface || "")}">${esc(source.slice(span.start, span.end))}</mark>`;
    cursor = span.end;
  });
  html += esc(source.slice(cursor));
  return decoratePlain(html, blanks, null);
}

function decoratePlain(html, blanks, plain) {
  let out = html.replace(/\[([A-H])\]/g, '<span class="para-mark">$1</span>');
  if (!blanks) return out;
  const numbers = blanks instanceof Set ? blanks : null;
  out = out.replace(/_{2,}\s*(\d{1,3})\s*_*/g, (all, num) => (!numbers || numbers.has(num) ? `<span class="blank">${num}</span>` : all));
  return out;
}

async function annotateRoot(root) {
  const nodes = [...root.querySelectorAll(".annot")];
  if (!nodes.length) return;
  const texts = {};
  nodes.forEach((node) => {
    const key = node.dataset.ann;
    if (key && state.texts[key] != null) texts[key] = state.texts[key];
  });
  let annotated = {};
  try {
    const data = await api("/api/annotate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texts, include_common: state.includeCommon }),
    });
    annotated = data.texts || {};
  } catch (_err) {
    annotated = {};
  }
  const blankNumbers = new Set();
  if (state.screen && state.screen.paper) {
    (state.screen.paper.sections || []).forEach((section) => {
      (section.questions || []).forEach((q) => { if (q.number) blankNumbers.add(String(q.number)); });
    });
  }
  nodes.forEach((node) => {
    const key = node.dataset.ann;
    const text = state.texts[key] || "";
    if (!text) {
      if (!node.textContent) node.textContent = "";
      return;
    }
    node.innerHTML = renderAnnotated(text, annotated[key], node.dataset.blanks ? blankNumbers : null);
  });
}

function showCard(mark) {
  const card = document.getElementById("word-card");
  const key = mark.dataset.key;
  const entry = state.lexicon[key];
  if (!entry) return;
  const surface = mark.dataset.surface || "";
  const same = surface.toLowerCase() === String(entry.word || "").toLowerCase();
  const cols = String(entry.collocations || "").replace(/；/g, "\n");
  card.hidden = false;
  card.innerHTML = `
    <header><h3>${esc(surface || entry.word)}</h3><button class="close" type="button" data-act="close-card">关闭</button></header>
    ${same ? "" : `<p class="lemma">词表词条 ${esc(entry.word)}</p>`}
    <dl>
      <div><dt>排名</dt><dd>${entry.rank ?? "未提供"}</dd></div>
      <div><dt>出现次数</dt><dd>${entry.count ?? "未提供"}</dd></div>
      <div><dt>文档频数</dt><dd>${entry.doc_freq ?? "未提供"}</dd></div>
    </dl>
    <p class="def">${esc(entry.definition || "词表里没有写释义。")}</p>
    ${cols ? `<p class="cols">${esc(cols)}</p>` : ""}
  `;
  const rect = mark.getBoundingClientRect();
  let top = rect.bottom + 8;
  let left = Math.min(rect.left, window.innerWidth - 360);
  left = Math.max(8, left);
  card.style.top = `${top}px`;
  card.style.left = `${left}px`;
  if (top + card.offsetHeight > window.innerHeight - 8) {
    card.style.top = `${Math.max(8, rect.top - card.offsetHeight - 8)}px`;
  }
}

async function previewEssay(id) {
  captureAnswers();
  const text = state.answers[id] || "";
  const box = document.querySelector(`[data-preview="${CSS.escape(id)}"]`);
  if (!box) return;
  box.hidden = false;
  if (!text.trim()) {
    box.textContent = "还没有写下文字。";
    return;
  }
  state.texts[`preview:${id}`] = text;
  box.innerHTML = `<div class="annot" data-ann="preview:${id}"></div>`;
  await annotateRoot(box);
}

async function revealModel(id) {
  const paperId = state.screen && state.screen.paper && state.screen.paper.id;
  const box = document.querySelector(`[data-model="${CSS.escape(id)}"]`);
  if (!box || !paperId) return;
  const data = await api(`/api/papers/${paperId}/model/${id}`);
  box.hidden = false;
  if (!data.model_answer) {
    box.textContent = "这道题没有参考范文或译文。";
    return;
  }
  state.texts[`model:${id}`] = data.model_answer;
  box.innerHTML = `<h3>参考</h3><div class="annot" data-ann="model:${id}"></div>`;
  await annotateRoot(box);
}

document.addEventListener("submit", (event) => {
  if (event.target.id === "editor") event.preventDefault();
});

document.addEventListener("click", async (event) => {
  const mark = event.target.closest("mark.w");
  if (mark) {
    showCard(mark);
    return;
  }
  if (!event.target.closest("#word-card")) {
    const card = document.getElementById("word-card");
    if (card && event.target.id !== "word-card") card.hidden = true;
  }
  const button = event.target.closest("[data-act]");
  if (!button) return;
  const act = button.dataset.act;
  try {
    if (act === "close-card") {
      document.getElementById("word-card").hidden = true;
    } else if (act === "filter") {
      state.levelFilter = button.dataset.level;
      await render();
    } else if (act === "scan") {
      button.disabled = true;
      flash("正在扫描资料文件夹…");
      const data = await api("/api/scan", { method: "POST" });
      sessionStorage.setItem("cet-scan", JSON.stringify(data));
      flash("");
      await render();
    } else if (act === "delete-paper") {
      if (!confirm("删除这份练习卷？错题本里已经记下的题会保留。")) return;
      await api(`/api/papers/${button.dataset.id}`, { method: "DELETE" });
      await render();
    } else if (act === "delete-text") {
      await api(`/api/unparsed/${button.dataset.id}`, { method: "DELETE" });
      await render();
    } else if (act === "save" || act === "save-start") {
      button.disabled = true;
      await saveDraft(act === "save-start");
    } else if (act === "add-section") {
      document.getElementById("sections").insertAdjacentHTML("beforeend", sectionEditor({ id: uid(), kind: "reading", title: "新的一部分", questions: [] }));
    } else if (act === "add-q") {
      const section = button.closest("[data-section-id]");
      section.querySelector(".qs").insertAdjacentHTML("beforeend", questionEditor({ id: uid(), qtype: "single" }));
    } else if (act === "del-q") {
      button.closest(".q-edit").remove();
    } else if (act === "del-section") {
      button.closest("[data-section-id]").remove();
    } else if (act === "reparse") {
      if (!state.draft || !state.draft.paper_id) return;
      if (!confirm("用保存的原文重新解析？当前页面上还没保存的修改会被覆盖。")) return;
      const data = await api(`/api/papers/${state.draft.paper_id}/reparse`, { method: "POST" });
      state.draft.paper = data.paper;
      state.draft.raw_text = data.raw_text || state.draft.raw_text;
      drawEditor(state.draft);
    } else if (act === "section") {
      await saveCurrentSection();
      state.sectionIndex = Number(button.dataset.index);
      drawSection();
    } else if (act === "submit-group") {
      await submitCurrentGroup();
    } else if (act === "submit") {
      await submitPractice();
    } else if (act === "reopen-group") {
      await api(`/api/papers/${button.dataset.id}/groups/${button.dataset.group}/reopen`, { method: "POST" });
      location.hash = `#/part/${encodeURIComponent(button.dataset.id)}/${button.dataset.group}`;
    } else if (act === "audio-toggle") {
      const audio = document.querySelector(`audio[data-audio="${CSS.escape(button.dataset.id)}"]`);
      if (!audio) return;
      if (audio.paused) await audio.play();
      else audio.pause();
    } else if (act === "audio-pick") {
      if (!state.screen) return;
      state.screen.audioId = button.dataset.id;
      refreshPlayer();
    } else if (act === "audio-remove") {
      const paper = state.screen && state.screen.paper;
      if (!paper) return;
      await api(`/api/papers/${paper.id}/audio/${button.dataset.id}`, { method: "DELETE" });
      paper.audio = (paper.audio || []).filter((item) => item.id !== button.dataset.id);
      if (state.screen.audioId === button.dataset.id) state.screen.audioId = (paper.audio.slice(-1)[0] || {}).id || "";
      refreshPlayer();
      drawSection();
    } else if (act === "preview-essay") {
      await previewEssay(button.dataset.id);
    } else if (act === "model") {
      await revealModel(button.dataset.id);
    } else if (act === "wrong-tab") {
      state.wrongStatus = button.dataset.status;
      await render();
    } else if (act === "retry-one") {
      await startRetry([button.dataset.id]);
    } else if (act === "retry-checked") {
      const ids = [...document.querySelectorAll(".wrong-check:checked")].map((box) => box.value);
      if (!ids.length) {
        flash("先勾选要重做的题。", "warn");
        return;
      }
      await startRetry(ids);
    } else if (act === "retry-all") {
      await startRetry(null);
    } else if (act === "master") {
      const on = button.dataset.on === "1";
      await api(`/api/wrong/${button.dataset.id}/mastered`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mastered: !on }),
      });
      await render();
    } else if (act === "drop-wrong") {
      if (!confirm("把这道题移出错题本？")) return;
      await api(`/api/wrong/${button.dataset.id}`, { method: "DELETE" });
      await render();
    } else if (act === "restore") {
      if (!confirm("用内置词表替换现在这份？")) return;
      await api("/api/vocab/restore", { method: "POST" });
      flash("已恢复内置词表。", "ok");
      await render();
    } else if (act === "promote") {
      const saved = await api(`/api/unparsed/${button.dataset.id}/save`, { method: "POST" });
      location.hash = `#/edit/${saved.id}`;
    }
  } catch (err) {
    flash(err.message, "bad");
    if (button) button.disabled = false;
  }
});

document.addEventListener("change", (event) => {
  if (event.target.matches(".opt input[type='radio']")) {
    const name = event.target.name;
    document.querySelectorAll(`input[name="${CSS.escape(name)}"]`).forEach((input) => {
      const row = input.closest(".opt");
      if (row) row.classList.toggle("selected", input.checked);
    });
  }
  if (event.target.id === "common-toggle") {
    state.includeCommon = event.target.checked;
    localStorage.setItem("cet-common", event.target.checked ? "1" : "0");
    annotateRoot(appEl());
    return;
  }
  if (state.screen && state.screen.name === "practice") {
    updateProgress();
    scheduleSectionSave();
  }
});

document.addEventListener("input", (event) => {
  if (state.screen && state.screen.name === "practice" && event.target.closest("#sheet")) {
    updateProgress();
    scheduleSectionSave();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") document.getElementById("word-card").hidden = true;
});

async function startRetry(ids) {
  const body = ids ? { ids } : { all_open: true };
  const data = await api("/api/wrong/session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  sessionStorage.setItem("cet-retry", JSON.stringify(data.paper));
  if ((location.hash || "") === "#/retry") await render();
  else location.hash = "#/retry";
}

window.addEventListener("hashchange", () => { flash(""); render(); });
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => {
  if (!event.target.closest("#drop")) event.preventDefault();
});
render();
