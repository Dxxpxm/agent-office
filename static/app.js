(() => {
  "use strict";

  const POLL_MS = 2500;
  const ERROR_POLL_MS = 6000;
  const MAX_LINE = 2;

  const ROOMS = [
    { id: "research", x: 44, y: 44, w: 316, h: 256, cols: 2, rows: 1 },
    { id: "engineering", x: 380, y: 44, w: 520, h: 536, cols: 4, rows: 3 },
    { id: "design", x: 920, y: 44, w: 316, h: 256, cols: 2, rows: 1 },
    { id: "front-office", x: 44, y: 320, w: 316, h: 260, cols: 2, rows: 1 },
    { id: "quality", x: 920, y: 320, w: 316, h: 260, cols: 2, rows: 1 },
    { id: "docs", x: 44, y: 600, w: 256, h: 196, cols: 2, rows: 1 },
    { id: "trading", x: 316, y: 600, w: 294, h: 196, cols: 2, rows: 1 },
    { id: "video", x: 936, y: 600, w: 300, h: 196, cols: 2, rows: 1 },
  ];
  const ATRIUM = { x: 626, y: 600, w: 294, h: 196 };

  const DEPT_IDS = new Set([
    "research", "engineering", "design", "front-office", "quality", "docs", "trading", "video",
  ]);
  const SKINS = ["#F4CFAC", "#E0AD83", "#C98F65", "#A96F49", "#F7DCC4", "#8E5C3D"];
  const HAIRS = ["#2B2118", "#4B2F22", "#7A4B2A", "#1C1C22", "#B9834B", "#D8C3A5", "#5C5C63"];
  const STATUS_COLORS = { working: "#1F8A70", thinking: "#C48924", waiting: "#6D68AD", away: "#96A29D" };
  const TOOL_NAMES = {
    shell: "Shell", bash: "Shell", read: "Read", edit: "Edit", write: "Write", glob: "Glob", grep: "Grep",
    skill: "Skill", execute: "Execute", task: "Delegate", websearch: "Web search", webfetch: "Web fetch",
    todowrite: "Plan", todoread: "Plan", question: "Question", apply_patch: "Patch", patch: "Patch",
    list: "List",
  };

  const params = new URLSearchParams(window.location.search);
  const state = {
    data: null,
    project: params.get("project") || null,
    demo: params.get("demo") === "1" || Boolean(window.__OFFICE_DEMO__),
    selectedId: null,
    error: null,
    connection: "loading",
    lastOk: 0,
    inFlight: false,
    timer: null,
    sidebarKey: null,
    projectSig: "",
    view: "office", // "office" or "party"
    zoom: 1.0,
    customPositions: {},
    dragging: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const els = {
    sourceChip: $("#sourceChip"),
    sourceChipText: $("#sourceChipText"),
    floorSummary: $("#floorSummary"),
    projectSelect: $("#projectSelect"),
    archiveBtn: $("#archiveBtn"),
    archiveCount: $("#archiveCount"),
    floorWrap: $("#floorWrap"),
    floor: $("#floor"),
    floorError: $("#floorError"),
    errTitle: $("#errTitle"),
    errBody: $("#errBody"),
    errDetail: $("#errDetail"),
    errHint: $("#errHint"),
    retryBtn: $("#retryBtn"),
    floorFoot: $("#floorFoot"),
    lastUpdated: $("#lastUpdated"),
    sidebar: $("#sidebar"),
    archiveDialog: $("#archiveDialog"),
    archiveLede: $("#archiveLede"),
    archiveList: $("#archiveList"),
    archiveClose: $("#archiveClose"),
    viewOffice: $("#viewOffice"),
    viewParty: $("#viewParty"),
    zoomIn: $("#zoomIn"),
    zoomOut: $("#zoomOut"),
    zoomReset: $("#zoomReset"),
    toasts: $("#toasts"),
  };

  // ── Small helpers ─────────────────────────────────────────

  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ESC_MAP[ch]);
  }

  function hashInt(text) {
    let h = 2166136261;
    for (let i = 0; i < text.length; i += 1) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function deptClass(id) {
    return DEPT_IDS.has(id) ? `dept-${id}` : "";
  }

  function fmtAgo(ts, now) {
    const s = Math.max(0, Math.floor((now - ts) / 1000));
    if (s < 5) return "just now";
    if (s < 60) return `${s}s ago`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m ago`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h}h ago`;
    const d = Math.floor(h / 24);
    return d === 1 ? "yesterday" : `${d}d ago`;
  }

  function fmtShort(ts, now) {
    const s = Math.max(0, Math.floor((now - ts) / 1000));
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    if (h < 24) return `${h}h`;
    return `${Math.floor(h / 24)}d`;
  }

  function fmtDuration(ms) {
    const m = Math.floor(Math.max(0, ms) / 60000);
    if (m < 1) return "under 1m";
    if (m < 60) return `${m}m`;
    const h = Math.floor(m / 60);
    const rm = m % 60;
    if (h < 24) return rm ? `${h}h ${rm}m` : `${h}h`;
    const d = Math.floor(h / 24);
    const rh = h % 24;
    return rh ? `${d}d ${rh}h` : `${d}d`;
  }

  function fmtClock(ts) {
    try {
      return new Date(ts).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    } catch (_) {
      return "";
    }
  }

  function fmtWhen(ts) {
    try {
      const date = new Date(ts);
      const today = new Date();
      const sameDay = date.toDateString() === today.toDateString();
      if (sameDay) return `Today, ${fmtClock(ts)}`;
      return `${date.toLocaleDateString([], { month: "short", day: "numeric" })}, ${fmtClock(ts)}`;
    } catch (_) {
      return "";
    }
  }

  function fmtNumber(n) {
    const value = Number(n) || 0;
    if (value >= 1e6) return `${(value / 1e6).toFixed(1)}M`;
    if (value >= 1e3) return `${(value / 1e3).toFixed(1)}k`;
    return String(value);
  }

  function fmtCost(cost) {
    const value = Number(cost) || 0;
    if (value <= 0) return "";
    if (value < 0.01) return `$${value.toFixed(4)}`;
    return `$${value.toFixed(2)}`;
  }

  function projectNameFor(data) {
    if (data.selected_project === "all") return "all projects";
    if (data.demo) return "the demo floor";
    const project = (data.projects || []).find((p) => p.id === data.selected_project);
    return project ? project.name : "this project";
  }

  // ── SVG building blocks ───────────────────────────────────

  function bubbleLines(text, maxChars, maxLines) {
    const words = String(text || "").replace(/\s+/g, " ").trim().split(" ").filter(Boolean);
    if (!words.length) return ["No task text"];
    const tokens = [];
    for (const word of words) {
      if (word.length <= maxChars) {
        tokens.push(word);
      } else {
        let rest = word;
        while (rest.length > maxChars) {
          tokens.push(rest.slice(0, maxChars));
          rest = rest.slice(maxChars);
        }
        if (rest) tokens.push(rest);
      }
    }
    const lines = [];
    let line = "";
    for (const token of tokens) {
      if (!line) {
        line = token;
      } else if (line.length + 1 + token.length <= maxChars) {
        line += ` ${token}`;
      } else {
        lines.push(line);
        line = token;
      }
    }
    if (line) lines.push(line);
    const clipped = lines.length > maxLines;
    const out = lines.slice(0, maxLines);
    if (clipped && out.length) {
      const last = out[out.length - 1];
      out[out.length - 1] = last.length >= maxChars ? `${last.slice(0, maxChars - 1).trimEnd()}…` : `${last}…`;
    }
    return out;
  }

  function slotPosition(room, index, count) {
    const row = Math.floor(index / room.cols);
    const inRow = row === Math.floor((count - 1) / room.cols)
      ? count - row * room.cols
      : room.cols;
    const colW = (room.w - 16) / room.cols;
    // Center a short last row (or a lone agent) in the room instead of leaving a hole.
    const col = (room.cols - inRow) / 2 + (index % room.cols);
    const cx = room.x + 8 + colW * (col + 0.5);
    let cy;
    if (room.rows === 1) {
      cy = room.y + Math.min(140, room.h - 82);
    } else {
      const first = room.y + 112;
      const last = room.y + room.h - 82;
      const step = (last - first) / (room.rows - 1);
      const usedRows = Math.min(room.rows, Math.ceil(count / room.cols));
      cy = (first + last) / 2 + (row - (usedRows - 1) / 2) * step;
    }
    return { cx, cy, colW };
  }

  function renderAgent(agent, pos, dept, selected, now) {
    const accent = dept.accent;
    const bw = Math.min(136, pos.colW - 4);
    const half = bw / 2;
    const maxChars = Math.max(12, Math.floor(bw / 6.6));
    const lines = bubbleLines(agent.task, maxChars, MAX_LINE);
    const seed = hashInt(agent.id);
    const skin = SKINS[seed % SKINS.length];
    const hair = HAIRS[(seed >>> 5) % HAIRS.length];
    const status = ["working", "thinking", "waiting", "away"].includes(agent.status) ? agent.status : "away";
    const dotColor = STATUS_COLORS[status];
    const live = Boolean(agent.is_live);
    const displayName = String(agent.name || "Agent").slice(0, 11);
    const classes = [
      "agent", live ? "is-live" : "is-away", `st-${status}`, agent.is_selected || selected ? "is-selected" : "",
    ].filter(Boolean).join(" ");

    const bubbleD = `M ${-half + 9} -70 H ${half - 9} Q ${half} -70 ${half} -61 V -41 Q ${half} -32 ${half - 9} -32 H 6 L 0 -26 L -6 -32 H ${-half + 9} Q ${-half} -32 ${-half} -41 V -61 Q ${-half} -70 ${-half + 9} -70 Z`;
    const textY = lines.length === 1 ? [-46.8] : [-55.2, -42.4];
    const bubbleText = lines
      .map((line, i) => `<text class="bubble-text" x="0" y="${textY[i]}" text-anchor="middle">${esc(line)}</text>`)
      .join("");

    const zzz = live ? "" : `<text class="zzz" x="9" y="-21">z z</text>`;
    const thoughts = live && status === "thinking"
      ? `<g class="thoughts">
           <circle class="thought-dot" cx="7" cy="-22" r="2.4"/>
           <circle class="thought-dot t2" cx="12.5" cy="-26.5" r="1.8"/>
           <circle class="thought-dot t3" cx="17" cy="-30" r="1.2"/>
         </g>`
      : "";
    const steam = live && status === "waiting"
      ? `<g class="steam">
           <path class="steam-path" d="M-26 3 q-2.2 -2.6 0 -5.2"/>
           <path class="steam-path s2" d="M-22.5 3 q2.2 -2.6 0 -5.2"/>
         </g>`
      : "";
    const screenLines = live
      ? `<rect class="screen-line l1" x="10.6" y="1.2" width="10.4" height="1.7" rx="0.85" fill="#1D5D50"/>
         <rect class="screen-line l2" x="10.6" y="4.2" width="6.4" height="1.7" rx="0.85" fill="#1D5D50"/>
         <rect class="screen-line l3" x="10.6" y="7.2" width="8.6" height="1.7" rx="0.85" fill="#1D5D50"/>`
      : `<rect class="screen-line l1" x="10.6" y="1.2" width="10.4" height="1.7" rx="0.85" fill="#3C5A54"/>
         <rect class="screen-line l2" x="10.6" y="4.2" width="6.4" height="1.7" rx="0.85" fill="#3C5A54"/>`;
    const screenFill = live ? "#9FE9D3" : "#5F746E";
    const shortTask = String(agent.task || "").replace(/\s+/g, " ").slice(0, 90);
    const aria = `${agent.name}, ${agent.role} in ${dept.name}. ${agent.status_label}. Task: ${shortTask}`;

    return `<g class="${classes}" data-session="${esc(agent.id)}" transform="translate(${pos.cx.toFixed(1)} ${pos.cy.toFixed(1)})"
        tabindex="0" role="button" aria-label="${esc(aria)}" style="--accent:${esc(accent)}">
      <rect class="sel-ring" x="${(-pos.colW / 2 + 5).toFixed(1)}" y="-79" width="${(pos.colW - 10).toFixed(1)}" height="151" rx="17"
        fill="none" stroke="${esc(accent)}" stroke-width="2.6" stroke-dasharray="7 6" stroke-linecap="round"/>
      ${zzz}
      <g class="bubble">
        <path d="${bubbleD}" transform="translate(0 3)" fill="#16302C" opacity="0.08"/>
        <path d="${bubbleD}" fill="#FFFDF8" stroke="${esc(accent)}" stroke-opacity="0.45" stroke-width="1.3" stroke-linejoin="round"/>
        ${bubbleText}
      </g>
      ${thoughts}
      <rect x="-26" y="-2" width="52" height="35" rx="11" fill="#28453F" opacity="0.24"/>
      <ellipse cx="0" cy="30" rx="40" ry="6" fill="#16302C" opacity="0.10"/>
      <g class="person">
        <path d="M-20 11 C-20 -1 -12 -6 -4 -6 C4 -6 11 -1 11 11 Z" fill="${esc(accent)}" stroke="#16302C" stroke-opacity="0.26" stroke-width="1"/>
        <rect x="-7.2" y="-11" width="6.4" height="7" rx="2" fill="${skin}"/>
        <circle cx="-4" cy="-16.5" r="10.6" fill="${skin}" stroke="#16302C" stroke-opacity="0.3" stroke-width="1"/>
        <path d="M-14.6 -17.2 A10.6 10.6 0 0 1 6.6 -17.2 Q-4 -24.2 -14.6 -17.2 Z" fill="${hair}"/>
        <circle cx="-7.4" cy="-14.8" r="1.05" fill="#17302C"/>
        <circle cx="-0.9" cy="-14.8" r="1.05" fill="#17302C"/>
        <path d="M8 1.5 Q15 2.5 17.2 8.5" fill="none" stroke="${esc(accent)}" stroke-width="5" stroke-linecap="round"/>
        <circle cx="17.6" cy="9" r="2.8" fill="${skin}"/>
      </g>
      <rect x="-34" y="10" width="68" height="15" rx="5" fill="#C8915A"/>
      <rect x="-34" y="21" width="68" height="5" rx="2.5" fill="#A97545"/>
      <g class="laptop">
        <rect x="6" y="-4" width="24" height="16" rx="3.5" fill="#223B37"/>
        <rect class="screen" x="8.6" y="-1.4" width="18.8" height="10.8" rx="1.8" fill="${screenFill}"/>
        ${screenLines}
        <rect x="1" y="11" width="34" height="3.5" rx="1.75" fill="#2E4A45"/>
      </g>
      <g class="mug">
        <rect x="-29" y="4" width="8" height="8.5" rx="2.5" fill="#F7F2E7" stroke="#16302C" stroke-opacity="0.22"/>
        <path d="M-21 6.2 q4.2 1.6 0 4" fill="none" stroke="#16302C" stroke-opacity="0.28" stroke-width="1.3"/>
        ${steam}
      </g>
      <g class="nameplate">
        <rect x="-42" y="47" width="84" height="21" rx="10.5" fill="#FFFDF8" fill-opacity="0.94" stroke="#16302C" stroke-opacity="0.18"/>
        <circle cx="-31" cy="57.5" r="3.4" fill="${dotColor}"/>
        <text class="nameplate-text" x="-23.5" y="61.7">${esc(displayName)}</text>
      </g>
    </g>`;
  }

  function renderEmptyRoom(room) {
    const cx = room.x + room.w / 2;
    const cy = room.y + Math.min(128, room.h - 86);
    return `<g class="room-empty" transform="translate(${cx} ${cy})" aria-hidden="true">
      <rect x="-26" y="2" width="52" height="9" rx="4" fill="#17302C" opacity="0.08"/>
      <rect x="-17" y="-9" width="19" height="11" rx="3" fill="none" stroke="#17302C" stroke-opacity="0.22" stroke-dasharray="3 3"/>
      <path d="M12 -5 v12 M8 0 h8" stroke="#17302C" stroke-opacity="0.22" stroke-width="2.2" stroke-linecap="round"/>
      <text class="room-empty-text" x="0" y="28" text-anchor="middle">Empty desk</text>
    </g>`;
  }

  function renderAtrium(data, now) {
    const c = data.counts || {};
    const live = c.live || 0;
    const working = c.working || 0;
    const thinking = c.thinking || 0;
    const waiting = c.waiting || 0;
    const sessions = c.sessions || 0;
    const digits = String(live).length;
    const sideX = 30 + digits * 33 + 12;
    const breakdown = [`${working} working`, `${thinking} thinking`];
    if (waiting > 0) breakdown.push(`${waiting} waiting`);
    const footLeft = data.demo ? "Demo floor · sample data" : "Read-only live view";
    return `<g class="atrium" transform="translate(${ATRIUM.x} ${ATRIUM.y})" aria-hidden="true">
      <rect x="0" y="0" width="${ATRIUM.w}" height="${ATRIUM.h}" rx="18" fill="#F7F2E6" stroke="#16302C" stroke-opacity="0.13" stroke-width="1.4"/>
      <rect x="14" y="14" width="${ATRIUM.w - 28}" height="${ATRIUM.h - 28}" rx="13" fill="#15332F"/>
      <circle class="board-dot" cx="32" cy="37" r="4.2" fill="#48D5A8"/>
      <text class="board-label" x="43" y="41.5" font-size="12.5">On the floor</text>
      <text class="board-number" x="30" y="105" font-size="58">${live}</text>
      <text class="board-sub" x="${sideX}" y="86" font-size="13.5">at their desks</text>
      <text class="board-muted" x="${sideX}" y="104" font-size="11.5">of ${sessions} sessions</text>
      <line x1="30" y1="122" x2="${ATRIUM.w - 30}" y2="122" stroke="#FFFFFF" stroke-opacity="0.10"/>
      <text class="board-muted" x="30" y="143" font-size="11">${esc(breakdown.join(" · "))}</text>
      <text class="board-muted" x="30" y="167" font-size="10.5">${esc(footLeft)}</text>
      <text class="board-sub" x="${ATRIUM.w - 30}" y="167" text-anchor="end" font-size="10.5">${esc(fmtClock(now))}</text>
    </g>`;
  }

  // ── Pool Party scene ─────────────────────────────────────

  const PARTY_ZONES = {
    research:      { x: 44,  y: 48,  w: 300, h: 176 },
    engineering:   { x: 356, y: 48,  w: 300, h: 176 },
    design:        { x: 668, y: 48,  w: 300, h: 176 },
    "front-office":{ x: 980, y: 48,  w: 256, h: 176 },
    quality:       { x: 44,  y: 640, w: 300, h: 152 },
    docs:          { x: 356, y: 640, w: 300, h: 152 },
    trading:       { x: 668, y: 640, w: 300, h: 152 },
    video:         { x: 980, y: 640, w: 256, h: 152 },
  };
  const POOL = { x: 320, y: 296, w: 640, h: 300 };

  function partyScene(data, now) {
    const c = data.counts || {};
    const deptMap = new Map((data.departments || []).map((d) => [d.id, d]));
    const working = (data.agents || []).filter((a) => a.status === "working");
    const poolSeats = 4;
    const inPool = working.slice(0, poolSeats);
    const poolSet = new Set(inPool.map((a) => a.id));
    const byZone = new Map(Object.keys(PARTY_ZONES).map((z) => [z, []]));
    for (const agent of data.agents || []) {
      if (poolSet.has(agent.id)) continue;
      const bucket = byZone.get(agent.department);
      if (bucket) bucket.push(agent);
    }

    let out = `<defs>
      <pattern id="poolTile" width="26" height="26" patternUnits="userSpaceOnUse">
        <path d="M26 0H0V26" fill="none" stroke="#ffffff" stroke-opacity="0.16" stroke-width="1.2"/>
      </pattern>
      <linearGradient id="waterGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#5fc6dc"/>
        <stop offset="1" stop-color="#2f9fb8"/>
      </linearGradient>
    </defs>`;

    // deck
    out += `<g class="building">
      <rect class="building-base" x="20" y="20" width="1240" height="800" rx="30" fill="#F2E9D8" stroke="#16302C" stroke-opacity="0.22" stroke-width="2"/>
      <g>
        ${Array.from({ length: 16 }, (_, i) =>
          `<line x1="${40 + i * 76}" y1="26" x2="${40 + i * 76}" y2="814" stroke="#16302C" stroke-opacity="0.05" stroke-width="1"/>`).join("")}
      </g>
    </g>`;

    // pool
    out += `<g class="pool-wrap">
      <rect x="${POOL.x - 14}" y="${POOL.y - 14}" width="${POOL.w + 28}" height="${POOL.h + 28}" rx="26" fill="#E8DDC8" stroke="#16302C" stroke-opacity="0.15"/>
      <rect x="${POOL.x}" y="${POOL.y}" width="${POOL.w}" height="${POOL.h}" rx="18" fill="url(#waterGrad)"/>
      <rect x="${POOL.x}" y="${POOL.y}" width="${POOL.w}" height="${POOL.h}" rx="18" fill="url(#poolTile)"/>
      ${[0.2, 0.5, 0.8].map((t, i) =>
        `<circle class="ripple" cx="${POOL.x + POOL.w * t}" cy="${POOL.y + POOL.h * (0.3 + 0.4 * t)}" r="34" style="animation-delay:${i * 1.2}s"/>`).join("")}
      <circle cx="${POOL.x + 60}" cy="${POOL.y + 60}" r="16" fill="none" stroke="#E7A7A0" stroke-width="7" opacity="0.7"/>
      <circle cx="${POOL.x + POOL.w - 56}" cy="${POOL.y + POOL.h - 56}" r="14" fill="none" stroke="#F0C766" stroke-width="7" opacity="0.7"/>
    </g>`;

    // people in the pool (working)
    inPool.forEach((agent, i) => {
      const px = POOL.x + 90 + i * (POOL.w - 180) / (poolSeats - 1);
      const py = POOL.y + (i % 2 === 0 ? POOL.h * 0.36 : POOL.h * 0.64);
      out += partyPerson(agent, px, py, deptMap.get(agent.department), agent.id === state.selectedId, now, true);
    });

    // zone pads
    for (const [zoneId, z] of Object.entries(PARTY_ZONES)) {
      const dept = deptMap.get(zoneId) || { name: zoneId, accent: "#2D6E99", tint: "#D8E8F3" };
      const list = byZone.get(zoneId) || [];
      const cap = Math.floor(z.w / 84);
      const shown = list.slice(0, cap);
      const extra = list.length - shown.length;
      out += `<g class="zone pad${list.length ? " has-live" : ""}" data-zone="${esc(zoneId)}" style="--accent:${esc(dept.accent)}">
        <rect x="${z.x}" y="${z.y}" width="${z.w}" height="${z.h}" rx="16" fill="${esc(dept.tint)}" stroke="${esc(dept.accent)}" stroke-opacity="0.35" stroke-width="1.5"/>
        <text class="room-name" x="${z.x + 16}" y="${z.y + 26}" fill="${esc(dept.accent)}">${esc(dept.name)}</text>
        ${list.length ? `<text class="room-count" x="${z.x + z.w - 16}" y="${z.y + 25}" text-anchor="end">${extra > 0 ? `${shown.length} of ${list.length}` : `${list.length} here`}</text>` : ""}
      </g>`;
      shown.forEach((agent, i) => {
        const lx = z.x + 42 + i * 84;
        const ly = z.y + (z.h > 160 ? z.h * 0.58 : z.h * 0.62);
        out += partyPerson(agent, lx, ly, dept, agent.id === state.selectedId, now, false);
      });
    }

    // bar counter (atrium replacement)
    out += `<g class="bar" transform="translate(44 268)">
      <rect x="0" y="0" width="230" height="76" rx="12" fill="#15332F"/>
      <rect x="0" y="0" width="230" height="76" rx="12" fill="none" stroke="#FFFFFF" stroke-opacity="0.1"/>
      <circle class="board-dot" cx="20" cy="22" r="4.2" fill="#48D5A8"/>
      <text class="board-label" x="32" y="26">The Bar</text>
      <text class="board-number" x="14" y="64" font-size="34">${c.live || 0}</text>
      <text class="board-sub" x="64" y="46">live right now</text>
      <text class="board-muted" x="64" y="62">of ${c.sessions || 0} sessions</text>
    </g>`;

    return out;
  }

  function partyPerson(agent, cx, cy, dept, selected, now, inPool) {
    const status = ["working", "thinking", "waiting", "away"].includes(agent.status) ? agent.status : "away";
    const seed = hashInt(agent.id);
    const skin = SKINS[seed % SKINS.length];
    const hair = HAIRS[(seed >>> 5) % HAIRS.length];
    const dotColor = STATUS_COLORS[status];
    const displayName = String(agent.name || "Agent").slice(0, 11);
    const shortTask = String(agent.task || "").replace(/\s+/g, " ").slice(0, 60);
    const aria = `${agent.name}, ${agent.role}. ${agent.status_label}. ${shortTask}`;
    const accent = dept ? dept.accent : "#2D6E99";
    const isCustom = state.customPositions[agent.id];
    const tx = isCustom ? isCustom.x : cx;
    const ty = isCustom ? isCustom.y : cy;

    let body;
    if (inPool) {
      body = `<g class="pool-person st-${status}">
        <ellipse cx="0" cy="10" rx="26" ry="8" fill="#FFFFFF" opacity="0.35"/>
        <circle cx="0" cy="-6" r="12" fill="${skin}" stroke="#16302C" stroke-opacity="0.25"/>
        <path d="M-12 -8 A12 12 0 0 1 12 -8 Q0 -20 -12 -8" fill="${hair}"/>
        <circle cx="-4" cy="-6" r="1.1" fill="#17302C"/><circle cx="4" cy="-6" r="1.1" fill="#17302C"/>
        <rect x="-16" y="8" width="32" height="10" rx="5" fill="${accent}"/>
        <path class="splash s1" d="M-30 2 q4 -4 0 -8" stroke="#FFFFFF" stroke-width="2" fill="none" stroke-linecap="round" opacity="0.7"/>
        <path class="splash s2" d="M30 2 q4 -4 0 -8" stroke="#FFFFFF" stroke-width="2" fill="none" stroke-linecap="round" opacity="0.7"/>
      </g>`;
    } else if (status === "away") {
      body = `<g class="lounge-l">
        <rect x="-26" y="6" width="52" height="12" rx="4" fill="#C8915A"/>
        <rect x="-22" y="-4" width="34" height="14" rx="6" fill="${accent}" opacity="0.9"/>
        <circle cx="-16" cy="3" r="7.5" fill="${skin}" stroke="#16302C" stroke-opacity="0.2"/>
        <text class="zzz" x="12" y="-6">z z</text>
      </g>`;
    } else {
      body = `<g class="lounge-r st-${status}">
        <rect x="-26" y="4" width="52" height="12" rx="4" fill="#C8915A"/>
        <path d="M-24 4 L-14 -6 L24 -6 L30 4 Z" fill="${accent}" opacity="0.85"/>
        <circle cx="-8" cy="0" r="8" fill="${skin}" stroke="#16302C" stroke-opacity="0.2"/>
        <path d="M-15 -2 A8 8 0 0 1 -1 -2 Q-8 -10 -15 -2" fill="${hair}"/>
        <circle cx="-10.5" cy="-1" r="1" fill="#17302C"/><circle cx="-5.5" cy="-1" r="1" fill="#17302C"/>
        ${status === "thinking" ? `<g class="thoughts"><circle class="thought-dot" cx="8" cy="-14" r="2.4"/><circle class="thought-dot t2" cx="13" cy="-18" r="1.8"/><circle class="thought-dot t3" cx="17.5" cy="-21" r="1.2"/></g>` : ""}
        ${status === "waiting" ? `<g class="drink"><rect x="20" y="-4" width="8" height="10" rx="2" fill="#E7A7A0"/><rect x="21.5" y="-8" width="2" height="4" fill="#C48924"/><path d="M22 -8 L26 -12" stroke="#C48924" stroke-width="1.5"/></g>` : ""}
      </g>`;
    }

    return `<g class="agent agent-party is-${inPool ? "pool" : "deck"} ${agent.is_live ? "is-live" : "is-away"} st-${status}${selected ? " is-selected" : ""}" data-session="${esc(agent.id)}" transform="translate(${tx.toFixed(1)} ${ty.toFixed(1)})" tabindex="0" role="button" aria-label="${esc(aria)}">
      <rect class="sel-ring" x="-36" y="-28" width="72" height="60" rx="14" fill="none" stroke="${esc(accent)}" stroke-width="2.6" stroke-dasharray="7 6" stroke-linecap="round"/>
      ${body}
      <g class="nameplate">
        <rect x="-42" y="22" width="84" height="21" rx="10.5" fill="#FFFDF8" fill-opacity="0.94" stroke="#16302C" stroke-opacity="0.18"/>
        <circle cx="-31" cy="32.5" r="3.4" fill="${dotColor}"/>
        <text class="nameplate-text" x="-23.5" y="36.7">${esc(displayName)}</text>
      </g>
    </g>`;
  }


  // ── Floor ─────────────────────────────────────────────────

  function renderFloor() {
    const data = state.data;
    if (!data) return;
    const now = Date.now();

    if (state.view === "party") {
      els.floor.innerHTML = partyScene(data, now);
      applyZoom();
      return;
    }

    const deptMap = new Map((data.departments || []).map((d) => [d.id, d]));
    const byDept = new Map(ROOMS.map((r) => [r.id, []]));
    for (const agent of data.agents || []) {
      const bucket = byDept.get(agent.department);
      if (bucket) bucket.push(agent);
    }
    for (const list of byDept.values()) {
      list.sort((a, b) => (Number(b.is_live) - Number(a.is_live)) || (b.updated_at - a.updated_at));
    }

    let out = `<defs>
      <pattern id="floorGrid" width="24" height="24" patternUnits="userSpaceOnUse">
        <path d="M24 0H0V24" fill="none" stroke="#17312E" stroke-opacity="0.06" stroke-width="1"/>
      </pattern>
      <clipPath id="buildingClip"><rect x="20" y="20" width="1240" height="800" rx="30"/></clipPath>
    </defs>`;

    out += `<g class="building">
      <rect class="building-base" x="20" y="20" width="1240" height="800" rx="30" fill="#E9E1D2" stroke="#16302C" stroke-opacity="0.22" stroke-width="2"/>
      <g clip-path="url(#buildingClip)"><rect x="20" y="20" width="1240" height="800" fill="url(#floorGrid)"/></g>
    </g>`;

    for (const room of ROOMS) {
      const dept = deptMap.get(room.id) || { id: room.id, name: room.id, accent: "#2D6E99", tint: "#D8E8F3" };
      const list = byDept.get(room.id) || [];
      const capacity = room.cols * room.rows;
      const shown = list.slice(0, capacity);
      const total = list.length;
      const liveCount = list.filter((a) => a.is_live).length;
      const countLabel = total === 0 ? "quiet" : total > capacity ? `${shown.length} of ${total} here` : `${total} here`;
      const roomClass = `room${liveCount ? " has-live" : ""}`;

      out += `<g class="${roomClass}" style="--accent:${esc(dept.accent)}">
        <rect class="room-bg" x="${room.x}" y="${room.y}" width="${room.w}" height="${room.h}" rx="18" fill="${esc(dept.tint)}"/>
        <text class="room-name" x="${room.x + 18}" y="${room.y + 29}" fill="${esc(dept.accent)}">${esc(dept.name)}</text>
        <text class="room-count" x="${room.x + room.w - 18}" y="${room.y + 28.5}" text-anchor="end">${esc(countLabel)}</text>`;

      if (!shown.length) {
        out += renderEmptyRoom(room);
      } else {
        shown.forEach((agent, index) => {
          out += renderAgent(agent, slotPosition(room, index, shown.length), dept, agent.id === state.selectedId, now);
        });
      }
      out += `</g>`;
    }

    out += renderAtrium(data, now);
    els.floor.innerHTML = out;
    applyZoom();
    // apply custom drag positions to office view
    for (const [sid, pos] of Object.entries(state.customPositions)) {
      const el = els.floor.querySelector(`.agent[data-session="${CSS.escape(sid)}"]`);
      if (el) el.setAttribute("transform", `translate(${pos.x} ${pos.y})`);
    }
  }

  // ── Sidebar ───────────────────────────────────────────────

  function sideFoot(data) {
    return `<div class="side-foot">
      <span>${data.demo ? "Demo floor · built-in sample data" : "Read-only · refreshes every 2.5 seconds"}</span>
      ${data.db_path ? `<span class="mono">${esc(data.db_path)}</span>` : ""}
      ${data.demo ? `<a class="text-link" href="/">Open the live floor</a>` : ""}
    </div>`;
  }

  function rosterItem(agent, now) {
    const away = agent.is_live ? "" : " is-away";
    return `<li><button class="roster-item" type="button" data-action="select" data-session="${esc(agent.id)}">
      <span class="avatar ${deptClass(agent.department)}${away}" aria-hidden="true">${esc(String(agent.name || "?").slice(0, 1))}</span>
      <span class="roster-main">
        <span class="roster-top"><span class="roster-name">${esc(agent.name)}</span><span class="roster-role">${esc(agent.role)}</span></span>
        <span class="roster-task">${esc(agent.task)}</span>
      </span>
      <span class="roster-side">
        <span class="mini-status st-${esc(agent.status)}"><i class="status-dot"></i>${esc(agent.status_label)}</span>
        <span class="roster-time">${esc(fmtShort(agent.updated_at, now))}</span>
      </span>
    </button></li>`;
  }

  function rosterHtml(data) {
    const now = Date.now();
    const live = data.agents.filter((a) => a.is_live);
    const away = data.agents.filter((a) => !a.is_live);
    const recent = away.slice(0, 6);
    const projectName = projectNameFor(data);
    const moreCount = away.length - recent.length;

    let html = `<div class="side-head">
      <h2 class="side-title">On the floor</h2>
      <span class="side-count">${data.counts.live} live · ${data.counts.sessions}</span>
    </div>
    <p class="side-lede">${live.length
      ? "Here is who is at a desk right now. Pick anyone to see their task and recent trail."
      : "Nobody is at a desk right now. Start a session in OpenCode and it will appear here."}</p>`;

    if (live.length) {
      html += `<ul class="roster">${live.map((a) => rosterItem(a, now)).join("")}</ul>`;
    } else {
      html += `<div class="empty-note">The office is quiet. Sessions appear as soon as an agent starts working.</div>`;
    }
    if (recent.length) {
      html += `<h3 class="section-title">Recently in ${esc(projectName)}</h3>
        <ul class="roster">${recent.map((a) => rosterItem(a, now)).join("")}</ul>`;
      if (moreCount > 0) html += `<p class="side-more">${moreCount} more in All sessions.</p>`;
    }
    html += `<button class="btn btn-quiet side-archive-btn" type="button" data-action="open-archive">Browse all ${data.counts.sessions} sessions</button>`;
    html += sideFoot(data);
    return html;
  }

  function trailLabel(item) {
    if (item.kind === "tool") {
      const base = String(item.tool || "tool").toLowerCase().split(/__|\./).pop();
      return TOOL_NAMES[base] || base.charAt(0).toUpperCase() + base.slice(1);
    }
    if (item.kind === "reasoning") return "Reasoning";
    if (item.kind === "text") return "Reply";
    return String(item.kind || "Step");
  }

  function trailStatus(item) {
    if (item.kind !== "tool") return "";
    if (item.status === "running") return "running";
    if (item.status === "pending") return "queued";
    if (item.status === "error") return "failed";
    return "";
  }

  function detailHtml(data, agent) {
    const now = Date.now();
    const dept = (data.departments || []).find((d) => d.id === agent.department) || { name: agent.department, role: agent.role };
    const away = agent.is_live ? "" : " is-away";
    const tokens = agent.tokens || {};
    const tokenLine = `${fmtNumber(tokens.input)} in · ${fmtNumber(tokens.output)} out · ${fmtNumber(tokens.reasoning)} reasoning`;
    const cost = fmtCost(agent.cost);
    const trail = (agent.trail || []).map((item) => {
      const status = trailStatus(item);
      const cls = `trail-item kind-${esc(item.kind)}${status ? ` status-${esc(status)}` : ""}`;
      const meta = [trailLabel(item), status, fmtAgo(item.at, now)].filter(Boolean).join(" · ");
      return `<li class="${cls}">
        <span class="trail-dot" aria-hidden="true"></span>
        <div class="trail-body">
          <p class="trail-summary">${esc(item.summary)}</p>
          <p class="trail-meta">${esc(meta)}</p>
        </div>
      </li>`;
    }).join("");

    const todos = (agent.todos || []).map((todo) => {
      const st = ["completed", "in_progress", "pending"].includes(todo.status) ? todo.status : "pending";
      const mark = st === "completed" ? "✓" : st === "in_progress" ? "…" : "";
      return `<li class="todo ${st}"><span class="todo-mark" aria-hidden="true">${mark}</span><span>${esc(todo.content)}</span></li>`;
    }).join("");

    return `<button class="back-btn" type="button" data-action="clear">
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3L5 8l5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        Everyone
      </button>
      <div class="detail-head">
        <div>
          <h2 class="detail-name">${esc(agent.name)}</h2>
          <p class="detail-role"><span class="dept-dot ${deptClass(agent.department)}" aria-hidden="true"></span>${esc(agent.role)} · ${esc(dept.name)}</p>
        </div>
        <span class="status-pill st-${esc(agent.status)}"><i></i>${esc(agent.status_label)}</span>
      </div>

      <div class="task-card">
        <h3>Assigned task</h3>
        <p>${esc(agent.task)}</p>
      </div>

      <div class="now-card">
        <div class="now-top">
          <span class="status-dot st-${esc(agent.status)}" aria-hidden="true"></span>
          <strong>${esc(agent.activity)}</strong>
          <span class="now-ago">${esc(fmtAgo(agent.updated_at, now))}</span>
        </div>
        ${agent.activity_detail ? `<p class="now-detail">${esc(agent.activity_detail)}</p>` : ""}
      </div>

      <h3 class="section-title">Recent trail</h3>
      ${trail ? `<ol class="trail">${trail}</ol>` : `<p class="side-more">No steps recorded yet.</p>`}

      ${todos ? `<h3 class="section-title">Checklist</h3><ul class="todos">${todos}</ul>` : ""}

      <dl class="meta">
        <div class="span-2"><dt>Model</dt><dd>${esc(agent.model)}</dd></div>
        <div><dt>Project</dt><dd title="${esc(agent.worktree)}">${esc(agent.project_name)}</dd></div>
        <div><dt>Time on task</dt><dd>${esc(fmtDuration(agent.duration_ms))}</dd></div>
        <div class="span-2"><dt>Tokens${cost ? " · cost" : ""}</dt><dd>${esc(tokenLine)}${cost ? ` · ${esc(cost)}` : ""}</dd></div>
        <div class="span-2"><dt>Session ID</dt><dd class="mono">${esc(agent.id)}</dd></div>
      </dl>
      ${sideFoot(data)}`;
  }

  function sidebarErrorHtml() {
    return `<h2 class="side-title">No one on the floor</h2>
      <p class="side-lede">The live office could not be read. Your OpenCode data is untouched. Try again, or open the demo floor to look around.</p>`;
  }

  function renderSidebar(forceTop = false) {
    const data = state.data;
    const key = data && state.selectedId ? `detail:${state.selectedId}` : data ? "roster" : "error";
    const prevTop = els.sidebar.scrollTop;
    let html;
    if (!data) {
      html = sidebarErrorHtml();
    } else {
      const selected = state.selectedId ? data.agents.find((a) => a.id === state.selectedId) : null;
      if (state.selectedId && !selected) state.selectedId = null;
      html = selected ? detailHtml(data, selected) : rosterHtml(data);
    }
    els.sidebar.innerHTML = html;
    els.sidebar.scrollTop = key === state.sidebarKey && !forceTop ? prevTop : 0;
    state.sidebarKey = key;
  }

  // ── Chrome, picker, archive ───────────────────────────────

  function updateChrome() {
    const c = state.data ? state.data.counts : null;
    let chipClass = "chip-idle";
    let label = "Connecting";
    let summary = "Reading the floor…";
    if (state.error || state.connection === "hard") {
      chipClass = "chip-down";
      label = "Offline";
      summary = "Live floor unavailable";
    } else if (state.connection === "retrying") {
      chipClass = "chip-down";
      label = "Reconnecting";
      summary = "Trying to reach the local server…";
    } else if (state.connection === "loading") {
      chipClass = "chip-idle";
      label = "Connecting";
      summary = "Reading the floor…";
    } else if (state.data && state.data.demo) {
      chipClass = "chip-demo";
      label = "Demo floor";
      summary = `Sample office · ${c.live} on the floor · ${c.sessions} sessions`;
    } else if (state.data) {
      chipClass = "chip-live";
      label = "Live";
      summary = `${c.live} on the floor · ${c.sessions} session${c.sessions === 1 ? "" : "s"} in view`;
    }
    els.sourceChip.className = `chip ${chipClass}`;
    els.sourceChipText.textContent = label;
    els.floorSummary.textContent = summary;
    els.archiveBtn.disabled = !state.data;
    els.archiveCount.textContent = state.data ? String(state.data.counts.sessions) : "0";
  }

  function renderProjectOptions() {
    const data = state.data;
    if (!data) {
      const sig = "empty";
      if (state.projectSig !== sig) {
        state.projectSig = sig;
        els.projectSelect.innerHTML = `<option value="">No project</option>`;
      }
      els.projectSelect.disabled = true;
      return;
    }
    const options = (data.projects || []).map((p) => ({
      value: p.id, label: `${p.name} (${p.session_count})`, title: p.worktree,
    }));
    if (!data.demo) {
      const total = options.reduce((sum, _opt, i) => sum + (data.projects[i].session_count || 0), 0);
      options.push({ value: "all", label: `All projects (${total})`, title: "Every project in the OpenCode database" });
    }
    const sig = JSON.stringify([data.demo, data.selected_project, options]);
    if (sig === state.projectSig) return;
    state.projectSig = sig;
    els.projectSelect.innerHTML = options
      .map((o) => `<option value="${esc(o.value)}"${o.value === data.selected_project ? " selected" : ""} title="${esc(o.title)}">${esc(o.label)}</option>`)
      .join("");
    els.projectSelect.disabled = Boolean(data.demo) || options.length === 0;
  }

  function syncUrl() {
    const url = new URL(window.location.href);
    const isDemo = Boolean(state.demo || (state.data && state.data.demo));
    if (isDemo) {
      url.searchParams.set("demo", "1");
      url.searchParams.delete("project");
    } else {
      url.searchParams.delete("demo");
      if (state.project && state.data) url.searchParams.set("project", state.project);
    }
    window.history.replaceState(null, "", url);
  }

  function renderArchive() {
    const data = state.data;
    if (!data) return;
    const now = Date.now();
    const sorted = [...data.agents].sort((a, b) => (Number(b.is_live) - Number(a.is_live)) || (b.updated_at - a.updated_at));
    els.archiveLede.textContent = `${sorted.length} session${sorted.length === 1 ? "" : "s"} in ${projectNameFor(data)}. ${
      data.demo ? "Built-in sample data." : "Live first, then newest activity."
    } Pick one to open their desk.`;
    els.archiveList.innerHTML = sorted.map((agent) => {
      const dept = (data.departments || []).find((d) => d.id === agent.department);
      return `<button class="archive-row" type="button" data-action="select" data-session="${esc(agent.id)}">
        <span class="avatar ${deptClass(agent.department)}${agent.is_live ? "" : " is-away"}" aria-hidden="true">${esc(String(agent.name || "?").slice(0, 1))}</span>
        <span class="archive-row-body">
          <span class="archive-row-top"><strong>${esc(agent.name)}</strong><span class="archive-row-dept">${esc(agent.role)} · ${esc(dept ? dept.name : agent.department)}</span></span>
          <span class="archive-row-task">${esc(agent.task)}</span>
          <span class="archive-row-title">${esc(agent.title)}</span>
        </span>
        <span class="archive-row-side">
          <span class="mini-status st-${esc(agent.status)}"><i class="status-dot"></i>${esc(agent.status_label)}</span>
          <span class="roster-time">${esc(fmtShort(agent.updated_at, now))} ago</span>
        </span>
      </button>`;
    }).join("");
  }

  function openArchive() {
    if (!state.data) return;
    renderArchive();
    if (typeof els.archiveDialog.showModal === "function") els.archiveDialog.showModal();
    else els.archiveDialog.setAttribute("open", "");
  }

  function closeArchive() {
    if (typeof els.archiveDialog.close === "function") els.archiveDialog.close();
    else els.archiveDialog.removeAttribute("open");
  }

  // ── Errors, fetch, selection ──────────────────────────────

  function showFloorError(error) {
    els.floorWrap.hidden = true;
    els.floorFoot.hidden = true;
    els.floorError.hidden = false;
    els.errTitle.textContent = error.title;
    els.errBody.textContent = error.body;
    els.errDetail.textContent = error.detail || "";
    els.errDetail.hidden = !error.detail;
    els.errHint.textContent = error.hint || "";
    els.errHint.hidden = !error.hint;
  }

  function showFloor() {
    els.floorError.hidden = true;
    els.floorWrap.hidden = false;
    els.floorFoot.hidden = false;
  }

  function setHardError(error) {
    state.error = error;
    state.data = null;
    state.connection = "hard";
    state.selectedId = null;
    state.projectSig = "";
    showFloorError(error);
    renderProjectOptions();
    renderSidebar(true);
    updateChrome();
  }

  function applySnapshot(body) {
    state.data = body;
    state.error = null;
    state.connection = "ok";
    state.lastOk = Date.now();
    state.demo = Boolean(body.demo);
    state.project = body.selected_project || null;
    if (state.selectedId && !body.agents.some((a) => a.id === state.selectedId)) state.selectedId = null;
    showFloor();
    syncUrl();
    updateChrome();
    renderProjectOptions();
    renderFloor();
    renderSidebar();
    if (els.archiveDialog.open) renderArchive();
  }

  function scheduleNext() {
    window.clearTimeout(state.timer);
    const delay = state.connection === "hard" || state.connection === "retrying" ? ERROR_POLL_MS : POLL_MS;
    state.timer = window.setTimeout(() => {
      if (document.hidden) {
        scheduleNext();
        return;
      }
      refresh();
    }, delay);
  }

  async function refresh(manual = false) {
    if (state.inFlight) return;
    state.inFlight = true;
    if (!state.data && !state.error) {
      state.connection = "loading";
      updateChrome();
    }
    try {
      const query = new URLSearchParams();
      if (state.demo) query.set("demo", "1");
      else if (state.project) query.set("project", state.project);
      const url = `/api/office${query.toString() ? `?${query}` : ""}`;
      const response = await fetch(url, { cache: "no-store", headers: { Accept: "application/json" } });
      let body = null;
      try {
        body = await response.json();
      } catch (_) {
        body = null;
      }
      if (!response.ok || !body || body.ok === false) {
        if (response.status === 503 && body) {
          setHardError({
            title: "Live floor unavailable",
            body: body.error || "OpenCode data could not be read.",
            detail: body.detail || "",
            hint: body.hint || "",
          });
          return;
        }
        throw new Error((body && body.error) || `The server answered with status ${response.status}.`);
      }
      applySnapshot(body);
    } catch (err) {
      if (state.data && !manual) {
        state.connection = "retrying";
        updateChrome();
      } else if (state.data && manual) {
        state.connection = "retrying";
        updateChrome();
      } else {
        setHardError({
          title: "Can't reach the office server",
          body: "Make sure `python app.py` is still running in a terminal, then try again.",
          detail: String((err && err.message) || err),
          hint: "This view only talks to 127.0.0.1, so nothing leaves your computer.",
        });
      }
    } finally {
      state.inFlight = false;
      scheduleNext();
      updateLastUpdated();
    }
  }

  function updateLastUpdated() {
    if (state.connection === "hard" || state.error) {
      els.lastUpdated.textContent = "Offline";
    } else if (state.connection === "retrying") {
      els.lastUpdated.textContent = "Retrying…";
    } else if (state.connection === "loading") {
      els.lastUpdated.textContent = "Connecting…";
    } else if (state.lastOk) {
      els.lastUpdated.textContent = `Refreshed ${fmtAgo(state.lastOk, Date.now())}`;
    }
  }

  function selectAgent(id) {
    if (!state.data || !state.data.agents.some((a) => a.id === id)) return;
    if (state.selectedId === id) {
      renderFloor();
      renderSidebar();
      return;
    }
    state.selectedId = id;
    state.sidebarKey = null;
    renderFloor();
    renderSidebar(true);
    if (window.matchMedia("(max-width: 1180px)").matches) {
      const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      els.sidebar.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    }
  }

  function clearSelection() {
    state.selectedId = null;
    state.sidebarKey = null;
    renderFloor();
    renderSidebar(true);
  }

  // ── Events ────────────────────────────────────────────────

  els.floor.addEventListener("click", (event) => {
    const node = event.target.closest ? event.target.closest(".agent") : null;
    if (node && node.dataset.session) selectAgent(node.dataset.session);
  });
  els.floor.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const node = event.target.closest ? event.target.closest(".agent") : null;
    if (!node || !node.dataset.session) return;
    event.preventDefault();
    selectAgent(node.dataset.session);
  });

  els.sidebar.addEventListener("click", (event) => {
    const target = event.target.closest ? event.target.closest("[data-action]") : null;
    if (!target) return;
    const action = target.dataset.action;
    if (action === "select") selectAgent(target.dataset.session);
    else if (action === "clear") clearSelection();
    else if (action === "open-archive") openArchive();
  });

  els.archiveBtn.addEventListener("click", openArchive);
  els.archiveClose.addEventListener("click", closeArchive);
  els.archiveDialog.addEventListener("click", (event) => {
    if (event.target === els.archiveDialog) closeArchive();
    const row = event.target.closest ? event.target.closest("[data-session]") : null;
    if (row) {
      closeArchive();
      selectAgent(row.dataset.session);
    }
  });

  els.projectSelect.addEventListener("change", () => {
    const value = els.projectSelect.value;
    if (!value) return;
    state.project = value;
    state.demo = false;
    state.selectedId = null;
    state.sidebarKey = null;
    state.error = null;
    state.projectSig = "";
    syncUrl();
    refresh(true);
  });

  els.retryBtn.addEventListener("click", () => refresh(true));

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      window.clearTimeout(state.timer);
      refresh();
    }
  });

  window.setInterval(() => {
    updateLastUpdated();
  }, 1000);

  refresh();
})();
