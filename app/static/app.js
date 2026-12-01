// MATLAB to Python, with proof: frontend.
// Plain ES module, no framework. Every dynamic string goes through textContent (never innerHTML):
// MATLAB source, variable names and model output are untrusted.

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = String(text);
  return n;
};

const VERDICT_WORDS = {
  verified: "Verified",
  verified_final_only: "Final values match",
  partial: "Partly verified",
  failed: "Doesn't match",
  cant_verify: "Can't check",
  rejected: "Not accepted",
  error: "Error",
};
const STATUS_WORDS = { match: "matches", mismatch: "differs", missing: "missing", not_reached: "not reached", pending: "pending" };
const STAGE_ORDER = ["precheck", "translate", "run", "compare", "repair", "verdict"];

// Static demo (free Hugging Face static Space): no server, recorded runs replayed in the browser.
const REPLAY = document.querySelector('meta[name="mm-mode"]')?.content === "replay";
const normalise = (src) => src.replace(/\r\n?/g, "\n").trim() + "\n";

const state = {
  examples: [],
  source: null,          // MATLAB text the current marks belong to
  es: null,
  rounds: [],            // [{index, python}]
  selectedRound: null,
  checkpoints: [],       // rows from the latest compare event
  divergence: null,
  verdict: null,
  log: [],
  mode: "agent",
  maxRounds: 5,
};

/* ------------------------------------------------------------------ editor + gutter */
const ta = $("matlab");
const gutter = $("gutter");

function lineMarks() {
  // MATLAB line -> worst status among its checkpoints; the first divergence gets its own mark.
  const marks = new Map();
  const rank = { match: 0, pending: 1, missing: 2, not_reached: 2, mismatch: 3 };
  const first = state.checkpoints.find((c) => c.status !== "match");
  for (const c of state.checkpoints) {
    if (c.line == null) continue;
    const prev = marks.get(c.line);
    if (!prev || rank[c.status] > rank[prev]) marks.set(c.line, c.status);
  }
  if (first && first.line != null) marks.set(first.line, "first");
  return marks;
}

function renderGutter() {
  const n = Math.max(1, ta.value.split("\n").length);
  const marks = ta.value === state.source ? lineMarks() : new Map();
  gutter.replaceChildren();
  for (let i = 1; i <= n; i++) {
    const row = el("div");
    const status = marks.get(i);
    if (status === "first") row.className = "mismatch first";
    else if (status) row.className = status;
    row.append(el("span", "mark"), el("span", "num", i));
    if (status) row.title = status === "first" ? "First line that differs" : `Checkpoint: ${STATUS_WORDS[status] || status}`;
    gutter.append(row);
  }
  gutter.scrollTop = ta.scrollTop;
}

ta.addEventListener("input", () => {
  if (state.source !== null && ta.value !== state.source) {
    $("callout").hidden = true;
  }
  renderGutter();
});
ta.addEventListener("scroll", () => { gutter.scrollTop = ta.scrollTop; });

function focusMatlabLine(line) {
  const lines = ta.value.split("\n");
  if (line < 1 || line > lines.length) return;
  let start = 0;
  for (let i = 0; i < line - 1; i++) start += lines[i].length + 1;
  ta.focus({ preventScroll: true });
  ta.setSelectionRange(start, start + lines[line - 1].length);
  const lh = parseFloat(getComputedStyle(ta).lineHeight) || 24;
  ta.scrollTop = Math.max(0, (line - 4) * lh);
  for (const row of gutter.children) row.classList.remove("focus");
  gutter.children[line - 1]?.classList.add("focus");
  gutter.scrollTop = ta.scrollTop;
}

/* ------------------------------------------------------------------ python view */
function diffChanged(prev, next) {
  // Lines of `next` not in the longest common subsequence with `prev`.
  const a = prev.split("\n"), b = next.split("\n");
  const m = a.length, n = b.length;
  const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--)
    for (let j = n - 1; j >= 0; j--)
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const changed = new Set();
  let i = 0, j = 0;
  while (j < n) {
    if (i < m && a[i] === b[j]) { i++; j++; }
    else if (i < m && dp[i + 1][j] >= dp[i][j + 1]) i++;
    else { changed.add(j); j++; }
  }
  return changed;
}

function renderPython() {
  const view = $("python");
  const tabs = $("rounds");
  tabs.replaceChildren();
  if (!state.rounds.length) return;
  for (const r of state.rounds) {
    const b = el("button", null, `Attempt ${r.index}`);
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(r.index === state.selectedRound));
    b.addEventListener("click", () => { state.selectedRound = r.index; renderPython(); });
    tabs.append(b);
  }
  const k = state.rounds.findIndex((r) => r.index === state.selectedRound);
  const cur = state.rounds[k];
  const changed = k > 0 ? diffChanged(state.rounds[k - 1].python, cur.python) : new Set();
  view.replaceChildren();
  cur.python.split("\n").forEach((text, i) => {
    const line = el("div", changed.has(i) ? "code-line changed" : "code-line");
    line.append(el("span", "n", i + 1), el("span", "t", text || " "));
    view.append(line);
  });
}

