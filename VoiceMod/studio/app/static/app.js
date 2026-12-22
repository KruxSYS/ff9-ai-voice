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

  // Swap in the server's current version of one line, so edits and new takes show without a page reload.
  async function refreshLine(line) {
    const r = await fetch(`/api/lines/${line.dataset.id}/row${line.dataset.who ? "?who=1" : ""}`);
    if (!r.ok) throw new Error("could not refresh the line");
    const box = document.createElement("div");
    box.innerHTML = await r.text();
    const fresh = box.querySelector(".line");
    const path = line.querySelector(".id");             // scene pages show that scene's own path
    if (path) fresh.querySelector(".id").replaceWith(path);
    if (playingBtn && line.contains(playingBtn)) stop();
    const wasFocused = focused === line;
    line.replaceWith(fresh);
    if (wasFocused) { focused = null; focusLine(fresh, false); }
    return fresh;
  }

  async function generate(line, btn) {
    if (line.dataset.busy) return line;
    line.dataset.busy = "1";
    if (btn) btn.disabled = true;
    toast("Generating a new take…", false, 120000);
    try {
      const r = await api(`/api/lines/${line.dataset.id}/generate`, {});
      const fresh = await refreshLine(line);
      toast(`New take ready (seed ${r.seed})`);
      play(fresh.querySelector(".play-btn"));
      return fresh;
    } catch (e) {
      toast(e.message, true, 6000);
      delete line.dataset.busy;
      if (btn) btn.disabled = false;
      return null;
    }
  }

  // ---- line editor
  const config = JSON.parse(document.getElementById("studio-config")?.textContent || "{}");

  function el(tag, props = {}, ...children) {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...children);
    return e;
  }

  function slider(label, value, max) {
    const out = el("output", { textContent: value.toFixed(2) });
    const input = el("input", { type: "range", min: 0, max, step: 0.05, value });
    input.addEventListener("input", () => { out.textContent = (+input.value).toFixed(2); wrap.classList.toggle("on", +input.value > 0); });
    const wrap = el("label", { className: "slider" + (value > 0 ? " on" : "") }, el("span", { textContent: label }), input, out);
    return { wrap, input };
  }

  async function openEditor(line) {
    const open = line.querySelector(".editor");
    if (open) { open.querySelector("textarea").focus(); return; }
    let data;
    try {
      const r = await fetch(`/api/lines/${line.dataset.id}`);
      if (!r.ok) throw new Error("could not load the line");
      data = await r.json();
    } catch (e) { toast(e.message, true); return; }
    if (line.querySelector(".editor")) return;

    const text = el("textarea", { value: data.spoken_text, rows: Math.min(6, 2 + Math.floor(data.spoken_text.length / 110)), maxLength: 2000 });
    text.setAttribute("aria-label", "What the voice says");
    const chips = el("div", { className: "chips" }, el("span", { className: "muted small", textContent: "Insert sound:" }));
    for (const name of config.effects || []) {
      const chip = el("button", { type: "button", className: "btn chip", textContent: name });
      chip.addEventListener("click", () => {
        const before = text.value.slice(0, text.selectionStart), after = text.value.slice(text.selectionEnd);
        const token = (before && !/\s$/.test(before) ? " " : "") + `{${name}}` + (after && !/^\s/.test(after) ? " " : "");
        text.setRangeText(token, text.selectionStart, text.selectionEnd, "end");
        text.focus();
      });
      chips.append(chip);
    }
    const sliders = {}, emo = el("div", { className: "sliders" });
    for (const name of config.emotions || []) {
      sliders[name] = slider(name, data.emotion_dict[name] || 0, 1);
      emo.append(sliders[name].wrap);
    }
    const alpha = slider("overall strength", data.emo_alpha ?? 0.55, 1);
    alpha.wrap.title = "How strongly the emotions colour the voice. Above about 0.8 the character starts to sound less like themselves.";

    const takes = el("div", { className: "takes" });
    if (data.takes.length) {
      takes.append(el("div", { className: "muted small", textContent: "Takes, newest first:" }));
      for (const t of data.takes.slice(0, 12)) {
        const row = el("div", { className: "take" },
          Object.assign(el("button", { type: "button", className: "btn play-btn", textContent: "▶", title: "Play this take" })),
          el("span", { className: "small muted", textContent: new Date(t.created * 1000).toLocaleString() + (t.duration ? ` · ${t.duration.toFixed(1)}s` : "") }));
        row.querySelector(".play-btn").dataset.src = `/audio/take/${t.id}`;
        if (t.id === data.current_take) row.append(el("span", { className: "pill ok", textContent: "in use" }));
        else {
          const use = el("button", { type: "button", className: "btn", textContent: "Use this take" });
          use.addEventListener("click", async () => {
            try { await api(`/api/lines/${line.dataset.id}/current/${t.id}`); await refreshLine(line); toast("Take switched"); }
            catch (e) { toast(e.message, true); }
          });
          row.append(use);
        }
        if (t.spoken && t.spoken !== data.spoken_text) row.append(el("span", { className: "small muted ellipsis", textContent: `“${t.spoken}”`, title: t.spoken }));
        takes.append(row);
      }
    }

    const button = (label, cls, title, fn) => {
      const b = el("button", { type: "button", className: "btn " + cls, textContent: label, title });
      b.addEventListener("click", fn);
      return b;
    };
    const save = async (thenGenerate, reset) => {
      const buttons = editor.querySelectorAll(".edit-actions .btn");
      buttons.forEach(b => (b.disabled = true));
      try {
        const emotion = Object.fromEntries(Object.entries(sliders).map(([k, s]) => [k, +s.input.value]));
        await api(`/api/lines/${line.dataset.id}/direction`,
                  reset ? { reset: true } : { spoken_text: text.value, emotion, emo_alpha: +alpha.input.value });
        if (thenGenerate) {
          if (!(await generate(line))) buttons.forEach(b => (b.disabled = false));   // keep the editor open on failure
        } else { await refreshLine(line); toast(reset ? "Back to the script's version" : "Saved"); }
      } catch (e) { toast(e.message, true, 6000); buttons.forEach(b => (b.disabled = false)); }
    };
    const actions = el("div", { className: "row edit-actions" },
      button("Save & generate", "primary", "Save and make a new take (Ctrl+Enter)", () => save(true)),
      button("Save", "", "Save the text without making a new take yet", () => save(false)),
      button("Cancel", "", "Close without saving (Esc)", () => { editor.remove(); focusLine(line, false); }));
    if (data.edited) actions.append(button("Reset to script", "bad", "Undo your edits and go back to the original text and emotion", () => save(false, true)));

    const editor = el("div", { className: "editor" },
      el("div", { className: "muted small", textContent: "What the voice says (the text shown in the game does not change):" }),
      text, chips, emo, alpha.wrap, actions, takes);
    editor.addEventListener("keydown", e => {
      if (e.key === "Escape") { e.preventDefault(); editor.remove(); focusLine(line, false); }
      else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save(true); }
    });
    line.append(editor);
    focusLine(line, false);
    text.focus();
  }

  document.addEventListener("click", e => {
    const playBtn = e.target.closest(".play-btn");
    if (playBtn) { e.preventDefault(); queue = []; play(playBtn); return; }
    const act = e.target.closest(".act");
    if (act) { setStatus(act.closest(".line"), act.dataset.status); return; }
    const gen = e.target.closest(".gen-btn");
    if (gen) { generate(gen.closest(".line"), gen); return; }
    const edit = e.target.closest(".edit-btn");
    if (edit) { openEditor(edit.closest(".line")); return; }
    if (e.target.closest(".editor")) return;
    const line = e.target.closest(".line");
    if (line && !e.target.closest("a")) focusLine(line, false);
  });

  const playAll = document.getElementById("play-all");
  if (playAll) playAll.addEventListener("click", () => {
    queue = [...document.querySelectorAll(".line .play .play-btn:not(:disabled)")];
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
    else if (e.key === "e" && focused && !e.ctrlKey && !e.metaKey) { e.preventDefault(); openEditor(focused); }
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
