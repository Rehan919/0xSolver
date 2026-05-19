/**
 * 0xSolver — Frontend Logic
 * Socket.IO streaming, terminal emulator, flag display, status management.
 */
(function () {
  "use strict";

  const MAX_ITER = 15;
  const $ = (s) => document.querySelector(s);

  // ── DOM refs ────────────────────────────────────────────────────────────────
  const form          = $("#solve-form");
  const solveBtn      = $("#solve-btn");
  const btnText       = $("#btn-text");
  const btnIcon       = $("#btn-icon");
  const termOutput    = $("#terminal-output");
  const statusText    = $("#status-text");
  const categoryBadge = $("#category-badge");
  const flagBanner    = $("#flag-banner");
  const flagValue     = $("#flag-value");
  const noFlagBanner  = $("#no-flag-banner");
  const iterFill      = $("#iter-fill");
  const iterLabel     = $("#iter-label");
  const fileInput     = $("#file-input");
  const fileInfo      = $("#file-info");
  const dropzone      = $("#dropzone");
  const clearBtn      = $("#clear-btn");
  const copyBtn       = $("#copy-btn");
  const copyFlagBtn   = $("#copy-flag-btn");
  const viewTraceBtn  = $("#view-trace-btn");
  const toast         = $("#toast");
  const ollamaDot     = $("#status-dot");
  const ollamaLabel   = $("#status-label");

  let currentIter = 0;
  let lastResult  = null;
  let rawBuffer   = "";   // accumulates raw LLM tokens

  // ── Socket ──────────────────────────────────────────────────────────────────
  const socket = io({ transports: ["websocket", "polling"] });

  socket.on("connect", () => {
    setStatus("READY", "");
  });

  socket.on("disconnect", () => {
    setStatus("DISCONNECTED", "failed");
  });

  socket.on("stream", (data) => {
    appendRaw(data.text || "");
  });

  socket.on("done", (data) => {
    _solving = false;
    lastResult = data;
    setLoading(false);
    flushRawBuffer();
    showResult(data);
  });

  socket.on("status", (data) => {
    if (data.status === "running") {
      setStatus("RUNNING...", "running");
    } else if (data.status === "aborted") {
      setStatus("ABORTED", "failed");
      setLoading(false);
      appendLine("[0xSolver] Solve aborted.", "t-error");
    }
  });

  let _solving = false;

  // ── Ollama status check ─────────────────────────────────────────────────────
  async function checkOllama() {
    try {
      const r = await fetch("/api/status");
      const d = await r.json();
      if (d.ollama) {
        ollamaDot.className = "status-dot online";
        const model = d.models.find(m => m.includes("deepseek")) || d.primary || "model";
        ollamaLabel.textContent = model.split(":")[0].toUpperCase();
      } else {
        ollamaDot.className = "status-dot offline";
        ollamaLabel.textContent = "OFFLINE";
      }
    } catch {
      ollamaDot.className = "status-dot offline";
      ollamaLabel.textContent = "OFFLINE";
    }
  }
  checkOllama();
  setInterval(checkOllama, 30000);

  // ── Form submit ─────────────────────────────────────────────────────────────
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    startSolve();
  });

  async function startSolve() {
    const challenge = $("#challenge").value.trim();
    const url       = $("#url-input").value.trim();
    const category  = $("#category").value;

    if (!challenge && !url && !(fileInput.files.length > 0)) {
      showToast("Provide a challenge description, file, or URL.", 3000);
      return;
    }

    resetOutput();
    setLoading(true);
    setStatus("RUNNING...", "running");
    currentIter = 0;
    updateIterBar(0);

    appendLine(`[0xSolver] Initializing solve...`, "system");
    if (category) appendLine(`[0xSolver] Category forced: ${category.toUpperCase()}`, "system");

    // File upload → use REST API (multipart)
    if (fileInput.files.length > 0) {
      const fd = new FormData();
      if (challenge) fd.append("challenge", challenge);
      fd.append("file", fileInput.files[0]);
      if (url) fd.append("url", url);
      if (category) fd.append("category", category);

      try {
        const resp = await fetch("/api/solve", { method: "POST", body: fd });
        const data = await resp.json();
        lastResult = data;
        showResult(data);
        if (data.category) showCategoryBadge(data.category);
      } catch (err) {
        showError("Upload failed: " + err.message);
      }
      setLoading(false);
      return;
    }

    // No file → WebSocket streaming
    _solving = true;
    socket.emit("solve", { challenge, url: url || null, category: category || null });
  }

  // ── Abort ─────────────────────────────────────────────────────────────────
  solveBtn.addEventListener("click", (e) => {
    if (_solving) {
      e.preventDefault();
      socket.emit("abort");
      setStatus("ABORTING...", "running");
    }
  });

  // ── Raw token buffer & smart parser ─────────────────────────────────────────
  // Buffer raw tokens, then flush to styled lines when we hit newlines.
  function appendRaw(text) {
    rawBuffer += text;
    // Flush complete lines
    const lines = rawBuffer.split("\n");
    rawBuffer = lines.pop(); // keep incomplete line in buffer
    lines.forEach(line => renderLine(line));
  }

  function flushRawBuffer() {
    if (rawBuffer.trim()) {
      renderLine(rawBuffer);
      rawBuffer = "";
    }
  }

  function renderLine(line) {
    const trimmed = line.trim();
    if (!trimmed) return;

    let cls = "t-raw";
    if (/^\[Iteration\s*\d+/i.test(trimmed)) {
      const m = trimmed.match(/(\d+)\/(\d+)/);
      if (m) {
        currentIter = parseInt(m[1]);
        updateIterBar(currentIter);
        appendLine(`── Iteration ${m[1]} / ${m[2]} ──`, "system");
        return;
      }
    }
    if (/THOUGHT\s*:/i.test(trimmed))    cls = "t-thought";
    else if (/ACTION\s*:/i.test(trimmed))     cls = "t-action";
    else if (/OBSERVE|OBSERVATION/i.test(trimmed)) cls = "t-obs";
    else if (/\[TOOL\]/i.test(trimmed))       cls = "t-tool";
    else if (/FLAG|FINAL_ANSWER/i.test(trimmed)) cls = "t-flag";
    else if (/ERROR|EXCEPTION|TIMEOUT/i.test(trimmed)) cls = "t-error";
    else if (/\[0xSolver\]/i.test(trimmed)) cls = "t-system";

    appendLine(line, cls);
  }

  function appendLine(text, cls = "t-raw") {
    const el = document.createElement("div");
    el.className = cls;
    el.textContent = text;
    termOutput.appendChild(el);
    termOutput.parentElement.scrollTop = termOutput.parentElement.scrollHeight;
  }

  function updateIterBar(iter) {
    const pct = Math.min((iter / MAX_ITER) * 100, 100);
    iterFill.style.width = pct + "%";
    iterLabel.textContent = `${iter} / ${MAX_ITER}`;
  }

  // ── Result display ───────────────────────────────────────────────────────────
  function showResult(data) {
    flushRawBuffer();
    if (data.category) showCategoryBadge(data.category);
    updateIterBar(data.iterations || currentIter);

    if (data.error && !data.flag) {
      showError(data.error);
      return;
    }

    if (data.flag) {
      appendLine("", "t-raw");
      appendLine(`🚩 FLAG: ${data.flag}`, "t-flag");
      setStatus("FLAG FOUND", "success");
      flagValue.textContent = data.flag;
      flagBanner.classList.remove("hidden");
      noFlagBanner.classList.add("hidden");
      // Copy flag on appear
      if (navigator.clipboard) navigator.clipboard.writeText(data.flag).catch(() => {});
    } else {
      setStatus(`NO FLAG (${data.iterations} iters)`, "failed");
      flagBanner.classList.add("hidden");
      noFlagBanner.classList.remove("hidden");
    }
  }

  function showCategoryBadge(cat) {
    categoryBadge.textContent = cat.toUpperCase();
    categoryBadge.className = `meta-badge cat-${cat} visible`;
  }

  function showError(msg) {
    appendLine("[ERROR] " + msg, "t-error");
    setStatus("ERROR", "failed");
    setLoading(false);
  }

  // ── UI state helpers ─────────────────────────────────────────────────────────
  function setLoading(loading) {
    if (loading) {
      _solving = true;
      const s = $("#active-spinner");
      if (s) s.remove();
      btnIcon.textContent = "\u25A0";  // stop square
      btnText.textContent = "ABORT";
      solveBtn.style.background = "linear-gradient(135deg, #7f0000, #ef4444)";
      solveBtn.style.boxShadow = "0 0 8px #ef444488";
      solveBtn.disabled = false;
    } else {
      _solving = false;
      const s = $("#active-spinner");
      if (s) s.remove();
      btnIcon.textContent = "\u26A1";
      btnText.textContent = "SOLVE";
      solveBtn.style.background = "";
      solveBtn.style.boxShadow = "";
      solveBtn.disabled = false;
    }
  }

  function setStatus(text, cls) {
    statusText.textContent = text;
    statusText.className = "meta-status " + (cls || "");
  }

  function resetOutput() {
    termOutput.innerHTML = "";
    rawBuffer = "";
    flagBanner.classList.add("hidden");
    noFlagBanner.classList.add("hidden");
    categoryBadge.className = "meta-badge";
    updateIterBar(0);
  }

  // ── Category quick-pick ──────────────────────────────────────────────────────
  document.querySelectorAll(".cat-badge").forEach(btn => {
    btn.addEventListener("click", () => {
      const cat = btn.dataset.cat;
      $("#category").value = cat;
      document.querySelectorAll(".cat-badge").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });

  // ── Dropzone ─────────────────────────────────────────────────────────────────
  if (dropzone) {
    dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("drag-over"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("drag-over");
      if (e.dataTransfer.files.length) {
        fileInput.files = e.dataTransfer.files;
        updateFileInfo(e.dataTransfer.files[0]);
      }
    });
  }

  fileInput && fileInput.addEventListener("change", () => {
    if (fileInput.files.length) updateFileInfo(fileInput.files[0]);
    else fileInfo.textContent = "";
  });

  function updateFileInfo(file) {
    const kb = (file.size / 1024).toFixed(1);
    fileInfo.textContent = `${file.name}  (${kb} KB)`;
    const display = $("#dropzone-display");
    if (display) {
      display.querySelector(".dropzone-text").textContent = file.name;
      display.querySelector(".dropzone-hint").textContent = `${kb} KB — ready`;
    }
  }

  // ── Buttons ──────────────────────────────────────────────────────────────────
  clearBtn && clearBtn.addEventListener("click", resetOutput);

  copyBtn && copyBtn.addEventListener("click", () => {
    const text = Array.from(termOutput.querySelectorAll("div"))
      .map(el => el.textContent).join("\n");
    navigator.clipboard.writeText(text).then(() => showToast("Output copied!"));
  });

  copyFlagBtn && copyFlagBtn.addEventListener("click", () => {
    navigator.clipboard.writeText(flagValue.textContent)
      .then(() => showToast("Flag copied to clipboard!"));
  });

  viewTraceBtn && viewTraceBtn.addEventListener("click", () => {
    if (lastResult && lastResult.sid) {
      window.location.href = `/result/${lastResult.sid}`;
    } else {
      showToast("No trace available for this solve.");
    }
  });

  // ── Toast helper ─────────────────────────────────────────────────────────────
  let toastTimer = null;
  function showToast(msg, duration = 2200) {
    toast.textContent = msg;
    toast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.add("hidden"), duration);
  }

})();
