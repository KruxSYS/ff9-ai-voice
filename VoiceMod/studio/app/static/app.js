// FF9 Voice Studio front end: playback, review actions, casting actions, keyboard shortcuts.
(() => {
  const audio = new Audio();
  let playingBtn = null;
  let queue = [];

  function toast(msg, err = false, ms = 3500) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.className = err ? "err" : "";
    t.style.display = "block";
    clearTimeout(t._h);
    t._h = setTimeout(() => (t.style.display = "none"), ms);
  }

  async function api(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || r.statusText);
    return data;
  }

  function stop() {
    audio.pause();
    if (playingBtn) playingBtn.classList.remove("playing");
    playingBtn = null;
  }

  function play(btn) {
    if (!btn || btn.disabled) return false;
    if (playingBtn === btn && !audio.paused) { stop(); queue = []; return true; }
    stop();
    audio.src = btn.dataset.src + (btn.dataset.src.includes("?") ? "" : "?t=" + Date.now() % 100000);
    audio.play().catch(e => toast("Cannot play: " + e.message, true));
    playingBtn = btn;
    btn.classList.add("playing");
    const line = btn.closest(".line");
    if (line) focusLine(line, false);
    return true;
  }

  audio.addEventListener("ended", () => {
    stop();
    while (queue.length) {
      const next = queue.shift();
      if (play(next)) return;
    }
  });
  audio.addEventListener("error", () => { if (playingBtn) toast("Audio not available", true); stop(); });

  // ---- focus + keyboard
  let focused = null;
  function focusLine(el, scroll = true) {
    if (focused) focused.classList.remove("focus");
    focused = el;
    if (el) { el.classList.add("focus"); if (scroll) el.scrollIntoView({ block: "nearest" }); }
  }

  async function setStatus(line, status) {
    let note;
    if (status === "rejected") {
      note = prompt("What is wrong with this line? (optional)", "");
      if (note === null) return;
    }
    try {
      await api(`/api/lines/${line.dataset.id}/status`, { status, note });
      line.className = line.className.replace(/status-\w+/, "status-" + status);
      const pill = line.querySelector(".pill.status");
      if (pill) pill.textContent = status;
      toast(status === "approved" ? "Approved" : "Rejected");
    } catch (e) { toast(e.message, true); }
  }

  async function generate(line, btn) {
    if (btn) btn.disabled = true;
    toast("Generating a new take…", false, 60000);
    try {
      const r = await api(`/api/lines/${line.dataset.id}/generate`, {});
      toast(`New take ready (seed ${r.seed}). Reloading…`);
      setTimeout(() => location.reload(), 600);
    } catch (e) { toast(e.message, true, 6000); if (btn) btn.disabled = false; }
  }

  document.addEventListener("click", e => {
    const playBtn = e.target.closest(".play-btn");
    if (playBtn) { e.preventDefault(); queue = []; play(playBtn); return; }
    const act = e.target.closest(".act");
    if (act) { setStatus(act.closest(".line"), act.dataset.status); return; }
    const gen = e.target.closest(".gen-btn");
    if (gen) { generate(gen.closest(".line"), gen); return; }
    const line = e.target.closest(".line");
    if (line && !e.target.closest("a")) focusLine(line, false);
  });

  const playAll = document.getElementById("play-all");
  if (playAll) playAll.addEventListener("click", () => {
    queue = [...document.querySelectorAll(".line .play-btn:not(:disabled)")];
    if (!queue.length) { toast("Nothing generated on this page yet"); return; }
    play(queue.shift());
  });

  document.addEventListener("keydown", e => {
    if (e.target.matches("input, textarea, select")) return;
    const lines = [...document.querySelectorAll(".line")];
    if (!lines.length) return;
    const i = focused ? lines.indexOf(focused) : -1;
    if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); focusLine(lines[Math.min(lines.length - 1, i + 1)]); }
    else if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); focusLine(lines[Math.max(0, i - 1)]); }
    else if (e.key === " " && focused) { e.preventDefault(); queue = []; play(focused.querySelector(".play-btn")); }
    else if (e.key === "a" && focused) { setStatus(focused, "approved").then(() => focusLine(lines[Math.min(lines.length - 1, i + 1)])); }
    else if (e.key === "r" && focused) { setStatus(focused, "rejected"); }
    else if (e.key === "g" && focused) { generate(focused, focused.querySelector(".gen-btn")); }
  });

  // ---- character profile + casting
  const profile = document.querySelector(".profile");
  if (profile) {
    const slug = profile.dataset.slug;
    const form = document.getElementById("profile-form");
    const values = () => Object.fromEntries(new FormData(form).entries());
    form.addEventListener("submit", async e => {
      e.preventDefault();
      try { await api(`/api/characters/${slug}`, values()); toast("Saved"); } catch (err) { toast(err.message, true); }
    });
    const design = document.getElementById("design-btn");
    if (design) design.addEventListener("click", async () => {
      design.disabled = true;
      toast("Designing 3 voices… this takes about 30–60 s", false, 120000);
      try {
        await api(`/api/characters/${slug}`, values());
        await api(`/api/characters/${slug}/design`, { n: 3 });
        location.reload();
      } catch (err) { toast(err.message, true, 8000); design.disabled = false; }
    });
  }
  document.querySelectorAll(".choose-btn").forEach(b => b.addEventListener("click", async () => {
    const cid = b.closest(".cand").dataset.cid;
    if (!confirm("Use this as the character's permanent voice? All lines will be generated with it.")) return;
    try { await api(`/api/candidates/${cid}/choose`); location.reload(); } catch (err) { toast(err.message, true); }
  }));
  document.querySelectorAll(".cand-reject").forEach(b => b.addEventListener("click", async () => {
    const cand = b.closest(".cand");
    try { await api(`/api/candidates/${cand.dataset.cid}/reject`); cand.classList.add("rejected"); b.remove(); }
    catch (err) { toast(err.message, true); }
  }));

  // ---- running jobs indicator (header, every page)
  async function pollActiveJobs() {
    const el = document.getElementById("job-status");
    if (!el) return;
    try {
      const jobs = await (await fetch("/api/jobs?active=1")).json();
      if (!jobs.length) { el.textContent = "no jobs running"; el.className = "pill muted"; return; }
      const j = jobs[0];
      const more = jobs.length > 1 ? ` (+${jobs.length - 1})` : "";
      el.textContent = `● ${j.name} ${j.done}/${j.total}${more}`;
      el.title = j.current ? `Now: ${j.current}` : "Background job running";
      el.className = j.stalled ? "pill warn" : "pill running";
    } catch (e) { /* studio restarting; try again on the next tick */ }
  }
  pollActiveJobs();
  setInterval(pollActiveJobs, 5000);

  // ---- TTS status pill
  fetch("/api/status").then(r => r.json()).then(s => {
    const el = document.getElementById("tts-status");
    if (!el) return;
    if (s.tts && s.tts.ok) {
      const slots = s.tts.line_slots ?? "?";
      el.textContent = `TTS online · ${s.tts.line_slots_free ?? "?"}/${slots} free`;
      el.className = "pill ok";
    } else {
      el.textContent = s.tts_configured ? "TTS offline" : "TTS not configured";
      el.className = "pill warn";
      el.title = (s.tts && s.tts.error) || "";
    }
  }).catch(() => {});
})();
