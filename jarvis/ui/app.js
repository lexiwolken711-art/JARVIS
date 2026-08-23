const EXAMPLE_PROMPTS = [
  "What's due tomorrow?",
  "Brief me.",
  "Plan my day.",
  "What did Coach Daniels say about practice?",
  "Who emailed me about the Lincoln game?",
];

const TYPE_LABELS = {
  class: "Class",
  assignment: "Assignment",
  grade: "Grade",
  person: "Person",
  game: "Game",
  practice: "Practice",
  stats: "Stats",
  journal: "Journal",
  todo: "Todo",
  email: "Email",
};

const TOOL_LABELS = {
  search_brain: "Search",
  research_web: "Web",
  read_inbox: "Inbox",
  brief_me: "Brief",
  remember: "Memory",
  plan_day: "Plan",
  conversation: "Chat",
};

let graph = null;
let captionTimer = null;

function showBanner(msg) {
  const el = document.getElementById("status-banner");
  el.textContent = msg;
  el.classList.add("show");
}

function setReactorState(state) {
  const reactor = document.getElementById("reactor");
  reactor.className = state === "idle" ? "" : state;
  document.getElementById("reactor-status").textContent = state;
}

function showCaption(text, ms = 5000) {
  const el = document.getElementById("caption");
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(captionTimer);
  captionTimer = setTimeout(() => el.classList.remove("show"), ms);
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

// ---------------- inspector (graph node) ----------------

function renderInspector(node, extra) {
  const empty = document.getElementById("inspector-empty");
  const content = document.getElementById("inspector-content");
  if (!node) {
    empty.style.display = "block";
    content.style.display = "none";
    return;
  }
  empty.style.display = "none";
  content.style.display = "block";
  document.getElementById("inspector-title").textContent = node.title;
  document.getElementById("inspector-type").textContent = TYPE_LABELS[node.type] || node.type;

  const fieldsEl = document.getElementById("inspector-fields");
  fieldsEl.innerHTML = "";
  for (const [k, v] of Object.entries(node.fields || {})) {
    const row = document.createElement("div");
    row.className = "field-row";
    row.innerHTML = `<span>${k}</span>${escapeHtml(String(v).replace(/\[\[|\]\]/g, ""))}`;
    fieldsEl.appendChild(row);
  }
  if (extra && extra.path) {
    const row = document.createElement("div");
    row.className = "field-row";
    row.innerHTML = `<span>path</span>${extra.path.map((id) => graph.nodesById.get(id)?.title || id).join(" → ")}`;
    fieldsEl.appendChild(row);
  }

  document.getElementById("inspector-body").innerHTML = "";
  document.getElementById("inspector-body").textContent = (node.body || "").replace(/\[\[|\]\]/g, "");
}

// ---------------- tool result card ----------------

function cardRow(title, secondary, onClick, tone) {
  const row = document.createElement("div");
  row.style.padding = "6px 0";
  row.style.borderBottom = "1px solid var(--panel-border)";
  if (onClick) { row.style.cursor = "pointer"; row.addEventListener("click", onClick); }
  const t = document.createElement("div");
  t.style.fontSize = "12.5px";
  t.style.color = tone === "warn" ? "#fb7185" : "var(--text)";
  t.textContent = title;
  row.appendChild(t);
  if (secondary) {
    const s = document.createElement("div");
    s.style.fontSize = "11px";
    s.style.color = "var(--text-faint)";
    s.textContent = secondary;
    row.appendChild(s);
  }
  return row;
}

function renderToolCard(tool, card) {
  const empty = document.getElementById("inspector-empty");
  const content = document.getElementById("inspector-content");
  empty.style.display = "none";
  content.style.display = "block";

  const titleEl = document.getElementById("inspector-title");
  const typeEl = document.getElementById("inspector-type");
  const fieldsEl = document.getElementById("inspector-fields");
  const bodyEl = document.getElementById("inspector-body");
  fieldsEl.innerHTML = "";
  bodyEl.innerHTML = "";
  typeEl.textContent = TOOL_LABELS[tool] || tool;

  if (tool === "search_brain") {
    const n = card.results.length;
    titleEl.textContent = n ? `${n} match${n > 1 ? "es" : ""}` : "No match";
    for (const r of card.results) {
      bodyEl.appendChild(cardRow(r.title, r.snippet, () => graph.focusNodeById(r.id)));
    }
  } else if (tool === "research_web") {
    titleEl.textContent = "Web result";
    bodyEl.appendChild(cardRow(card.error ? "Unavailable" : card.summary, card.source || ""));
    if (card.related_note) {
      bodyEl.appendChild(cardRow("Related note: " + card.related_note));
    }
  } else if (tool === "read_inbox") {
    titleEl.textContent = `${card.unread} unread / ${card.total} total`;
    for (const e of card.emails) {
      const label = (e.read ? "" : "● ") + e.subject;
      const knownNote = e.known_as && e.known_as !== e.from ? ` (${e.known_as})` : "";
      const sub = `${e.from} — ${e.known ? "in your files" + knownNote : "new sender"}`;
      bodyEl.appendChild(cardRow(label, sub, () => graph.focusNodeById(e.id), e.flag ? "warn" : null));
    }
  } else if (tool === "brief_me") {
    titleEl.textContent = "This week";
    for (const u of card.upcoming) {
      bodyEl.appendChild(cardRow(u.title, `${u.date} — ${TYPE_LABELS[u.type] || u.type}`));
    }
    for (const s of card.slipped) {
      bodyEl.appendChild(cardRow(s.title, `overdue since ${s.due}`, null, "warn"));
    }
  } else if (tool === "plan_day") {
    titleEl.textContent = `${card.items.length} for today`;
    card.items.forEach((it, i) => {
      bodyEl.appendChild(cardRow(`${i + 1}. ${it.title}`, `${it.kind} — ${it.date}`, null, it.overdue ? "warn" : null));
    });
  } else if (tool === "remember") {
    titleEl.textContent = "Remembered";
    bodyEl.appendChild(cardRow(card.content, card.file));
  }
}

function renderHubs(nodes) {
  const list = document.getElementById("hubs-list");
  list.innerHTML = "";
  const top = [...nodes].sort((a, b) => b.degree - a.degree).slice(0, 10);
  for (const n of top) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${escapeHtml(n.title)}</span><span class="hub-count">${n.degree}</span>`;
    li.addEventListener("click", () => graph.focusNodeById(n.id));
    list.appendChild(li);
  }
}

function renderFilters(counts) {
  const container = document.getElementById("filter-list");
  container.innerHTML = "";
  const visible = new Set(Object.keys(counts));
  const order = Object.keys(TYPE_LABELS).filter((t) => counts[t]);

  for (const type of order) {
    const row = document.createElement("div");
    row.className = "filter-row";
    row.innerHTML = `
      <span class="filter-swatch" style="background:var(--type-${type})"></span>
      <span class="filter-name">${TYPE_LABELS[type] || type}</span>
      <span class="filter-count">${counts[type]}</span>
    `;
    row.addEventListener("click", () => {
      if (visible.has(type)) visible.delete(type); else visible.add(type);
      row.classList.toggle("disabled", !visible.has(type));
      graph.setFilters(visible);
    });
    container.appendChild(row);
  }
}

function rotateExamplePrompt() {
  const el = document.getElementById("example-prompt");
  let i = 0;
  const show = () => {
    el.style.opacity = 0;
    setTimeout(() => {
      el.textContent = "try: “" + EXAMPLE_PROMPTS[i % EXAMPLE_PROMPTS.length] + "”";
      el.style.opacity = 1;
      i++;
    }, 350);
  };
  show();
  setInterval(show, 5000);
}

// ---------------- ask ----------------

async function ask(message) {
  if (!message) return;
  setReactorState("thinking");
  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    const result = await res.json();
    if (result.error) {
      showCaption("Error: " + result.error);
      setReactorState("idle");
      return;
    }
    showCaption(result.spoken);
    if (result.card) renderToolCard(result.tool, result.card);
    if (!result.model_available) {
      const badge = document.getElementById("model-badge");
      badge.textContent = "NO MODEL — keyword routing";
      badge.classList.add("show");
    }
  } catch (err) {
    showCaption("Can't reach JARVIS right now.");
  }
  setReactorState("idle");
}

function wireAskBar() {
  const input = document.getElementById("ask-input");
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    ask(q);
  });

  document.getElementById("brief-btn").addEventListener("click", () => ask("brief me"));
  document.getElementById("plan-btn").addEventListener("click", () => ask("plan my day"));
  document.getElementById("memory-btn").addEventListener("click", () => {
    const fact = window.prompt("What should I remember?");
    if (fact && fact.trim()) ask("remember " + fact.trim());
  });
  document.getElementById("mic-btn").addEventListener("click", () => showCaption("Voice comes in step 4.", 2500));
  document.getElementById("mute-btn").addEventListener("click", () => showCaption("Voice comes in step 4.", 2500));
}

async function boot() {
  rotateExamplePrompt();
  wireAskBar();
  setReactorState("idle");

  try {
    const status = await (await fetch("/api/status")).json();
    if (!status.model_available) {
      const badge = document.getElementById("model-badge");
      badge.textContent = "NO MODEL — keyword routing";
      badge.classList.add("show");
    }
  } catch (err) { /* status is best-effort */ }

  let payload;
  try {
    const res = await fetch("/api/graph");
    payload = await res.json();
  } catch (err) {
    showBanner("Can't reach the JARVIS server. Is main.py running?");
    return;
  }

  if (!payload.nodes || !payload.nodes.length) {
    showBanner("No notes indexed. Check JARVIS_DEMO / JARVIS_REAL_DIR.");
  }

  const canvas = document.getElementById("graph-canvas");
  graph = new JarvisGraph(canvas, { nodes: payload.nodes, edges: payload.edges });
  graph.onFocus = (node, extra) => renderInspector(node, extra);
  graph.onHover = (node) => { if (!graph.focusedId) renderInspector(node); };

  renderHubs(payload.nodes);
  renderFilters(payload.counts);

  if (payload.demo) {
    document.title = "JARVIS (demo)";
  }
}

boot();