/* ------------------------------------------------------------------ checkpoints table */
function renderCheckpoints(flashChanged = false, previous = []) {
  const body = $("ck-body");
  body.replaceChildren();
  if (!state.checkpoints.length) {
    const tr = el("tr", "placeholder");
    const td = el("td", null, "No checkpoints for this run.");
    td.colSpan = 4;
    tr.append(td);
    body.append(tr);
    return;
  }
  const firstIdx = state.checkpoints.findIndex((c) => c.status !== "match");
  state.checkpoints.forEach((c, i) => {
    const tr = el("tr");
    if (i === firstIdx) tr.classList.add("first-div");
    if (flashChanged && previous[i] && previous[i].status !== c.status) tr.classList.add("flash");
    if (c.line != null) {
      tr.dataset.line = c.line;
      tr.tabIndex = 0;
      tr.addEventListener("click", () => focusMatlabLine(c.line));
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter") focusMatlabLine(c.line); });
    }
    const [name, out] = c.name.split("#");
    const label = out ? `${name} → output ${out}` : name;
    tr.append(el("td", "var", label), el("td", "num", out ? `call ${c.occurrence}` : `#${c.occurrence}`),
      el("td", "num", c.line ?? ""));
    const tdS = el("td");
    tdS.append(el("span", `chip ${c.status}`, STATUS_WORDS[c.status] || c.status));
    tr.append(tdS);
    body.append(tr);
  });
  const matched = state.checkpoints.filter((c) => c.status === "match").length;
  $("ck-summary").textContent = `${matched} of ${state.checkpoints.length} values match`;
}

function renderCallout() {
  const box = $("callout");
  if (!state.divergence) { box.hidden = true; return; }
  // First two meaningful lines of the divergence report.
  const lines = state.divergence.split("\n").filter((l) => l.trim() && !l.startsWith("Checkpoints matched"));
  box.replaceChildren(el("strong", null, `${(lines[0] || "").replace(/^First divergence:\s*/, "First line that differs: ")}`), el("br"), el("span", null, (lines[1] || "").trim()));
  box.hidden = false;
}

/* ------------------------------------------------------------------ log */
function addLog(cls, text) {
  const list = $("log");
  if (list.querySelector(".placeholder")) list.replaceChildren();
  const li = el("li", cls, text);
  list.append(li);
  list.scrollTop = list.scrollHeight;   // scroll the log box only, never the page
  state.log.push({ cls, text });
}

function toolLabel(tool, args) {
  if (!args || args === "None" || args === "{}") return `${tool}()`;
  return `${tool}(${String(args).slice(0, 140)}${String(args).length > 140 ? "…" : ""})`;
}

/* ------------------------------------------------------------------ stages + status */
function setStage(stage, cls = "active") {
  const idx = STAGE_ORDER.indexOf(stage);
  for (const li of $("stages").children) {
    const i = STAGE_ORDER.indexOf(li.dataset.stage);
    li.classList.remove("active", "done", "failed");
    if (i < idx) li.classList.add("done");
    else if (i === idx) li.classList.add(cls);
  }
}
function status(text, isError = false) {
  const s = $("status-line");
  s.textContent = text;
  s.title = text;
  s.classList.toggle("error", isError);
}

/* ------------------------------------------------------------------ verdict */
function resetVerdict() {
  $("verdict").className = "verdict idle";
  $("verdict-word").textContent = "Working on it";
  $("verdict-detail").textContent = "The result appears here when the check is done.";
}

