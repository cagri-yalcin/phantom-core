// Phantom Core panel.
//
// Every value that comes from the API reaches the page through textContent or
// an attribute set by property, never through innerHTML. Event fields are
// attacker-influenced in a real deployment (an actor name is whatever the log
// said it was), so the panel treats them as text, always. A test enforces this
// by refusing any innerHTML/outerHTML/insertAdjacentHTML/document.write here.

"use strict";

const API = "/api/v1";
const POLL_MS = 400;
const POLL_LIMIT = 150;

const CONTRIBUTION_LABELS = {
  severity_base: "Temel şiddet",
  rule_prior: "Örüntü önceliği",
  volume: "Hacim",
  velocity: "Hız",
  asset_criticality: "Varlık kritikliği",
  chain_depth: "Zincir derinliği",
  baseline_deviation: "Taban çizgisinden sapma",
  recency_decay: "Tazelik azalması",
};

const LEVEL_LABELS = {
  info: "bilgi",
  low: "düşük",
  medium: "orta",
  high: "yüksek",
  critical: "kritik",
};

const VERDICT_LABELS = {
  open: "açık",
  confirmed: "gerçek tehdit",
  false_positive: "yanlış alarm",
};

const STAGE_LABELS = {
  recon_access: "deneme",
  access: "erişim",
  post_access: "erişim sonrası",
  other: "diğer",
};

const state = { runs: [], current: null, findings: [], selected: null, key: "", readOnly: false };

// ------------------------------------------------------------------ helpers

