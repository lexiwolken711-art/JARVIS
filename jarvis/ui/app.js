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

let graph = null;
let graphData = null;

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

  document.getElementById("inspector-body").textContent = (node.body || "").replace(/\[\[|\]\]/g, "");
}

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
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

function wireAskBar() {
  const input = document.getElementById("ask-input");
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const q = input.value.trim();
    if (!q) return;
    const results = graphData.search ? graphData.search(q) : [];
    if (results.length) {
      graph.focusNodeById(results[0].id);
    }
    input.value = "";
  });
}

function clientSearch(nodes) {
  return function (query) {
    const q = query.toLowerCase();
    const terms = q.split(/\s+/).filter(Boolean);
    const scored = [];
    for (const n of nodes) {
      let score = 0;
      const title = n.title.toLowerCase();
      const tags = (n.tags || []).join(" ").toLowerCase();
      const body = (n.body || "").toLowerCase();
      for (const t of terms) {
        if (title.includes(t)) score += 5;
        if (tags.includes(t)) score += 3;
        if (body.includes(t)) score += 1;
      }
      if (score > 0) scored.push({ score, node: n });
    }
    scored.sort((a, b) => b.score - a.score);
    return scored.map((s) => s.node);
  };
}

async function boot() {
  rotateExamplePrompt();
  wireAskBar();
  setReactorState("idle");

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

  graphData = { nodes: payload.nodes, search: null };
  graphData.search = clientSearch(payload.nodes);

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
