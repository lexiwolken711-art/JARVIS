// Voice tuning — the one place to adjust turn-taking feel.
const SILENCE_MS = 900;        // how long you can go quiet before the turn ends and sends
const SILENCE_LEVEL = 0.02;    // mic RMS level below this counts as "quiet"
const MIN_VOICED_MS = 350;     // must hear *something* before silence can end the turn
const MAX_RECORD_MS = 30000;   // hard cap so a stuck mic doesn't record forever
const LEVEL_POLL_MS = 100;     // setInterval tick — NOT requestAnimationFrame, which stalls in a backgrounded tab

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
  event: "Event",
};

const TOOL_LABELS = {
  search_brain: "Search",
  research_web: "Web",
  read_inbox: "Inbox",
  brief_me: "Brief",
  remember: "Memory",
  plan_day: "Plan",
  conversation: "Chat",
  get_time: "Time",
  get_weather: "Weather",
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
  } else if (tool === "get_time") {
    titleEl.textContent = card.time;
    bodyEl.appendChild(cardRow(card.date));
  } else if (tool === "get_weather") {
    if (card.error) {
      titleEl.textContent = "Unavailable";
      bodyEl.appendChild(cardRow(card.error));
    } else {
      titleEl.textContent = `${Math.round(card.temperature_f)}°F — ${card.place}`;
      bodyEl.appendChild(cardRow(card.description, `Humidity ${card.humidity_pct}% — Wind ${card.wind_mph} mph`));
    }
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

// ---------------- ask (text) ----------------

function showModelBadge() {
  const badge = document.getElementById("model-badge");
  badge.textContent = "NO MODEL — keyword routing";
  badge.classList.add("show");
}

// Posts a message to /api/ask, updates caption + card + badge, returns the
// result (or null on failure). Shared by the text ask bar and the voice loop.
async function sendMessage(message) {
  if (!message) return null;
  setReactorState("thinking");
  let result = null;
  try {
    const res = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
    });
    result = await res.json();
    if (result.error) {
      showCaption("Error: " + result.error);
      return null;
    }
    showCaption(result.spoken);
    if (result.card) renderToolCard(result.tool, result.card);
    if (!result.model_available) showModelBadge();
  } catch (err) {
    showCaption("Can't reach JARVIS right now.");
    return null;
  }
  return result;
}

async function ask(message) {
  const result = await sendMessage(message);
  setReactorState("idle");
  return result;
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
}