function el(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  if (options.text !== undefined) node.textContent = String(options.text);
  if (options.cls) node.className = options.cls;
  if (options.title) node.title = String(options.title);
  for (const child of children) {
    if (child !== null && child !== undefined) node.appendChild(child);
  }
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function $(id) {
  return document.getElementById(id);
}

// ---------------------------------------------------------------- API keys
// Only when the server has api.auth.enabled. The key lives in sessionStorage:
// gone when the tab closes, never in a URL, never written into the page.

const KEY_STORAGE = "phantom-core-api-key";

function storedKey() {
  try { return sessionStorage.getItem(KEY_STORAGE) || ""; } catch (e) { return ""; }
}

function storeKey(key) {
  try {
    if (key) sessionStorage.setItem(KEY_STORAGE, key);
    else sessionStorage.removeItem(KEY_STORAGE);
  } catch (e) { /* storage unavailable: the key lasts until reload */ }
  state.key = key;
}

function withKey(init) {
  const options = Object.assign({}, init || {});
  if (state.key) {
    options.headers = Object.assign({}, options.headers || {}, { Authorization: "Bearer " + state.key });
  }
  return options;
}

class AuthError extends Error {}

async function api(path, init) {
  const response = await fetch(API + path, withKey(init));
  if (response.status === 401) {
    storeKey("");
    showKeyForm(true);
    throw new AuthError("AUTH_REQUIRED: API anahtarı gerekli ya da geçersiz");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const code = body && body.error_code ? body.error_code : "HTTP_" + response.status;
    const message = body && body.message ? body.message : response.statusText;
    throw new Error(code + ": " + message);
  }
  return body;
}

function formatTime(iso) {
  if (!iso) return "-";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString("tr-TR");
}

function setStatus(text, kind) {
  const node = $("run-status");
  node.textContent = text;
  node.className = "status" + (kind ? " " + kind : "");
}

// ------------------------------------------------------------------ sources

async function loadSources() {
  const select = $("source-select");
  clear(select);
  try {
    const { sources } = await api("/sources");
    if (!sources.length) {
      select.appendChild(el("option", { text: "izinli dizinde dosya yok" }));
      $("run-button").disabled = true;
      return;
    }
    for (const source of sources) {
      const option = el("option", { text: source.path });
      option.value = source.path;
      option.dataset.format = source.format;
      select.appendChild(option);
    }
  } catch (error) {
    select.appendChild(el("option", { text: "kaynaklar okunamadı" }));
    setStatus(error.message, "error");
  }
}

async function startAnalysis() {
  const select = $("source-select");
  const option = select.options[select.selectedIndex];
  if (!option || !option.value) return;
  const button = $("run-button");
  button.disabled = true;
  setStatus("kuyruğa alındı…");
  try {
    const accepted = await api("/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: { type: option.dataset.format, path: option.value } }),
    });
    const run = await pollUntilDone(accepted.run_id);
    if (run.status === "completed") {
      setStatus("tamamlandı", "ok");
      await loadRuns();
      await selectRun(run.run_id);
    } else {
      setStatus("başarısız: " + (run.error_message || run.error_code || "bilinmiyor"), "error");
      await loadRuns();
    }
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

async function pollUntilDone(runId) {
  for (let attempt = 0; attempt < POLL_LIMIT; attempt += 1) {
    try {
      const run = await api("/analyses/" + encodeURIComponent(runId));
      if (run.status === "completed" || run.status === "failed") return run;
      setStatus(run.status === "running" ? "çalışıyor…" : "kuyrukta…");
    } catch (error) {
      // Jobs are visible from submission (AIL-028); tolerate a 404 anyway so an
      // older server keeps working with this panel.
      if (!String(error.message).startsWith("RUN_NOT_FOUND")) throw error;
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error("zaman aşımı: analiz bitmedi");
}

// --------------------------------------------------------------------- runs

async function loadRuns() {
  const { runs } = await api("/runs?limit=50");
  state.runs = runs;
  const list = $("run-list");
  clear(list);
  if (!runs.length) {
    list.appendChild(el("li", { cls: "muted", text: "henüz çalıştırma yok" }));
  }
  for (const run of runs) {
    const item = el("li", { cls: "run-item" + (state.current === run.run_id ? " active" : "") }, [
      el("span", { cls: "run-id", text: run.run_id }),
      el("span", { cls: "badge " + run.status, text: run.status }),
      el("span", {
        cls: "run-counts muted",
        text: `${run.counts.valid} geçerli · ${run.counts.duplicate} tekrar · ${run.counts.invalid} hatalı`,
      }),
    ]);
    item.tabIndex = 0;
    item.addEventListener("click", () => selectRun(run.run_id));
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter") selectRun(run.run_id);
    });
    list.appendChild(item);
  }
  fillDiffSelects(runs);
}

function fillDiffSelects(runs) {
  for (const id of ["diff-a", "diff-b"]) {
    const select = $(id);
    const previous = select.value;
    clear(select);
    for (const run of runs) {
      const option = el("option", { text: `${run.run_id} (${formatTime(run.created_at)})` });
      option.value = run.run_id;
      select.appendChild(option);
    }
    if (previous) select.value = previous;
  }
  if (runs.length > 1 && !$("diff-a").dataset.touched) {
    $("diff-a").value = runs[1].run_id;
    $("diff-b").value = runs[0].run_id;
  }
}

async function selectRun(runId) {
  const [run, findings, incidents, report] = await Promise.all([
    api("/analyses/" + encodeURIComponent(runId)),
    api("/analyses/" + encodeURIComponent(runId) + "/findings"),
    api("/analyses/" + encodeURIComponent(runId) + "/incidents"),
    api("/analyses/" + encodeURIComponent(runId) + "/report?format=json"),
  ]);
  state.current = run.run_id;
  state.findings = findings.findings;
  state.selected = null;

  $("empty-state").hidden = true;
  $("diff-view").hidden = true;
  $("run-view").hidden = false;

  renderRun(run, report);
  renderFindings();
  renderIncidents(incidents.incidents);
  renderRejected(report.rejected_records || []);
  renderDetail(null);
  await loadRuns();
  if (state.findings.length) selectFinding(state.findings[0].finding_id);
}

function renderRun(run, report) {
  $("run-title").textContent = run.run_id;
  $("run-subtitle").textContent =
    `${formatTime(run.created_at)} · referans zaman ${formatTime(run.reference_time)}`;

  const base = API + "/analyses/" + encodeURIComponent(run.run_id) + "/report";
  $("download-json").href = base + "?format=json";
  $("download-csv").href = base + "?format=csv";
  $("download-pdf").href = base + "?format=pdf";
  $("download-json").dataset.filename = run.run_id + ".json";
  $("download-csv").dataset.filename = run.run_id + ".csv";
  $("download-pdf").dataset.filename = run.run_id + ".pdf";

  const summary = report.summary || {};
  const stats = $("stats");
  clear(stats);
  const cards = [
    ["Toplam kayıt", summary.total_records],
    ["Geçerli", summary.valid_events],
    ["Tekrar", summary.duplicate_records],
    ["Hatalı", summary.invalid_records],
    ["Olay zinciri", summary.incidents],
    ["Bulgu", summary.findings],
  ];
  for (const [label, value] of cards) {
    stats.appendChild(
      el("div", { cls: "stat" }, [
        el("span", { cls: "stat-value", text: value === undefined ? "-" : value }),
        el("span", { cls: "stat-label", text: label }),
      ]),
    );
  }

  const fingerprint = $("fingerprint");
  clear(fingerprint);
  const parts = [
    ["Değer", run.fingerprint.value],
    ["Veri", run.fingerprint.data_hash],
    ["Konfigürasyon", run.fingerprint.config_hash],
    ["Kural seti", run.fingerprint.ruleset_version],
    ["Kod", run.fingerprint.code_version],
    ["Taban çizgisi", run.fingerprint.baseline_state],
  ];
  for (const [label, value] of parts) {
    fingerprint.appendChild(el("dt", { text: label }));
    fingerprint.appendChild(el("dd", { text: value }));
  }
}

// ----------------------------------------------------------------- findings

function renderFindings() {
  const body = $("finding-rows");
  clear(body);
  $("finding-count").textContent = String(state.findings.length);
  if (!state.findings.length) {
    $("hint-filter").hidden = true;
    const row = el("tr", {}, [el("td", { cls: "muted", text: "Bu çalıştırmada bulgu yok." })]);
    row.firstChild.colSpan = 4;
    body.appendChild(row);
    return;
  }
  const hinted = state.findings.filter((f) => f.hint).length;
  $("hint-filter").hidden = !hinted;
  $("hint-count").textContent = String(hinted);
  const hide = hinted > 0 && $("hide-hinted").checked;
  for (const finding of state.findings) {
    if (hide && finding.hint) continue;
    const bar = el("span", { cls: "score-bar" }, [el("span", { cls: "score-fill " + finding.level })]);
    bar.firstChild.style.width = Math.max(2, Math.min(100, finding.score)) + "%";
    const row = el("tr", { cls: state.selected === finding.finding_id ? "selected" : "" }, [
      el("td", { cls: "score-cell" }, [el("span", { cls: "score-number", text: finding.score.toFixed(2) }), bar]),
      el("td", {}, [el("span", { cls: "level " + finding.level, text: LEVEL_LABELS[finding.level] || finding.level })]),
      el("td", { cls: "mono", text: finding.rule_id }),
      el("td", {}, [
        el("span", { text: finding.title }),
        verdictOf(finding) === "open"
          ? null
          : el("span", { cls: "verdict " + verdictOf(finding), text: VERDICT_LABELS[verdictOf(finding)] }),
        finding.hint ? el("span", { cls: "hint-tag", text: "yazım hatası?" }) : null,
      ]),
    ]);
    row.tabIndex = 0;
    row.addEventListener("click", () => selectFinding(finding.finding_id));
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter") selectFinding(finding.finding_id);
    });
    body.appendChild(row);
  }
}

