// Canvas force-directed graph. No DOM nodes per element (that stalls past
// ~1500 nodes with SVG) — everything is drawn each frame on one canvas,
// with a spatial grid so repulsion stays near-linear instead of O(n^2).

const TYPE_COLORS = {
  class: "#38bdf8",
  assignment: "#fbbf24",
  grade: "#4ade80",
  person: "#c084fc",
  game: "#fb7185",
  practice: "#fb923c",
  stats: "#2dd4bf",
  journal: "#f472b6",
  todo: "#94a3b8",
  email: "#818cf8",
};
const DEFAULT_COLOR = "#6b7280";

// force tuning
const REPEL_STRENGTH = 2600;
const REPEL_CUTOFF = 240;      // distance cutoff keeps repulsion near-linear
const GRID_CELL = REPEL_CUTOFF;
const SPRING_LENGTH = 90;
const SPRING_STRENGTH = 0.045;
const GRAVITY_STRENGTH = 0.0022;
const DAMPING = 0.82;
const ALPHA_DECAY = 0.018;
const ALPHA_MIN = 0.035;       // never fully settles — this is the "breathing"
const BREATHE_SPEED = 0.00045;
const BREATHE_AMOUNT = 0.22;

const PULSE_INTERVAL_MS = [2600, 5200]; // random range between idle link pulses
const PULSE_DURATION_MS = 950;

function colorForType(t) {
  return TYPE_COLORS[t] || DEFAULT_COLOR;
}

function hexToRgba(hex, alpha) {
  const h = hex.replace("#", "");
  const r = parseInt(h.substring(0, 2), 16);
  const g = parseInt(h.substring(2, 4), 16);
  const b = parseInt(h.substring(4, 6), 16);
  return `rgba(${r},${g},${b},${alpha})`;
}

class JarvisGraph {
  constructor(canvas, { nodes, edges }) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");

    this.nodesById = new Map();
    this.nodes = nodes.map((n) => {
      const angle = Math.random() * Math.PI * 2;
      const r = 60 + Math.random() * 220;
      const node = {
        ...n,
        x: Math.cos(angle) * r,
        y: Math.sin(angle) * r,
        vx: 0,
        vy: 0,
        radius: 5 + Math.sqrt(Math.max(0, n.degree)) * 3.4,
        pinned: false,
      };
      this.nodesById.set(node.id, node);
      return node;
    });
    this.edges = edges.map((e) => ({ a: e.a, b: e.b }));
    this.adjacency = new Map();
    for (const n of this.nodes) this.adjacency.set(n.id, new Set());
    for (const e of this.edges) {
      this.adjacency.get(e.a) && this.adjacency.get(e.a).add(e.b);
      this.adjacency.get(e.b) && this.adjacency.get(e.b).add(e.a);
    }

    this.camera = { x: 0, y: 0, zoom: 1 };
    this.alpha = 1;
    this.hoveredId = null;
    this.focusedId = null;
    this.secondFocusedId = null;
    this.pathEdgeSet = null; // Set of "a|b" sorted-key strings
    this.visibleTypes = new Set(Object.keys(TYPE_COLORS));

    this.onFocus = null; // callback(node)
    this.onHover = null; // callback(node|null)

    this._dragging = null;   // node being dragged
    this._panning = false;
    this._panStart = null;
    this._lastMouse = { x: 0, y: 0 };

    this._nextPulseAt = performance.now() + this._randPulseDelay();
    this._activePulse = null; // {edge, start}

    this._bindEvents();
    this._resize();
    window.addEventListener("resize", () => this._resize());