function renderVerdict(v) {
  const box = $("verdict");
  box.className = `verdict ${v.verdict}`;
  $("verdict-word").textContent = VERDICT_WORDS[v.verdict] || v.verdict;
  // One sentence for the outcome, one for the cost. The counts are only spelled out when the
  // pipeline sent no message (its message already states them).
  const counts = [];
  if (!v.message && v.checkpoints_total) counts.push(`${v.checkpoints_matched} of ${v.checkpoints_total} recorded values match`);
  if (!v.message && v.total) counts.push(`${v.matched} of ${v.total} final variables match`);
  const cost = [];
  if (v.rounds) cost.push(`${v.rounds} attempt${v.rounds > 1 ? "s" : ""}`);
  if (v.tool_calls) cost.push(`${v.tool_calls} agent step${v.tool_calls > 1 ? "s" : ""}`);
  if (v.usage && v.usage.calls) cost.push(`${(v.usage.prompt_tokens + v.usage.completion_tokens).toLocaleString()} tokens`);
  if (v.elapsed) cost.push(`${Math.round(v.elapsed)} s`);
  const outcome = v.message ? v.message.replace(/\s*\(round \d+\)/, "").replace(/\.?$/, ".")
                            : (counts.length ? counts.join(", ") + "." : "");
  let detail = [outcome, cost.length ? cost.join(", ") + "." : ""].filter(Boolean).join(" ");
  detail = detail.charAt(0).toUpperCase() + detail.slice(1);
  if (v.instrument_note) detail += ` Note: ${v.instrument_note}.`;
  const unhandled = (v.flags || []).filter((f) => f !== "random");
  if (unhandled.length) detail += ` Flagged: ${unhandled.join(", ")} (clocks are not compared).`;
  $("verdict-detail").textContent = detail;
  $("download-py").hidden = !v.best_python;
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = el("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

$("download-py").addEventListener("click", () => {
  if (state.verdict?.best_python) download("translation.py", state.verdict.best_python + "\n", "text/x-python");
});
$("download-report").addEventListener("click", () => {
  const v = state.verdict || {};
  const rows = state.checkpoints.map((c) => `| ${c.name} | ${c.occurrence} | ${c.line ?? ""} | ${c.status} |`).join("\n");
  const md = [
    `# Translation check`,
    ``,
    `**${VERDICT_WORDS[v.verdict] || v.verdict || "unknown"}**: ${$("verdict-detail").textContent}`,
    ``,
    `## Checkpoints`,
    ``,
    `| Variable | Assignment | MATLAB line | Status |`,
    `|---|---|---|---|`,
    rows,
    ``,
    `## Log`,
    ``,
    ...state.log.map((l) => `- ${l.text}`),
    ``,
    `## MATLAB`,
    ``, "```matlab", state.source || "", "```",
    ``,
    `## Python`,
    ``, "```python", v.best_python || "", "```",
  ].join("\n");
  download("translation-check.md", md, "text/markdown");
});

/* ------------------------------------------------------------------ events */
function handle(e) {
  switch (e.stage) {
    case "queued":
      status(`Others are using it right now. You're number ${e.position} in line.`);
      break;
    case "precheck":
      setStage("precheck");
      status("Running your MATLAB script in GNU Octave to get the numbers to match.");
      break;
    case "translate":
      setStage("translate");
      status("Writing the Python version.");
      addLog("round", "Attempt 1: first translation");
      break;
    case "run":
      setStage("run");
      status(`Attempt ${e.round}: running both programs and recording every value.`);
      {
        const python = e.python_src || "";
        const prev = state.rounds[state.rounds.length - 1];
        if (prev && prev.python === python) {
          // The attempt changed nothing: no new tab with identical code.
          addLog("bad", `Attempt ${e.round}: no fix was submitted, the code is unchanged.`);
        } else {
          state.rounds.push({ index: e.round, python });
          state.selectedRound = e.round;
          renderPython();
        }
      }
      break;
    case "compare": {
      setStage("compare");
      const previous = state.checkpoints;
      state.checkpoints = e.checkpoints || [];
      state.divergence = e.divergence || null;
      renderCheckpoints(true, previous);
      renderGutter();
      renderCallout();
      const ck = e.checkpoints_total ? `${e.checkpoints_matched} of ${e.checkpoints_total} recorded values` : "no line-by-line values";
      addLog(e.ok ? "" : "bad", `Attempt ${e.round}: ${ck}, ${e.matched} of ${e.total} final variables match.`);
      status(e.ok ? `Attempt ${e.round}: every number matches.` : `Attempt ${e.round}: ${ck} match. The first line that differs is marked in red.`);
      break;
    }
    case "retry":
      setStage("repair");
      $("round-counter").textContent = `${e.round}/${state.maxRounds}`;
      if (state.mode === "agent") {
        addLog("round", `Attempt ${e.round}: the agent investigates`);
        status(`Attempt ${e.round}: the agent is working out why that line differs.`);
      } else {
        addLog("round", `Attempt ${e.round}: retry`);
        status(`Attempt ${e.round}: asking for a corrected translation.`);
      }
      break;
    case "repair":
      addLog("tool", toolLabel(e.tool, e.args));
      break;
    case "diagnosis":
      addLog("diagnosis", e.submitted ? e.diagnosis || "Fix submitted." : "No improvement in this attempt.");
      break;
    case "verdict":
      state.verdict = e;
      setStage("verdict", e.verdict === "verified" ? "done" : "failed");
      if (e.verdict === "verified") for (const li of $("stages").children) li.classList.replace("active", "done");
      status(VERDICT_WORDS[e.verdict] ? `${VERDICT_WORDS[e.verdict]}.` : "Finished.", !["verified", "partial", "verified_final_only"].includes(e.verdict));
      if (["rejected", "cant_verify"].includes(e.verdict)) addLog("bad", e.message);
      renderVerdict(e);
      break;
    case "error":
      state.verdict = { verdict: "error", message: e.message };
      status(e.message, true);
      renderVerdict(state.verdict);
      break;
  }
}

function replay(events) {
  // Original timing, sped up so that a run lasts about 20 seconds at most.
  const total = events.length ? events[events.length - 1].t || 0 : 0;
  const speed = Math.max(1, total / 20);
  let i = 0, last = 0;
  const next = () => {
    if (i >= events.length) { finishRun(); return; }
    const e = { ...events[i++] };
    const t = e.t ?? last;
    delete e.t;
    setTimeout(() => {
      try { handle(e); } catch (err) { console.error(err); }
      next();
    }, Math.max(0, (t - last) * 1000 / speed));
    last = t;
  };
  next();
}

function finishRun() {
  document.body.classList.remove("running");
  if (state.es) { state.es.close(); state.es = null; }
  if (!state.verdict) {
    $("verdict-word").textContent = "No result yet";
    $("verdict-detail").textContent = "Run a script to see whether the Python computes the same numbers.";
  }
  ta.readOnly = false;
  $("go").disabled = false;
  $("go").textContent = "Translate and check";
}

async function start(evt) {
  evt.preventDefault();
  const source = ta.value;
  if (!source.trim()) { status("Paste a MATLAB script or pick a lab script first.", true); return; }
  const recorded = REPLAY ? state.examples.find((x) => normalise(x.source) === normalise(source)) : null;
  if (REPLAY && !recorded) {
    status("This online demo only replays the recorded lab scripts. To check your own script, run the tool on your computer.", true);
    return;
  }
  Object.assign(state, { source, rounds: [], selectedRound: null, checkpoints: [], divergence: null,
                         verdict: null, log: [], mode: "agent" });
  $("log").replaceChildren(el("li", "placeholder", "Starting…"));
  $("python").replaceChildren(el("p", "empty", "Waiting for the translation…"));
  $("rounds").replaceChildren();
  resetVerdict();
  $("callout").hidden = true;
  $("round-counter").textContent = "";
  renderCheckpoints();
  renderGutter();
  setStage("precheck");
  ta.readOnly = true;
  $("go").disabled = true;
  $("go").textContent = "Checking…";
  document.body.classList.add("running");
  status("Submitting.");
  if (recorded) { replay(recorded.events); return; }

  let resp;
  try {
    resp = await fetch("/api/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source, mode: state.mode }),
    });
  } catch {
    status("The server can't be reached. Check your connection and try again.", true);
    finishRun();
    return;
  }
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    status(typeof body.detail === "string" ? body.detail : `The request failed (HTTP ${resp.status}).`, true);
    setStage("precheck", "failed");
    finishRun();
    return;
  }
  const es = new EventSource(`/api/runs/${body.run_id}/events`);
  state.es = es;
  es.onmessage = (m) => {
    try { handle(JSON.parse(m.data)); } catch (err) { console.error(err); }
  };
  es.addEventListener("end", finishRun);
  es.onerror = () => {
    // EventSource reconnects by itself and resumes with Last-Event-ID; only report a closed stream.
    if (es.readyState === EventSource.CLOSED && !state.verdict) {
      status("Lost the connection to the server.", true);
      finishRun();
    }
  };
}