function selectFinding(findingId) {
  state.selected = findingId;
  renderFindings();
  renderDetail(state.findings.find((f) => f.finding_id === findingId) || null);
}

function verdictOf(finding) {
  return finding.decision ? finding.decision.verdict : "open";
}

function triageButtons() {
  return document.querySelectorAll(".triage-buttons button");
}

function renderDecision(finding) {
  const decision = finding.decision;
  $("triage-current").textContent = decision
    ? `${VERDICT_LABELS[decision.verdict]} · ${decision.decided_by} · ${formatTime(decision.decided_at)}` +
      (decision.note ? ` · ${decision.note}` : "")
    : "Henüz karar verilmedi. Karar puanı değiştirmez.";
  for (const button of triageButtons()) {
    button.disabled = state.readOnly || button.dataset.verdict === verdictOf(finding);
  }
  $("triage-note").disabled = state.readOnly;
}

async function decide(verdict) {
  const finding = state.findings.find((f) => f.finding_id === state.selected);
  if (!finding || !state.current) return;
  for (const button of triageButtons()) button.disabled = true;
  try {
    const path = "/analyses/" + encodeURIComponent(state.current) + "/findings/" +
      encodeURIComponent(finding.finding_id) + "/decisions";
    finding.decision = await api(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verdict, note: $("triage-note").value }),
    });
    if (state.selected === finding.finding_id) $("triage-note").value = "";
    renderFindings();
  } catch (error) {
    if (!(error instanceof AuthError)) setStatus(error.message, "error");
  } finally {
    if (state.selected === finding.finding_id) renderDecision(finding);
  }
}

