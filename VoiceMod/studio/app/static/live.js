// Live page: background jobs, TTS server status and the activity log (polled, works behind any proxy).
(() => {
  const logEl = document.getElementById("log");
  const levelSel = document.getElementById("log-level");
  const sourceSel = document.getElementById("log-source");
  const pauseBtn = document.getElementById("log-pause");
  const stateEl = document.getElementById("log-state");
  let lastId = 0;
  let paused = false;
  const MAX_ROWS = 1000;

  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const clock = ts => new Date(ts * 1000).toLocaleTimeString();
  function dur(sec) {
    if (sec == null) return "–";
    sec = Math.round(sec);
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`;
  }

  function row(e) {
    const who = e.character
      ? (e.slug ? `<a href="/c/${esc(e.slug)}">${esc(e.character)}</a>` : esc(e.character)) : "";
    return `<div class="log-row lvl-${esc(e.level)}">
      <span class="t">${clock(e.ts)}</span>
      <span class="src">${esc(e.source)}</span>
      <span class="who">${who}</span>
      <span class="msg">${esc(e.message)}</span></div>`;
  }

  async function pollLog(reset = false) {
    if (paused && !reset) return;
    if (reset) { lastId = 0; logEl.innerHTML = ""; }
    const params = new URLSearchParams({ after: lastId, limit: reset ? 300 : 200, level: levelSel.value, source: sourceSel.value });
    try {
      const rows = await (await fetch("/api/events?" + params)).json();
      if (rows.length) {
        lastId = Math.max(lastId, ...rows.map(r => r.id));
        logEl.insertAdjacentHTML("afterbegin", rows.map(row).join(""));  // rows arrive newest first
        while (logEl.children.length > MAX_ROWS) logEl.lastElementChild.remove();
      } else if (!logEl.children.length) {
        logEl.innerHTML = '<div class="muted empty">No activity yet.</div>';
      }
      stateEl.textContent = paused ? "paused" : `live · updated ${new Date().toLocaleTimeString()}`;
    } catch (e) {
      stateEl.textContent = "connection lost, retrying…";
    }
  }

  async function pollJobs() {
    const el = document.getElementById("jobs");
    try {
      const jobs = await (await fetch("/api/jobs?limit=8")).json();
      if (!jobs.length) { el.innerHTML = '<span class="muted">No jobs yet.</span>'; return; }
      el.innerHTML = jobs.map(j => {
        const pct = j.total ? Math.min(100, 100 * j.done / j.total) : 0;
        const state = j.stalled ? "stalled" : j.status;
        const rate = j.done && j.elapsed ? `${dur(j.elapsed / j.done)} each` : "";
        return `<div class="job job-${state}">
          <div class="job-head"><b>${esc(j.name)}</b>
            <span class="pill st-${state}">${state === "stalled" ? "no update for 10+ min" : state}</span>
            <span class="muted small">${j.done}/${j.total} · started ${clock(j.started)} · ${dur(j.elapsed)}${rate ? " · " + rate : ""}${j.eta ? " · ETA " + dur(j.eta) : ""}</span></div>
          <div class="bar"><span class="${j.status === "failed" ? "bad" : j.status === "finished" ? "ok" : "gen"}" style="width:${pct}%"></span></div>
          ${j.current && j.status === "running" ? `<div class="small">Now: ${esc(j.current)}</div>` : ""}
          ${j.message ? `<div class="small muted">${esc(j.message)}</div>` : ""}
        </div>`;
      }).join("");
    } catch (e) { el.innerHTML = '<span class="muted">Cannot load jobs.</span>'; }
  }

  async function pollTts() {
    const el = document.getElementById("tts-detail");
    try {
      const s = await (await fetch("/api/status")).json();
      const t = s.tts || {};
      if (!t.ok) { el.innerHTML = `<span class="pill warn">offline</span> <span class="small">${esc(t.error || "")}</span>`; return; }
      const slots = Array.isArray(t.indextts2) ? t.indextts2.length : "?";
      el.innerHTML = `<div><span class="pill ok">online</span></div>
        <div class="small">Line slots: <b>${t.line_slots_free ?? "?"}</b> free of ${t.line_slots ?? slots}</div>
        <div class="small">Voice design: ${esc(t.voicedesign?.status ?? "?")}</div>`;
    } catch (e) { el.textContent = "cannot reach the studio"; }
  }

  levelSel.addEventListener("change", () => pollLog(true));
  sourceSel.addEventListener("change", () => pollLog(true));
  pauseBtn.addEventListener("click", () => {
    paused = !paused;
    pauseBtn.textContent = paused ? "Resume" : "Pause";
    if (!paused) pollLog();
    stateEl.textContent = paused ? "paused" : "live";
  });

  pollLog(true); pollJobs(); pollTts();
  setInterval(pollLog, 2000);
  setInterval(pollJobs, 3000);
  setInterval(pollTts, 5000);
})();