    this._runInitialSettle();
    this._raf = requestAnimationFrame((t) => this._tick(t));
  }

  _randPulseDelay() {
    const [lo, hi] = PULSE_INTERVAL_MS;
    return lo + Math.random() * (hi - lo);
  }

  _resize() {
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = window.innerWidth * dpr;
    this.canvas.height = window.innerHeight * dpr;
    this.canvas.style.width = window.innerWidth + "px";
    this.canvas.style.height = window.innerHeight + "px";
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  setFilters(visibleTypes) {
    this.visibleTypes = visibleTypes;
  }

  focusNodeById(id) {
    const node = this.nodesById.get(id);
    if (!node) return;
    this.focusedId = id;
    this.secondFocusedId = null;
    this.pathEdgeSet = null;
    if (this.onFocus) this.onFocus(node);
  }

  // ---------------- spatial grid + forces ----------------

  _buildGrid() {
    const grid = new Map();
    for (const n of this.nodes) {
      const cx = Math.floor(n.x / GRID_CELL);
      const cy = Math.floor(n.y / GRID_CELL);
      const key = cx + "," + cy;
      if (!grid.has(key)) grid.set(key, []);
      grid.get(key).push(n);
    }
    return grid;
  }

  _step(alpha) {
    const grid = this._buildGrid();

    // repulsion, using neighboring grid cells only
    for (const n of this.nodes) {
      if (n.pinned) continue;
      const cx = Math.floor(n.x / GRID_CELL);
      const cy = Math.floor(n.y / GRID_CELL);
      let fx = 0, fy = 0;
      for (let gx = cx - 1; gx <= cx + 1; gx++) {
        for (let gy = cy - 1; gy <= cy + 1; gy++) {
          const bucket = grid.get(gx + "," + gy);
          if (!bucket) continue;
          for (const other of bucket) {
            if (other === n) continue;
            let dx = n.x - other.x;
            let dy = n.y - other.y;
            let d2 = dx * dx + dy * dy;
            if (d2 > REPEL_CUTOFF * REPEL_CUTOFF) continue;
            if (d2 < 4) { d2 = 4; dx = (Math.random() - 0.5); dy = (Math.random() - 0.5); }
            const d = Math.sqrt(d2);
            const f = (REPEL_STRENGTH * alpha) / d2;
            fx += (dx / d) * f;
            fy += (dy / d) * f;
          }
        }
      }
      n.vx += fx;
      n.vy += fy;
    }

    // springs along edges
    for (const e of this.edges) {
      const a = this.nodesById.get(e.a);
      const b = this.nodesById.get(e.b);
      if (!a || !b) continue;
      let dx = b.x - a.x;
      let dy = b.y - a.y;
      let d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      const f = (d - SPRING_LENGTH) * SPRING_STRENGTH * alpha;
      const fx = (dx / d) * f;
      const fy = (dy / d) * f;
      if (!a.pinned) { a.vx += fx; a.vy += fy; }
      if (!b.pinned) { b.vx -= fx; b.vy -= fy; }
    }

    // gravity toward center, gently breathing in/out
    const breathe = 1 + BREATHE_AMOUNT * Math.sin(performance.now() * BREATHE_SPEED);
    for (const n of this.nodes) {
      if (n.pinned) continue;
      n.vx += -n.x * GRAVITY_STRENGTH * breathe;
      n.vy += -n.y * GRAVITY_STRENGTH * breathe;
    }

    // integrate
    for (const n of this.nodes) {
      if (n.pinned) continue;
      n.vx *= DAMPING;
      n.vy *= DAMPING;
      n.x += n.vx;
      n.y += n.vy;
    }
  }

  _runInitialSettle() {
    // settle fast before first paint, per spec ("settles on load")
    for (let i = 0; i < 260; i++) this._step(1);
    this.alpha = ALPHA_MIN * 2;
  }

  // ---------------- render loop ----------------

  _tick(now) {
    this.alpha += (ALPHA_MIN - this.alpha) * ALPHA_DECAY;
    this._step(this.alpha);
    this._maybeAdvancePulse(now);
    this._render(now);
    this._raf = requestAnimationFrame((t) => this._tick(t));
  }

  _maybeAdvancePulse(now) {
    if (!this._activePulse && now >= this._nextPulseAt && this.edges.length) {
      const visibleEdges = this.edges.filter((e) => this._edgeVisible(e));
      if (visibleEdges.length) {
        const edge = visibleEdges[Math.floor(Math.random() * visibleEdges.length)];
        this._activePulse = { edge, start: now };
      }
      this._nextPulseAt = now + this._randPulseDelay();
    }
    if (this._activePulse && now - this._activePulse.start > PULSE_DURATION_MS) {
      this._activePulse = null;
    }
  }

  _edgeVisible(e) {
    const a = this.nodesById.get(e.a);
    const b = this.nodesById.get(e.b);
    return a && b && this.visibleTypes.has(a.type) && this.visibleTypes.has(b.type);
  }

  worldToScreen(x, y) {
    const cx = window.innerWidth / 2;
    const cy = window.innerHeight / 2;
    return {
      x: cx + (x - this.camera.x) * this.camera.zoom,
      y: cy + (y - this.camera.y) * this.camera.zoom,
    };
  }
  screenToWorld(x, y) {
    const cx = window.innerWidth / 2;
    const cy = window.innerHeight / 2;
    return {
      x: (x - cx) / this.camera.zoom + this.camera.x,
      y: (y - cy) / this.camera.zoom + this.camera.y,
    };
  }

  _connectedSetFor(id) {
    const set = new Set([id]);
    const neighbors = this.adjacency.get(id);
    if (neighbors) for (const nb of neighbors) set.add(nb);
    return set;
  }

  _render(now) {
    const ctx = this.ctx;
    const w = window.innerWidth, h = window.innerHeight;
    ctx.clearRect(0, 0, w, h);

    const emphasisId = this.hoveredId || this.focusedId;
    const emphasisSet = emphasisId ? this._connectedSetFor(emphasisId) : null;

    // edges
    for (const e of this.edges) {
      if (!this._edgeVisible(e)) continue;
      const a = this.nodesById.get(e.a);
      const b = this.nodesById.get(e.b);
      const pa = this.worldToScreen(a.x, a.y);
      const pb = this.worldToScreen(b.x, b.y);

      const onPath = this.pathEdgeSet && this.pathEdgeSet.has(this._edgeKey(e.a, e.b));
      const inEmphasis = emphasisSet && emphasisSet.has(e.a) && emphasisSet.has(e.b);

      let alpha = 0.10;
      let width = 1;
      let stroke = "rgba(255,255,255,0.16)";
      if (emphasisSet && !inEmphasis) alpha = 0.03;
      if (inEmphasis) { alpha = 0.55; width = 1.4; }
      if (onPath) { alpha = 0.9; width = 2.2; stroke = "rgba(94,231,255,0.9)"; }

      ctx.strokeStyle = onPath ? stroke : `rgba(255,255,255,${alpha})`;
      ctx.lineWidth = width;
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
    }

    // idle pulse traveling a random link
    if (this._activePulse) {
      const { edge, start } = this._activePulse;
      const a = this.nodesById.get(edge.a);
      const b = this.nodesById.get(edge.b);
      if (a && b) {
        const t = Math.min(1, (now - start) / PULSE_DURATION_MS);
        const pa = this.worldToScreen(a.x, a.y);
        const pb = this.worldToScreen(b.x, b.y);
        const px = pa.x + (pb.x - pa.x) * t;
        const py = pa.y + (pb.y - pa.y) * t;
        ctx.beginPath();
        ctx.fillStyle = "rgba(94,231,255,0.9)";
        ctx.shadowColor = "#5ee7ff";
        ctx.shadowBlur = 12;
        ctx.arc(px, py, 3, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
      }
    }

    // nodes, most-connected first (drawn first = labels win priority)
    const sorted = [...this.nodes]
      .filter((n) => this.visibleTypes.has(n.type))
      .sort((x, y) => y.degree - x.degree);

    const labelBoxes = [];
    for (const n of sorted) {
      const p = this.worldToScreen(n.x, n.y);
      const inEmphasis = !emphasisSet || emphasisSet.has(n.id);
      const isFocused = n.id === this.focusedId || n.id === this.secondFocusedId;
      const isHovered = n.id === this.hoveredId;
      const color = colorForType(n.type);
      const alpha = inEmphasis ? 1 : 0.1;
      const r = n.radius * this.camera.zoom * (isHovered || isFocused ? 1.25 : 1);

      ctx.globalAlpha = alpha;
      if (isHovered || isFocused) {
        ctx.shadowColor = color;
        ctx.shadowBlur = 18;
      } else {
        ctx.shadowBlur = 0;
      }
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(p.x, p.y, Math.max(2, r), 0, Math.PI * 2);
      ctx.fill();
      if (isFocused) {
        ctx.lineWidth = 2;
        ctx.strokeStyle = "#ffffff";
        ctx.stroke();
      }
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;

      // label: reject overlapping boxes, most-connected placed first
      const shouldLabel = inEmphasis && (r > 7 || isHovered || isFocused) && this.camera.zoom > 0.35;
      if (shouldLabel) {
        ctx.font = "11px -apple-system, sans-serif";
        const textW = ctx.measureText(n.title).width;
        const box = { x: p.x + r + 5, y: p.y - 7, w: textW + 4, h: 14 };
        const collides = labelBoxes.some(
          (b) => box.x < b.x + b.w && box.x + box.w > b.x && box.y < b.y + b.h && box.y + box.h > b.y
        );
        if (!collides) {
          labelBoxes.push(box);
          ctx.fillStyle = isHovered || isFocused ? "#ffffff" : "rgba(231,234,240,0.75)";
          ctx.fillText(n.title, box.x, p.y + 3);
        }
      }
    }
  }

  _edgeKey(a, b) {
    return [a, b].sort().join("|");
  }

  _shortestPath(startId, endId) {
    if (startId === endId) return [startId];
    const visited = new Set([startId]);
    const prev = new Map();
    const queue = [startId];
    while (queue.length) {
      const cur = queue.shift();
      const neighbors = this.adjacency.get(cur);
      if (!neighbors) continue;
      for (const nb of neighbors) {
        if (visited.has(nb)) continue;
        visited.add(nb);
        prev.set(nb, cur);
        if (nb === endId) {
          const path = [endId];
          let c = endId;
          while (prev.has(c)) { c = prev.get(c); path.push(c); }
          return path.reverse();
        }
        queue.push(nb);
      }
    }
    return null;
  }

  // ---------------- interaction ----------------

  _nodeAtScreen(sx, sy) {
    let best = null, bestD = Infinity;
    for (const n of this.nodes) {
      if (!this.visibleTypes.has(n.type)) continue;
      const p = this.worldToScreen(n.x, n.y);
      const r = Math.max(6, n.radius * this.camera.zoom) + 4;
      const dx = sx - p.x, dy = sy - p.y;
      const d = Math.sqrt(dx * dx + dy * dy);
      if (d <= r && d < bestD) { best = n; bestD = d; }
    }
    return best;
  }

  _bindEvents() {
    const c = this.canvas;

    c.addEventListener("mousedown", (e) => {
      const node = this._nodeAtScreen(e.clientX, e.clientY);
      if (node) {
        this._dragging = node;
        node.pinned = true;
      } else {
        this._panning = true;
        this._panStart = { x: e.clientX, y: e.clientY, camX: this.camera.x, camY: this.camera.y };
        c.classList.add("dragging");
      }
      this._lastMouse = { x: e.clientX, y: e.clientY };
    });

    window.addEventListener("mousemove", (e) => {
      if (this._dragging) {
        const world = this.screenToWorld(e.clientX, e.clientY);
        this._dragging.x = world.x;
        this._dragging.y = world.y;
        this._dragging.vx = 0;
        this._dragging.vy = 0;
        this.alpha = Math.max(this.alpha, 0.3);
        return;
      }
      if (this._panning) {
        const dx = (e.clientX - this._panStart.x) / this.camera.zoom;
        const dy = (e.clientY - this._panStart.y) / this.camera.zoom;
        this.camera.x = this._panStart.camX - dx;
        this.camera.y = this._panStart.camY - dy;
        return;
      }
      const node = this._nodeAtScreen(e.clientX, e.clientY);
      const newHover = node ? node.id : null;
      if (newHover !== this.hoveredId) {
        this.hoveredId = newHover;
        c.classList.toggle("node-hover", !!node);
        if (this.onHover) this.onHover(node);
      }
    });

    window.addEventListener("mouseup", (e) => {
      if (this._dragging) {
        this._dragging.pinned = false;
        this._dragging = null;
      }
      if (this._panning) {
        this._panning = false;
        c.classList.remove("dragging");
      }
    });

    c.addEventListener("click", (e) => {
      // avoid treating a drag-release as a click
      const moved = Math.abs(e.clientX - this._lastMouse.x) + Math.abs(e.clientY - this._lastMouse.y);
      if (moved > 4) return;
      const node = this._nodeAtScreen(e.clientX, e.clientY);
      if (!node) {
        this.focusedId = null;
        this.secondFocusedId = null;
        this.pathEdgeSet = null;
        return;
      }
      if (e.shiftKey && this.focusedId && this.focusedId !== node.id) {
        const path = this._shortestPath(this.focusedId, node.id);
        this.secondFocusedId = node.id;
        if (path && path.length > 1) {
          const set = new Set();
          for (let i = 0; i < path.length - 1; i++) set.add(this._edgeKey(path[i], path[i + 1]));
          this.pathEdgeSet = set;
        } else {
          this.pathEdgeSet = new Set();
        }
        if (this.onFocus) this.onFocus(node, { path });
      } else {
        this.focusedId = node.id;
        this.secondFocusedId = null;
        this.pathEdgeSet = null;
        if (this.onFocus) this.onFocus(node);
      }
    });

    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      const before = this.screenToWorld(e.clientX, e.clientY);
      const factor = Math.exp(-e.deltaY * 0.001);
      this.camera.zoom = Math.min(4, Math.max(0.15, this.camera.zoom * factor));
      const after = this.screenToWorld(e.clientX, e.clientY);
      this.camera.x += before.x - after.x;
      this.camera.y += before.y - after.y;
    }, { passive: false });
  }
}