/* ------------------------------------------------------------------ setup */
$("controls").addEventListener("submit", start);
$("example").addEventListener("change", () => {
  const ex = state.examples.find((x) => x.id === $("example").value);
  if (!ex || ta.readOnly) return;
  ta.value = ex.source;
  status("Ready. Translate and check when you are.");
  renderGutter();
});
$("upload").addEventListener("change", async () => {
  const file = $("upload").files[0];
  if (!file || ta.readOnly) return;
  if (file.size > 20000) { status("That file is larger than 20,000 characters.", true); return; }
  ta.value = await file.text();
  $("example").value = "";
  status(`Loaded ${file.name}.`);
  renderGutter();
});

(async function init() {
  renderGutter();
  try {
    if (REPLAY) {
      document.querySelector('label[for="upload"]').hidden = true;
      status("Pick a lab script, then translate and check. This demo replays recorded runs.");
    }
    const data = await (await fetch(REPLAY ? "./demo.json" : "/api/examples")).json();
    const examples = REPLAY ? data.examples : data;
    state.examples = examples;
    for (const ex of examples) {
      const o = el("option", null, ex.title);
      o.value = ex.id;
      $("example").append(o);
    }
    if (examples.length) {
      $("example").value = examples[0].id;
      ta.value = examples[0].source;
      renderGutter();
    }
  } catch {
    status("The lab scripts could not be loaded. You can still paste your own.", true);
  }
})();