async function explainSelected() {
  const finding = state.findings.find((f) => f.finding_id === state.selected);
  if (!finding || !state.current) return;
  const button = $("explain-button");
  button.disabled = true;
  button.textContent = "Açıklanıyor…";
  try {
    const path = "/analyses/" + encodeURIComponent(state.current) + "/findings/" +
      encodeURIComponent(finding.finding_id) + "/explanation";
    const result = await api(path);
    if (state.selected !== finding.finding_id) return;
    $("explain-text").textContent = result.text;
    const parts = [result.source.startsWith("llm:") ? "Kaynak: yerel model " + result.source.slice(4) : "Kaynak: kural tabanlı"];
    if (!result.verified) parts.push("Doğrulanamayan: " + result.unverified.join(", "));
    for (const note of result.notes || []) parts.push(note);
    parts.push(result.disclaimer);
    $("explain-meta").textContent = parts.join(" · ");
    $("explain-box").classList.toggle("unverified", !result.verified);
    $("explain-box").hidden = false;
  } catch (error) {
    if (!(error instanceof AuthError)) setStatus(error.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Açıkla";
  }
}

function renderDetail(finding) {
  $("detail-empty").hidden = Boolean(finding);
  $("detail-body").hidden = !finding;
  $("explain-box").hidden = true;
  if (!finding) return;

  $("triage-note").value = "";
  renderDecision(finding);
  $("detail-title").textContent = finding.title;
  const techniques = finding.attack || [];
  $("detail-attack").textContent = techniques.length
    ? "MITRE ATT&CK: " + techniques.map((t) => `${t.technique_id} ${t.name}`).join(" · ")
    : "";
  $("detail-hint").hidden = !finding.hint;
  $("detail-hint").textContent = finding.hint
    ? `Ön değerlendirme: ${finding.hint.text} Puanı değiştirmez; karar senin.`
    : "";
  $("detail-score").textContent = finding.score.toFixed(2);
  const raw = finding.contributions.reduce((sum, c) => sum + c.value, 0);
  $("detail-formula").textContent =
    `S = ${raw.toFixed(2)} → puan = 100 · (1 − e^(−S/τ)) · ${LEVEL_LABELS[finding.level] || finding.level}`;

  const container = $("contributions");
  clear(container);
  const peak = Math.max(1, ...finding.contributions.map((c) => Math.abs(c.value)));
  for (const contribution of finding.contributions) {
    const width = (Math.abs(contribution.value) / peak) * 50;
    const fill = el("span", { cls: "contrib-fill " + (contribution.value < 0 ? "negative" : "positive") });
    fill.style.width = width + "%";
    if (contribution.value < 0) fill.style.right = "50%";
    else fill.style.left = "50%";

    container.appendChild(
      el("div", { cls: "contrib" }, [
        el("div", { cls: "contrib-head" }, [
          el("span", { cls: "contrib-name", text: CONTRIBUTION_LABELS[contribution.name] || contribution.name }),
          el("span", {
            cls: "contrib-value " + (contribution.value < 0 ? "negative" : contribution.value > 0 ? "positive" : "zero"),
            text: (contribution.value > 0 ? "+" : "") + contribution.value.toFixed(2),
          }),
        ]),
        el("div", { cls: "contrib-track" }, [el("span", { cls: "contrib-axis" }), fill]),
        el("p", { cls: "contrib-reason", text: contribution.reason }),
      ]),
    );
  }

  loadEvidence(finding);
}

// ------------------------------------------------------- evidence timeline

const MAX_LANES = 10;

function elapsed(seconds) {
  if (seconds < 60) return `+${Math.round(seconds)} sn`;
  if (seconds < 3600) return `+${Math.floor(seconds / 60)} dk ${Math.round(seconds % 60)} sn`;
  return `+${Math.floor(seconds / 3600)} sa ${Math.floor((seconds % 3600) / 60)} dk`;
}

async function loadEvidence(finding) {
  clear($("evidence"));
  clear($("timeline"));
  $("evidence-note").textContent = "yükleniyor…";
  try {
    const path = "/analyses/" + encodeURIComponent(state.current) + "/findings/" +
      encodeURIComponent(finding.finding_id) + "/evidence";
    const result = await api(path);
    if (state.selected !== finding.finding_id) return; // another row was chosen meanwhile
    renderEvidence(result);
  } catch (error) {
    if (state.selected === finding.finding_id) $("evidence-note").textContent = error.message;
  }
}

function renderEvidence({ events, total, truncated }) {
  const times = events.map((e) => new Date(e.timestamp).getTime());
  const start = times[0];
  const span = times[times.length - 1] - start;

  const body = $("evidence");
  events.forEach((event, i) => {
    body.appendChild(
      el("tr", {}, [
        el("td", { cls: "mono", text: i === 0 ? formatTime(event.timestamp) : elapsed((times[i] - start) / 1000) }),
        el("td", {}, [el("span", { cls: "dot sev-" + event.severity }), el("span", { text: event.event_type })]),
        el("td", { text: event.actor }),
        el("td", { text: event.asset_id }),
        el("td", { cls: "mono muted", text: event.event_id }),
      ]),
    );
  });

  // One lane per asset: a brute force is one busy lane, lateral movement is a staircase.
  const lanes = new Map();
  events.forEach((event, i) => {
    if (!lanes.has(event.asset_id)) lanes.set(event.asset_id, []);
    lanes.get(event.asset_id).push(i);
  });
  const timeline = $("timeline");
  for (const [asset, indexes] of [...lanes].slice(0, MAX_LANES)) {
    const track = el("div", { cls: "lane-track" });
    for (const i of indexes) {
      const dot = el("span", {
        cls: "lane-dot sev-" + events[i].severity,
        title: `${events[i].event_type} · ${events[i].actor} · ${formatTime(events[i].timestamp)}`,
      });
      dot.style.left = (span ? ((times[i] - start) / span) * 100 : 50) + "%";
      track.appendChild(dot);
    }
    timeline.appendChild(el("div", { cls: "lane" }, [el("span", { cls: "lane-name mono", text: asset, title: asset }), track]));
  }
  const notes = [`${total} olay, ${elapsed(span / 1000).slice(1)} içinde`];
  if (truncated) notes.push(`ilk ${events.length} tanesi gösteriliyor`);
  if (lanes.size > MAX_LANES) notes.push(`${lanes.size} varlığın ilk ${MAX_LANES} tanesi çizildi`);
  $("evidence-note").textContent = notes.join(" · ");
}

// ---------------------------------------------------------------- incidents

function renderIncidents(incidents) {
  const container = $("incidents");
  clear(container);
  $("incident-count").textContent = String(incidents.length);
  for (const incident of incidents) {
    const stages = el(
      "div",
      { cls: "chips" },
      incident.stages.map((stage) => el("span", { cls: "chip stage " + stage, text: STAGE_LABELS[stage] || stage })),
    );
    container.appendChild(
      el("div", { cls: "incident" }, [
        el("div", { cls: "incident-head" }, [
          el("span", { cls: "mono", text: incident.incident_id }),
          el("span", { cls: "muted", text: `${formatTime(incident.started_at)} → ${formatTime(incident.ended_at)}` }),
        ]),
        el("p", {
          text: `aktör: ${incident.actors.join(", ")} · varlık: ${incident.assets.join(", ")} · ${incident.event_ids.length} olay`,
        }),
        stages,
      ]),
    );
  }
}

function renderRejected(records) {
  $("rejected-panel").hidden = !records.length;
  const list = $("rejected");
  clear(list);
  for (const record of records) {
    list.appendChild(
      el("li", {}, [
        el("span", { cls: "mono", text: `satır ${record.line_no}` }),
        el("span", { text: " — " + record.reasons.join("; ") }),
      ]),
    );
  }
}

// --------------------------------------------------------------------- diff

const DIFF_CAUSES = {
  data_hash: "veri",
  config_hash: "konfigürasyon",
  ruleset_version: "kural seti",
  code_version: "kod sürümü",
  baseline_state: "taban çizgisi",
};

async function showDiff() {
  const a = $("diff-a").value;
  const b = $("diff-b").value;
  if (!a || !b) return;
  const diff = await api(`/runs/diff?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);

  $("empty-state").hidden = true;
  $("run-view").hidden = true;
  $("diff-view").hidden = false;

  const causes = diff.fingerprint_differs_in.map((key) => DIFF_CAUSES[key] || key);
  $("diff-cause").textContent = causes.length
    ? `Parmak izi şu bileşenlerde farklı: ${causes.join(", ")}.`
    : "Parmak izleri aynı: iki çalıştırma aynı analiz.";

  const body = $("diff-body");
  clear(body);
  const groups = [
    ["Yeni bulgular", diff.added, "added"],
    ["Kaybolan bulgular", diff.removed, "removed"],
  ];
  for (const [title, ids, cls] of groups) {
    body.appendChild(el("h3", { text: `${title} (${ids.length})` }));
    body.appendChild(el("div", { cls: "chips" }, ids.map((id) => el("span", { cls: "chip mono " + cls, text: id }))));
  }
  body.appendChild(el("h3", { text: `Puanı değişenler (${diff.changed.length})` }));
  for (const change of diff.changed) {
    body.appendChild(
      el("p", {
        cls: "mono",
        text: `${change.rule_id} ${change.finding_id}: ${change.score_before.toFixed(2)} → ${change.score_after.toFixed(2)}`,
      }),
    );
  }
}

// -------------------------------------------------------------------- start

async function loadHealth() {
  try {
    const health = await api("/health");
    $("health").textContent = `v${health.code_version} · şema ${health.schema_version}`;
    return health;
  } catch (error) {
    $("health").textContent = "API'ye ulaşılamıyor";
    return null;
  }
}

function showKeyForm(failed) {
  $("key-form").hidden = false;
  $("key-form").classList.toggle("error", Boolean(failed));
  $("whoami").textContent = "";
  $("key-input").focus();
}

async function loadIdentity() {
  const me = await api("/whoami");
  $("key-form").hidden = true;
  $("whoami").textContent = me.auth === "api_key" ? `${me.name} · ${me.role}` : "";
  // The server enforces roles; this only avoids offering a button that would fail.
  state.readOnly = me.role === "viewer";
  $("run-button").disabled = me.role === "viewer";
  $("run-button").title = me.role === "viewer" ? "viewer rolü analiz başlatamaz" : "";
}

// With a key, a plain link cannot carry the Authorization header, so reports
// are fetched and saved from memory instead.
async function download(event) {
  if (!state.key) return;
  event.preventDefault();
  const link = event.currentTarget;
  try {
    const response = await fetch(link.getAttribute("href"), withKey());
    if (!response.ok) throw new Error("HTTP_" + response.status);
    const url = URL.createObjectURL(await response.blob());
    const temp = document.createElement("a");
    temp.href = url;
    temp.download = link.dataset.filename || "report";
    document.body.appendChild(temp);
    temp.click();
    temp.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    setStatus(error.message, "error");
  }
}

async function loadEverything() {
  await loadIdentity();
  await loadSources();
  await loadRuns();
  if (state.runs.length) await selectRun(state.runs[0].run_id);
}

document.addEventListener("DOMContentLoaded", async () => {
  state.key = storedKey();
  $("key-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    storeKey($("key-input").value.trim());
    $("key-input").value = "";
    try { await loadEverything(); } catch (error) { if (!(error instanceof AuthError)) setStatus(error.message, "error"); }
  });
  $("explain-button").addEventListener("click", explainSelected);
  $("hide-hinted").addEventListener("change", renderFindings);
  for (const button of triageButtons()) {
    button.addEventListener("click", () => decide(button.dataset.verdict));
  }
  for (const id of ["download-json", "download-csv", "download-pdf"]) {
    $(id).addEventListener("click", download);
  }
  $("run-button").addEventListener("click", startAnalysis);
  $("diff-button").addEventListener("click", () => showDiff().catch((e) => setStatus(e.message, "error")));
  for (const id of ["diff-a", "diff-b"]) {
    $(id).addEventListener("change", () => { $("diff-a").dataset.touched = "1"; });
  }
  const health = await loadHealth();
  if (health && health.auth === "api_key" && !state.key) {
    showKeyForm(false);
    return;
  }
  try { await loadEverything(); } catch (error) { if (!(error instanceof AuthError)) setStatus(error.message, "error"); }
});