async function boot() {
  rotateExamplePrompt();
  wireAskBar();
  wireVoice();
  wireMobilePanels();
  setReactorState("idle");

  try {
    const status = await (await fetch("/api/status")).json();
    if (!status.model_available) showModelBadge();
    voiceAvailable = !!status.voice_available;
    if (!voiceAvailable) {
      showBanner("No ElevenLabs key in .env — voice is off. Text still works.");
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

// ---------------- voice ----------------
// Turn-taking: press mic once, then just talk. We watch the real mic level
// with a Web Audio AnalyserNode; when it's been quiet for SILENCE_MS, the
// turn ends and gets sent. The mic is fully stopped (not just muted) while
// JARVIS speaks, so it can't transcribe itself. Barge-in (mic / Space / Esc)
// is the only way to interrupt — never automatic.

let voiceState = "idle"; // idle | listening | thinking | speaking
let continuousVoice = false;
let muted = false;
let voiceAvailable = false;

let audioCtx = null;
let analyser = null;
let mediaStream = null;
let mediaRecorder = null;
let recordedChunks = [];
let levelTimer = null;
let silenceStartedAt = null;
let voiceDetectedAt = null;
let recordStartedAt = null;
let ttsAudioEl = null;

function currentLevel() {
  if (!analyser) return 0;
  const data = new Uint8Array(analyser.fftSize);
  analyser.getByteTimeDomainData(data);
  let sumSquares = 0;
  for (let i = 0; i < data.length; i++) {
    const v = (data[i] - 128) / 128;
    sumSquares += v * v;
  }
  return Math.sqrt(sumSquares / data.length);
}

const BAR_MAX_PX = [10, 16, 22, 16, 10];
function updateLevelBars(level) {
  const bars = document.querySelectorAll("#level-bars .bar");
  const norm = Math.min(1, level / 0.35);
  bars.forEach((b, i) => {
    const h = Math.max(4, Math.round(norm * BAR_MAX_PX[i]));
    b.style.height = h + "px";
    b.classList.toggle("on", norm > 0.08);
  });
}

async function startListening() {
  if (voiceState !== "idle") return;
  if (!voiceAvailable) {
    showCaption("Voice isn't set up — add an ElevenLabs key to .env.", 4000);
    return;
  }
  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    showCaption("Can't get the microphone — check this site's mic permission.", 5000);
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  const source = audioCtx.createMediaStreamSource(mediaStream);
  analyser = audioCtx.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser);

  recordedChunks = [];
  const mimeType = window.MediaRecorder && MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
    ? "audio/webm;codecs=opus"
    : (window.MediaRecorder && MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "");
  try {
    mediaRecorder = mimeType ? new MediaRecorder(mediaStream, { mimeType }) : new MediaRecorder(mediaStream);
  } catch (err) {
    showCaption("This browser can't record audio.", 4000);
    mediaStream.getTracks().forEach((t) => t.stop());
    return;
  }
  mediaRecorder.ondataavailable = (e) => { if (e.data.size > 0) recordedChunks.push(e.data); };
  mediaRecorder.start();

  voiceState = "listening";
  setReactorState("listening");
  document.getElementById("mic-btn").classList.add("recording");
  document.getElementById("level-bars").classList.add("show");
  showCaption("Listening…", 999999);

  silenceStartedAt = null;
  voiceDetectedAt = null;
  recordStartedAt = performance.now();

  levelTimer = setInterval(() => {
    const level = currentLevel();
    updateLevelBars(level);
    const now = performance.now();

    if (level > SILENCE_LEVEL) {
      if (!voiceDetectedAt) voiceDetectedAt = now;
      silenceStartedAt = null;
    } else if (voiceDetectedAt && !silenceStartedAt) {
      silenceStartedAt = now;
    }

    const voicedLongEnough = voiceDetectedAt && (now - voiceDetectedAt) >= MIN_VOICED_MS;
    const quietLongEnough = silenceStartedAt && (now - silenceStartedAt) >= SILENCE_MS;
    const tooLong = (now - recordStartedAt) >= MAX_RECORD_MS;

    if ((voicedLongEnough && quietLongEnough) || tooLong) finishListening();
  }, LEVEL_POLL_MS);
}

function stopMic() {
  clearInterval(levelTimer);
  levelTimer = null;
  document.getElementById("level-bars").classList.remove("show");
  document.getElementById("mic-btn").classList.remove("recording");
  if (mediaRecorder && mediaRecorder.state !== "inactive") { try { mediaRecorder.stop(); } catch (e) {} }
  if (mediaStream) mediaStream.getTracks().forEach((t) => t.stop());
  if (audioCtx) audioCtx.close();
  mediaStream = null; audioCtx = null; analyser = null;
}

function finishListening() {
  if (voiceState !== "listening") return;
  voiceState = "thinking";
  setReactorState("thinking");
  showCaption("Transcribing…", 999999);

  const recorder = mediaRecorder;
  const mimeType = recorder.mimeType || "audio/webm";

  recorder.addEventListener("stop", async () => {
    const chunks = recordedChunks;
    stopMic();
    const blob = new Blob(chunks, { type: mimeType });

    if (blob.size < 400) {
      showCaption("Didn't catch that.", 2500);
      voiceState = "idle";
      setReactorState("idle");
      if (continuousVoice) startListening();
      return;
    }

    let text = "";
    try {
      const res = await fetch("/api/listen", { method: "POST", headers: { "Content-Type": mimeType }, body: blob });
      const result = await res.json();
      if (result.error) {
        showCaption(result.error, 4500);
        voiceState = "idle";
        setReactorState("idle");
        return;
      }
      text = result.text;
    } catch (err) {
      showCaption("Can't reach JARVIS to transcribe.", 4000);
      voiceState = "idle";
      setReactorState("idle");
      return;
    }

    if (!text) {
      showCaption("Didn't catch that.", 2500);
      voiceState = "idle";
      setReactorState("idle");
      if (continuousVoice) startListening();
      return;
    }

    showCaption("heard: " + text, 3000);
    await askAndSpeak(text);
  }, { once: true });

  if (recorder.state !== "inactive") recorder.stop();
}

async function askAndSpeak(message) {
  const result = await sendMessage(message);
  if (!result) {
    voiceState = "idle";
    setReactorState("idle");
    return;
  }

  if (muted || !voiceAvailable) {
    voiceState = "idle";
    setReactorState("idle");
    if (continuousVoice) startListening();
    return;
  }

  voiceState = "speaking";
  setReactorState("speaking");
  try {
    const res = await fetch("/api/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: result.spoken }),
    });
    if (!res.ok) {
      const err = await res.json();
      showCaption(err.error || "Couldn't speak that.", 4000);
      voiceState = "idle";
      setReactorState("idle");
      if (continuousVoice) startListening();
      return;
    }
    const blob = await res.blob();
    ttsAudioEl.src = URL.createObjectURL(blob);
    await ttsAudioEl.play();
  } catch (err) {
    showCaption("Couldn't play that back.", 3000);
    voiceState = "idle";
    setReactorState("idle");
    if (continuousVoice) startListening();
  }
}

function onTtsEnded() {
  if (ttsAudioEl.src) URL.revokeObjectURL(ttsAudioEl.src);
  if (voiceState !== "speaking") return; // interrupted — bargeIn() already moved state on
  voiceState = "idle";
  setReactorState("idle");
  if (continuousVoice) startListening();
}

function bargeIn() {
  if (voiceState === "speaking") {
    ttsAudioEl.pause();
    ttsAudioEl.currentTime = 0;
    voiceState = "idle";
    setReactorState("idle");
    startListening();
  }
}

function hardStop() {
  ttsAudioEl.pause();
  stopMic();
  continuousVoice = false;
  voiceState = "idle";
  setReactorState("idle");
  showCaption("Stopped.", 1500);
}

function toggleMic() {
  if (voiceState === "idle") {
    continuousVoice = true;
    startListening();
  } else if (voiceState === "listening") {
    continuousVoice = false;
    finishListening();
  } else if (voiceState === "speaking") {
    bargeIn();
  }
}

function wireVoice() {
  ttsAudioEl = document.getElementById("tts-audio");
  ttsAudioEl.addEventListener("ended", onTtsEnded);

  document.getElementById("mic-btn").addEventListener("click", toggleMic);
  document.getElementById("mute-btn").addEventListener("click", () => {
    muted = !muted;
    document.getElementById("mute-btn").classList.toggle("active", muted);
    showCaption(muted ? "Muted." : "Unmuted.", 1500);
    if (muted && voiceState === "speaking") {
      ttsAudioEl.pause();
      voiceState = "idle";
      setReactorState("idle");
      if (continuousVoice) startListening();
    }
  });

  window.addEventListener("keydown", (e) => {
    const inInput = document.activeElement === document.getElementById("ask-input");
    if (e.code === "Space" && !inInput) { e.preventDefault(); toggleMic(); }
    if (e.code === "Escape") { e.preventDefault(); hardStop(); }
  });
}

// ---------------- mobile panel drawers ----------------
// On a phone the inspector/filter panels are too wide to float beside the
// graph, so below 700px they become slide-in drawers toggled by two corner
// buttons, per the same closeAll-then-open pattern as any drawer nav.

function wireMobilePanels() {
  const left = document.getElementById("left-panel");
  const right = document.getElementById("right-panel");
  const scrim = document.getElementById("panel-scrim");

  function closeAll() {
    left.classList.remove("open");
    right.classList.remove("open");
    scrim.classList.remove("show");
  }
  function toggle(panel) {
    const willOpen = !panel.classList.contains("open");
    closeAll();
    if (willOpen) {
      panel.classList.add("open");
      scrim.classList.add("show");
    }
  }

  document.getElementById("toggle-left").addEventListener("click", () => toggle(left));
  document.getElementById("toggle-right").addEventListener("click", () => toggle(right));
  scrim.addEventListener("click", closeAll);
}

boot();
